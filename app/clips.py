"""Reader-selected passages. Only the library can supply evidence for a draft."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import citations, retrieval
from .db import connect, now
from .run_api import owner

router = APIRouter()
MAX_CLIPS = 120


def space(request):
    key = owner(request)
    if not key:
        raise HTTPException(400, "请从工作台打开研究空间")
    return key


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: str = Field(min_length=1, max_length=80)
    chunk_id: int = Field(ge=1, le=2**63 - 1)
    page: int = Field(ge=1, le=1000000)
    text: str = Field(min_length=1, max_length=24000)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    note: str = Field(max_length=1200)
    status: Literal["include", "pending", "exclude"]


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def current(db, record):
    row = db.execute(
        retrieval.FIELDS + "WHERE c.doc_id=? AND d.sha256=? AND c.page=? AND c.ordinal=? "
        "AND d.status IN ('ready','indexing')",
        (record["doc_id"], record["sha256"], record["page"], record["ordinal"]),
    ).fetchone()
    if not row or fingerprint(row["text"]) != record["text_sha256"]:
        return None
    return retrieval.source(row)


def unpack(db, record):
    snapshot = json.loads(record["snapshot"])
    src = current(db, record)
    return {
        **{
            k: record[k]
            for k in ("id", "text_sha256", "revision", "note", "status", "created_at", "updated_at")
        },
        "archived": src is None,
        "source": src or snapshot["source"],
        "reference": snapshot["reference"],
    }


def lookup(db, who, key, revision):
    result = db.execute("SELECT * FROM clips WHERE id=? AND owner=?", (key, who)).fetchone()
    if not result:
        raise HTTPException(404, "未找到当前研究空间的摘录")
    if result["revision"] != revision:
        raise HTTPException(409, "此摘录已在另一窗口更新。请先复制个人批注，再重新打开证据夹。")
    return result


@router.get("/api/clips")
def index(request: Request):
    who = space(request)
    with connect() as db:
        return [
            unpack(db, r)
            for r in db.execute(
                "SELECT * FROM clips WHERE owner=? ORDER BY updated_at DESC LIMIT ?", (who, MAX_CLIPS)
            )
        ]


@router.post("/api/clips")
def capture(data: Capture, request: Request):
    who = space(request)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            retrieval.FIELDS
            + "WHERE c.doc_id=? AND c.id=? AND c.page=? AND d.status IN ('ready','indexing')",
            (data.doc_id, data.chunk_id, data.page),
        ).fetchone()
        if not row or data.text != row["text"]:
            raise HTTPException(409, "当前内容与库中段落不一致，请从阅读页重新摘录原文")
        src = retrieval.source(row)
        key = (who, data.doc_id, src["sha256"], src["ordinal"], data.page, fingerprint(row["text"]))
        exists = db.execute(
            "SELECT * FROM clips WHERE owner=? AND doc_id=? AND sha256=? AND ordinal=? AND page=? AND text_sha256=?",
            key,
        ).fetchone()
        if exists:
            return unpack(db, exists)
        if db.execute("SELECT COUNT(*) FROM clips WHERE owner=?", (who,)).fetchone()[0] >= MAX_CLIPS:
            raise HTTPException(409, f"当前证据夹已满，最多保存 {MAX_CLIPS} 段。请先导出并移除旧段落。")
        paper = db.execute("SELECT * FROM documents WHERE id=?", (data.doc_id,)).fetchone()
        snapshot = json.dumps(dict(source=src, reference=citations.reference(paper)), ensure_ascii=False)
        date = now()
        ident = uuid.uuid4().hex
        db.execute(
            "INSERT INTO clips(id,owner,doc_id,sha256,ordinal,page,text_sha256,snapshot,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (ident, *key, snapshot, date, date),
        )
        return unpack(db, lookup(db, who, ident, 1))


@router.put("/api/clips/{key}")
def revise(key: str, data: Review, request: Request):
    who = space(request)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = lookup(db, who, key, data.revision)
        if data.status == "include" and current(db, row) is None:
            raise HTTPException(409, "段落已发生变化，请对照原页重新摘录")
        db.execute(
            "UPDATE clips SET note=?,status=?,revision=revision+1,updated_at=? WHERE id=? AND owner=?",
            (data.note.strip(), data.status, now(), key, who),
        )
        return unpack(db, lookup(db, who, key, data.revision + 1))


@router.delete("/api/clips/{key}")
def remove(key: str, request: Request, revision: int = Query(ge=1)):
    who = space(request)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        lookup(db, who, key, revision)
        db.execute("DELETE FROM clips WHERE id=? AND owner=?", (key, who))
    return {"ok": True}


def originals(db, who, keys):
    """Reload by owner and content. Notes and user-supplied metadata never enter generation."""
    rows = []
    for key in keys:
        saved = db.execute(
            "SELECT * FROM clips WHERE owner=? AND id=? AND status='include'", (who, key)
        ).fetchone()
        if not saved or not (source := current(db, saved)):
            raise ValueError("摘录未核对、已失效或不属于当前研究空间，请在证据夹中重新选择。")
        if any(r["doc_id"] == source["doc_id"] for r in rows):
            raise ValueError("生成时每篇文献限选一段，请在证据夹中重新选择。")
        rows.append(source)
    return rows
