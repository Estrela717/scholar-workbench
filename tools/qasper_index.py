"""Index public, pre-segmented QASPER text in an independent benchmark directory.

Only abstract and section paragraphs are indexed. The reader never indexes questions,
answers, annotations, figures, or the test-only evaluation script.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PARTS = {
    "dev": ("qasper-train-dev-v0.3.tgz", "a28fdf966db827bcee3d873107d6b6669864fb7ca8fbf73a192f5e39191bdb5a"),
    "test": (
        "qasper-test-and-evaluator-v0.3.tgz",
        "72a52a41193e2838b8074f80ac074b94f956b84886c36a61c58a7df4171bdd72",
    ),
}
BASE_URL = "https://qasper-dataset.s3.us-west-2.amazonaws.com/"


def load_dataset(split):
    filename, digest = PARTS[split]
    src = ROOT / ".cache" / filename
    if not src.is_file():
        raise SystemExit(f"Download {BASE_URL}{filename} to {src}")
    if hashlib.sha256(src.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"{filename} checksum mismatch")
    with tarfile.open(src) as tar:
        part = tar.extractfile(f"qasper-{split}-v0.3.json")
        return json.load(part)


def normalize(s):
    return " ".join((s or "").split())


def paragraphs(paper):
    for section in [{"section_name": "Abstract", "paragraphs": [paper.get("abstract")]}] + paper["full_text"]:
        for t in section["paragraphs"]:
            if normalize(t):
                yield (section["section_name"] or ""), normalize(t)


def init(split):
    os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / ".cache" / "qasper" / split)
    from app.config import DATA

    assert DATA == Path(os.environ["SCHOLAR_DATA_DIR"]).resolve()
    from app.db import init_db

    init_db()
    return DATA


def build(split):
    dest = init(split)
    from app.config import EMBED_MODEL
    from app.db import connect, now
    from app.parser import index_document

    d = load_dataset(split)
    start = time.perf_counter()
    with connect() as db:
        for key, paper in d.items():
            rows = list(paragraphs(paper))
            signature = hashlib.sha256(json.dumps([key, rows]).encode()).hexdigest()
            existing = db.execute("select sha256 from documents where id=?", (key,)).fetchone()
            if existing:
                if existing[0] != signature:
                    raise ValueError(f"Stale corpus for {key}")
                continue
            db.execute(
                "insert into documents(id,filename,title,sha256,status,created_at,chunk_count)"
                " values(?,?,?,?,'ready',?,?)",
                (key, key, paper["title"], signature, now(), len(rows)),
            )
            # These synthetic input rows have no PDF page numbers or layout.
            db.executemany(
                "insert into chunks(doc_id,ordinal,heading,text,page,bbox) values(?,?,?,?,0,'[]')",
                [(key, i, h, t) for i, (h, t) in enumerate(rows)],
            )
        if db.execute("select count(*) from documents").fetchone()[0] != len(d):
            raise ValueError("Use a clean directory for the selected split")
    print(f"Loaded {len(d)} documents", flush=True)
    for n, key in enumerate(d, 1):
        for _ in range(3):
            with connect() as db:
                remaining = db.execute(
                    "select count(*) from chunks where doc_id=? and "
                    "(embedding is null or embedding_model<>?)",
                    (key, EMBED_MODEL),
                ).fetchone()[0]
            if not remaining:
                break
            index_document(key)
        else:
            raise RuntimeError(f"Check embedding server and restart for {key}")
        if n % 10 == 0:
            print(f"{n}/{len(d)}  {time.perf_counter() - start:.1f}s", flush=True)
    with connect() as db:
        count, embedded = db.execute("select count(*),count(embedding) from chunks").fetchone()
    result = dict(
        split=split,
        papers=len(d),
        paragraphs=count,
        embedded=embedded,
        model=EMBED_MODEL,
        archive=PARTS[split][0],
        sha256=PARTS[split][1],
    )
    print(result, flush=True)
    (dest / "index.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=list(PARTS))
    build(parser.parse_args().split)
