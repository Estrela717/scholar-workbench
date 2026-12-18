"""Page-level parsing and bidirectional reference anchors. No user-provided filesystem paths."""
from __future__ import annotations

import re
from functools import lru_cache
from fastapi import APIRouter,HTTPException
from fastapi.responses import Response
from . import bibliography
from . import render
from .pdfworker import scan_tables as scan_tables
from .db import connect,document

router=APIRouter()


def page_guard(doc_id,page):
    item=document(doc_id)
    if not item or not 1<=page<=item["page_count"]:
        raise HTTPException(404,"文献或页码不存在")
    return item


@router.get("/api/documents/{doc_id}/mentions/{label}")
def mentions(doc_id:str,label:str):
    if not re.fullmatch(r"[A-Za-z0-9+-]{1,20}",label):
        raise HTTPException(400,"书目标号无效")
    with connect() as db:
        ref=db.execute("SELECT * FROM paper_references WHERE doc_id=? AND label=?",(doc_id,label)).fetchone()
        if not ref:
            raise HTTPException(404,"没有对应书目")
        if not bibliography.ENTRY.match(ref['text']):
            return {"items":[],"explicit":False}
        fragments=db.execute("SELECT id,ordinal,page,heading,text FROM chunks "
                             "WHERE doc_id=? AND kind NOT IN ('reference','heading') AND instr(text,'[')>0 "
                             "ORDER BY ordinal",(doc_id,))
        data=[]
        for row in fragments:
            if label not in bibliography.labels(row["text"]):
                continue
            marker=next(m for m in bibliography.MARKERS.finditer(row["text"]) if label in bibliography.labels(m[0]))
            data.append({**dict(row),"text":bibliography.flat(row["text"][max(0,marker.start()-80):marker.end()+85])})
            if len(data)>=120:
                break
    return {"items":data,"explicit":True}


def structures(doc_id,page):
    item=page_guard(doc_id,page)
    if item["status"] not in ("ready","indexing"):
        raise HTTPException(409,"请等待页面解析完成")
    with connect() as db:
        rev=db.execute("SELECT min(id) FROM chunks WHERE doc_id=? AND page=?",(doc_id,page)).fetchone()[0]
    return cached_structures(doc_id,page,rev)


@lru_cache(maxsize=36)
def cached_structures(doc_id,page,revision):
    with connect() as db:
        rows=[dict(r) for r in db.execute("SELECT id,text,bbox,kind FROM chunks WHERE doc_id=? AND page=? ORDER BY ordinal",(doc_id,page))]
    return render.run(doc_id,page,"structures",revision=revision,rows=rows)


@router.get("/api/documents/{doc_id}/pages/{page}/structures")
def page_structures(doc_id:str,page:int):
    return structures(doc_id,page)


@router.get("/api/documents/{doc_id}/pages/{page}/region/{kind}/{idx}")
def region(doc_id:str,page:int,kind:str,idx:int):
    if kind not in ("figures","tables") or idx<0:
        raise HTTPException(404,"图表不存在")
    parts=structures(doc_id,page)[kind]
    if idx>=len(parts):
        raise HTTPException(404,"未找到这个图表")
    image=render.run(doc_id,page,"region",box=parts[idx]["bbox"])
    return Response(image,media_type="image/png",headers={"Cache-Control":"private,max-age=3600"})
