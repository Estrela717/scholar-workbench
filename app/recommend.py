"""Interpretable per-reader ranking. No interest profile, votes or library text is sent upstream."""

from __future__ import annotations

import json
import math
from collections import Counter

from . import catalog, reproducibility
from .db import connect, index_terms

STOP = set(
    """an as at by from in is it be to do of on or we you its so if us he my no up need has all the and for with over but from using have under shown these those each used where how out many made
are was our any this their they were other than same into without all more through about new can between here
not that than paper which such first one two three approach method results based model models task tasks analysis
has most work large also propose show our well improve performance recent research different study via work use
understanding based proposed while existing across learns similar trained learning been effective using research
from present 用于 研究 提出 本文 已经 我们 方法 可以 模型 的一 一个 该文 结果 表明 通过 一种 基于""".split()
)


def terms(text):
    return [
        w for w in index_terms(text) if len(w) >= 2 and len(w) <= 40 and not w.isnumeric() and w not in STOP
    ]


def counts(p):
    values = Counter(terms(p.get("abstract", "")[:2600]))
    for w in terms(p.get("title", "")):
        values[w] += 5
    return values


def normalized(row, idf):
    weights = {w: (1 + math.log(c)) * idf[w] for w, c in row.items()}
    norm = math.sqrt(sum(v * v for v in weights.values())) or 1
    return {w: v / norm for w, v in weights.items()}


def similarity(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(w, 0) for w, v in a.items())


def signals(paper, repos):
    """Evidence of an accessible project increases priority, without certifying reproduction."""
    links = reproducibility.repositories(paper)
    checks = [repos.get(url.lower()) for url in links]
    available = [r for r in checks if r and not r["archived"] and not r.get("stale", False)]
    features = max(
        (
            sum(map(bool, [r.get("readme"), r.get("files"), r.get("license"), r.get("code")]))
            for r in available
        ),
        default=0,
    )
    bonus = (
        0.08 + 0.0125 * features
        if available
        else 0.045
        if links and not any(checks)
        else 0.01
        if links
        else 0
    )
    return links, checks, bonus


def rank(papers, owner, newest=False):
    if not papers:
        return []
    with connect() as db:
        library = [
            dict(r)
            for r in db.execute(
                "SELECT id,arxiv_id,title,substr(abstract,1,2600) abstract,starred FROM documents "
                "WHERE status IN ('ready','indexing') ORDER BY starred DESC,created_at DESC LIMIT 600"
            )
        ]
        previous = [
            (r["arxiv_id"], r["vote"], json.loads(r["payload"]))
            for r in db.execute(
                "SELECT preferences.*,catalog_papers.payload FROM preferences JOIN catalog_papers "
                "ON preferences.arxiv_id=catalog_papers.id WHERE owner=? ORDER BY updated_at DESC LIMIT 200",
                (owner,),
            )
        ]
    votes = {i: v for i, v, _ in previous}
    repos = reproducibility.stored()
    # Work in a single IDF space, deduplicating reference versions for preference propagation.
    local = {catalog.base_id(p["arxiv_id"]) or p["id"]: p for p in reversed(library)}
    examples = {catalog.base_id(k): (vote, p) for k, vote, p in reversed(previous)}
    rows = [counts(p) for p in [*local.values(), *(p for _, p in examples.values()), *papers]]
    freq = Counter(w for row in rows for w in row)
    idf = {w: 1 + math.log((1 + len(rows)) / (1 + n)) for w, n in freq.items()}
    matrix = [normalized(r, idf) for r in rows]
    neighbors = list(zip(local.items(), matrix))
    feedback = list(zip(examples.items(), matrix[len(local) :]))
    ranked = []
    for paper, features in zip(papers, matrix[len(local) + len(examples) :]):
        key = catalog.base_id(paper["id"])
        closest = sorted(
            [
                (similarity(features, v) * (1.16 if p["starred"] else 1), p, v)
                for (name, p), v in neighbors
                if name != key
            ],
            key=lambda x: -x[0],
        )[:3]
        affinity = max(0, min(1, sum(s * w for (s, _, _), w in zip(closest, [0.7, 0.2, 0.1]))))
        terms_shared = []
        related = None
        if closest and closest[0][0] > 0.04:
            _, p, v = closest[0]
            terms_shared = sorted(set(features) & set(v), key=lambda w: (-features[w] * v[w], w))[:4]
            related = {"id": p["id"], "title": p["title"], "starred": bool(p["starred"])}
        # Like/dislike propagates to similar unseen records without affecting another owner.
        affinities = [
            (vote, similarity(features, vec)) for (other, (vote, _)), vec in feedback if other != key
        ]
        reaction = sum(v * sim * sim for v, sim in affinities) / max(1, sum(sim for _, sim in affinities))
        direct = votes.get(paper["id"], 0)
        links, checks, bonus = signals(paper, repos)
        total = 0.76 * affinity + 0.30 * reaction + bonus + direct * 0.85
        match = local.get(key)
        exact = next((p for p in library if p["arxiv_id"] == paper["id"]), None)
        reasons = []
        if terms_shared:
            reasons.append(
                "与" + ("收藏" if related["starred"] else "本地") + "文献共享 " + "、".join(terms_shared)
            )
        if links:
            reasons.append("已有公开仓库元数据" if bonus >= 0.08 else "附 GitHub 线索，仍需检查")
        if direct:
            reasons.append("已标为感兴趣" if direct > 0 else "已降低此条优先级")
        if abs(reaction) > 0.005:
            reasons.append("与偏好主题接近" if reaction > 0 else "与降权主题接近")
        ranked.append(
            {
                **paper,
                "feedback": direct,
                "local_id": exact["id"] if exact else "",
                "other_version": match["id"] if match and not exact else "",
                "related": related,
                "terms": terms_shared,
                "relevance": round(affinity, 4),
                "adaptation": round(0.30 * reaction, 5),
                "score": round(total, 5),
                "bonus": round(bonus, 4),
                "repositories": links,
                "checks": checks,
                "recommendation_reason": " · ".join(reasons) or "尚无明显的本地主题重合",
            }
        )
    if newest:
        ranked.sort(key=lambda p: (p.get("published", ""), p["score"]), reverse=True)
    else:
        ranked.sort(key=lambda p: p["score"], reverse=True)
    return ranked
