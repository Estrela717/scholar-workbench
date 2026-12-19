"""Check the browser's leave-one-paper-out calculation with an independent linear solve.

Default mode reads only the distributed graph, without the paper library.
--extract rebuilds the numeric fixture from the specified public files, after
verifying their checksums. No PDF, paragraph or private account ID is exported.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "docs/benchmarks/graph.json"


def extract():
    os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / "data-national")
    sys.path.insert(0, str(ROOT))
    from app import network
    from app.db import connect

    expected = json.loads((ROOT / "docs/benchmarks/public-samples.json").read_text(encoding="utf8"))["corpus"]
    found = {}
    with connect() as db:
        for doc in db.execute("SELECT id,filename,sha256 FROM documents WHERE status='ready'"):
            name = doc["filename"].removesuffix(".pdf")
            if name in expected and doc["sha256"] == expected[name]["sha256"]:
                found[doc["id"]] = name
    if set(found.values()) != set(expected):
        raise RuntimeError("Use all published inputs with the recorded PDF fingerprints.")
    graph = network.build(list(found))
    nodes = sorted(graph["nodes"], key=lambda p: found[p["id"]])
    index = {p["id"]: i + 1 for i, p in enumerate(nodes)}
    by_id = {p["id"]: p for p in nodes}
    edges = []
    with connect() as db:
        for e in graph["edges"]:
            row = db.execute(
                "SELECT c.ordinal,r.text FROM chunks c JOIN paper_references r ON c.id=r.chunk_id "
                "WHERE c.doc_id=? AND c.id=? AND c.page=? AND r.doc_id=c.doc_id AND r.page=c.page AND r.label=?",
                (e["source"], e["chunk_id"], e["page"], e["label"]),
            ).fetchall()
            hit = next((r for r in row if r["text"][:900] == e["reference"]), None)
            if hit is None:
                raise RuntimeError("Unresolved edge at " + found[e["source"]])
            text = " ".join(hit["text"].casefold().split())
            p = by_id[e["target"]]
            arxiv = re.sub(r"v\d+$", "", p["arxiv_id"] or "")
            checks = []
            if arxiv and arxiv in set(re.findall(r"(?<!\d)\d{4}\.\d{4,5}(?!\d)", text)):
                checks.append("arxiv")
            if p["doi"] and p["doi"].lower().strip() in text:
                checks.append("doi")
            title = network.normalize(p["title"])
            if len(title) >= 14 and title in network.normalize(text):
                checks.append("title")
            if not checks:
                raise RuntimeError("Target could not be checked")
            edges.append(
                {
                    "source": index[e["source"]],
                    "target": index[e["target"]],
                    "page": e["page"],
                    "ordinal": hit["ordinal"],
                    "via": checks,
                }
            )
    return {
        "nodes": [
            dict(id=index[p["id"]], filename=found[p["id"]] + ".pdf", score=p["score"], role=p["role"])
            for p in nodes
        ],
        "edges": sorted(edges, key=lambda r: (r["source"], r["target"])),
    }


def solve(matrix):
    """x = 0.85 P^T x + 0.15 / N. Independent of the UI's power iteration."""
    n = len(matrix)
    totals = matrix.sum(axis=1)
    transitions = np.full((n, n), 1 / n)
    ok = totals > 0
    transitions[ok] = matrix[ok] / totals[ok, None]
    x = np.linalg.solve(np.eye(n) - 0.85 * transitions.T, np.full(n, 0.15 / n))
    if abs(x.sum() - 1) > 1e-9 or x.min() < 0:
        raise ValueError("Invalid PageRank distribution")
    return x


def rank(scores):
    rounded = np.round(scores, 6)
    return (rounded[:, None] < rounded[None, :]).sum(axis=1) + 1


def reference(graph):
    nodes = graph["nodes"]
    n = len(nodes)
    a = np.zeros((n, n))
    if [item["id"] for item in nodes] != list(range(1, n + 1)):
        raise ValueError("Unexpected node order")
    for e in graph["edges"]:
        i, j = e["source"] - 1, e["target"] - 1
        if i == j or a[i, j] or not 0 <= min(i, j) <= max(i, j) < n:
            raise ValueError("Invalid edge")
        a[i, j] = 1
    x = solve(a)
    if not np.allclose([p["score"] for p in nodes], x, atol=5.01e-7, rtol=0):
        raise ValueError("Backend PageRank disagrees with check")
    runs = []
    for i in range(n):
        keep = np.arange(n) != i
        y = solve(a[keep][:, keep])
        before, after = rank(x[keep]), rank(y)
        runs.append(
            dict(removed=i + 1, before=before.tolist(), after=after.tolist(), scores=np.round(y, 12).tolist())
        )
    return runs


def main(extract_sources):
    graph = extract() if extract_sources else json.loads(DEST.read_text(encoding="utf8"))
    results = reference(graph)
    if extract_sources:
        graph["runs"] = results
        DEST.parent.mkdir(exist_ok=True)
        DEST.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
    elif results != graph["runs"]:
        for calc, row in zip(results, graph["runs"], strict=True):
            for k in ["removed", "before", "after"]:
                if calc[k] != row[k]:
                    raise ValueError("Different comparable rank")
            np.testing.assert_allclose(calc["scores"], row["scores"], rtol=0, atol=2e-12)
    changes = Counter(abs(i - j) for run in results for i, j in zip(run["before"], run["after"], strict=True))
    print(len(graph["nodes"]), "nodes", len(graph["edges"]), "edges", sum(changes.values()), "ordered pairs")
    print("absolute rank movements", sorted(changes.items()))
    print("anchor basis", Counter("+".join(e["via"]) for e in graph["edges"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--extract", action="store_true")
    main(cli.parse_args().extract)
