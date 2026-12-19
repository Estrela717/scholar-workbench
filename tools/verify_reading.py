"""Live, resumable translation and image-to-LaTeX check on a public sample. No cloud API needed."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / "data-national")
from app import formulas, jobs, language, llm
from app.db import connect, now


def verify():
    if llm.API_BASE:
        raise RuntimeError("This test is restricted to a local Ollama instance")
    with connect() as db:
        p = db.execute(
            "SELECT id,page_count,chunk_count,filename FROM documents WHERE filename='1706.03762v1.pdf' AND status='ready'"
        ).fetchone()
        if not p:
            raise RuntimeError("Import the public v1 PDF first")
        formula = db.execute(
            "SELECT id,page FROM chunks WHERE doc_id=? AND text LIKE '%Attention(%' AND text LIKE '%softmax%' ORDER BY ordinal LIMIT 1",
            (p["id"],),
        ).fetchone()
    data = {
        "file": p["filename"],
        "pages": p["page_count"],
        "chunks": p["chunk_count"],
        "started": now(),
        "model": llm.MODEL,
    }
    if formula:
        try:
            r = formulas.transcribe(formula["id"])
            data["latex"] = {k: r[k] for k in ("model", "latex", "reviewed")} | {"page": formula["page"]}
            print("Formula", data["latex"], flush=True)
        except Exception as exc:
            data["formula_error"] = str(exc)[:160]
            print("Formula", type(exc).__name__, flush=True)
    with connect() as db:
        count = db.execute(
            "SELECT count(*) FROM translations t JOIN chunks c ON c.id=t.chunk_id WHERE doc_id=?", (p["id"],)
        ).fetchone()[0]
        data["cached_on_start"] = count
        db.execute(
            "INSERT OR REPLACE INTO translation_jobs(doc_id,status,total,updated_at) VALUES(?,'queued',?,?)",
            (p["id"], p["chunk_count"], now()),
        )
    start = time.perf_counter()
    retry = "--retry" in sys.argv
    if retry:
        with connect() as db:
            candidates = db.execute(
                "SELECT c.id FROM chunks c JOIN translations t ON t.chunk_id=c.id "
                "WHERE c.doc_id=? AND t.model=?",
                (p["id"], language.REVIEW),
            ).fetchall()
        data["retry_count"] = len(candidates)
        for candidate in candidates:
            language.translate_chunk(candidate[0], force=True)
    jobs.translate_document(p["id"])
    data["elapsed_s"] = round(time.perf_counter() - start, 2)
    with connect() as db:
        job = db.execute("SELECT * FROM translation_jobs WHERE doc_id=?", (p["id"],)).fetchone()
        data["job"] = {k: job[k] for k in ["status", "error", "completed", "total", "updated_at"]}
        results = db.execute(
            "SELECT c.text,t.text AS translated,t.model,c.page FROM translations t JOIN chunks c ON c.id=t.chunk_id WHERE c.doc_id=? ORDER BY c.ordinal",
            (p["id"],),
        ).fetchall()
    if "--audit" in sys.argv:
        classified = []
        for s in results:
            value, model = language.classify(s["text"], s["translated"], s["model"])
            classified.append({**dict(s), "model": model, "translated": value})
        results = classified
    data["counts"] = Counter(s["model"] for s in results)
    data["pages_with_cache"] = len({s["page"] for s in results})
    data["keep_regions"] = sum(len(language.ISLAND.findall(s["text"])) for s in results)
    data["keep_passed"] = sum(
        1 for s in results for m in language.ISLAND.finditer(s["text"]) if m.group() in s["translated"]
    )
    data["missing_numerals"] = sum(
        bool(Counter(language.DIGITS.findall(s["text"])) - Counter(language.DIGITS.findall(s["translated"])))
        for s in results
    )
    data["has_han"] = sum(bool(re.search(r"[\u4e00-\u9fff]", s["translated"])) for s in results)
    output = ROOT / "artifacts/national" / ("reading-retry.json" if retry else "reading.json")
    if "--audit" in sys.argv:
        output = output.with_name("reading-audit.json")
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(data, flush=True)
    if job["status"] != "done" or len(results) != p["chunk_count"]:
        raise SystemExit("Some passages are not ready")


if __name__ == "__main__":
    verify()
