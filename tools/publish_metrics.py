"""Build shareable receipts from private experiments, or recheck them offline.

No prompts, answers, source passages, local paths, tokens or live databases
are needed for --verify. NumPy is the only non-standard import used by the
offline check. Subject IDs come from the public evaluation set.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from qasper_agent import COUNTS, summarize
from qasper_bench import METRICS, paired

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/benchmarks"
LOCAL = ROOT / "artifacts/national"
METHODS = ["bm25", "bge_m3", "hybrid", "weighted", "cross_encoder"]
TEST = "qasper-test-cross-final"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(file):
    return json.loads(file.read_text(encoding="utf-8"))


def local(key):
    return read(LOCAL / (key + ".json"))


def pick(row, keys):
    return {k: row[k] for k in keys.split()}


def ensure(expr, message):
    if not expr:
        raise ValueError(message)


def retrieval():
    cached = read(ROOT / ".cache/qasper/test" / (TEST + "-items.json"))
    header = local(TEST)
    header["columns"] = METRICS
    header["methods"] = METHODS
    # Keep only numeric results and public IDs. Retaining order preserves
    # the association between paper and bootstrap multiplicity.
    rows = [
        {
            **pick(r, "doc id complete n_gold latency_ms rerank_ms"),
            "metrics": {k: r["metrics"][k] for k in METHODS},
        }
        for r in cached
    ]
    header["selection"] = pick(local("qasper-dev-tuning"), "questions papers filters metrics")
    return header, rows


def diagnostic(label):
    test = local("qasper-agent-test-" + label)
    report = pick(
        test, "selection source_sha256 split subset_sha256 python_sha256 model embedding scope summary"
    )
    report["items"] = [
        pick(
            row,
            "question_id paper stratum mode seconds has_claim has_supported explicit_abstention "
            "withdrawn retrieved_gold cited_gold all_citations_in_gold n_citations n_hit",
        )
        for row in test["items"]
    ]
    return report


def citations():
    report = diagnostic("frozen")
    report["replication"] = diagnostic("replicate")
    report["dev"] = {
        label: pick(local("qasper-agent-dev-" + label), "subset_sha256 python_sha256 summary")
        for label in ["baseline", "scope", "relation", "repair"]
    }
    return report


def traces(stem):
    case = local(stem)
    result = case["result"]
    sources = result["sources"]
    valid = [c for c in result["claims"] if c["status"] in ("anchored", "supported")]
    records = {}
    for claim in valid:
        for ref in claim["refs"]:
            ensure(1 <= ref <= len(sources), f"Invalid reference in {stem}")
            source = sources[ref - 1]
            records[ref] = pick(source, "filename page ordinal")
    # Bibliography is a direct database lookup. There are no generated claims.
    if result["mode"] == "bibliography" and sources:
        records[1] = pick(sources[0], "filename page ordinal")
    return {
        **pick(case, "case tested_at"),
        **pick(result, "mode validated elapsed_ms"),
        "claims": dict(Counter(c["status"] for c in result["claims"])),
        "cited": [records[k] for k in sorted(records)],
        "page_neighbors": result["audit"].get("page_neighbors", []),
        "pass": case["check"]["probe_pass"],
        "first_text_s": case["check"]["first_text_s"],
    }


def public_tests():
    inputs = local("fresh")
    structure = local("structure")
    corpus = {
        key: {
            **pick(stats, "pages chunks indexed sha256 ocr_pages parse index"),
            "structure": pick(
                structure["files"][key + ".pdf"],
                "headings references byline_count institutions abstract_chars",
            ),
        }
        for key, stats in inputs.items()
    }
    frontier = local("frontier")
    discovery = local("discovery")
    evidence = local("ai4s-agent")
    example = evidence["example"]
    audit = local("reading-audit")
    tables = {}
    for pdf in local("tables-formulas")["papers"]:
        tables[pdf["file"]] = [
            {
                **pick(p, "page figures tables scan"),
                **{k: p[k] for k in ["bleu", "costs_flagged"] if k in p},
                "formula_checks": [
                    {"sha256": z["sha256"], "methods": [m["model"] for m in z["alternatives"]]}
                    for z in p.get("formula", [])
                ],
            }
            for p in pdf["pages"]
        ]
    writing = {}
    for kind in ["outline", "review", "future", "diagram", "translate"]:
        w = local("writing/" + kind)
        r = w["result"]
        writing[kind] = {
            **pick(w, "tested elapsed"),
            "sources": len(r["sources"]),
            "references": len(r.get("references", [])),
            "audit": r.get("audit"),
            "scripts": list(r.get("scripts", {})),
        }
    return {
        "scope": "Local public samples only. No official competition test pack.",
        "corpus": corpus,
        "ocr": local("ocr"),
        "layout": tables,
        "translation": pick(
            audit, "file pages chunks counts keep_regions keep_passed missing_numerals has_han"
        ),
        "review_translations": {
            k: pick(
                v, "pages chunks counts number_mismatches marked_translation_without_han unchecked_issues"
            )
            for k, v in local("reviewer-translation").items()
        },
        "graph": pick(structure, "nodes edges resolvable_anchors ms ranking"),
        "future": {
            **pick(frontier, "papers idea_count dedup statuses chronology_checks"),
            "paired_sources_found": sum(p["matched"] for p in frontier["pairs"]),
            "questions": sum(bool(p["question"]) for p in frontier["pairs"]),
        },
        "discovery": {
            **pick(discovery, "tested samples network references feedback download"),
            "checked": [pick(r, "repo checked_at") for r in discovery["repositories"]],
        },
        "probes": [traces("qa/" + p.stem) for p in sorted((LOCAL / "qa").glob("*.json"))],
        "previous_probes": [
            traces("qa-fec2abe/" + p.stem) for p in sorted((LOCAL / "qa-fec2abe").glob("*.json"))
        ],
        "writing": writing,
        "plots": {k: pick(v, "columns rows") for k, v in local("figures/summary")["methods"].items()},
        "ai4s": {
            **pick(example, "delta combined ratio unit rho assumptions sensitivity"),
            "inputs": [
                pick(r, "arxiv_id sha256 page ordinal value uncertainty unit") for r in example["inputs"]
            ],
            "agent": pick(evidence["agent"], "validated mode elapsed_ms"),
        },
        "service": {
            "pages": local("service-pages"),
            "stream": {
                **pick(local("service-stream"), "tested_at health isolated aborted_task_saved"),
                "trials": [
                    pick(r, "first_ms events mode elapsed_ms") for r in local("service-stream")["streams"]
                ],
            },
            "local_review": pick(
                local("review-login"), "tested address protected library indexed pages credits"
            ),
            "docker": local("container"),
            "docker_restart": local("rerun-check"),
            "recovered": local("restore-check"),
            "browser": browser_receipt(),
            "loading": {k: local("loading-" + k) for k in ("before", "split")},
        },
    }


def browser_receipt():
    path = ROOT / "output/national-qa"
    ui = read(path / "ui/checks-all.json")
    review = read(path / "review/checks.json")
    ensure(not ui["errors"] and not review["errors"], "Failed browser check")
    return {
        "ui": pick(
            ui, "browser cases auditJump translation clips authorLinks scrollBackDiff scrolling influence"
        ),
        "review": pick(
            review,
            "browser views library unauthenticated reported15 historyIsolation clipIsolation crossProfileDeletionStatus graphNodes draftIsolation logout",
        ),
    }


HISTORICAL = (
    "retrieval.json",
    "retrieval-items.jsonl",
    "citations.json",
    "public-samples.json",
    "graph.json",
)
FILES = (*HISTORICAL, "national.json", "table-evidence.json", "regression.json")
UNSAFE = re.compile(
    r"(?:[a-z]:[\\/]|/users/|/home/|@[\w.-]+\.[a-z]+|(?:^|[^a-z])(?:bearer\s|sk-[a-z0-9_-]{16,}|ghp_\w+)|"
    r'"(?:password|user|token|access_token|api_key|cookie|session|notes|text|quote|prompt|query|answer|run_id|doc_id)"\s*:\s*")',
    re.I,
)


def validate(header, rows, verdict, samples):
    for filename, sha in header["retrieval_sha256"].items():
        ensure(filename in {"rerank.py", "retrieval.py"}, "Unexpected retrieval source")
        ensure(digest((ROOT / "app" / filename).read_bytes()) == sha, f"Retrieval code changed: {filename}")
    ensure(header["columns"] == METRICS and header["methods"] == METHODS, "Unexpected evaluation protocol")
    ensure(header["seed"] == 20261219 and header["replicates"] == 2000, "Different bootstrap plan")
    ensure(len({r["id"] for r in rows}) == len(rows), "Duplicate question IDs")
    for r in rows:
        ensure(r["n_gold"] >= 1 and set(r["metrics"]) == set(METHODS), "Missing gold or method")
        for top, five, eight, rr, recall in r["metrics"].values():
            ensure(0 <= top <= five <= eight <= 1 and 0 <= rr <= 1 and 0 <= recall <= 1, "Invalid score")
            ensure(bool(eight) == bool(rr) == bool(recall), "Score mismatch")
            ensure((rr == 1) == bool(top) and (rr >= 0.2) == bool(five), "First hit mismatch")
    for key, selected in [("primary", rows), ("fully_textual", [r for r in rows if r["complete"]])]:
        ensure(paired(selected, METHODS) == header[key], f"Bootstrap did not reproduce: {key}")
    print("PASS retrieval means and 95% paired intervals", len(rows), "questions")
    repeated = verdict["replication"]
    ensure(repeated["subset_sha256"] == verdict["subset_sha256"], "Different diagnostic samples")
    ensure(
        repeated["model"] == verdict["model"] and repeated["embedding"] == verdict["embedding"],
        "Models changed",
    )
    validate_diagnostic(header, verdict)
    validate_diagnostic(header, repeated)
    validate_public(samples)


def validate_diagnostic(header, verdict):
    items = verdict["items"]
    ensure(header["index"]["sha256"] == verdict["source_sha256"], "Data split mismatch")
    ensure(len({r["paper"] for r in items}) == len(items), "Diagnostic must use one question per paper")
    ensure(dict(Counter(r["stratum"] for r in items)) == COUNTS["test"], "Group sizes changed")
    ids = "\n".join(r["question_id"] for r in items)
    ensure(digest(ids.encode()) == verdict["subset_sha256"], "Diagnostic selection mismatch")
    ensure(summarize(items) == verdict["summary"], "Citation/abstention totals differ")
    for row in items:
        ensure(not (row["withdrawn"] and row["explicit_abstention"]), "Withdrawal counted twice")
        ensure(
            not row["has_claim"] or not (row["withdrawn"] or row["explicit_abstention"]),
            "Claim and withdrawal",
        )
        ensure(
            0 <= row["n_hit"] <= row["n_citations"] and bool(row["n_hit"]) == row["cited_gold"],
            "Citation mismatch",
        )
        ensure(not row["cited_gold"] or row["retrieved_gold"], "Cited evidence missing from retrieval")
    print("PASS final citations and abstentions", len(items), "questions")


def validate_public(samples):
    docs = samples["corpus"]
    ensure(all(r["indexed"] == r["chunks"] for r in docs.values()), "Incomplete public sample index")
    for report in [samples["translation"], *samples["review_translations"].values()]:
        ensure(sum(report["counts"].values()) == report["chunks"], "Translation count mismatch")
    graph = samples["graph"]
    ensure(sum(r["in_degree"] for r in graph["ranking"]) == graph["edges"], "Graph indegree mismatch")
    ensure(sum(r["out_degree"] for r in graph["ranking"]) == graph["edges"], "Graph outdegree mismatch")
    science = samples["ai4s"]
    x, y = science["inputs"]
    a, b = x["uncertainty"], y["uncertainty"]
    for r in science["sensitivity"] + [science]:
        diff = y["value"] - x["value"]
        u = (a * a + b * b - 2 * r["rho"] * a * b) ** 0.5
        ensure(
            max(abs(diff - r["delta"]), abs(u - r["combined"]), abs(abs(diff) / u - r["ratio"])) < 1e-10,
            "AI4S calculation",
        )
    probes = samples["probes"]
    ensure(
        {p["case"] for p in probes} == {p["case"] for p in samples["previous_probes"]}, "Different scenarios"
    )
    ensure(len(probes) == 19, "Missing scenario checks")
    speeds = samples["service"]["loading"]
    ensure(speeds["before"]["profile"] == speeds["split"]["profile"], "Different link profiles")
    for measurement in speeds.values():
        rows = measurement["samples"]
        ensure(
            len(rows) == 5 and sorted(x["first_row_ms"] for x in rows)[2] == measurement["median_ms"],
            "Loading median",
        )
    ensure(
        speeds["split"]["recovery"]["returned"] and speeds["split"]["recovery"]["reloaded"], "Module recovery"
    )
    ui = samples["service"]["browser"]["ui"]
    ensure(all(row["width"][0] <= row["width"][1] + 2 for row in ui["cases"]), "Viewport overflow")
    ensure(samples["service"]["browser"]["review"]["crossProfileDeletionStatus"] == 404, "Profile isolation")
    print(
        "PASS public source counts and conditional calculations",
        len(docs),
        "files. Scenario checks:",
        sum(r["pass"] for r in probes),
        "/",
        len(probes),
    )


def current_release():
    """Allowlist numerical fields. Never export a raw answer, PDF passage, run ID or cookie."""
    test = diagnostic("finalguard")
    dev = {}
    for label in ["sections", "finalguard"]:
        row = local("qasper-agent-dev-" + label)
        dev[label] = {
            **pick(row, "selection source_sha256 split subset_sha256 python_sha256 model embedding summary"),
            "items": [
                pick(
                    item,
                    "question_id paper stratum mode seconds has_claim has_supported explicit_abstention "
                    "withdrawn retrieved_gold cited_gold all_citations_in_gold n_citations n_hit",
                )
                for item in row["items"]
            ],
        }
    matched = local("qasper-qualifiers")
    paired_rows = []
    for item in matched["items"]:
        row = pick(item, "paper question_id group annotations")
        for k in ("off", "on"):
            labels = "mode has_claim has_supported abstained withdrawn passes"
            # Missing or disputed reference sets have no headline citation measure.
            if row["group"] == "text":
                labels += " cited_gold all_citations_in_gold"
            row[k] = pick(item[k], labels)
        paired_rows.append(row)

    def prompts(rows):
        return [
            {
                **pick(r, "example mode accepted_claims references_intact passed"),
                "fields": [pick(g, "paper page match") for g in r["fields"]],
            }
            for r in rows
        ]

    review = prompts(local("review-repeats/01"))
    repeats = [prompts(local(f"review-repeats/{i:02}")) for i in range(2, 5)]
    reader = read(ROOT / "output/national-qa/reader-return/guide-checks.json")
    ensure(not reader["errors"] and reader["blockedExternal"] == 0, "Reader test failed")
    return {
        "backend": "bc1b928",
        "test": test,
        "dev": dev,
        "paired": {
            **pick(matched, "python_sha256 subset_sha256 source_sha256 model embedding"),
            "items": paired_rows,
        },
        "review": review,
        "review_repeats": repeats,
        "scenarios": [
            traces("qa-finalguard/" + p.stem) for p in sorted((LOCAL / "qa-finalguard").glob("*.json"))
        ],
        "reader": pick(reader, "views links trips pairedPages markdown phoneHighlight mobileSwitch logout"),
    }


def validate_release(header, original, public, final):
    app_sha = digest(b"".join(f.read_bytes() for f in sorted((ROOT / "app").glob("*.py"))))
    if app_sha != final["test"]["python_sha256"]:
        print("INFO: national.json preserves the earlier run. The later backend is checked separately.")
    test = final["test"]
    ensure(test["subset_sha256"] == original["subset_sha256"], "Final sample mismatch")
    ensure(
        (test["model"], test["embedding"]) == (original["model"], original["embedding"]), "Different models"
    )
    validate_diagnostic(header, test)
    after = final["dev"]["finalguard"]
    for record in final["dev"].values():
        ensure(
            record["split"] == "dev"
            and record["subset_sha256"] == original["dev"]["repair"]["subset_sha256"],
            "Dev set mismatch",
        )
        ensure(
            dict(Counter(x["stratum"] for x in record["items"])) == COUNTS["dev"],
            "Incorrect development group sizes",
        )
        ensure(summarize(record["items"]) == record["summary"], "Incorrect development totals")
        ensure(
            digest("\n".join(x["question_id"] for x in record["items"]).encode()) == record["subset_sha256"],
            "Development IDs differ",
        )
    pairs = final["paired"]
    ensure(
        after["python_sha256"] == test["python_sha256"] == pairs["python_sha256"],
        "Backend changed between final runs",
    )
    ensure(after["source_sha256"] == pairs["source_sha256"], "Unexpected split")
    data = pairs["items"]
    ensure(len({x["question_id"] for x in data}) == len(data), "Duplicate paired question")
    ensure(
        digest("\n".join(x["question_id"] for x in data).encode()) == pairs["subset_sha256"],
        "Paired IDs differ",
    )
    papers = {x["paper"] for x in data}
    ensure(
        papers.isdisjoint(x["paper"] for x in after["items"]), "Paired papers overlap the development sample"
    )
    text = [x for x in data if x["group"] == "text"]
    for x in data:
        for arm in ("off", "on"):
            status = x[arm]
            ensure(sum(status[k] for k in ["has_claim", "abstained", "withdrawn"]) == 1, "Unaccounted result")
            ensure(not status.get("cited_gold") or status["has_claim"], "Implied citation without a claim")
    transitions = Counter((x["off"]["cited_gold"], x["on"]["cited_gold"]) for x in text)
    print(
        "PASS paired comparison:",
        len(data),
        "questions on",
        len(papers),
        "additional papers,",
        len(text),
        "mapped, hits off/on",
        *[sum(x[k]["cited_gold"] for x in text) for k in ["off", "on"]],
        "gained/lost",
        transitions[(False, True)],
        transitions[(True, False)],
    )
    scenarios = final["scenarios"]
    ensure(
        len(scenarios) == len(public["probes"])
        and {x["case"] for x in scenarios} == {x["case"] for x in public["probes"]},
        "Changed scenarios",
    )
    examples = read(ROOT / "src/review-examples.json")
    rounds = [final["review"], *final["review_repeats"]]
    ensure(len(rounds) == 4, "Unexpected review round count")
    for index, rows in enumerate(rounds):
        ensure([x["example"] for x in rows] == [k[0] for k in examples], "Changed review prompts")
        for base, row in zip(final["review"], rows, strict=True):
            ensure(
                [(g["paper"], g["page"]) for g in row["fields"]]
                == [(g["paper"], g["page"]) for g in base["fields"]],
                "Changed expected prompt pages",
            )
            if not row["passed"]:
                continue
            ensure(
                row["references_intact"] and all(g["match"] for g in row["fields"]), "Review anchor failed"
            )
            ensure(
                (
                    row["accepted_claims"] > 0
                    if row["fields"]
                    else row["mode"] == "insufficient" and not row["accepted_claims"]
                ),
                "Review result differs",
            )
        print("Review prompt round", index + 1, sum(x["passed"] for x in rows), "/", len(rows))
    reader = final["reader"]
    ensure(
        all(reader[k] for k in ["mobileSwitch", "markdown", "pairedPages", "logout"]),
        "Reading navigation failed",
    )
    ensure(
        len(reader["trips"]) == 2 and all(abs(t["top"] - t["after"]) <= 8 for t in reader["trips"]),
        "Return location lost",
    )
    ensure(
        all(v["guideOverflow"] <= 1 and v["pageOverflow"] <= 1 for v in reader["views"].values()),
        "Guide overflow",
    )
    print(
        "PASS national receipts: scenario checks",
        sum(x["pass"] for x in scenarios),
        "/",
        len(scenarios),
        "review prompts (same examples repeated)",
        sum(x["passed"] for rows in rounds for x in rows),
        "/",
        sum(len(rows) for rows in rounds),
    )


def generate():
    header, rows = retrieval()
    verdict, samples = citations(), public_tests()
    validate(header, rows, verdict, samples)
    encoded = {}
    for name, content in zip(
        HISTORICAL, (header, rows, verdict, samples, read(OUT / "graph.json")), strict=True
    ):
        if name.endswith(".jsonl"):
            data = "".join(json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n" for r in content)
        else:
            data = json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        hit = UNSAFE.search(data)
        ensure(not hit, f"Unexpected private or free text in {name}, position {hit.start() if hit else ''}")
        encoded[name] = data.encode("utf8")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, binary in encoded.items():
        (OUT / name).write_bytes(binary)
    update_release(check_history=False)


def update_release(check_history=True):
    if check_history:
        # Preserve the original observations byte-for-byte. Re-running the
        # experiments on the current version should not rewrite history.
        manifest = (OUT / "SHA256SUMS").read_text().splitlines()
        for i, name in enumerate(HISTORICAL):
            ensure(
                manifest[i] == f"{digest((OUT / name).read_bytes())}  {name}",
                "Historic record changed: " + name,
            )
    obj = current_release()
    validate_release(read(OUT / HISTORICAL[0]), read(OUT / HISTORICAL[2]), read(OUT / HISTORICAL[3]), obj)
    data = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ensure(not UNSAFE.search(data), "Private fields found in national run")
    (OUT / "national.json").write_bytes(data.encode("utf8"))
    (OUT / "SHA256SUMS").write_bytes(
        "".join(f"{digest((OUT / name).read_bytes())}  {name}\n" for name in FILES).encode()
    )


def validate_regression(header, prior, tables, checks):
    from verify_table_evidence import CASES, V7, backend
    from verify_table_evidence import verify as verify_tables

    verify_tables(tables)
    ensure(
        tables["python_sha256"] == checks["test"]["python_sha256"] == checks["dev"]["python_sha256"],
        "Different backend in table and text checks",
    )
    ensure(tables["code"] == checks["code"], "Wrong code identifier")
    if tables["python_sha256"] != backend():
        print("WARNING: source differs from the recorded regression backend")
    for k in CASES:
        base = tables["cases"][k]["before"]
        ensure(
            len(base["blocks"]) == 8 and base["model"] == tables["model"] and base["elapsed_ms"] > 0,
            "Wrong baseline model or missing block list",
        )
        ensure(all(1 <= r <= 8 for claim in base["claims"] for r in claim["refs"]), "Bad baseline reference")
        if k.startswith(("q2-", "q3-")):
            ensure("28.4" in base["answer"], "Expected baseline error missing")
    cols = tables["column_order"]
    ensure(
        cols["python_sha256"] == tables["python_sha256"] and cols["input_sha256"] == tables["files"][V7],
        "Column-order experiment used different inputs",
    )
    ensure(
        not cols["model"]
        and [(r["mode"], r["column"], r["value"]) for r in cols["checks"]]
        == [("original", 3, "41.8"), ("swapped", 2, "41.8"), ("headers", 2, "28.4"), ("values", 3, "28.4")],
        "Column-order results changed",
    )
    ensure(
        all(r["header"] == ["BLEU", "EN-FR"] and r["body"] == "41.0" for r in cols["checks"]),
        "Wrong translation direction or modified body",
    )
    ui = tables["browser"]
    ensure(
        ui["ok"] and not ui["errors"] and {r["viewport"] for r in ui["widths"]} == {320, 390, 768, 1536},
        "Browser checks missing",
    )
    ensure(
        all(r["overflow"] <= 1 and r["document"] <= r["viewport"] + 1 for r in ui["widths"]), "UI overflow"
    )
    validate_diagnostic(header, checks["test"])
    validate_diagnostic(header, checks["repeat"])
    ensure(
        checks["repeat"]["python_sha256"] == checks["test"]["python_sha256"],
        "Repeated diagnostic must use the same backend",
    )
    for split, earlier in [
        ("dev", prior["dev"]["finalguard"]),
        ("test", prior["test"]),
        ("repeat", checks["test"]),
    ]:
        run = checks[split]
        ensure(
            run["split"] == earlier["split"] and run["source_sha256"] == earlier["source_sha256"],
            "Changed split",
        )
        ensure(run["subset_sha256"] == earlier["subset_sha256"], "Changed question split")
        for field in ("model", "embedding"):
            ensure(run[field] == prior["test"][field], f"Changed {field} in regression test")
        ensure(
            [(x["question_id"], x["paper"], x["stratum"]) for x in run["items"]]
            == [(x["question_id"], x["paper"], x["stratum"]) for x in earlier["items"]],
            "Question order changed",
        )
        ensure(summarize(run["items"]) == run["summary"], "Regression totals do not reproduce")
    ensure(
        sorted(x["case"] for x in prior["scenarios"]) == sorted(x["case"] for x in checks["scenarios"]),
        "Different scenario set",
    )
    print(
        "PASS column variants, browser widths, dev/test/repeat diagnostics and scenario records:",
        sum(x["pass"] for x in checks["scenarios"]),
        "/",
        len(checks["scenarios"]),
    )


def verify():
    lines = (OUT / "SHA256SUMS").read_text().splitlines()
    ensure(len(lines) == len(FILES), "Manifest length")
    for line, name in zip(lines, FILES, strict=True):
        ensure(line == f"{digest((OUT / name).read_bytes())}  {name}", f"Changed receipt: {name}")
    header, rows, verdict, samples, graph_path, current, tables, regression = (OUT / name for name in FILES)
    validate(
        read(header),
        [json.loads(s) for s in rows.read_text(encoding="utf8").splitlines()],
        read(verdict),
        read(samples),
    )
    validate_release(read(header), read(verdict), read(samples), read(current))
    validate_regression(read(header), read(current), read(tables), read(regression))
    from check_influence import main as check_graph

    ensure(len(read(graph_path)["edges"]) == read(samples)["graph"]["edges"], "Graph edge count differs")
    check_graph(False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--verify", action="store_true", help="Check distributed receipts without model or source PDFs"
    )
    mode.add_argument(
        "--build", action="store_true", help="Rebuild after running all the experiments on this machine"
    )
    mode.add_argument(
        "--update-national",
        action="store_true",
        help="Refresh final results without changing earlier records",
    )
    args = cli.parse_args()
    if args.build:
        generate()
    elif args.update_national:
        update_release()
    verify()
