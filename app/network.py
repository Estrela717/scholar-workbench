"""An auditable, version-aware graph. Only actual local bibliography entries create edges."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict

import networkx as nx

from .db import connect


def normalize(value):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value).casefold())


def family(paper):
    if paper.get("family_hint"):
        return paper["family_hint"]
    if paper["arxiv_id"]:
        return "arxiv:" + re.sub(r"v\d+$", "", paper["arxiv_id"].lower())
    if paper.get("doi"):
        return "doi:" + paper["doi"].lower().strip()
    return "id:" + paper["id"]


def rev(p):
    m = re.search(r"v(\d+)$", p["arxiv_id"])
    return int(m[1]) if m else 0


def character_shingles(db, doc_id):
    """Scans may lose English word boundaries. Use contiguous characters, never filenames."""
    text = "".join(
        row[0]
        for row in db.execute(
            "SELECT text FROM chunks WHERE doc_id=? AND page<=4 ORDER BY ordinal LIMIT 500", (doc_id,)
        )
    )
    text = normalize(text)[:19000]
    return {text[i : i + 5] for i in range(len(text) - 4)}


def identify_scans(db, papers):
    """Attach a local grouping hint only on a high-margin match to one distinct work."""
    scans = {r["id"] for r in db.execute("SELECT id FROM documents WHERE warnings LIKE '%OCR%'")}
    suspects = [p for p in papers if p["id"] in scans and not p["arxiv_id"]]
    if not suspects:
        return
    profiles = {p["id"]: character_shingles(db, p["id"]) for p in papers}
    for scan in suspects:
        a = profiles[scan["id"]]
        if len(a) < 420:
            continue
        scores = defaultdict(float)
        for p in papers:
            if p["id"] in scans:
                continue
            b = profiles[p["id"]]
            common = len(a & b)
            key = family(p)
            scores[key] = max(scores[key], common / max(1, len(a) + len(b) - common))
        best = sorted(scores.items(), key=lambda t: -t[1])
        if best and best[0][1] >= 0.72 and (len(best) == 1 or best[0][1] - best[1][1] >= 0.09):
            scan.update(family_hint=best[0][0], scan_similarity=round(best[0][1], 3))


def relink():
    """Prefer identifiers, then distinctive full titles. Never infer an edge from topical similarity."""
    with connect() as db:
        papers = [
            dict(p)
            for p in db.execute(
                "SELECT id,title,arxiv_id,doi,filename FROM documents WHERE status IN ('ready','indexing')"
            )
        ]
        identify_scans(db, papers)
        keys = {p["id"]: family(p) for p in papers}
        names = sorted(
            [(p, normalize(p["title"]), family(p)) for p in papers],
            key=lambda x: (-rev(x[0]), -len(x[1]), x[0]["id"]),
        )
        changes = []
        for ref in db.execute("SELECT id,doc_id,text,target_doc_id FROM paper_references"):
            text = " ".join(ref["text"].casefold().split())
            bib = normalize(text)
            ids = set(re.findall(r"(?<!\d)\d{4}\.\d{4,5}(?!\d)", text))
            candidates = []
            for p, title, key in names:
                if key == keys.get(ref["doc_id"]):
                    continue
                exact_id = key.startswith("arxiv:") and key[6:] in ids
                exact_doi = bool(p["doi"]) and p["doi"].lower().strip() in text
                exact_title = len(title) >= 14 and title in bib
                if exact_id or exact_doi or exact_title:
                    candidates.append((3 if exact_id or exact_doi else 1, len(title), rev(p), p["id"]))
            target = max(candidates)[-1] if candidates else None
            if target != ref["target_doc_id"]:
                changes.append((target, ref["id"]))
        db.executemany("UPDATE paper_references SET target_doc_id=? WHERE id=?", changes)


def page_rank(net):
    # Power iteration remains installable without SciPy. Handle dangling nodes explicitly.
    n = len(net)
    if not n:
        return {}
    values = {node: 1 / n for node in net}
    for _ in range(100):
        missing = sum(values[k] for k in net if net.out_degree(k) == 0)
        updated = {node: (0.15 + 0.85 * missing) / n for node in net}
        for node in net:
            if net.out_degree(node):
                weight = 0.85 * values[node] / net.out_degree(node)
                for target in net.successors(node):
                    updated[target] += weight
        if sum(abs(updated[k] - values[k]) for k in net) < 1.0e-9:
            return updated
        values = updated
    return values


def build(doc_ids=None, collapse=True):
    with connect() as db:
        papers = [
            dict(p)
            for p in db.execute(
                "SELECT id,title,year,authors,arxiv_id,doi,filename FROM documents "
                "WHERE status IN ('ready','indexing') ORDER BY year,title,id"
            )
        ]
        identify_scans(db, papers)
        refs = [
            dict(r)
            for r in db.execute(
                "SELECT doc_id,target_doc_id,label,text,page,chunk_id FROM paper_references "
                "WHERE target_doc_id IS NOT NULL ORDER BY doc_id,page,id"
            )
        ]
    families = {p["id"]: family(p) for p in papers}
    if doc_ids:
        papers = [p for p in papers if p["id"] in doc_ids]
    grouped = defaultdict(list)
    for p in papers:
        grouped[family(p) if collapse else p["id"]].append(p)
    nodes = []
    canonical = {}
    for key, group in grouped.items():
        best = max(group, key=lambda p: (not p.get("family_hint"), rev(p), p["id"]))
        best["versions"] = [
            {
                "id": p["id"],
                "arxiv_id": p["arxiv_id"],
                "filename": p["filename"],
                "scan_similarity": p.get("scan_similarity"),
            }
            for p in group
        ]
        canonical[key] = best["id"]
        nodes.append(best)
    net = nx.DiGraph()
    net.add_nodes_from(p["id"] for p in nodes)
    edges = []
    for r in refs:
        # Use the displayed revision's own references, never union the old revision into it.
        a = r["doc_id"]
        b = canonical.get(families.get(r["target_doc_id"])) if collapse else r["target_doc_id"]
        if a not in net or b not in net or a == b or net.has_edge(a, b):
            continue
        net.add_edge(a, b)
        edges.append(
            {
                "source": a,
                "target": b,
                "label": r["label"],
                "page": r["page"],
                "chunk_id": r["chunk_id"],
                "reference": r["text"][:900],
            }
        )
    scores = page_rank(net)
    between = nx.betweenness_centrality(net, k=80 if len(net) > 200 else None, normalized=True, seed=7)
    connected = sorted((k for k in net if net.in_degree(k) > 0), key=lambda k: (-scores[k], k))
    core = set(connected[: max(1, math.ceil(len(connected) * 0.18))])
    communities = (
        sorted(
            nx.community.greedy_modularity_communities(net.to_undirected()), key=lambda c: (-len(c), min(c))
        )
        if edges and len(net) <= 400
        else []
    )
    cluster = {k: i for i, c in enumerate(communities) for k in c}
    for p in nodes:
        key = p["id"]
        indeg, outdeg = net.in_degree(key), net.out_degree(key)
        role = (
            "基石"
            if key in core
            else "桥接"
            if between[key] > 0
            else "孤立"
            if not indeg + outdeg
            else "衍生"
            if not indeg
            else "相关"
        )
        p.update(
            score=round(scores[key], 6),
            in_degree=indeg,
            out_degree=outdeg,
            centrality=round(between[key], 6),
            cluster=cluster.get(key, -1),
            role=role,
        )
    return {
        "nodes": nodes,
        "edges": edges,
        "version_count": len(papers) - len(nodes),
        "scope": "箭头从引用者指向被引者。基石取库内有入边节点中 PageRank 前 18%（向上取整），桥接表示介数大于零。衍生仅指有出边且无入边。",
        "algorithm": "PageRank α=0.85 · directed betweenness · greedy modularity",
    }
