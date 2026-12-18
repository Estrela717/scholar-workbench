import json
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pymupdf as fitz

from . import llm, scan
from .config import EMBED_MODEL, FILES
from .db import connect, document, record
from .versions import version_pair

_IMPORTS = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdf-import")
OCR_LOCK = threading.Lock()
_ocr = None


def tokens(text):
    latin = re.findall(r"[a-z0-9]+", text.lower())
    chinese = re.findall(r"[\u4e00-\u9fff]+", text)
    return latin + [s[i : i + 2] for s in chinese for i in range(max(1, len(s) - 1))]


def recognize_pixels(pixels):
    global _ocr
    with OCR_LOCK:
        if _ocr is None:
            from rapidocr_onnxruntime import RapidOCR

            _ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=2)
        result, _ = _ocr(pixels)
    return result or []


def rapid_blocks(page):
    scale = min(1.7, 2700 / max(page.rect.width, page.rect.height, 1))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    pixels = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    result = recognize_pixels(pixels)
    blocks = []
    for points, text, confidence in result or []:
        if float(confidence) < 0.45:
            continue
        xs, ys = zip(*points)
        blocks.append(
            {
                "text": text,
                "bbox": [min(xs) / scale, min(ys) / scale, max(xs) / scale, max(ys) / scale],
                "kind": "ocr",
                "size": 10,
            }
        )
    return blocks


def ocr_blocks(page):
    primary = rapid_blocks(page)
    if scan.enabled() and (not primary or scan.prefer_english(primary)):
        with OCR_LOCK:
            english = scan.english_blocks(page)
        if scan.select_english(primary, english):
            return english
    return primary


def page_blocks(page):
    blocks = []
    for block in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]:
        if block["type"] != 0:
            continue
        lines, sizes = [], []
        for line in block["lines"]:
            lines.append("".join(span["text"] for span in line["spans"]))
            sizes.extend(span["size"] for span in line["spans"] if span["text"].strip())
        text = unicodedata.normalize("NFKC", "\n".join(lines).strip())
        text = re.sub(r"(?<=\w)-\n(?=\w)", "", text)
        if text:
            blocks.append(
                {
                    "text": text,
                    "bbox": list(block["bbox"]),
                    "kind": "paragraph",
                    "size": max(sizes) if sizes else 10,
                }
            )
    if sum(len(b["text"]) for b in blocks) < 40:
        blocks = ocr_blocks(page)
    # Split two-column reading bands at full-width blocks, then read left/right columns.
    width = page.rect.width
    full = sorted(
        [b for b in blocks if b["bbox"][0] < width * 0.35 and b["bbox"][2] > width * 0.65],
        key=lambda b: b["bbox"][1],
    )
    narrow = [b for b in blocks if b not in full]
    ordered = []
    for separator in full + [None]:
        end = separator["bbox"][1] if separator else float("inf")
        band = [b for b in narrow if b["bbox"][1] < end]
        narrow = [b for b in narrow if b["bbox"][1] >= end]
        left = [b for b in band if b["bbox"][0] < width * 0.48]
        right = [b for b in band if b["bbox"][0] >= width * 0.48]
        ordered.extend(sorted(left, key=lambda b: b["bbox"][1]))
        ordered.extend(sorted(right, key=lambda b: b["bbox"][1]))
        if separator:
            ordered.append(separator)
    return ordered


def split_text(text, limit=1600):
    if len(text) <= limit:
        return [text]
    parts = []
    while len(text) > limit:
        pos = max(text.rfind("\n", 0, limit), text.rfind(". ", 0, limit), text.rfind("。", 0, limit))
        if pos < limit // 2:
            pos = limit
        parts.append(text[: pos + 1].strip())
        text = text[pos + 1 :]
    if text.strip():
        parts.append(text.strip())
    return parts


def update_document(doc_id, **values):
    with connect() as db:
        db.execute(
            "UPDATE documents SET " + ",".join(f"{key}=?" for key in values) + " WHERE id=?",
            (*values.values(), doc_id),
        )


def parse_document(doc_id):
    # Every fitz import happens on the same worker. Page views are separate processes.
    try:
        _IMPORTS.submit(_parse_document, doc_id).result()
    except Exception as error:
        update_document(doc_id, status="error", error=f"{type(error).__name__}: {str(error)[:250]}")
        record("error", f"文献解析失败：{doc_id}")


def _parse_document(doc_id):
    item = document(doc_id)
    if not item:
        return
    update_document(doc_id, status="parsing", progress=0, error="")
    with connect() as db:
        db.execute("DELETE FROM paper_references WHERE doc_id=?", (doc_id,))
        db.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
    with fitz.open(FILES / f"{doc_id}.pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("文件已加密，请先提供可阅读的 PDF")
        count = len(pdf)
        update_document(doc_id, page_count=count)
        heading, ordinal, reference_mode = "", 0, False
        headings, warnings, page_sizes, first_blocks, first_text = [], [], [], [], ""
        figures = []
        for page_index in range(count):
            page = pdf[page_index]
            page_sizes.append([page.rect.width, page.rect.height])
            blocks = page_blocks(page)
            if any(b["kind"] == "ocr" for b in blocks):
                warnings.append(f"第 {page_index + 1} 页使用 OCR，公式和表格结构需人工核对")
            if not blocks:
                warnings.append(f"第 {page_index + 1} 页未识别到正文")
            if page_index == 0:
                first_blocks = blocks
                first_text = "\n".join(b["text"] for b in blocks)
            sizes = [b["size"] for b in blocks if len(b["text"]) > 60]
            normal_size = float(np.median(sizes)) if sizes else 10
            entries = []
            for block in blocks:
                text = block["text"]
                compact = " ".join(text.split())
                kind = block["kind"]
                if len(compact) < 180 and (
                    block["size"] > normal_size * 1.16
                    or re.match(r"^\d+(?:\.\d+){0,2}\s+[A-Z\u4e00-\u9fff]", compact)
                    or compact.lower()
                    in ("abstract", "references", "bibliography", "conclusion", "摘要", "参考文献")
                ):
                    kind = "heading"
                    heading = compact
                    number = re.match(r"^(\d+(?:\.\d+){0,2})\b", compact)
                    level = min(3, 1 + number.group(1).count(".")) if number else 1
                    headings.append(
                        {
                            "title": compact,
                            "page": page_index + 1,
                            "bbox": block["bbox"],
                            "level": level,
                            "ordinal": ordinal,
                        }
                    )
                if re.fullmatch(r"(?:\d+\.?\s+)?(?:references|bibliography|参考文献)[:：]?", compact, re.I):
                    reference_mode = True
                elif kind == "heading" and re.match(r"^(?:appendi(?:x|ces)\b|[A-Z]\s+[A-Z]|附录)", compact):
                    reference_mode = False
                elif re.match(r"^(Table|Figure|Fig\.|表\s*\d|图\s*\d)\s*\d*", compact, re.I):
                    kind = "caption"
                if reference_mode and kind != "heading":
                    kind = "reference"
                for part in split_text(text):
                    entries.append(
                        (doc_id, page_index + 1, ordinal, part, json.dumps(block["bbox"]), kind, heading)
                    )
                    ordinal += 1
            with connect() as db:
                db.executemany(
                    "INSERT INTO chunks(doc_id,page,ordinal,text,bbox,kind,heading) VALUES(?,?,?,?,?,?,?)",
                    entries,
                )
            # Keep figure positions, not all decoded images, in metadata.
            for image in page.get_image_info():
                if len(figures) < 300:
                    figures.append({"page": page_index + 1, "bbox": list(image["bbox"])})
            update_document(
                doc_id, progress=round((page_index + 1) / max(count, 1) * 90), chunk_count=ordinal
            )
        metadata = pdf.metadata or {}
        outline = [
            {"title": t, "level": min(int(level), 3), "page": p}
            for level, t, p in pdf.get_toc()
            if 0 < p <= count and t.strip()
        ]
        if len(outline) >= 3:
            for h in outline:
                anchor = next(
                    (
                        x
                        for x in headings
                        if x["page"] == h["page"]
                        and re.sub(r"\W", "", h["title"]).lower() in re.sub(r"\W", "", x["title"]).lower()
                    ),
                    None,
                )
                if anchor:
                    h.update(ordinal=anchor["ordinal"], bbox=anchor["bbox"])
            headings = outline
    title_candidates = [
        b
        for b in first_blocks
        if len(" ".join(b["text"].split())) > 12
        and b["bbox"][1] < 350
        and b["bbox"][2] - b["bbox"][0] > 80
        and not re.match(r"^arxiv\s*:", b["text"], re.I)
    ]
    largest = max((b["size"] for b in title_candidates), default=10)
    title_parts = sorted(
        [b for b in title_candidates if b["size"] >= largest - 0.4], key=lambda b: b["bbox"][1]
    )
    inferred_title = (
        " ".join(b["text"] for b in title_parts if b["bbox"][1] < title_parts[0]["bbox"][1] + 90)
        if title_parts
        else item["filename"]
    )
    title = metadata.get("title", "").strip()
    if len(title) < 10 or title.lower().endswith(".pdf"):
        title = " ".join(inferred_title.split())[:300]
    from .frontmatter import header

    info = header(doc_id, title, metadata.get("author") or "")
    byline = info["byline"]
    authors = ", ".join(a["name"] for a in byline) or (metadata.get("author") or "")[:3000]
    arxiv_match = re.search(r"arXiv\s*[:\s]\s*(\d{4}\.\d{4,5})(v\d+)?", first_text, re.I)
    if not arxiv_match:
        arxiv_match = re.fullmatch(r"(\d{4}\.\d{4,5})(v\d+)?\.pdf", item["filename"], re.I)
    arxiv_id = "".join(x or "" for x in arxiv_match.groups()) if arxiv_match else ""
    doi_match = re.search(r"10\.\d{4,9}/[^\s<>]+", first_text)
    abstract = info["abstract"]
    year_match = re.search(r"\b(20[0-2]\d|19\d{2})\b(?!\.\d)", first_text)
    year = ("20" + arxiv_id[:2]) if arxiv_id else (year_match.group(0) if year_match else "")
    update_document(
        doc_id,
        title=title,
        authors=authors,
        abstract=abstract,
        arxiv_id=arxiv_id,
        doi=doi_match.group(0) if doi_match else "",
        year=year,
        warnings=json.dumps(warnings, ensure_ascii=False),
        metadata=json.dumps(
            {
                "headings": headings,
                "page_sizes": page_sizes,
                "figures": figures,
                "affiliations": info["affiliations"],
                "byline": byline,
            },
            ensure_ascii=False,
        ),
        progress=96,
    )
    extract_references(doc_id)
    update_document(doc_id, status="ready", progress=100)
    link_references()
    record("import", f"已解析《{title}》，{count} 页 / {ordinal} 个内容块")


def extract_references(doc_id):
    from .bibliography import extract

    extract(doc_id)


def link_references():
    from .network import relink

    relink()


def index_document(doc_id):
    item = document(doc_id)
    if not item or item["status"] not in ("ready", "indexing"):
        return
    try:
        update_document(doc_id, status="indexing", progress=0, error="")
        with connect() as db:
            total = db.execute("SELECT count(*) FROM chunks WHERE doc_id=?", (doc_id,)).fetchone()[0]
            done = db.execute(
                "SELECT count(*) FROM chunks WHERE doc_id=? AND embedding IS NOT NULL AND embedding_model=?",
                (doc_id, EMBED_MODEL),
            ).fetchone()[0]
        while done < total:
            with connect() as db:
                batch = db.execute(
                    "SELECT id,text FROM chunks WHERE doc_id=? AND (embedding IS NULL OR embedding_model<>?) "
                    "ORDER BY ordinal LIMIT 24",
                    (doc_id, EMBED_MODEL),
                ).fetchall()
            if not batch:
                break
            values = llm.embeddings([row["text"] for row in batch])
            if (
                len(batch) != len(values)
                or not np.isfinite(values).all()
                or not np.all(np.linalg.norm(values, axis=1) > 0)
            ):
                raise ValueError("嵌入批次缺失或包含无效向量")
            done += len(batch)
            with connect() as db:
                db.executemany(
                    "UPDATE chunks SET embedding=?,embedding_model=? WHERE id=?",
                    [
                        (value.astype(np.float32).tobytes(), EMBED_MODEL, row["id"])
                        for row, value in zip(batch, values)
                    ],
                )
                db.execute(
                    "UPDATE documents SET progress=? WHERE id=?", (round(done / max(total, 1) * 100), doc_id)
                )
        record("index", f"已建立《{item['title']}》的语义索引")
    except Exception as error:
        update_document(doc_id, error=f"语义索引未完成，可继续关键词检索：{type(error).__name__}")
    finally:
        update_document(doc_id, status="ready", progress=100)


def duplicates(doc_id):
    with connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT id,title,arxiv_id,filename,created_at,status FROM documents WHERE status IN ('ready','indexing') ORDER BY created_at DESC"
            )
        ]
        item = next((p for p in rows if p["id"] == doc_id), None)
        if not item:
            return []
        profile = fingerprint(db, item["id"])
        return [
            match
            for other in rows
            if other["id"] != doc_id
            and (match := duplicate_pair(item, other, profile, fingerprint(db, other["id"])))
        ]


def fingerprint(db, identifier):
    samples = db.execute(
        "SELECT text,embedding,embedding_model FROM chunks WHERE doc_id=? ORDER BY ordinal LIMIT 100",
        (identifier,),
    ).fetchall()
    terms = set(tokens(" ".join(s["text"] for s in samples)))
    values = [
        np.frombuffer(r["embedding"], dtype=np.float32)
        for r in samples[:80]
        if r["embedding"] and r["embedding_model"] == EMBED_MODEL
    ]
    vector = None
    if values and len({v.size for v in values}) == 1:
        mean = np.mean(values, axis=0)
        vector = mean / max(np.linalg.norm(mean), 1e-8)
    return terms, vector


def duplicate_pair(item, other, profile, other_profile):
    own, vector = profile
    terms, v2 = other_profile
    similarity = len(own & terms) / max(len(own | terms), 1)
    semantic = (
        float(vector @ v2) if vector is not None and v2 is not None and vector.size == v2.size else None
    )
    same_arxiv = bool(item["arxiv_id"]) and re.sub(r"v\d+$", "", item["arxiv_id"]) == re.sub(
        r"v\d+$", "", other["arxiv_id"]
    )
    if not (
        same_arxiv or similarity > 0.7 or (semantic is not None and semantic > 0.95 and similarity > 0.35)
    ):
        return None
    if same_arxiv and similarity < 0.18 and (semantic is None or semantic < 0.85):
        reason = "标识相同但正文重合较低，请核对标识"
        order = {"newer_id": None, "recommendation": "暂不建议覆盖。请先核对两个文件是否确为同一作品。"}
    else:
        reason = (
            "同一 arXiv 论文的版本"
            if same_arxiv
            else "语义与正文内容高度相似"
            if semantic and semantic > 0.95
            else "正文词项高度重合"
        )
        order = version_pair(item, other)
    return {
        **other,
        "score": round(similarity, 3),
        "semantic_score": round(semantic, 3) if semantic is not None else None,
        "reason": reason,
        **order,
    }


def version_inbox():
    """One content sample per paper, independent of filename. No PDF bytes or vectors leave the server."""
    with connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT id,title,arxiv_id,filename,created_at,status,json_extract(metadata,'$.kept_versions') AS kept "
                "FROM documents WHERE status IN ('ready','indexing') ORDER BY created_at DESC,id"
            )
        ]
        profiles = {r["id"]: fingerprint(db, r["id"]) for r in rows}
    kept = {r["id"]: set(json.loads(r.pop("kept") or "[]")) for r in rows}
    pairs = []
    for i, p in enumerate(rows):
        for q in rows[i + 1 :]:
            match = duplicate_pair(p, q, profiles[p["id"]], profiles[q["id"]])
            if match:
                acknowledged = q["id"] in kept[p["id"]] or p["id"] in kept[q["id"]]
                pairs.append({"current": p, "other": match, "acknowledged": acknowledged})
    return sorted(
        pairs, key=lambda t: (t["acknowledged"], not bool(t["other"]["newer_id"]), -t["other"]["score"])
    )
