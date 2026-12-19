"""Revision-aware, per-browser storage. Never attribute a manual edit to a verified model result."""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from . import clips, diagrams, writing
from .db import connect, now
from .run_api import owner, slots, stream_job

router = APIRouter()


def identity(request):
    key = owner(request)
    if key is None:
        raise HTTPException(400, "请先从工作台打开研究空间")
    return key


class Draft(BaseModel):
    kind: Literal["outline", "review", "future", "translate", "diagram"]
    topic: str = Field(min_length=1, max_length=50000)
    doc_ids: list[str] = Field(default_factory=list, max_length=30)
    clip_ids: list[str] = Field(default_factory=list, max_length=6)
    idea_key: str | None = Field(default=None, max_length=64)
    idea_scope: list[str] = Field(default_factory=list, max_length=150)
    pair_key: str | None = Field(default=None, max_length=64)

    @field_validator("clip_ids")
    @classmethod
    def valid_clips(cls, ids):
        if any(not re.fullmatch(r"[a-f0-9]{32}", value) for value in ids) or len(ids) != len(set(ids)):
            raise ValueError("摘录编号无效或重复")
        return ids

    @field_validator("doc_ids", "idea_scope")
    @classmethod
    def ids(cls, ids):
        if any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", x) for x in ids):
            raise ValueError("文献编号不合法")
        return list(dict.fromkeys(ids))

    @field_validator("topic")
    @classmethod
    def validate_topic(cls, v, info):
        if not v.strip():
            raise ValueError("输入内容为空")
        if info.data.get("kind") != "translate" and len(v) > 2000:
            raise ValueError("请将研究主题精简到 2000 个字符以内")
        return v.strip()


class Edit(BaseModel):
    text: str = Field(min_length=1, max_length=120000)
    revision: int = Field(ge=1)


class Paths(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=18)
    revision: int = Field(ge=1)

    @field_validator("paths")
    @classmethod
    def sizes(cls, values):
        if any(len(x) > 360 for x in values):
            raise ValueError("单条路径过长，请将关键节点精简到 10 个以内。")
        return values


def unpack(row):
    meta = json.loads(row["payload"])
    return {
        **meta,
        "id": row["id"],
        "kind": row["kind"],
        "title": row["title"],
        "text": row["text"],
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "edited": row["generated"] != row["text"],
        "original": row["generated"],
    }


def produce(data, who, send=None, stopped=None):
    started = time.perf_counter()
    steps = []

    def notify(message):
        if stopped and stopped.is_set():
            raise InterruptedError()
        step = {"detail": message, "elapsed_ms": round((time.perf_counter() - started) * 1000)}
        steps.append(step)
        if send:
            send({"type": "step", "step": step})

    args = data.model_dump(exclude={"clip_ids"})
    if data.clip_ids:
        if (
            data.kind not in ("review", "outline")
            or data.doc_ids
            or data.idea_key
            or data.pair_key
            or data.idea_scope
        ):
            raise ValueError("已选摘录仅可单独用于综述或大纲，请清除其他范围。")
        notify("核对已选摘录的文件指纹、段落内容与使用状态")
        with connect() as db:
            args["originals"] = clips.originals(db, who, data.clip_ids)
    result = writing.compose(**args, notify=notify)
    notify("保存原文锚点与可编辑草稿")
    key = uuid.uuid4().hex
    date = now()
    text = result.pop("text")
    meta = {**result, "input": data.model_dump(), "steps": steps}
    if stopped and stopped.is_set():
        raise InterruptedError()
    with connect() as db:
        if data.clip_ids:
            db.execute("BEGIN IMMEDIATE")
            if clips.originals(db, who, data.clip_ids) != args["originals"]:
                raise ValueError("写作过程中原文已发生变化，请重新核对选段。")
        db.execute(
            "INSERT INTO drafts(owner,id,kind,title,text,generated,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                who,
                key,
                data.kind,
                " ".join(data.topic.split())[:100],
                text,
                text,
                json.dumps(meta, ensure_ascii=False),
                date,
                date,
            ),
        )
        row = db.execute("SELECT * FROM drafts WHERE id=? AND owner=?", (key, who)).fetchone()
    return unpack(row)


@router.post("/api/write")
def generate(data: Draft, request: Request):
    who = identity(request)
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "模型任务较多，请稍后再试")
    try:
        return produce(data, who)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    finally:
        slots.release()


@router.post("/api/write/stream")
async def stream_draft(data: Draft, request: Request):
    who = identity(request)
    return stream_job(lambda send, stopped: produce(data, who, send, stopped))


@router.get("/api/notes")
def notes(request: Request):
    with connect() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,kind,title,revision,created_at,updated_at FROM drafts WHERE owner=? ORDER BY updated_at DESC LIMIT 100",
                (identity(request),),
            )
        ]


@router.get("/api/notes/{key}")
def read(key: str, request: Request):
    with connect() as db:
        row = db.execute("SELECT * FROM drafts WHERE owner=? AND id=?", (identity(request), key)).fetchone()
        if not row:
            raise HTTPException(404, "没有找到当前研究空间的草稿")
        data = unpack(row)
        for s in data.get("sources", []):
            s["archived"] = not bool(
                db.execute(
                    "SELECT 1 FROM chunks c JOIN documents d ON d.id=c.doc_id "
                    "WHERE c.doc_id=? AND c.id=? AND d.sha256=?",
                    (s.get("doc_id"), s.get("id"), s.get("sha256")),
                ).fetchone()
            )
    return data


@router.put("/api/notes/{key}")
def edit(key: str, data: Edit, request: Request):
    who = identity(request)
    if not data.text.strip():
        raise HTTPException(422, "请保留非空的草稿正文")
    with connect() as db:
        row = db.execute("SELECT kind,payload FROM drafts WHERE owner=? AND id=?", (who, key)).fetchone()
        if not row:
            raise HTTPException(404, "草稿不存在")
        if row["kind"] == "diagram":
            raise HTTPException(422, "结构图以节点与边为准，请从研究构想重新生成")
        if row["kind"] in {"outline", "review", "future"}:
            meta = json.loads(row["payload"])
            n = len(meta.get("references", []))
            body = data.text.split("## References", 1)[0]
            # The paper may cite its own [11] inside a verbatim extract. Only exempt
            # the exact quote on record, never text a user has newly put in quotation marks.
            for record in meta.get("evidence", []):
                if record.get("status") == "extract" and record.get("quote"):
                    body = body.replace("“" + record["quote"] + "”", "")
            if any(len(k) > 2 or not 1 <= int(k) <= n for k in re.findall(r"\[(\d+)\]", body)):
                raise HTTPException(422, "存在未关联的引用编号，请先检查文末 References")
        if not db.execute(
            "UPDATE drafts SET text=?,revision=revision+1,updated_at=? WHERE owner=? AND id=? AND revision=?",
            (data.text, now(), who, key, data.revision),
        ).rowcount:
            raise HTTPException(409, "草稿已在其他窗口更新，请复制当前内容，再打开最新版本。")
    return read(key, request)


@router.delete("/api/notes/{key}")
def delete(key: str, request: Request):
    with connect() as db:
        if not db.execute("DELETE FROM drafts WHERE owner=? AND id=?", (identity(request), key)).rowcount:
            raise HTTPException(404, "草稿不存在")
    return {"ok": True}


@router.put("/api/notes/{key}/topology")
def revise_topology(key: str, data: Paths, request: Request):
    who = identity(request)
    try:
        graph = diagrams.from_paths(data.model_dump())
        scripts = diagrams.compile_scripts(graph)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    with connect() as db:
        row = db.execute(
            "SELECT * FROM drafts WHERE owner=? AND id=? AND kind='diagram'", (who, key)
        ).fetchone()
        if not row:
            raise HTTPException(404, "未找到当前空间的方法图")
        meta = json.loads(row["payload"])
        meta.update(topology=graph, scripts=scripts, paths=data.paths)
        if not db.execute(
            "UPDATE drafts SET text=?,payload=?,revision=revision+1,updated_at=? "
            "WHERE owner=? AND id=? AND revision=?",
            (scripts["mermaid"], json.dumps(meta, ensure_ascii=False), now(), who, key, data.revision),
        ).rowcount:
            raise HTTPException(409, "图已更新，请先重新打开。")
    return read(key, request)
