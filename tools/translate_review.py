"""Precompute bilingual pages of the CC BY demonstration library on local Ollama.

A stopped translation resumes from the first uncached paragraph. Results are
excluded from Git and carry a separate state for text needing manual review.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(
    SCHOLAR_DATA_DIR=str(ROOT / "data-review"),
    LLM_BASE_URL="",
    LLM_API_KEY="",
    PUBLIC_REVIEW_TOKEN="",
    OLLAMA_URL="http://127.0.0.1:11434",
)

from app import jobs, language, llm
from app.db import connect, now
from app.review_access import verify_library


def run(keys):
    verify_library()
    if llm.API_BASE or not llm.status()["available"]:
        raise RuntimeError("Reviewer precomputation requires the local language model")
    with connect() as db:
        rows = db.execute(
            "SELECT id,filename,page_count,chunk_count FROM documents ORDER BY starred DESC,created_at"
        ).fetchall()
    lookup = {p["filename"][:-4]: p for p in rows}
    preferred = [
        "N19-1423",
        "2023.emnlp-main.398",
        "D18-1259",
        "2024.naacl-long.20",
        "1906.08237v2",
        "P18-2124",
        "D16-1264",
        "2302.13971v1",
    ]
    keys = keys or list(dict.fromkeys(preferred + list(lookup)))
    out = ROOT / "artifacts/national/reviewer-translation.json"
    out.parent.mkdir(exist_ok=True, parents=True)
    data = json.loads(out.read_text(encoding="utf8")) if out.exists() else {}
    for key in keys:
        p = lookup[key]
        start = time.monotonic()
        with connect() as db:
            current = db.execute(
                "SELECT count(*) FROM chunks c JOIN translations t ON t.chunk_id=c.id WHERE c.doc_id=?",
                (p["id"],),
            ).fetchone()[0]
            if current < p["chunk_count"]:
                db.execute(
                    "INSERT OR REPLACE INTO translation_jobs(doc_id,status,total,updated_at) VALUES(?,'queued',?,?)",
                    (p["id"], p["chunk_count"], now()),
                )
        if current < p["chunk_count"]:
            print(key, "start", current, p["chunk_count"], flush=True)
            jobs.translate_document(p["id"])
        with connect() as db:
            cached = db.execute(
                "SELECT c.id,c.text,t.model,t.text AS translation FROM chunks c JOIN translations t "
                "ON t.chunk_id=c.id WHERE c.doc_id=?",
                (p["id"],),
            ).fetchall()
            retry = [
                r
                for r in cached
                if r["model"] == language.REVIEW
                or not language.same_numbers(r["text"], r["translation"])
                or (
                    r["model"] != language.ORIGINAL
                    and (language.suspicious(r["text"], r["translation"]) or language.rights_line(r["text"]))
                )
            ]
        for row in retry:
            language.translate_chunk(row["id"], force=True)
        with connect() as db:
            result = db.execute(
                "SELECT c.page,c.text,t.model,t.text AS translation FROM chunks c JOIN translations t "
                "ON t.chunk_id=c.id WHERE c.doc_id=?",
                (p["id"],),
            ).fetchall()
        if len(result) != p["chunk_count"]:
            raise RuntimeError("Translation interrupted for " + key)
        classified = []
        for s in result:
            value, model = language.classify(s["text"], s["translation"], s["model"])
            classified.append({**dict(s), "model": model, "translation": value})
        result = classified
        record = {
            "pages": p["page_count"],
            "touched_pages": len({s["page"] for s in result}),
            "counts": dict(Counter(s["model"] for s in result)),
            "chunks": len(result),
            "number_mismatches": sum(not language.same_numbers(s["text"], s["translation"]) for s in result),
            "identical_to_input": sum(s["text"].strip() == s["translation"].strip() for s in result),
            "marked_translation_without_han": sum(
                s["model"] not in (language.ORIGINAL, language.REVIEW)
                and not re.search(r"[\u3400-\u9fff]", s["translation"])
                for s in result
            ),
            "unchecked_issues": sum(
                s["model"] not in (language.ORIGINAL, language.REVIEW)
                and (language.suspicious(s["text"], s["translation"]) or language.rights_line(s["text"]))
                for s in result
            ),
            "retry_candidates": len(retry),
            "elapsed_s": round(time.monotonic() - start, 2),
            "updated": now(),
        }
        if (
            current != p["chunk_count"]
            or key not in data
            or retry
            or "unchecked_issues" not in data[key]
            or data[key].get("counts") != record["counts"]
        ):
            data[key] = record
            out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
        print(key, record["counts"], record["elapsed_s"], flush=True)
        if record["number_mismatches"] or record["unchecked_issues"]:
            raise ValueError("Translation validation failed for " + key)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys", nargs="*")
    run(p.parse_args().keys)
