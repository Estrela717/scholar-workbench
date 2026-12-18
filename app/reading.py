"""Page-level parsing and bidirectional reference anchors. No user-provided filesystem paths."""
from __future__ import annotations

import json
import re
from functools import lru_cache
import pymupdf as fitz
from fastapi import APIRouter,HTTPException
from fastapi.responses import Response
from . import bibliography
from .config import FILES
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


def pictures(page,tables):
    """Combine raster objects with connected drawing groups, excluding page-sized scan backgrounds."""
    output=[]
    rect=page.rect
    def add(box,kind):
        region=fitz.Rect(box)&rect
        area=region.get_area()
        if not area or min(region.width,region.height)<28 or area<.004*rect.get_area() or area>.86*rect.get_area():
            return
        if any((fitz.Rect(t["bbox"])&region).get_area()>area*.62 for t in [*output,*tables]):
            return
        output.append({"bbox":list(region),"kind":kind})
    for img in page.get_image_info()[:120]:
        add(img["bbox"],"raster")
    try:
        if len(output)<18:
            for region in page.cluster_drawings(x_tolerance=6,y_tolerance=6)[:140]:
                add(region,"vector")
    except (ValueError,RuntimeError,AttributeError,TypeError):
        pass
    return output[:18]


def scan_tables(rows):
    """Conservative row reconstruction for image-only pages, kept separate from vector tables."""
    lines=[]
    for r in sorted(rows,key=lambda item:json.loads(item["bbox"])[1]):
        box=json.loads(r["bbox"])
        center=(box[1]+box[3])/2
        if not lines or center-lines[-1][0]>max(3,(box[3]-box[1])*.6):
            lines.append((center,[]))
        lines[-1][1].append((box,r["text"]))
    candidates=[]
    band=[]
    def finish():
        if len(band)<3:
            return
        flat=[v for line in band for v in line]
        if sum(bool(re.search(r"\d",t)) for _,t in flat)<3:
            return
        bbox=fitz.Rect(flat[0][0])
        for box,_ in flat[1:]:
            bbox|=fitz.Rect(box)
        data=[[text for _,text in sorted(row,key=lambda v:v[0][0])] for row in band]
        candidates.append({"bbox":list(bbox),"rows":data,"row_count":len(data),
                           "col_count":max(map(len,data)),"mode":"ocr_rows"})
    for y,row in lines:
        if len(row)>=2 and all(len(t)<100 for _,t in row):
            band.append(row)
        else:
            finish()
            band=[]
    finish()
    return candidates[:5]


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
    tables=[]
    warnings=[]
    scan=any(r["kind"]=="ocr" for r in rows)
    with fitz.open(FILES/f"{doc_id}.pdf") as doc:
        current=doc[page-1]
        try:
            detected=current.find_tables()
            for t in detected.tables[:12]:
                if t.row_count>=2 and t.col_count>=2:
                    tables.append({"bbox":list(t.bbox),"rows":t.extract()[:160],"row_count":t.row_count,
                                   "col_count":t.col_count,"mode":"vector"})
        except Exception:
            warnings.append("表格自动解析未完成，请查看原图。")
        if scan and not tables:
            tables=scan_tables(rows)
            warnings.append("图像页的表格按 OCR 位置聚合为候选行，单元格边界有待核对。")
        figures=pictures(current,tables)
    captions=[{"id":r["id"],"text":r["text"],"bbox":json.loads(r["bbox"])} for r in rows if r["kind"]=="caption"]
    formulas=[{"id":r["id"],"text":r["text"],"bbox":json.loads(r["bbox"])} for r in rows
              if len(r["text"])<700 and re.search(r"[∑∏∫√∂∇]|\b(?:softmax|Attention|MultiHead)\s*\(|[=≈≤≥].*[+−×/]",r["text"])]
    return {"figures":figures,"tables":tables,"formula_candidates":formulas,"captions":captions,
            "warnings":warnings,"scan":scan,"note":"表格、图片和公式均由本页识别。请对照坐标与原图校正。"}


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
    with fitz.open(FILES/f"{doc_id}.pdf") as doc:
        sheet=doc[page-1]
        box=fitz.Rect(parts[idx]["bbox"])
        clip=fitz.Rect(box.x0-5,box.y0-5,box.x1+5,box.y1+5)&sheet.rect
        if clip.is_empty:
            raise HTTPException(404,"无效区域")
        scale=min(3,1600/max(clip.width,clip.height,1))
        image=sheet.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=clip,alpha=False).tobytes("png")
    return Response(image,media_type="image/png",headers={"Cache-Control":"private,max-age=3600"})
