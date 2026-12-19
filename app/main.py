import hashlib
import io
import json
import mimetypes
import os
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import catalog, formulas, language, llm, render, research, tracking
from .citations import bibtex, reference
from .clips import router as clip_router
from .config import EMBED_MODEL, FILES, ROOT
from .db import connect, decode_document, document, init_db, now, record
from .discovery import router as discovery_router
from .drafts import router as draft_router
from .frontier import router as frontier_router
from .jobs import translate_document
from .measurements import router as measurement_router
from .parser import duplicates, index_document, link_references, parse_document
from .reading import attach_citations
from .reading import router as reading_router
from .review_access import protect, review_sources, verify_library
from .run_api import Question
from .run_api import router as run_router
from .visual import router as visual_router

init_db()
# Windows registry associations can label .js as text/plain. Browser modules
# require a JavaScript MIME type; keep the production build portable.
mimetypes.init()
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


@asynccontextmanager
async def lifespan(app):
    from .db import recover_interrupted

    token = os.getenv("PUBLIC_REVIEW_TOKEN", "")
    if token:
        if len(token) < 24 or llm.API_BASE:
            raise RuntimeError("Reviewer instances require local inference and a long random password")
        verify_library()
    elif os.getenv("SCHOLAR_RECOVER_JOBS", "1") != "0":
        recover_interrupted()
    catalog.install_samples()
    stop = threading.Event()
    worker = threading.Thread(target=tracking.loop, args=(stop,), daemon=True)
    if not token:
        worker.start()
    try:
        yield
    finally:
        stop.set()
        render.shutdown()


app = FastAPI(title="知研 · Scholar Workbench", version="2.0.0", lifespan=lifespan)
app.middleware("http")(protect)
app.include_router(run_router)
app.include_router(reading_router)
app.include_router(frontier_router)
app.include_router(discovery_router)
app.include_router(draft_router)
app.include_router(clip_router)
app.include_router(visual_router)
app.include_router(measurement_router)


@app.exception_handler(llm.ModelUnavailable)
async def model_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)


def require_document(doc_id):
    item = document(doc_id)
    if not item:
        raise HTTPException(404, "文献不存在")
    return item


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": app.version,
        "local_only": not bool(os.environ.get("PUBLIC_REVIEW_TOKEN")),
    }


@app.get("/api/status")
def status():
    with connect() as db:
        count = db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        pages = db.execute("SELECT COALESCE(SUM(page_count),0) FROM documents").fetchone()[0]
        chunks = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        embedded = db.execute("SELECT COUNT(*) FROM chunks WHERE embedding IS NOT NULL").fetchone()[0]
        activity = [dict(r) for r in db.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 8")]
    review = bool(os.environ.get("PUBLIC_REVIEW_TOKEN"))
    model = llm.status()
    if review:
        model.pop("models", None)
    return {
        "documents": count,
        "pages": pages,
        "chunks": chunks,
        "embedded": embedded,
        "model": model,
        "activity": [] if review else activity,
        "review": review,
    }


@app.get("/api/review/sources")
def review_catalog():
    if not os.environ.get("PUBLIC_REVIEW_TOKEN"):
        return []
    return review_sources()


@app.get("/api/documents")
def documents(compact: bool = False):
    with connect() as db:
        if compact:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT d.id,d.title,d.filename,d.year,d.authors,d.arxiv_id,d.doi,d.page_count,d.chunk_count,d.status,"
                    "d.progress,d.created_at,d.starred,d.error,json_array_length(d.warnings) AS warning_count,"
                    "(SELECT count(*) FROM chunks c WHERE c.doc_id=d.id AND c.embedding_model=? "
                    "AND c.embedding IS NOT NULL) AS indexed_chunks,"
                    "(SELECT count(*) FROM paper_references r WHERE r.doc_id=d.id) AS reference_count,"
                    "(SELECT count(*) FROM chunks c JOIN translations t ON t.chunk_id=c.id WHERE c.doc_id=d.id) AS translated "
                    "FROM documents d ORDER BY d.created_at DESC",
                    (EMBED_MODEL,),
                )
            ]
        return [
            decode_document(row) for row in db.execute("SELECT * FROM documents ORDER BY created_at DESC")
        ]


MAX_PDF_BYTES = 256 * 1024 * 1024
PART_BYTES = 1024 * 1024


def save_pdf_stream(stream, filename, background, source_url=""):
    """Copy and hash a bounded stream without keeping a book-sized bytes object in RAM."""
    filename = Path(filename.replace("\\", "/")).name[:240] or "untitled.pdf"
    doc_id = uuid.uuid4().hex
    target = FILES / f"{doc_id}.pdf"
    staging = FILES / f".{doc_id}.part"
    digest = hashlib.sha256()
    total = 0
    installed = False
    try:
        with staging.open("xb") as output:
            while True:
                buf = stream.read(PART_BYTES)
                if not buf:
                    break
                if not total and not buf.lstrip(b"\xef\xbb\xbf \n\r\t").startswith(b"%PDF-"):
                    raise HTTPException(400, "文件不是有效 PDF")
                total += len(buf)
                if total > MAX_PDF_BYTES:
                    raise HTTPException(413, "单个 PDF 最大 256 MiB")
                digest.update(buf)
                output.write(buf)
        if total < 5:
            raise HTTPException(400, "PDF 为空或不完整")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT id FROM documents WHERE sha256=?", (digest.hexdigest(),)).fetchone()
            if existing:
                return {"duplicate": True, "document": document(existing["id"])}
            db.execute(
                "INSERT INTO documents(id,filename,title,sha256,created_at,source_url) VALUES(?,?,?,?,?,?)",
                (doc_id, filename, Path(filename).stem, digest.hexdigest(), now(), source_url),
            )
            staging.replace(target)
            installed = True
    except Exception:
        if installed:
            target.unlink(missing_ok=True)
        raise
    finally:
        staging.unlink(missing_ok=True)
    background.add_task(ingest, doc_id)
    return {"duplicate": False, "document": document(doc_id)}


def save_pdf(content, filename, background, source_url=""):
    return save_pdf_stream(io.BytesIO(content), filename, background, source_url)


def ingest(doc_id):
    parse_document(doc_id)
    if os.getenv("SCHOLAR_AUTO_INDEX", "0") != "1" or not llm.status()["embedding_available"]:
        return
    with connect() as db:
        changed = db.execute(
            "UPDATE documents SET status='indexing',progress=0 WHERE id=? AND status='ready'", (doc_id,)
        ).rowcount
    if changed:
        index_document(doc_id)


@app.post("/api/documents")
def upload(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    if file.size and file.size > MAX_PDF_BYTES:
        raise HTTPException(413, "单个 PDF 最大 256 MiB")
    return save_pdf_stream(file.file, file.filename or "untitled.pdf", background_tasks)


@app.get("/api/documents/{doc_id}")
def detail(doc_id: str):
    item = require_document(doc_id)
    with connect() as db:
        refs = [
            dict(r)
            for r in db.execute("SELECT * FROM paper_references WHERE doc_id=? ORDER BY id", (doc_id,))
        ]
        indexed = db.execute(
            "SELECT COUNT(*) FROM chunks WHERE doc_id=? AND embedding IS NOT NULL", (doc_id,)
        ).fetchone()[0]
        anchors = {
            r["ordinal"]: r["id"]
            for r in db.execute(
                "SELECT ordinal,id FROM chunks WHERE doc_id=? AND (kind='heading' OR page=1)", (doc_id,)
            )
        }
    for h in item["metadata"].get("headings", []):
        h["id"] = anchors.get(h.get("ordinal"))
    for a in item["metadata"].get("byline", []):
        a["anchors"] = [anchors[x] for x in a.get("anchor_ordinals", []) if x in anchors]
    return {**item, "references": refs, "duplicates": duplicates(doc_id), "indexed_chunks": indexed}


@app.get("/api/documents/{doc_id}/compare/{other_id}")
def compare_versions(doc_id: str, other_id: str):
    from .versions import compare

    current, other = require_document(doc_id), require_document(other_id)
    candidate = next((v for v in duplicates(doc_id) if v["id"] == other_id), None)
    if other_id == doc_id or not candidate:
        raise HTTPException(400, "请选择同一作品的两个版本")
    report = compare(current, other)
    return {**report, "recommendation": candidate["recommendation"], "newer_id": candidate["newer_id"]}


@app.get("/api/versions")
def version_warnings():
    from .parser import version_inbox

    return version_inbox()


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str):
    item = require_document(doc_id)
    if item["status"] in ("queued", "parsing", "indexing"):
        raise HTTPException(409, "请等待当前任务完成后删除")
    with connect() as db:
        db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    (FILES / f"{doc_id}.pdf").unlink(missing_ok=True)
    link_references()
    return {"ok": True}


@app.post("/api/documents/{doc_id}/parse")
def reparse(doc_id: str, background_tasks: BackgroundTasks):
    item = require_document(doc_id)
    if item["status"] in ("queued", "parsing", "indexing"):
        raise HTTPException(409, "任务正在运行")
    with connect() as db:
        db.execute("UPDATE documents SET status='queued' WHERE id=?", (doc_id,))
    background_tasks.add_task(ingest, doc_id)
    return {"queued": True}


@app.post("/api/documents/{doc_id}/index")
def index(doc_id: str, background_tasks: BackgroundTasks):
    item = require_document(doc_id)
    if item["status"] != "ready":
        raise HTTPException(409, "请等待解析完成")
    with connect() as db:
        changed = db.execute(
            "UPDATE documents SET status='indexing',progress=0 WHERE id=? AND status='ready'", (doc_id,)
        ).rowcount
        if not changed:
            raise HTTPException(409, "索引任务已经运行")
    background_tasks.add_task(index_document, doc_id)
    return {"queued": True}


@app.post("/api/documents/{doc_id}/star")
def star(doc_id: str):
    require_document(doc_id)
    with connect() as db:
        db.execute("UPDATE documents SET starred=1-starred WHERE id=?", (doc_id,))
    return {"ok": True}


@app.get("/api/documents/{doc_id}/file")
def pdf_file(doc_id: str):
    require_document(doc_id)
    return FileResponse(FILES / f"{doc_id}.pdf", media_type="application/pdf")


@app.get("/api/documents/{doc_id}/pages/{page}")
def page_details(doc_id: str, page: int, words: bool = False):
    item = require_document(doc_id)
    if not 1 <= page <= item["page_count"]:
        raise HTTPException(404, "页码不存在")
    with connect() as db:
        rows = db.execute(
            "SELECT c.id,c.page,c.ordinal,c.text,c.bbox,c.kind,c.heading,t.text AS translation,t.model AS translation_model,t.created_at AS stamp FROM chunks c LEFT JOIN translations t ON t.chunk_id=c.id WHERE c.doc_id=? AND c.page=? ORDER BY c.ordinal",
            (doc_id, page),
        ).fetchall()
        chunks = []
        for row in rows:
            entry = dict(row)
            entry["bbox"] = json.loads(entry["bbox"])
            original = entry["text"]
            value, model = entry["translation"], entry["translation_model"]
            entry["translation_revision"] = language.revision(original, value, model, entry.pop("stamp"))
            entry["translation"], entry["translation_model"] = language.classify(original, value, model)
            chunks.append(entry)
    sizes = item["metadata"].get("page_sizes", [])
    if page > len(sizes):
        raise HTTPException(409, "页面尚在解析，请稍后重试")
    layer = list(render.run(doc_id, page, "words")) if words else []
    attach_citations(doc_id, chunks, layer)
    return {"page": page, "size": sizes[page - 1], "chunks": chunks, "words": layer}


@app.get("/api/documents/{doc_id}/pages/{page}/image")
def page_image(doc_id: str, page: int):
    item = require_document(doc_id)
    if not 1 <= page <= item["page_count"]:
        raise HTTPException(404, "页码不存在")
    content = render.run(doc_id, page, "page")
    return Response(content, media_type="image/png", headers={"Cache-Control": "private,max-age=3600"})


@app.get("/api/documents/{doc_id}/pages/{page}/thumbnail")
def thumbnail(doc_id: str, page: int):
    """Small, browser-cached covers avoid rendering a full page for each row of the library."""
    item = require_document(doc_id)
    if not 1 <= page <= item["page_count"]:
        raise HTTPException(404, "页面不存在")
    content = render.run(doc_id, page, "thumbnail")
    return Response(content, media_type="image/jpeg", headers={"Cache-Control": "private,max-age=86400"})


@app.get("/api/passages/{chunk_id}/crop")
def passage_crop(chunk_id: int):
    """Render only the cited rectangle. The client cannot provide a local path or arbitrary crop."""
    with connect() as db:
        row = db.execute("SELECT doc_id,page,bbox FROM chunks WHERE id=?", (chunk_id,)).fetchone()
    if not row:
        raise HTTPException(404, "该段原文已移除")
    png = render.run(row["doc_id"], row["page"], "passage", box=json.loads(row["bbox"]))
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


class ResolveDuplicate(BaseModel):
    other_id: str
    action: str


@app.post("/api/documents/{doc_id}/resolve-duplicate")
def resolve_duplicate(doc_id: str, request: ResolveDuplicate):
    item = require_document(doc_id)
    other = require_document(request.other_id)
    if item["status"] != "ready" or other["status"] != "ready":
        raise HTTPException(409, "请等待两个版本都完成处理")
    if request.other_id not in [x["id"] for x in duplicates(doc_id)]:
        raise HTTPException(400, "这两篇文献没有被识别为重复版本")
    if request.action in ("replace", "discard_upload"):
        removed = other if request.action == "replace" else item
        kept = item if request.action == "replace" else other
        with connect() as db:
            db.execute("DELETE FROM documents WHERE id=?", (removed["id"],))
        (FILES / f"{removed['id']}.pdf").unlink(missing_ok=True)
        link_references()
        record("version", f"用户选择保留 {kept['title']}，移除另一版本")
        return {"ok": True, "kept_id": kept["id"]}
    elif request.action == "keep":
        with connect() as db:
            meta = item["metadata"]
            kept = meta.setdefault("kept_versions", [])
            if request.other_id not in kept:
                kept.append(request.other_id)
            db.execute(
                "UPDATE documents SET metadata=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), doc_id)
            )
    else:
        raise HTTPException(400, "未知操作")
    return {"ok": True}


class TranslationRequest(BaseModel):
    chunk_id: int | None = None
    force: bool = False
    text: str = Field(default="", max_length=10000)


@app.get("/api/documents/{doc_id}/translation")
def translation_job(doc_id: str):
    require_document(doc_id)
    with connect() as db:
        row = db.execute("SELECT * FROM translation_jobs WHERE doc_id=?", (doc_id,)).fetchone()
    return dict(row) if row else {"status": "none", "completed": 0, "total": 0}


@app.get("/api/documents/{doc_id}/translation/export")
def export_translation(doc_id: str):
    item = require_document(doc_id)
    with connect() as db:
        rows = db.execute(
            "SELECT c.page,c.text,c.ordinal,t.text AS translated,t.model FROM chunks c LEFT JOIN translations t ON t.chunk_id=c.id WHERE c.doc_id=? ORDER BY c.ordinal",
            (doc_id,),
        ).fetchall()
    output = [
        "# " + item["title"],
        "\n来源 " + (item["source_url"] or item["filename"]),
        "\nPDF SHA-256　" + item["sha256"],
        "\n段落编号以 PDF 内容块为准。公式、书目和代码可保留原文，自动译文请核对。",
    ]
    previous = None
    for r in rows:
        if previous != r["page"]:
            previous = r["page"]
            output.append(f"\n## 第 {previous} 页\n")
        translated, model = language.classify(r["text"], r["translated"], r["model"])
        flag = {
            language.ORIGINAL: "保留原文",
            language.REVIEW: "需要复核，保留原文",
            language.MANUAL: "读者校订",
            None: "未翻译",
        }.get(model, "机器翻译")
        output.append(
            f"\n<!-- page={previous} block={r['ordinal'] + 1} -->\n"
            + (f"**[{flag}]** " if flag else "")
            + (translated or r["text"])
        )
    return Response(
        "\n".join(output),
        media_type="text/markdown;charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="translation.md"'},
    )


@app.get("/api/documents/{doc_id}/translation/audit")
def translation_summary(doc_id: str):
    """Compute on demand. Avoid scanning a long book during job polling."""
    require_document(doc_id)
    counts = dict(generated=0, verbatim=0, review=0, manual=0, pending=0)
    issues = []
    with connect() as db:
        rows = db.execute(
            "SELECT c.id,c.ordinal,c.page,c.text,t.text AS translated,t.model FROM chunks c LEFT JOIN translations t "
            "ON c.id=t.chunk_id WHERE c.doc_id=? ORDER BY c.ordinal",
            (doc_id,),
        )
        for row in rows:
            _, model = language.classify(row["text"], row["translated"], row["model"])
            category = {
                None: "pending",
                language.ORIGINAL: "verbatim",
                language.MANUAL: "manual",
                language.REVIEW: "review",
            }.get(model, "generated")
            counts[category] += 1
            if category in ("review", "manual"):
                issues.append(
                    {
                        "page": row["page"],
                        "id": row["id"],
                        "ordinal": row["ordinal"],
                        "preview": " ".join(row["text"][:160].split()),
                        "status": category,
                    }
                )
    return {"counts": counts, "total": sum(counts.values()), "issues": issues}


class ManualTranslation(BaseModel):
    text: str = Field(min_length=1, max_length=50000)
    revision: str = Field(pattern="^[a-f0-9]{64}$")


@app.put("/api/documents/{doc_id}/translation/{chunk_id}")
def revise_translation(doc_id: str, chunk_id: int, data: ManualTranslation):
    if os.environ.get("PUBLIC_REVIEW_TOKEN"):
        raise HTTPException(403, "评审版不保存共享文献的人工校订。")
    try:
        return language.revise(doc_id, chunk_id, data.text, data.revision)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/documents/{doc_id}/translation")
def start_translation(doc_id: str, background_tasks: BackgroundTasks):
    item = require_document(doc_id)
    if item["status"] != "ready":
        raise HTTPException(409, "请等待文献处理完成")
    with connect() as db:
        row = db.execute("SELECT status FROM translation_jobs WHERE doc_id=?", (doc_id,)).fetchone()
        if row and row["status"] in ("running", "queued"):
            return {"status": row["status"]}
        db.execute(
            "INSERT OR REPLACE INTO translation_jobs(doc_id,status,total,updated_at) VALUES(?,'queued',?,?)",
            (doc_id, item["chunk_count"], now()),
        )
    background_tasks.add_task(translate_document, doc_id)
    return {"status": "queued"}


@app.post("/api/documents/{doc_id}/translation/cancel")
def cancel_translation(doc_id: str):
    require_document(doc_id)
    with connect() as db:
        db.execute(
            "UPDATE translation_jobs SET status='cancelled',updated_at=? WHERE doc_id=? AND status IN ('queued','running')",
            (now(), doc_id),
        )
    return {"ok": True}


@app.get("/api/export/bibtex")
def export_bibtex():
    with connect() as db:
        papers = db.execute("SELECT * FROM documents WHERE status='ready'").fetchall()
    output = bibtex([reference(paper) for paper in papers])
    return Response(
        output,
        media_type="text/plain;charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="library.bib"'},
    )


@app.post("/api/translate")
def translate(request: TranslationRequest):
    try:
        if request.chunk_id:
            return language.translate_chunk(
                request.chunk_id, request.force, persist=not os.environ.get("PUBLIC_REVIEW_TOKEN")
            )
        if not request.text.strip():
            raise HTTPException(400, "请输入需要翻译的正文")
        return {"text": language.translate(request.text), "cached": False, "model": llm.MODEL}
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/search")
def search(request: Question):
    sources, mode = research.retrieve(request.query, request.doc_ids)
    return {"sources": sources, "mode": mode}


@app.get("/api/graph")
def graph():
    return research.graph()


class ImportRequest(BaseModel):
    arxiv_id: str = Field(max_length=80)


@app.post("/api/discover/import")
def import_arxiv(request: ImportRequest, background_tasks: BackgroundTasks):
    identifier = catalog.identifier(request.arxiv_id)
    if not identifier:
        raise HTTPException(400, "不支持的 arXiv 编号")
    try:
        content = catalog.fetch_pdf(identifier)
        return save_pdf(
            content,
            identifier.replace("/", "_") + ".pdf",
            background_tasks,
            "https://arxiv.org/pdf/" + identifier,
        )
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except httpx.HTTPError as error:
        raise HTTPException(502, "论文下载失败，请稍后重试或手动上传 PDF") from error


@app.post("/api/csv")
async def csv_upload(file: UploadFile = File(...)):
    try:
        return research.parse_csv(await file.read(2_000_001))
    except (ValueError, UnicodeDecodeError) as error:
        raise HTTPException(400, str(error)) from error


@app.get("/api/formulas/{chunk_id}/image")
def preview_formula(chunk_id: int):
    try:
        content = formulas.preview(chunk_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    return Response(content, media_type="image/png", headers={"Cache-Control": "private,max-age=3600"})


@app.post("/api/formulas/{chunk_id}")
def transcribe_formula(chunk_id: int):
    try:
        return formulas.transcribe(chunk_id)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


class FormulaEdit(BaseModel):
    latex: str = Field(min_length=1, max_length=6000)


@app.put("/api/formulas/{chunk_id}")
def edit_formula(chunk_id: int, request: FormulaEdit):
    with connect() as db:
        if not db.execute("SELECT id FROM chunks WHERE id=?", (chunk_id,)).fetchone():
            raise HTTPException(404, "段落不存在")
        db.execute(
            "INSERT OR REPLACE INTO formulas(chunk_id,latex,model,reviewed,updated_at) VALUES(?,?,?,?,?)",
            (chunk_id, request.latex, "user-reviewed", 1, now()),
        )
    return {"ok": True}


@app.get("/api/formulas/{chunk_id}")
def get_formula(chunk_id: int):
    try:
        return formulas.current(chunk_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error


if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="frontend")
