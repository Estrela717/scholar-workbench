"""Per-browser research history and cancellable newline-delimited JSON delivery."""

from __future__ import annotations

import asyncio
import hashlib
import json
import queue
import re
import threading

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from . import agent
from .db import connect

router = APIRouter()
slots = threading.BoundedSemaphore(4)


class Question(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    doc_ids: list[str] = Field(default_factory=list, max_length=30)
    agent: bool = False
    allow_external: bool = False
    parent: str | None = Field(default=None, max_length=60)

    @field_validator("query")
    @classmethod
    def trim(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("问题不能为空")
        return value

    @field_validator("doc_ids")
    @classmethod
    def ids(cls, value):
        if any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", v) for v in value):
            raise ValueError("文献编号无效")
        return list(dict.fromkeys(value))


def owner(request):
    import os

    token = request.headers.get("x-research-space", "")
    if re.fullmatch("[0-9a-f]{32,64}", token):
        return hashlib.sha256(token.encode()).hexdigest()
    return None if os.environ.get("PUBLIC_REVIEW_TOKEN") else "local"


@router.get("/api/runs")
def history(request: Request):
    with connect() as db:
        rows = db.execute(
            "SELECT id,question,created_at,scope,json_extract(result,'$.mode') AS mode "
            "FROM research_runs WHERE owner=? ORDER BY created_at DESC LIMIT 50",
            (owner(request),),
        )
        return [{**dict(r), "scope": json.loads(r["scope"])} for r in rows]


@router.get("/api/runs/{run_id}")
def get_run(run_id: str, request: Request):
    with connect() as db:
        row = db.execute(
            "SELECT question,created_at,result FROM research_runs WHERE id=? AND owner=?",
            (run_id, owner(request)),
        ).fetchone()
        if not row:
            raise HTTPException(404, "记录不存在或不属于当前研究空间")
        result = json.loads(row["result"])
        for s in result["sources"]:
            chunk = db.execute(
                "SELECT c.id FROM chunks c JOIN documents d ON d.id=c.doc_id "
                "WHERE c.id=? AND c.doc_id=? AND d.sha256=?",
                (s["id"], s["doc_id"], s["sha256"]),
            ).fetchone()
            s["archived"] = not bool(chunk)
        return {**result, "question": row["question"], "created_at": row["created_at"]}


@router.delete("/api/runs/{run_id}")
def forget(run_id: str, request: Request):
    with connect() as db:
        if not db.execute(
            "DELETE FROM research_runs WHERE id=? AND owner=?", (run_id, owner(request))
        ).rowcount:
            raise HTTPException(404, "记录不存在")
    return {"ok": True}


@router.post("/api/ask")
def answer(data: Question, request: Request):
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "本地模型任务较多，请稍后再试")
    try:
        return agent.run(**data.model_dump(), owner=owner(request))
    finally:
        slots.release()


@router.post("/api/ask/stream")
async def stream(data: Question, request: Request):
    space = owner(request)
    return stream_job(
        lambda send, stopped: agent.run(**data.model_dump(), owner=space, emit=send, cancelled=stopped)
    )


def stream_job(job):
    """Bounded back pressure, cooperative cancellation and keepalives for local model tasks."""
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "本地模型任务较多，请稍后再试")
    events = queue.Queue(maxsize=256)
    stopped = threading.Event()

    def send(event):
        while not stopped.is_set():
            try:
                events.put(event, timeout=0.25)
                return
            except queue.Full:
                continue
        raise InterruptedError()

    def worker():
        try:
            result = job(send, stopped)
            send({"type": "result", "result": result})
        except InterruptedError:
            pass
        except ValueError as error:
            if not stopped.is_set():
                send({"type": "error", "message": str(error)[:230]})
        except Exception:
            import logging

            logging.getLogger(__name__).exception("Research workflow failed")
            if not stopped.is_set():
                send({"type": "error", "message": "研究任务未完成，请缩小文献范围或检查模型连接后重试。"})
        finally:
            slots.release()

    async def body():
        try:
            yield '{"type":"start"}' + "\n"
            while not stopped.is_set():
                try:
                    event = await asyncio.to_thread(events.get, True, 1.5)
                except queue.Empty:
                    yield '{"type":"ping"}' + "\n"
                    continue
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if event["type"] in ("result", "error"):
                    break
        finally:
            stopped.set()

    threading.Thread(target=worker, name="research-run", daemon=True).start()
    return StreamingResponse(
        body(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )
