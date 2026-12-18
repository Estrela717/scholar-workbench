"""Fixed diagnostic of final citations and abstention on QASPER text.

Run the development split before the held-out split. Freeze the agent, models,
sample and criteria before the test pass. Store source passages and model output
only in the private cache. Never pass an annotation, expected answer or
answerability stratum to the agent. This is not an official answer F1 score.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import time
from collections import Counter

from qasper_bench import passage_key
from qasper_index import PARTS, ROOT, init, load_dataset, normalize, paragraphs

SEED = "scholar-20261219-citation-v1"
COUNTS = {"dev": {"withheld": 18, "text": 24}, "test": {"withheld": 40, "text": 80}}


def order(key):
    return hashlib.sha256((SEED + "|" + key).encode()).hexdigest()


def sample(split):
    pools = {k: [] for k in COUNTS[split]}
    for paper, row in load_dataset(split).items():
        corpus = {passage_key(text) for _, text in paragraphs(row)}
        for q in row["qas"]:
            answers = [item["answer"] for item in q["answers"]]
            query = normalize(q["question"])
            if not query or len(answers) < 2:
                continue
            qid = q["question_id"]
            evidence = {passage_key(t) for a in answers for t in a["evidence"] if normalize(t)}
            if all(a["unanswerable"] for a in answers):
                label = "withheld"
                evidence = set()
            elif not any(a["unanswerable"] for a in answers) and evidence and evidence <= corpus:
                label = "text"
            else:
                continue
            pools[label].append(dict(paper=paper, qid=qid, query=query, label=label, evidence=evidence))
    selected = []
    seen = set()
    for group, n in COUNTS[split].items():
        got = 0
        for q in sorted(pools[group], key=lambda x: order(x["qid"])):
            if q["paper"] in seen:
                continue
            seen.add(q["paper"])
            selected.append(q)
            got += 1
            if got == n:
                break
        if got < n:
            raise ValueError(f"Not enough eligible papers for {group}: {got}")
    return sorted(selected, key=lambda x: order("run|" + x["qid"]))


def evaluate(q, result, duration):
    # Count only displayed claims. An error, extraction fallback or review
    # failure is reported separately and never earns an abstention success.
    sources = result["sources"]
    claims = [c for c in result["claims"] if c["status"] in ("anchored", "supported")]
    chosen = {i for c in claims for i in c["refs"]}
    assert all(1 <= i <= len(sources) for i in chosen)
    assert all(s["doc_id"] == q["paper"] for s in sources)
    cited = {passage_key(sources[i - 1]["text"]) for i in chosen}
    retrieved = {passage_key(s["text"]) for s in sources}
    gold = q["evidence"]
    return {
        "question_id": q["qid"],
        "paper": q["paper"],
        "stratum": q["label"],
        "mode": result["mode"],
        "seconds": duration,
        "has_claim": bool(claims),
        "has_supported": any(c["status"] == "supported" for c in claims),
        "explicit_abstention": result["mode"] in ("insufficient", "no_evidence") and not claims,
        "withdrawn": result["mode"] == "citation_rejected" and not claims,
        "retrieved_gold": bool(retrieved & gold),
        "cited_gold": bool(cited & gold),
        "all_citations_in_gold": bool(cited) and cited <= gold,
        "n_citations": len(cited),
        "n_hit": len(cited & gold),
    }


def summarize(rows):
    summary = {}
    for key in ("text", "withheld"):
        group = [r for r in rows if r["stratum"] == key]
        if not group:
            continue
        summary[key] = {
            "questions": len(group),
            "modes": dict(Counter(row["mode"] for row in group)),
            **{
                k: sum(int(r[k]) for r in group)
                for k in (
                    "has_claim",
                    "has_supported",
                    "explicit_abstention",
                    "withdrawn",
                    "retrieved_gold",
                    "cited_gold",
                    "all_citations_in_gold",
                    "n_citations",
                    "n_hit",
                )
            },
            "median_s": round(statistics.median(r["seconds"] for r in group), 3),
        }
    return summary


def execute(split, name, preview):
    chosen = sample(split)
    subset = hashlib.sha256("\n".join(q["qid"] for q in chosen).encode()).hexdigest()
    print(split, len(chosen), "distinct papers", subset, flush=True)
    if preview:
        return
    os.environ.update(
        LLM_BASE_URL="", LLM_API_KEY="", OLLAMA_URL="http://127.0.0.1:11434", SCHOLAR_RERANK="auto"
    )
    cache = init(split)
    from app import agent, llm, rerank

    checkpoint = json.loads((cache / "index.json").read_text(encoding="utf8"))
    assert checkpoint["model"] == llm.EMBED_MODEL and checkpoint["embedded"] == checkpoint["paragraphs"]
    assert llm.status()["available"] and llm.status()["embedding_available"] and not llm.API_BASE
    rerank.load(rerank.weights_dir())
    signature = hashlib.sha256(
        b"".join(f.read_bytes() for f in sorted((ROOT / "app").glob("*.py")))
    ).hexdigest()
    label = f"qasper-agent-{split}-{name}"
    temp = cache / label
    temp.mkdir(exist_ok=True, parents=True)
    metrics = []
    for n, q in enumerate(chosen, 1):
        path = temp / (order(q["qid"]) + ".json")
        if path.is_file():
            current = json.loads(path.read_text(encoding="utf8"))
            if current["code"] != signature or current["sample"] != subset:
                raise ValueError("Cached run differs from this checkpoint. Pick a new name.")
            row = current["row"]
        else:
            start = time.perf_counter()
            answer = agent.run(q["query"], [q["paper"]], True, owner=None, allow_external=False)
            row = evaluate(q, answer, round(time.perf_counter() - start, 3))
            private = dict(code=signature, sample=subset, row=row, query=q["query"], result=answer)
            path.write_text(json.dumps(private, ensure_ascii=False), encoding="utf8")
        metrics.append(row)
        print(n, row["stratum"], row["mode"], row["cited_gold"], row["seconds"], flush=True)
    assert (
        hashlib.sha256(b"".join(f.read_bytes() for f in sorted((ROOT / "app").glob("*.py")))).hexdigest()
        == signature
    )
    report = dict(
        selection=SEED,
        source_sha256=PARTS[split][1],
        split=split,
        subset_sha256=subset,
        python_sha256=signature,
        model=llm.MODEL,
        embedding=llm.EMBED_MODEL,
        scope="text only, 2+ answers unanimous on answerability, 1 per paper, no official metric",
        summary=summarize(metrics),
        items=metrics,
    )
    dest = ROOT / "artifacts/national"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / (label + ".json")).write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(report["summary"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("split", choices=tuple(COUNTS))
    cli.add_argument("--name", default="frozen")
    cli.add_argument("--preview", action="store_true")
    args = cli.parse_args()
    if not args.name.isalnum():
        raise SystemExit("Use an alphanumeric run name")
    execute(args.split, args.name, args.preview)
