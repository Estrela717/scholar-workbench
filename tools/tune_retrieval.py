"""Pre-defined development-only comparison of semantic-heavy rank fusion and reranking.

Runs solely on the dev split. No model is fitted. Query text is embedded by local
Ollama in batches. No evidence or answer strings influence candidate ranking.
"""

from __future__ import annotations

import json
import os
import time
from collections import Counter

import numpy as np
from qasper_bench import examples, metrics, paired, passage_key
from qasper_index import ROOT, init, load_dataset


def main():
    os.environ.update(OLLAMA_URL="http://127.0.0.1:11434", LLM_BASE_URL="", LLM_API_KEY="")
    cache = init("dev")
    from app import llm, rerank, retrieval
    from app.db import connect

    stats = Counter()
    queries = []
    banks = {}
    paragraphs = {}
    with connect() as db:
        for key, paper in load_dataset("dev").items():
            raw = {r[0]: r[1] for r in db.execute("select id,text from chunks where doc_id=?", (key,))}
            paragraphs.update(raw)
            banks[key] = {k: passage_key(v) for k, v in raw.items()}
            queries.extend(
                (key, qid, q, exact, gold)
                for qid, q, exact, gold in examples(paper, set(banks[key].values()), stats)
            )
    rows = []
    start = time.monotonic()
    for start_idx in range(0, len(queries), 16):
        group = queries[start_idx : start_idx + 16]
        vectors = llm.embeddings([x[2][:1500] for x in group])
        for (key, qid, q, exact, gold), vec in zip(group, vectors, strict=True):
            with connect() as db:
                dense = retrieval.dense(db, vec, [key], 48)
                sparse = retrieval.sparse(db, retrieval.search_terms(q), [key], 48)
            rankings = {}
            for frac in (0, 0.1, 0.15, 0.25, 0.5):
                scores = rerank.combine(dense, sparse, fraction=frac)
                rankings[str(frac)] = sorted(scores, key=lambda k: (-scores[k], k))[:16]
            ids = rankings["0.15"]
            values = rerank.logits(q, [paragraphs[k] for k in ids])
            for frac in (0.35, 0.5, 0.65, 1):
                rankings["cross_" + str(frac)] = rerank.blend(ids, values, frac)
            rows.append(
                {
                    "doc": key,
                    "id": qid,
                    "exact": exact,
                    "metrics": {
                        name: metrics([banks[key][k] for k in order[:8]], gold)
                        for name, order in rankings.items()
                    },
                }
            )
        if start_idx % 96 == 0:
            print(len(rows), round(time.monotonic() - start, 1), flush=True)
    methods = list(rows[0]["metrics"])
    result = paired(rows, methods)
    result["split"] = "dev"
    result["batch_size"] = 16
    result["filters"] = stats
    result["seconds"] = round(time.monotonic() - start, 2)
    (cache / "tuning-items.json").write_text(json.dumps(rows), encoding="utf8")
    (ROOT / "artifacts/national/qasper-dev-tuning.json").write_text(
        json.dumps(result, indent=2), encoding="utf8"
    )
    for m in methods:
        print(m, np.round([v["mean"] for v in result["metrics"][m].values()], 4))


if __name__ == "__main__":
    main()
