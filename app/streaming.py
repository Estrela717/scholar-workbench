"""Streaming adapters. Deliver only answer text, never model reasoning or tool arguments."""

import json

import httpx

from . import llm


def _content(parts):
    buffer = ""
    inside = False
    for value in parts:
        buffer += value
        while buffer:
            tag = "</think>" if inside else "<think>"
            pos = buffer.lower().find(tag)
            if pos >= 0:
                if pos and not inside:
                    yield buffer[:pos]
                buffer = buffer[pos + len(tag) :]
                inside = not inside
                continue
            # Keep incomplete tags across chunks, including providers splitting '<think>'.
            tail = next(
                (
                    i
                    for i in range(min(len(tag) - 1, len(buffer)), 0, -1)
                    if tag.startswith(buffer[-i:].lower())
                ),
                0,
            )
            visible = buffer[: len(buffer) - tail]
            if visible and not inside:
                yield visible
            buffer = buffer[len(buffer) - tail :]
            break
    if buffer and not inside and not "<think>".startswith(buffer.lower()):
        yield buffer


def provider_text(response, compatible):
    completed = False
    for line in response.iter_lines():
        if not line or line.startswith(":"):
            continue
        if compatible:
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                completed = True
                break
            data = json.loads(raw)
            if data.get("error"):
                raise llm.ModelUnavailable("模型服务中断了本次生成。")
            if not data.get("choices"):
                continue
            choice = data["choices"][0]
            if choice.get("finish_reason") in ("length", "content_filter"):
                raise llm.ModelUnavailable("生成达到服务上限，已撤回不完整的草稿。")
            completed |= choice.get("finish_reason") == "stop"
            yield choice.get("delta", {}).get("content") or ""
        else:
            data = json.loads(line)
            if data.get("error"):
                raise llm.ModelUnavailable("本地模型没有完成生成。")
            if data.get("done_reason") == "length":
                raise llm.ModelUnavailable("生成达到长度上限，请缩短问题重试。")
            yield data.get("message", {}).get("content") or ""
            completed |= bool(data.get("done"))
    if not completed:
        raise llm.ModelUnavailable("连接提前结束，已撤回不完整的草稿。")


def generate(system, prompt, max_tokens=1500, schema=None):
    compatible = bool(llm.API_BASE)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    payload = {"model": llm.MODEL, "messages": messages, "stream": True}
    headers = {}
    if compatible:
        url = llm.API_BASE + "/chat/completions"
        if llm.API_KEY:
            headers["Authorization"] = "Bearer " + llm.API_KEY
        payload.update(temperature=0.1, max_tokens=max_tokens)
        if schema:
            payload["response_format"] = {"type": "json_object"}
    else:
        url = llm.OLLAMA + "/api/chat"
        thinking = llm.MODEL.lower().split(":")[0] == "qwen3"
        payload.update(
            think=thinking,
            keep_alive="15m",
            options={
                "temperature": 0.1,
                "seed": 42,
                "num_ctx": llm.CONTEXT,
                "num_predict": max_tokens + 2048 if thinking else max_tokens,
            },
        )
        if schema:
            payload["format"] = schema
            payload["options"]["temperature"] = 0
    try:
        stream = httpx.stream if compatible else llm._LOCAL_CLIENT.stream
        with llm.MODEL_LOCK, stream("POST", url, json=payload, headers=headers, timeout=360) as response:
            response.raise_for_status()
            yield from _content(provider_text(response, compatible))
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise llm.ModelUnavailable("模型连接或返回格式异常，本次仅展示检索到的原文。") from exc
