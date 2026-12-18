"""Build a review library from a fixed CC BY manifest. Never copy a user's SQLite database."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path

import review_corpus as corpus
from fastapi import BackgroundTasks

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TARGET = ROOT / "data-review"
os.environ["SCHOLAR_DATA_DIR"] = str(TARGET)
os.environ["PUBLIC_REVIEW_TOKEN"] = ""
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""

from app import catalog, db, parser, review_access
from app.config import EMBED_MODEL
from app.main import save_pdf


def prepare(skip_index=False, rotate=False):
    dataset = corpus.ensure()
    expected = {p["sha256"] for p in dataset}
    with db.connect() as conn:
        actual = {row[0] for row in conn.execute("SELECT sha256 FROM documents")}
    if actual - expected:
        raise SystemExit(
            "Unexpected documents in data-review. No changes were made. Choose an empty review directory."
        )
    for item in dataset:
        key = item["id"]
        file = corpus.local_path(key)
        saved = save_pdf(file.read_bytes(), file.name, BackgroundTasks(), item["source"])
        doc_id = saved["document"]["id"]
        if db.document(doc_id)["status"] not in ("indexing", "ready"):
            parser.parse_document(doc_id)
        paper = db.document(doc_id)
        if paper["status"] not in ("indexing", "ready") or paper["page_count"] != item["pages"]:
            raise ValueError("Could not parse " + key)
        parser.update_document(
            doc_id,
            title=item["title"],
            authors=", ".join(item["authors"]),
            year=item["year"],
            arxiv_id=key if key in corpus.ARXIV else "",
            doi=item.get("doi", ""),
            starred=int(key == "N19-1423"),
        )
        if not skip_index:
            with db.connect() as conn:
                count = conn.execute(
                    "SELECT count(*) FROM chunks WHERE doc_id=? AND embedding IS NOT NULL "
                    "AND embedding_model=?",
                    (doc_id, EMBED_MODEL),
                ).fetchone()[0]
            if count < paper["chunk_count"] or paper["status"] == "indexing":
                parser.index_document(doc_id)
                status = db.document(doc_id)
                if status["error"]:
                    raise ValueError(status["error"])
        print("Ready", key, paper["chunk_count"], flush=True)
    parser.link_references()
    catalog.install_samples()
    review_access.verify_library()
    credentials = ROOT / "runtime" / "national-review.json"
    credentials.parent.mkdir(exist_ok=True)
    if rotate or not credentials.exists():
        creds = {"account": "reviewer", "password": secrets.token_urlsafe(24)}
        credentials.write_text(json.dumps(creds, indent=2), encoding="utf8")
        credentials.chmod(0o600)
    print("Review data verified. Private credentials are in runtime/national-review.json.", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--skip-index", action="store_true")
    p.add_argument(
        "--rotate",
        action="store_true",
        help="Replace the local password. Restart the review server to apply.",
    )
    args = p.parse_args()
    prepare(args.skip_index, args.rotate)
