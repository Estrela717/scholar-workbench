"""Paired paragraph-retrieval experiment on a local, isolated QASPER split.

This is not a run of the official QASPER answer or evidence generation metric.
A question is eligible if at least one answerable annotation names a verbatim
abstract/body paragraph. Scored at unique whitespace-normalized text level.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import time
from collections import Counter, defaultdict

import numpy as np
from qasper_index import PARTS, ROOT, init, load_dataset, normalize

SEED = 20261219
METRICS = ["hit@1", "hit@5", "hit@8", "mrr@8", "recall@8"]


def metrics(order, gold):
    distinct = list(dict.fromkeys(order))[:8]
    first = next((i for i, k in enumerate(distinct, 1) if k in gold), 0)
    return [
        int(first == 1),
        int(0 < first <= 5),
        int(first > 0),
        1 / first if first else 0,
        len(gold.intersection(distinct)) / len(gold),
    ]


def paired(rows, approaches):
    """Questions from one paper stay together in every bootstrap replicate."""
    group = defaultdict(list)
    for row in rows:
        group[row["doc"]].append([row["metrics"][m] for m in approaches])
    partitions = [np.array(v) for v in group.values()]
    counts = np.array([len(v) for v in partitions])
    totals = np.array([v.sum(axis=0) for v in partitions])
    values = totals.sum(axis=0) / counts.sum()
    draws = np.random.default_rng(SEED).multinomial(
        len(counts), np.full(len(counts), 1 / len(counts)), size=2000
    )
    samples = np.einsum("ij,jkl->ikl", draws, totals, optimize=True) / (draws @ counts)[:, None, None]

    def describe(average, array):
        lower, upper = np.quantile(array, [0.025, 0.975], axis=0)
        return {
            k: dict(mean=round(float(m), 5), ci95=[round(float(lo), 5), round(float(hi), 5)])
            for k, m, lo, hi in zip(METRICS, average, lower, upper)
        }

    results = {}
    for i, m in enumerate(approaches):
        results[m] = describe(values[i], samples[:, i, :])
    delta = {}
    for i, m in enumerate(approaches):
        for j, baseline in enumerate(approaches[:i]):
            delta[f"{m} - {baseline}"] = describe(values[i] - values[j], samples[:, i, :] - samples[:, j, :])
    return dict(questions=len(rows), papers=len(group), metrics=results, paired_difference=delta)


def passage_key(text):
    return hashlib.sha256(normalize(text).encode()).hexdigest()


def examples(paper, corpus, stats):
    seen = set()
    for qa in paper["qas"]:
        stats["total"] += 1
        question = normalize(qa["question"])
        qid = qa["question_id"]
        if not question or qid in seen:
            stats["blank_or_duplicate_id"] += 1
            continue
        seen.add(qid)
        annotations = [a["answer"] for a in qa["answers"] if not a["answer"]["unanswerable"]]
        if not annotations:
            stats["no_answerable_annotation"] += 1
            continue
        evidence = {passage_key(t) for a in annotations for t in a["evidence"] if normalize(t)}
        gold = evidence.intersection(corpus)
        if not gold:
            stats["no_verbatim_text_evidence"] += 1
            continue
        complete = gold == evidence
        stats["all_evidence_is_text" if complete else "partial_text_only"] += 1
        yield qid, question, complete, gold


def main(split, use_cross, limit):
    os.environ.update(
        LLM_API_KEY="", LLM_BASE_URL="", SCHOLAR_RERANK="0", OLLAMA_URL="http://127.0.0.1:11434"
    )
    cache = init(split)
    from app import rerank, retrieval
    from app.config import EMBED_MODEL
    from app.db import connect

    index = json.loads((cache / "index.json").read_text(encoding="utf8"))
    if index["model"] != EMBED_MODEL or index["embedded"] != index["paragraphs"]:
        raise RuntimeError("Complete the embedding index for this split")
    data = load_dataset(split)
    methods = ["bm25", "bge_m3", "hybrid", "weighted"] + (["cross_encoder"] if use_cross else [])
    stats = Counter()
    rows = []
    start = time.perf_counter()
    if use_cross:
        rerank.load(rerank.weights_dir())
    for key, paper in data.items():
        with connect() as db:
            corpus = {
                r[0]: passage_key(r[1])
                for r in db.execute("select id,text from chunks where doc_id=?", (key,))
            }
        for qid, question, complete, gold in examples(paper, set(corpus.values()), stats):
            begin = time.perf_counter()
            hybrid, mode = retrieval.retrieve(question, [key], 8, rank_policy="legacy")
            if mode != "hybrid":
                raise RuntimeError(f"Unexpected retrieval mode: {mode}")
            elapsed = (time.perf_counter() - begin) * 1000
            vec = retrieval.query_embedding(EMBED_MODEL, question[:1500])
            with connect() as db:
                bm = retrieval.sparse(db, retrieval.search_terms(question), [key], 8)
                dense = retrieval.dense(db, vec, [key], 8)
            weighted, mode = retrieval.retrieve(question, [key], 8, rank_policy="weighted")
            if mode != "hybrid":
                raise RuntimeError("Vector retrieval failed")
            outputs = dict(
                bm25=[corpus[r[0]] for r in bm],
                bge_m3=[corpus[r[0]] for r in dense],
                hybrid=[corpus[r["id"]] for r in hybrid],
                weighted=[corpus[r["id"]] for r in weighted],
            )
            cost = None
            if use_cross:
                begin = time.perf_counter()
                reranked, mode = retrieval.retrieve(question, [key], 8, rank_policy="required")
                if mode != "hybrid":
                    raise RuntimeError("Vector retrieval failed")
                applied = any(r["signals"].get("refined_rank") for r in reranked)
                if applied:
                    cost = round((time.perf_counter() - begin) * 1000, 2)
                    stats["cross_encoder_applied"] += 1
                else:
                    stats["ineligible_for_cross_encoder"] += 1
                outputs["cross_encoder"] = [corpus[r["id"]] for r in reranked]
            scores = {m: metrics(order, gold) for m, order in outputs.items()}
            rows.append(
                dict(
                    doc=key,
                    id=qid,
                    complete=complete,
                    n_gold=len(gold),
                    metrics=scores,
                    latency_ms=round(elapsed, 2),
                    rerank_ms=cost,
                )
            )
            if len(rows) % 50 == 0:
                print(split, len(rows), round(time.perf_counter() - start, 1), flush=True)
            if limit and len(rows) >= limit:
                break
        if limit and len(rows) >= limit:
            break

    def timing(name):
        values = [r[name] for r in rows if r[name] is not None]
        return (
            dict(
                n=len(values),
                p50=round(statistics.median(values), 2),
                p95=round(float(np.quantile(values, 0.95)), 2),
            )
            if values
            else {}
        )

    summary = dict(
        index=index,
        seconds=round(time.perf_counter() - start, 2),
        filters=stats,
        seed=SEED,
        replicates=2000,
        protocol="single-document, union of verbatim abstract/body gold, ordered unique text, macro by question",
        policy=dict(
            fusion_k=8, lexical_weight=0.15, rerank_weight=0.5, legacy_rank_policy="legacy", tuning="dev only"
        ),
        retrieval_sha256={
            p: hashlib.sha256((ROOT / "app" / p).read_bytes()).hexdigest()
            for p in ("rerank.py", "retrieval.py")
        },
        timing_ms={
            "hybrid_including_query_embedding": timing("latency_ms"),
            "candidate_retrieval_cached_query_and_cross_encoder": timing("rerank_ms"),
        },
        primary=paired(rows, methods),
        fully_textual=paired([r for r in rows if r["complete"]], methods),
    )
    if use_cross:
        summary["cross_encoder"] = dict(repo=rerank.REPO, revision=rerank.REVISION, candidates=16, tokens=256)
    report = ROOT / "artifacts/national"
    report.mkdir(parents=True, exist_ok=True)
    stem = "qasper-" + split + ("-cross" if use_cross else "") + "-final" + ("-smoke" if limit else "")
    (cache / (stem + "-items.json")).write_text(json.dumps(rows), encoding="utf8")
    (report / (stem + ".json")).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8")
    print(stats)
    for m, vals in summary["primary"]["metrics"].items():
        print(m, *[f"{k}={v['mean']:.3f}" for k, v in vals.items()])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("split", choices=list(PARTS))
    cli.add_argument("--cross", action="store_true")
    cli.add_argument("--limit", type=int, default=0)
    args = cli.parse_args()
    main(args.split, args.cross, args.limit)
