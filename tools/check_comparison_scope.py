"""Paired, targeted stress test on the unused portion of the QASPER development set.

Collect all questions matching predefined subject/order or exclusive-language
cues, excluding every paper in the 42-paper agent development sample. Toggle
the qualifier checks and their narrow language prompt together. Each run still does retrieval, generation,
review and at most one repair. Queries and completions stay in the private cache.
This diagnostic is not a random sample and is not the official QASPER score.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from contextlib import ExitStack
from unittest.mock import patch

from qasper_agent import order, sample
from qasper_bench import passage_key
from qasper_index import PARTS, ROOT, init, load_dataset, normalize, paragraphs

os.environ.update(
    LLM_BASE_URL="",
    LLM_API_KEY="",
    OLLAMA_URL="http://127.0.0.1:11434",
    SCHOLAR_RERANK="auto",
)
from app import qualifiers


def selection():
    excluded = {row["paper"] for row in sample("dev")}
    selected = []
    for paper, row in load_dataset("dev").items():
        if paper in excluded:
            continue
        corpus = {passage_key(t) for _, t in paragraphs(row)}
        for question in row["qas"]:
            query = normalize(question["question"])
            if not (
                qualifiers.target_language(query)
                or qualifiers.BEST.search(query)
                or qualifiers.PREDICATE.search(query)
            ):
                continue
            answers = [x["answer"] for x in question["answers"]]
            gold = {passage_key(t) for a in answers for t in a["evidence"] if normalize(t)}
            tag = "mixed_or_unmapped"
            if answers and all(a["unanswerable"] for a in answers):
                tag = "marked_unanswerable"
            elif answers and not any(a["unanswerable"] for a in answers) and gold and gold <= corpus:
                tag = "text"
            selected.append((question["question_id"], paper, query, tag, len(answers), gold))
    return sorted(selected, key=lambda x: order("qualifiers|" + x[0]))


def evaluate(result, gold):
    kept = [c for c in result["claims"] if c["status"] in ("supported", "anchored")]
    refs = {i for c in kept for i in c["refs"]}
    used = {passage_key(result["sources"][i - 1]["text"]) for i in refs}
    return {
        "mode": result["mode"],
        "has_claim": bool(kept),
        "has_supported": any(c["status"] == "supported" for c in kept),
        "abstained": not kept and result["mode"] in ("no_evidence", "insufficient"),
        "withdrawn": not kept and result["mode"] == "citation_rejected",
        "cited_gold": bool(used & gold),
        "all_citations_in_gold": bool(used) and used <= gold,
        "passes": result["audit"]["passes"],
    }


def summarize(items):
    counts = {}
    for group in sorted({v["group"] for v in items}):
        subset = [v for v in items if v["group"] == group]
        counts[group] = {"n": len(subset), "multi_annotated": sum(x["annotations"] >= 2 for x in subset)}
        for variant in ["off", "on"]:
            counts[group][variant] = dict(
                Counter(k for x in subset for k, val in x[variant].items() if val is True)
            )
    return counts


def signature():
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted((ROOT / "app").glob("*.py")))).hexdigest()


def execute():
    private = init("dev")
    from app import agent, llm, rerank

    index = json.loads((private / "index.json").read_text(encoding="utf8"))
    assert index["embedded"] == index["paragraphs"] and index["model"] == llm.EMBED_MODEL
    assert not llm.API_BASE and llm.status()["available"] and llm.status()["embedding_available"]
    rerank.load(rerank.weights_dir())
    version = signature()
    batch = selection()
    subset = hashlib.sha256("\n".join(x[0] for x in batch).encode()).hexdigest()
    # Keep paths below the legacy Windows limit. The manifest checks both
    # full identities before any cached completion is used.
    short_id = hashlib.sha256((version + subset).encode()).hexdigest()[:24]
    output = private / "contrasts" / short_id
    output.mkdir(parents=True, exist_ok=True)
    identity = output / "identity.json"
    keys = {"python_sha256": version, "subset_sha256": subset}
    if identity.exists() and json.loads(identity.read_text(encoding="utf8")) != keys:
        raise ValueError("Cached source or selection has changed")
    identity.write_text(json.dumps(keys, indent=2), encoding="utf8")
    items = []
    print("Paired review:", len(batch), len({x[1] for x in batch}), subset, flush=True)
    for n, (qid, paper, query, group, annotation_count, gold) in enumerate(batch):
        row = {"question_id": qid, "paper": paper, "group": group, "annotations": annotation_count}
        # Alternate which condition is first. Never put the label or the
        # expected passages inside an agent prompt.
        for variant in ["off", "on"] if n % 2 == 0 else ["on", "off"]:
            path = output / (order(qid) + "-" + variant + ".json")
            if path.exists():
                result = json.loads(path.read_text(encoding="utf8"))["result"]
            else:
                with ExitStack() as stack:
                    if variant == "off":
                        stack.enter_context(patch.object(qualifiers, "issue", return_value=""))
                        stack.enter_context(patch.object(qualifiers, "target_language", return_value=""))
                    result = agent.run(query, [paper], True, owner=None, allow_external=False)
                assert result["mode"] != "extractive"
                assert all(s["doc_id"] == paper for s in result["sources"])
                path.write_text(
                    json.dumps({"query": query, "result": result}, ensure_ascii=False), encoding="utf8"
                )
            row[variant] = evaluate(result, gold)
        items.append(row)
        print(n + 1, row["off"]["mode"], row["on"]["mode"], flush=True)
    assert version == signature()
    obj = {
        "selection": "explicit qualifiers on remaining dev papers after excluding 42 papers",
        "python_sha256": version,
        "subset_sha256": subset,
        "source_sha256": PARTS["dev"][1],
        "model": llm.MODEL,
        "embedding": llm.EMBED_MODEL,
        "items": items,
        "summary": summarize(items),
    }
    dest = ROOT / "artifacts/national/qasper-qualifiers.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf8")
    print(obj["summary"], flush=True)


if __name__ == "__main__":
    execute()
