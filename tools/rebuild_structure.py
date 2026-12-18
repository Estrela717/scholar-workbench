"""Reconcile the public samples' chapter and reference boundaries, keeping embeddings and passage anchors."""

import json
import os
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ["SCHOLAR_DATA_DIR"] = str(BASE / "data-national")
from app import bibliography, frontmatter, network, parser
from app.db import connect, init_db, now


def main():
    init_db()
    catalog = json.loads((BASE / "docs/corpus.json").read_text(encoding="utf8"))
    permitted = {p["id"] + ".pdf" for p in catalog["papers"]} | {"attention-v1-scan-local.pdf"}
    with connect() as db:
        papers = [
            dict(r)
            for r in db.execute(
                "SELECT id,filename,title,authors,metadata FROM documents WHERE status='ready' ORDER BY filename"
            )
            if r["filename"] in permitted
        ]
    report = {}
    for paper in papers:
        key = paper["id"]
        data = frontmatter.header(key, paper["title"], paper["authors"])
        abstract = data.pop("abstract")
        meta = {**json.loads(paper["metadata"]), **data}
        authors = paper["authors"]
        if paper["filename"] == "attention-v1-scan-local.pdf":
            authors = ", ".join(b["name"] for b in data["byline"])
        parser.update_document(
            key, metadata=json.dumps(meta, ensure_ascii=False), abstract=abstract, authors=authors
        )
        bibliography.extract(key)
        with connect() as db:
            row = db.execute(
                "SELECT json_array_length(metadata,'$.headings'),page_count,chunk_count FROM documents WHERE id=?",
                (key,),
            ).fetchone()
            refs = db.execute("SELECT count(*) FROM paper_references WHERE doc_id=?", (key,)).fetchone()[0]
        report[paper["filename"]] = {
            "pages": row[1],
            "chunks": row[2],
            "headings": row[0],
            "references": refs,
            "byline_count": len(data["byline"]),
            "institutions": len(data["affiliations"]),
            "abstract_chars": len(abstract),
        }
    parser.link_references()
    start = time.perf_counter()
    graph = network.build([p["id"] for p in papers]) if papers else {"edges": [], "nodes": []}
    elapsed = round((time.perf_counter() - start) * 1000, 2)

    def count(p):
        return {
            "filename": p["filename"],
            **{k: p[k] for k in ["role", "score", "centrality", "in_degree", "out_degree"]},
        }

    nodes = {n["id"]: n for n in graph["nodes"]}
    anchors = 0
    with connect() as db:
        for edge in graph["edges"]:
            ok = db.execute(
                "SELECT 1 FROM chunks WHERE doc_id=? AND id=? AND page=?",
                (edge["source"], edge["chunk_id"], edge["page"]),
            ).fetchone()
            anchors += bool(ok)
    output = {
        "reconciled": now(),
        "files": report,
        "nodes": len(nodes),
        "edges": len(graph["edges"]),
        "ms": elapsed,
        "resolvable_anchors": anchors,
        "ranking": [count(p) for p in sorted(nodes.values(), key=lambda r: -r["score"])],
    }
    (BASE / "artifacts/national/structure.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(
        "Books and papers",
        len(report),
        "nodes",
        len(nodes),
        "edges",
        len(graph["edges"]),
        "anchors",
        anchors,
        "ms",
        elapsed,
    )
    for p in output["ranking"][:6]:
        print(p["filename"], p["in_degree"], p["score"])


if __name__ == "__main__":
    main()
