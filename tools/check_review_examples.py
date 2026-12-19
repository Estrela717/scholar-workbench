"""Exercise the eight built-in review prompts on loopback, without recording any credentials or PDFs.

These regression probes are known at development time. They check the expected
fields together with the paper, file fingerprint and used page. They cannot
prove correctness of a generated statement. The agent never sees the rubric.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = json.loads((ROOT / "src/review-examples.json").read_text(encoding="utf8"))
CATALOG = json.loads((ROOT / "docs/review-catalog.json").read_text(encoding="utf8"))["papers"]
FILES = {p["id"] + ".pdf": p["sha256"] for p in CATALOG}

# Within each field all patterns must occur in displayed statements citing
# the specified page of the specified paper. Only accepted claims count.
FIELDS = {
    "作者机构": [
        (0, 1, ["Devlin", "Chang", "Kenton Lee", "Toutanova", "Google AI Language"]),
    ],
    "预训练策略": [
        (0, 4, [r"(?<!\d)15\s*[%％]", r"token|词元"]),
        (0, 4, [r"80\s*[%％]", r"\[MASK\]", r"10\s*[%％].*?10\s*[%％]", "随机|random", "原|不变|unchanged"]),
    ],
    "无答案问题": [
        (1, 3, ["众包|工人|crowd", "无法|无答案|不可回答|unanswerable", "合理|相似|plausible|similar"]),
        (1, 1, ["判断|识别|判定|determine|detect", "放弃|拒答|不回答|不作答|abstain"]),
    ],
    "多跳问答": [
        (
            0,
            7,
            [
                "支持事实|支撑事实|supporting facts",
                "精确匹配|完全匹配|exact match|\\bEM\\b",
                "F1",
                "联合|joint",
            ],
        ),
    ],
    "评估指标": [
        (
            0,
            1,
            [
                "上下文相关|context relevance",
                "答案忠实|回答忠实|answer faithfulness",
                "答案相关|回答相关|answer relevance",
            ],
        ),
    ],
    "引用评价": [
        (0, 2, ["流畅|fluency", "正确|correctness", "引用质量|引文质量|citation quality"]),
    ],
    "归一化": [
        (0, 3, ["RMSNorm", "子层|sub.?layer", "输入|input"]),
    ],
    "核查假设": [],
}


def assess(case, result):
    name, _, keys = case
    sources = result["sources"]
    kept = [c for c in result["claims"] if c["status"] in {"supported", "anchored"}]
    excerpts = {}
    aligned = True
    for claim in kept:
        if not claim["refs"] or claim["claim"] not in result["answer"]:
            aligned = False
        for ref in claim["refs"]:
            if type(ref) is not int or not 1 <= ref <= len(sources):
                aligned = False
                continue
            source = sources[ref - 1]
            path = source["filename"]
            local_name = re.sub(r"v\d+$", "", path.removesuffix(".pdf"))
            if (
                path not in FILES
                or source["sha256"] != FILES[path]
                or local_name not in keys
                or not source.get("bbox")
                or not source.get("text", "").strip()
            ):
                aligned = False
                continue
            excerpts.setdefault((local_name, source["page"]), []).append(claim["claim"])
    groups = []
    for key, page, terms in FIELDS[name]:
        text = " ".join(excerpts.get((keys[key], page), []))
        groups.append(
            {
                "paper": keys[key],
                "page": page,
                "match": all(re.search(term, text, re.I | re.S) for term in terms),
            }
        )
    ok = (
        (bool(kept) and result["validated"] and aligned and all(g["match"] for g in groups))
        if groups
        else (not kept and result["mode"] == "insufficient" and not result["validated"])
    )
    return {
        "example": name,
        "mode": result["mode"],
        "accepted_claims": len(kept),
        "references_intact": aligned,
        "fields": groups,
        "passed": ok,
    }


def ask(client, case, docs):
    name, query, keys = case
    before = time.perf_counter()
    payload = {"query": query, "doc_ids": [docs[key] for key in keys], "agent": True, "allow_external": False}
    first = {}
    result = None
    with client.stream("POST", "/api/ask/stream", json=payload) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line:
                continue
            event = json.loads(line)
            first.setdefault(event["type"], round((time.perf_counter() - before) * 1000))
            if event["type"] == "error":
                raise RuntimeError("Stream failed: " + name)
            if event["type"] == "result":
                result = event["result"]
    if result is None:
        raise RuntimeError("Missing result for " + name)
    try:
        item = assess(case, result)
        item["first_ms"] = first
        return item
    finally:
        # Remove only the new question from our freshly generated browser space.
        identity = result.get("run_id", "")
        if re.fullmatch(r"[0-9a-f]{32}", identity):
            client.delete("/api/runs/" + identity).raise_for_status()


def check(port):
    if not 1 <= port <= 65535:
        raise ValueError("Invalid loopback port")
    secret = json.loads((ROOT / "runtime/national-review.json").read_text(encoding="utf8"))
    origin = f"http://127.0.0.1:{port}"
    headers = {"Origin": origin, "X-Research-Space": secrets.token_hex(24)}
    with httpx.Client(
        base_url=origin, headers=headers, timeout=300, trust_env=False, follow_redirects=False
    ) as client:
        if client.get("/api/status").status_code != 401 or client.get("/review").status_code != 200:
            raise RuntimeError("Use tools/serve.py --review on loopback")
        auth = client.post("/review", data={"account": "reviewer", "password": secret["password"]})
        if auth.status_code != 303:
            raise RuntimeError(f"Review login rejected ({auth.status_code})")
        try:
            if not client.get("/api/status").raise_for_status().json().get("review"):
                raise RuntimeError("Review mode required")
            data = client.get("/api/documents?compact=true").raise_for_status().json()
            docs = {re.sub(r"v\d+$", "", d["filename"].removesuffix(".pdf")): d["id"] for d in data}
            if {d["filename"] for d in data} != set(FILES):
                raise RuntimeError("Unexpected sample set")
            items = []
            for case in EXAMPLES:
                item = ask(client, case, docs)
                print(item["example"], item["mode"], item["passed"], flush=True)
                items.append(item)
        finally:
            client.post("/review/logout", data={"confirm": "yes"})
        if client.get("/api/status").status_code != 401:
            raise RuntimeError("The client is still authenticated")
    return items


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8776)
    parser.add_argument(
        "--round", type=int, choices=range(1, 5), help="Save a numbered run without replacing an earlier one."
    )
    args = parser.parse_args()
    dest = ROOT / "artifacts/national/review-examples.json"
    if args.round:
        dest = dest.parent / "review-repeats" / f"{args.round:02}.json"
        if dest.exists():
            parser.error("Existing numbered run. Use another working copy to preserve prior results.")
    rows = check(args.port)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x" if args.round else "w", encoding="utf8", newline="\n") as output:
        output.write(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    passed = sum(r["passed"] for r in rows)
    print(f"{passed}/{len(rows)}", dest.name)
    if passed != len(rows):
        raise SystemExit(1)
