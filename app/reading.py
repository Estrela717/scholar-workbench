"""Page-level parsing and bidirectional reference anchors. No user-provided filesystem paths."""

from __future__ import annotations

import re
from functools import lru_cache

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from . import bibliography, render, triage
from .db import connect, document
from .pdfworker import scan_tables as scan_tables

router = APIRouter()


def page_guard(doc_id, page):
    item = document(doc_id)
    if not item or not 1 <= page <= item["page_count"]:
        raise HTTPException(404, "文献或页码不存在")
    return item


def _reference_index(doc_id):
    # Cache by monotonically allocated row IDs, never by the PDF's filename.
    with connect() as db:
        latest = db.execute("SELECT max(id) FROM paper_references WHERE doc_id=?", (doc_id,)).fetchone()[0]
    return _ref_index(doc_id, latest)


@lru_cache(maxsize=24)
def _ref_index(doc_id, latest):
    with connect() as db:
        refs = db.execute(
            "SELECT label,text FROM paper_references WHERE doc_id=? ORDER BY id LIMIT 4000", (doc_id,)
        ).fetchall()
    return triage.surname_index(refs)


def cited_spans(text, index):
    output = []
    for label, match in triage.surname_matches(text, index):
        i, j = match.span()
        if "(" in match[0] and text[j : j + 1] == ")":
            j += 1
        output.append({"start": i, "end": j, "label": label, "text": text[i:j]})
    return output


def attach_citations(doc_id, chunks, words):
    """Join uniquely attributed author-year citations to the real page word boxes.

    Text offsets refer to Unicode code points. Restrict word alignment to the
    containing paragraph. Never turn a bare year or ambiguous surname into a link.
    """
    index = _reference_index(doc_id)
    if not index:
        return

    def term(word):
        return re.sub(r"[^a-z0-9À-ž]", "", word.casefold())

    for chunk in chunks:
        if chunk["kind"] in {"reference", "heading", "formula"}:
            continue
        found = cited_spans(chunk["text"], index)
        if not found:
            continue
        chunk["citations"] = found
        if not words:
            continue
        x, y, r, b = chunk["bbox"]
        visible = [
            (n, term(w[4]))
            for n, w in enumerate(words)
            if x - 1 <= (w[0] + w[2]) / 2 <= r + 1 and y - 1 <= (w[1] + w[3]) / 2 <= b + 1 and term(w[4])
        ]
        for match in found:
            key = [term(s) for s in match["text"].split() if term(s)]
            if len(key) < 2:
                continue
            for offset, (n, t) in enumerate(visible):
                span = visible[offset : offset + len(key)]
                if t == key[0] and [z[1] for z in span] == key:
                    for pos, _ in span:
                        if len(words[pos]) == 5:
                            words[pos] = [*words[pos], match["label"]]


@router.get("/api/documents/{doc_id}/mentions/{label}")
def mentions(doc_id: str, label: str):
    if not re.fullmatch(r"[A-Za-z0-9+-]{1,20}", label):
        raise HTTPException(400, "书目标号无效")
    alphabetic = _reference_index(doc_id)
    with connect() as db:
        ref = db.execute(
            "SELECT * FROM paper_references WHERE doc_id=? AND label=?", (doc_id, label)
        ).fetchone()
        if not ref:
            raise HTTPException(404, "没有对应书目")
        numeric = bool(bibliography.ENTRY.match(ref["text"]))
        if not numeric and label not in {value[0] for value in alphabetic.values()}:
            return {"items": [], "explicit": False, "style": "ambiguous"}
        fragments = db.execute(
            "SELECT id,ordinal,page,heading,text FROM chunks WHERE doc_id=? AND kind NOT IN "
            "('reference','heading','formula') ORDER BY ordinal",
            (doc_id,),
        )
        data = []
        for row in fragments:
            body = row["text"]
            if numeric:
                marker = next(
                    (m for m in bibliography.MARKERS.finditer(body) if label in bibliography.labels(m[0])),
                    None,
                )
            else:
                marker = next(
                    (m for key, m in triage.surname_matches(body, alphabetic) if key == label), None
                )
            if marker is None:
                continue
            data.append(
                {
                    **dict(row),
                    "text": bibliography.flat(body[max(0, marker.start() - 80) : marker.end() + 85]),
                    "marker": bibliography.flat(marker[0]),
                }
            )
            if len(data) >= 120:
                break
    return {"items": data, "explicit": numeric, "style": "bracket" if numeric else "author-year"}


def structures(doc_id, page):
    item = page_guard(doc_id, page)
    if item["status"] not in ("ready", "indexing"):
        raise HTTPException(409, "请等待页面解析完成")
    with connect() as db:
        rev = db.execute("SELECT min(id) FROM chunks WHERE doc_id=? AND page=?", (doc_id, page)).fetchone()[0]
    return cached_structures(doc_id, page, rev)


@lru_cache(maxsize=36)
def cached_structures(doc_id, page, revision):
    with connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT id,text,bbox,kind FROM chunks WHERE doc_id=? AND page=? ORDER BY ordinal",
                (doc_id, page),
            )
        ]
    return render.run(doc_id, page, "structures", revision=revision, rows=rows)


@router.get("/api/documents/{doc_id}/pages/{page}/structures")
def page_structures(doc_id: str, page: int):
    return structures(doc_id, page)


@router.get("/api/documents/{doc_id}/pages/{page}/region/{kind}/{idx}")
def region(doc_id: str, page: int, kind: str, idx: int):
    if kind not in ("figures", "tables") or idx < 0:
        raise HTTPException(404, "图表不存在")
    parts = structures(doc_id, page)[kind]
    if idx >= len(parts):
        raise HTTPException(404, "未找到这个图表")
    image = render.run(doc_id, page, "region", box=parts[idx]["bbox"])
    return Response(image, media_type="image/png", headers={"Cache-Control": "private,max-age=3600"})
