"""Import the reproducible public corpus into its own SQLite database and measure real work."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

import psutil
from fastapi import BackgroundTasks

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASE = ROOT / "data-national"
if "--clean-room" in sys.argv:
    os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / ".cache" / "benchmark-public")
else:
    os.environ["SCHOLAR_DATA_DIR"] = str(BASE)
from app import parser, research
from app.db import connect, document, now
from app.main import save_pdf

EVIDENCE = ROOT / "artifacts" / "national"
EVIDENCE.mkdir(parents=True, exist_ok=True)
LOG = EVIDENCE / "corpus.json"


def measure(fn, *args):
    samples = []
    process = psutil.Process()
    stop = threading.Event()

    def monitor():
        while not stop.is_set():
            samples.append(process.memory_info().rss)
            stop.wait(0.1)

    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    start = time.perf_counter()
    try:
        fn(*args)
    finally:
        stop.set()
        thread.join()
    return {
        "seconds": round(time.perf_counter() - start, 3),
        "peak_rss_mib": round(max(samples or [process.memory_info().rss]) / 2**20, 1),
    }


def ingest(paper, path, rows, embed=False, refresh=False):
    key = paper["id"]
    content = path.read_bytes()
    saved = save_pdf(content, path.name, BackgroundTasks(), paper["url"])
    did = saved["document"]["id"]
    detail = rows.setdefault(key, {})
    if refresh or not saved["duplicate"] or document(did)["status"] != "ready":
        print("Parsing", key, flush=True)
        detail["parse"] = measure(parser.parse_document, did)
        doc = document(did)
        if doc["status"] != "ready":
            raise RuntimeError(doc["error"])
        detail["inferred_title"] = doc["title"]
        detail["inferred_id"] = doc["arxiv_id"]
        if key != "attention-v1-scan-local":
            # Record the parser result separately before reconciling verified author metadata.
            parser.update_document(
                did,
                title=paper["title"],
                authors=", ".join(paper["authors"]),
                year=paper["year"],
                arxiv_id=key if key[0].isdigit() else "",
            )
        if key == "1706.03762v1":
            detail["duplicate_after_v7"] = [
                {k: v for k, v in m.items() if k != "id"} for m in parser.duplicates(did)
            ]
    doc = document(did)
    detail.update(
        {
            "pages": doc["page_count"],
            "chunks": doc["chunk_count"],
            "sha256": hashlib.sha256(content).hexdigest(),
            "headings": len(doc["metadata"]["headings"]),
            "ocr_pages": sum("OCR" in w for w in doc["warnings"]),
            "metadata_source": "PDF" if key == "attention-v1-scan-local" else "arXiv / publisher catalog",
        }
    )
    with connect() as db:
        detail["references"] = db.execute(
            "SELECT count(*) FROM paper_references WHERE doc_id=?", (did,)
        ).fetchone()[0]
        detail["indexed"] = db.execute(
            "SELECT count(*) FROM chunks WHERE doc_id=? AND embedding IS NOT NULL", (did,)
        ).fetchone()[0]
    if embed and detail["indexed"] < detail["chunks"]:
        print("Embedding", key, detail["chunks"], flush=True)
        detail["index"] = measure(parser.index_document, did)
        if document(did)["error"]:
            raise RuntimeError(document(did)["error"])
        with connect() as db:
            detail["indexed"] = db.execute(
                "SELECT count(*) FROM chunks WHERE doc_id=? AND embedding IS NOT NULL", (did,)
            ).fetchone()[0]
    print(key, detail["pages"], detail["chunks"], detail["indexed"], flush=True)
    (BASE / "last-import.json").write_text(json.dumps({"key": key, "time": now()}), encoding="utf-8")
    LOG.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--embed", action="store_true")
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--log", default="corpus")
    ap.add_argument(
        "--clean-room", action="store_true", help="Use a separate .cache/benchmark-public validation database"
    )
    ap.add_argument(
        "--refresh",
        action="store_true",
        help="Reparse selected PUBLIC samples, replacing their derived indexes and translations",
    )
    args = ap.parse_args()
    global LOG
    if args.refresh and not args.clean_room and args.only != ["attention-v1-scan-local"]:
        raise SystemExit("For source documents, use --clean-room to protect the working translation cache")
    LOG = EVIDENCE / (("fresh" if args.clean_room else Path(args.log).name) + ".json")
    rows = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {}
    papers = json.loads((ROOT / "docs/corpus.json").read_text(encoding="utf-8"))["papers"]
    papers.append({"id": "attention-v1-scan-local", "url": "local:rasterized-public-1706.03762v1"})
    for paper in papers:
        if args.only and paper["id"] not in args.only:
            continue
        path = BASE / "samples" / (paper["id"] + ".pdf")
        if path.exists():
            ingest(paper, path, rows, args.embed, args.refresh)
    parser.link_references()
    graph = research.graph()
    print("Graph", len(graph["nodes"]), len(graph["edges"]), flush=True)


if __name__ == "__main__":
    run()
