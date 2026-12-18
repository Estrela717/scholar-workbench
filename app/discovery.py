"""Discover, trace and prioritize papers without treating API abstracts as full-text evidence."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from . import catalog, recommend, reproducibility, tracking, triage
from .db import connect, now
from .run_api import owner

router = APIRouter()


def identity(request):
    key = owner(request)
    if key is None:
        raise HTTPException(400, "请使用工作台打开个人研究空间")
    return key


class Query(BaseModel):
    q: str = Field(default="", max_length=300)
    mode: Literal["topic", "title", "latest", "samples"] = "topic"
    refresh: bool = False


@router.post("/api/discover")
def find(query: Query, request: Request):
    who = identity(request)
    value = query.q.strip()
    if query.mode == "samples":
        response = catalog.public_samples(value)
    else:
        try:
            response = catalog.search(
                value, newest=query.mode == "latest", title=query.mode == "title", refresh=query.refresh
            )
        except catalog.Unavailable as error:
            response = catalog.public_samples(value)
            if not response["results"]:
                raise HTTPException(502, str(error)) from error
            response["warning"] = "arXiv 暂不可用，以下为公开样本中匹配的历史记录。"
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
    results = recommend.rank(response["results"], who, newest=query.mode == "latest")
    target = catalog.identifier(value)
    if query.mode == "title" and not target:
        for r in results:
            r["title_similarity"] = triage.matching_title(value, r["title"])
        results.sort(key=lambda r: (r["title_similarity"], r["score"]), reverse=True)
    if target:
        results = [
            r
            for r in results
            if r["id"].lower() == target.lower() or catalog.base_id(r["id"]) == target.lower()
        ]
    return {**response, "results": results}


@router.get("/api/discover")
def get_search(q: str, request: Request, newest: bool = False):
    if len(q) > 300:
        raise HTTPException(400, "检索词过长")
    return find(Query(q=q, mode="latest" if newest else "topic"), request)


class Choice(BaseModel):
    arxiv_id: str = Field(min_length=1, max_length=80)


class Feedback(Choice):
    vote: Literal[-1, 0, 1]


class Repository(Choice):
    index: int = Field(default=0, ge=0, le=3)
    refresh: bool = False


@router.put("/api/discover/feedback")
def feedback(data: Feedback, request: Request):
    who = identity(request)
    if not catalog.lookup(data.arxiv_id):
        raise HTTPException(404, "未找到原始目录记录，请先检索论文")
    with connect() as db:
        if not data.vote:
            db.execute("DELETE FROM preferences WHERE owner=? AND arxiv_id=?", (who, data.arxiv_id))
        else:
            db.execute(
                "INSERT OR REPLACE INTO preferences VALUES(?,?,?,?)", (who, data.arxiv_id, data.vote, now())
            )
    return {"ok": True}


@router.post("/api/discover/code")
def check_repository(data: Repository):
    paper = catalog.lookup(data.arxiv_id)
    if paper is None:
        raise HTTPException(404, "请先检索论文，无法核验用户指定的外部地址")
    try:
        return reproducibility.inspect(paper, data.index, data.refresh)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except catalog.Unavailable as error:
        raise HTTPException(502, str(error)) from error


@router.get("/api/discover/references/{doc_id}")
def rank_references(doc_id: str):
    try:
        return triage.citation_report(doc_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/api/tracking")
def tracked(request: Request):
    who = identity(request)
    result = tracking.snapshot(who)
    return {**result, "results": recommend.rank(result["results"], who)}


class Subscription(BaseModel):
    topic: str = Field(min_length=2, max_length=150)
    enabled: bool = True
    interval_hours: int = Field(default=24, ge=1, le=168)

    @field_validator("topic")
    @classmethod
    def topic_valid(cls, value):
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("请填写追踪主题")
        catalog.parameters(value)
        return value


@router.put("/api/tracking")
def subscribe(data: Subscription, request: Request):
    who = identity(request)
    with connect() as db:
        if (
            db.execute(
                "SELECT COUNT(*) FROM subscriptions WHERE owner=? AND topic<>?", (who, data.topic)
            ).fetchone()[0]
            >= 12
        ):
            raise HTTPException(409, "每个研究空间最多追踪 12 个主题")
        db.execute(
            "INSERT INTO subscriptions(owner,topic,enabled,interval_hours) VALUES(?,?,?,?) "
            "ON CONFLICT(owner,topic) DO UPDATE SET enabled=excluded.enabled,interval_hours=excluded.interval_hours,"
            "next_run=CASE WHEN subscriptions.enabled<>excluded.enabled OR subscriptions.interval_hours<>excluded.interval_hours "
            "THEN 0 ELSE subscriptions.next_run END",
            (who, data.topic, int(data.enabled), data.interval_hours),
        )
    return {"ok": True}


@router.delete("/api/tracking")
def remove_subscription(data: Subscription, request: Request):
    with connect() as db:
        db.execute("DELETE FROM subscriptions WHERE owner=? AND topic=?", (identity(request), data.topic))
    return {"ok": True}


@router.post("/api/tracking/refresh")
def refresh_tracking(request: Request):
    return tracking.refresh_due(True, identity(request))


@router.post("/api/tracking/read")
def read_tracking(request: Request):
    with connect() as db:
        db.execute("UPDATE topic_papers SET is_new=0 WHERE owner=?", (identity(request),))
    return {"ok": True}
