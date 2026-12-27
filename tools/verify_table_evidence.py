"""Replay same-paper table/paragraph checks or verify the published receipts offline.

The oracle lives in this test, never in the application. A match requires the
correct task, place, source blocks and scope. Seeing a number in a reply is
insufficient. These cases are regressions on known papers, not a held-out set.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DOCS = ROOT / "docs" / "benchmarks"
V1 = "1706.03762v1"
V7 = "1706.03762v7"
SCAN = "attention-v1-scan-local"
PROMPTS = [
    "在 WMT 2014 英译法任务上，Transformer (big) 的 BLEU 是多少？",
    "只看第 8 页表 2，Transformer (big) 的英译法 BLEU 是多少？",
    "请比较第 8 页表 2 和同页正文报告的 Transformer (big) 英译法 BLEU，分别给出原文依据。",
]
# Numbering here and in the report starts at one.
BLOCKS = {V1: [129, 120, 121, 130, 15], V7: [126, 117, 118, 132, 17], SCAN: [163, 161, 162, 164]}
REGIONS = {"auto": 5, "table": 3, "compare": 4}
CASES = {
    f"q{q}-v{v}": (prompt, [paper], region)
    for q, (prompt, region) in enumerate(zip(PROMPTS, REGIONS, strict=True), 1)
    for v, paper in ((1, V1), (7, V7))
}
EXTRA = {
    "joint": (PROMPTS[0], [V1, V7], "auto"),
    "scan": (PROMPTS[2], [SCAN], "compare"),
    "base": (PROMPTS[1].replace("(big)", "(base model)"), [V7], "table"),
    "english": (
        "What BLEU score did Transformer (big) obtain on English-to-French in Table 2 on page 8?",
        [V7],
        "table",
    ),
    "bilingual": ("WMT 2014 英德和英法两项翻译中，Transformer big 的 BLEU 分数各是多少？", [V1], "auto"),
    "paragraph": ("只看第八页正文，Transformer (big) 的英译法 BLEU 是多少？", [V7], "body"),
    "reject_page": (PROMPTS[1].replace("第 8 页", "第 9 页"), [V7], "table"),
    "reject_table": (PROMPTS[1].replace("表 2", "表 3"), [V1], "table"),
    "reject_task": (PROMPTS[1].replace("英译法", "法译英"), [V7], "table"),
    "reject_year": (PROMPTS[0].replace("2014", "2016"), [V7], "auto"),
}
ALL = {**CASES, **EXTRA}


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def backend():
    return hashlib.sha256(b"".join(f.read_bytes() for f in sorted((ROOT / "app").glob("*.py")))).hexdigest()


def compact(result):
    d = result["table_evidence"]
    cells = []
    for cell in d["cells"]:
        record = {
            k: cell[k]
            for k in (
                "row",
                "column",
                "name",
                "axis",
                "headers",
                "value",
                "table",
                "page",
                "mode",
                "boxes",
                "filename",
                "refs",
                "anchor_refs",
                "conflict",
            )
        }
        record["notes"] = [
            {k: n[k] for k in ("ref", "value", "kind", "page", "same", "unspecified")} for n in cell["notes"]
        ]
        cells.append(record)
    return dict(
        mode=result["mode"],
        region=d["region"],
        validated=result["validated"],
        elapsed_ms=result["elapsed_ms"],
        source_ms=result["audit"]["source_ms"],
        review=result["audit"].get("model_review"),
        answer=result["answer"],
        cells=cells,
        refs=[[s["filename"], s["page"], s["ordinal"] + 1] for s in result["sources"]],
    )


def check(name, row):
    _, scope, region = ALL[name]

    def ok(v, label):
        require(v, f"{name}: {label}")

    ok(row["region"] == region, "wrong scope")
    ok(0 <= row["source_ms"] <= row["elapsed_ms"], "invalid elapsed time")
    readings = row["cells"]
    refs = row["refs"]
    answer = row["answer"]
    if name.startswith("reject_"):
        ok(not row["validated"] and row["mode"] == "insufficient", "missing abstention")
        ok("证据不足" in answer and not refs and not readings, "unexpected evidence")
        ok(all(x not in answer for x in ("28.4", "41.0", "41.8")), "unsupported number")
        return
    ok(row["validated"], "not validated")
    if name == "paragraph":
        ok(
            row["mode"] == "text_evidence" and not readings and refs == [[V7 + ".pdf", 8, 132]],
            "wrong paragraph",
        )
        ok("41.0" in answer and "41.8" not in answer and "28.4" not in answer, "cross-source contamination")
        return
    ok(row["mode"] == "table_evidence", "wrong mode")
    ok(len(readings) == (2 if name == "bilingual" else len(scope)), "unexpected number of values")
    ok(row["review"] is not None, "missing model review state")
    expected_refs = set()
    for i, c in enumerate(readings):
        key = scope[0] if name == "bilingual" else scope[i]
        paper = key + ".pdf"
        german = name == "bilingual" and i == 0
        base = name == "base"
        target = "28.4" if german else "38.1" if base else "41.8" if key == V7 else "41.0"
        task = "EN-DE" if german else "EN-FR"
        label = "Transformer (base model)" if base else "Transformer (big)"
        ok(c["value"] == target and c["name"] == label and c["axis"] == task, "wrong value, row or task")
        ok(c["headers"] == ["BLEU", task] and c["page"] == 8 and c["table"] == "2", "invalid headings")
        ok(c["column"] == (2 if german else 3) and c["row"] == (12 if base else 13), "wrong grid position")
        ok(c["filename"] == paper and len(c["boxes"]) == 4, "wrong paper or missing coordinates")
        ok(c["mode"] == ("ocr_grid" if key == SCAN else "text_grid"), "unexpected grid type")
        ok(target in answer and task in answer and label in answer, "wrong display")
        ok(c["conflict"] == (key == V7 and region != "table"), "wrong disagreement flag")
        raw = BLOCKS[key][: REGIONS[region]]
        if base:
            raw[0] -= 1
        if german:
            raw[3] = 116
        expected = [[paper, 7 if german and j == 3 else 1 if j == 4 else 8, v] for j, v in enumerate(raw)]
        ok([refs[n - 1] for n in c["refs"]] == expected[:3], "incorrect table references")
        ok([refs[n - 1] for n in c["anchor_refs"]] == [expected[0], *expected[:3]], "wrong cell references")
        ok([refs[n["ref"] - 1] for n in c["notes"]] == expected[3:], "incorrect paragraph or abstract")
        for n, kind in zip(c["notes"], ["body", "abstract"][: len(expected) - 3], strict=True):
            value = "28.4" if german else "41.0" if kind == "body" else target
            ok(n["kind"] == kind and n["value"] == value and value in answer, "wrong prose")
            ok(
                n["unspecified"] == (kind == "abstract") and n["same"] == (target == value),
                "invalid prose attribution",
            )
        expected_refs.update(tuple(x) for x in expected)
    ok(set(tuple(x) for x in refs) == expected_refs and len(refs) == len(expected_refs), "unrelated evidence")
    ok(("不一致" in answer) == any(c["conflict"] for c in readings), "wrong visible comparison")
    ok(name == "bilingual" or "28.4" not in answer, "wrong language direction")
    if region == "table":
        ok("正文" not in answer and "摘要" not in answer, "wrong scope")
    if region == "compare":
        ok("摘要" not in answer and "正文" in answer, "missing same-page comparison")


def verify(report):
    expected = load(DOCS / "public-samples.json")["corpus"]
    require(report["rounds"] > 0, "missing attempts")
    names = set(CASES) | set(EXTRA)
    if not report["scan"]:
        names.remove("scan")
    require(set(report["cases"]) == names, "changed probes")
    count = matched = reviews = 0
    for k, case in report["cases"].items():
        q, scope, _ = ALL[k]
        require((q, scope) == (case["query"], case["scope"]), "changed probe")
        for key in scope:
            require(expected[key]["sha256"] == report["files"][key], "PDF revisions differ")
        require(len(case["runs"]) == (report["rounds"] if k in CASES else 1), "wrong attempt count")
        for row in case["runs"]:
            check(k, row)
            count += 1
            if row["review"]:
                reviews += 1
                matched += int(row["review"]["state"] == "agrees")
    print(
        f"PASS {len(CASES)} primary probes x {report['rounds']} rounds, "
        f"{len(names) - len(CASES)} extra probes, {count} calls, {matched}/{reviews} reviews agree"
    )
    if backend() != report["python_sha256"]:
        print("Recorded results belong to an earlier backend. Use the recorded version to reproduce.")


def run(db_path, rounds, scan):
    require((db_path / "library.sqlite3").exists(), "Import the public PDFs first")
    os.environ.update(
        SCHOLAR_DATA_DIR=str(db_path.resolve()),
        OLLAMA_URL="http://127.0.0.1:11434",
        LLM_API_KEY="",
        LLM_BASE_URL="",
        LLM_MODEL="qwen3-vl:4b-instruct",
    )
    from app import agent, llm, render
    from app.config import FILES
    from app.db import connect

    require(llm.status()["available"] and not llm.API_BASE, "Local model required")
    signature = backend()
    expected = load(DOCS / "public-samples.json")["corpus"]
    names = [k for k in ALL if k != "scan" or scan]
    files = {}
    ids = {}
    with connect() as db:
        for key in [V1, V7] + ([SCAN] if scan else []):
            sha = expected[key]["sha256"]
            doc = db.execute(
                "SELECT id FROM documents WHERE sha256=? AND filename=? AND status='ready'",
                (sha, key + ".pdf"),
            ).fetchone()
            require(doc is not None, "Missing indexed version " + key)
            ids[key] = doc[0]
            require(
                hashlib.sha256((FILES / (doc[0] + ".pdf")).read_bytes()).hexdigest() == sha, "PDF changed"
            )
            files[key] = sha
    report = dict(
        started_at=datetime.now(timezone.utc).isoformat(),
        model=llm.MODEL,
        python_sha256=signature,
        files=files,
        scan=scan,
        rounds=rounds,
        cases={},
    )
    try:
        for n in range(rounds):
            for k in names:
                if n and k not in CASES:
                    continue
                query, scope, _ = ALL[k]
                case = report["cases"].setdefault(k, dict(query=query, scope=scope, runs=[]))
                events = []
                answer = agent.run(
                    query, [ids[p] for p in scope], True, owner=None, allow_external=False, emit=events.append
                )
                row = compact(answer)
                for s in answer["sources"]:
                    require(s["sha256"] in {files[p] for p in scope}, "Out-of-scope citation")
                for claim in answer["claims"]:
                    for i in claim["refs"]:
                        src = answer["sources"][i - 1]
                        require(src["doc_id"] == claim["doc_id"], "Misattribution")
                        if claim.get("quote"):
                            require(
                                claim["quote"] in " ".join(src["text"].split()), "Quote missing in source"
                            )
                draft = "".join(e["text"] for e in events if e["type"] == "delta")
                require(not draft or draft == answer["answer"], "Different number shown while streaming")
                check(k, row)
                case["runs"].append(row)
                print(
                    n + 1,
                    k,
                    row["mode"],
                    row["source_ms"],
                    row["elapsed_ms"],
                    (row["review"] or {}).get("state", "-"),
                    flush=True,
                )
    finally:
        render.shutdown()
    require(signature == backend(), "Backend changed during replay")
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Call the local model. Default is offline verification."
    )
    parser.add_argument("--data", type=Path, default=ROOT / "data-national")
    parser.add_argument("--rounds", type=int, default=3, choices=range(1, 11))
    parser.add_argument(
        "--scan", action="store_true", help="Also require the exact local scan in public-samples.json."
    )
    args = parser.parse_args()
    if args.run:
        result = run(args.data, args.rounds, args.scan)
        verify(result)
        dest = ROOT / "artifacts" / "national" / "table-evidence.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    else:
        verify(load(DOCS / "table-evidence.json"))
