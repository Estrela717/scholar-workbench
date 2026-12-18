"""Check selected original formula and table crops via the private loopback server.

These are fixed smoke cases from public Attention v1 and its local image-only
copy. This script is not an evaluation on the organizer's undistributed archive.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path
from time import perf_counter

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/national"
NAMES = ["1706.03762v1.pdf", "attention-v1-scan-local.pdf"]


def checked(result):
    result.raise_for_status()
    return result.json()


def check_formula(client, doc, rows, page, transcribe):
    info = []
    for row in rows:
        url = f"/api/formulas/{row['id']}"
        response = client.get(url + "/image")
        response.raise_for_status()
        assert response.content.startswith(b"\x89PNG")
        digest = hashlib.sha256(response.content).hexdigest()
        label = Path(doc).stem + "-" + str(page) + "-" + str(len(info) + 1)
        (OUT / "crops" / (label + ".png")).write_bytes(response.content)
        entry = {"name": label, "sha256": digest, "n_fragments": len(row["fragments"]), "bbox": row["bbox"]}
        if transcribe:
            existing = checked(client.get(url))
            result = client.post(url, json={})
            entry["from_cache"] = bool(existing and not existing.get("can_compare"))
            if result.is_success:
                response = checked(result)
                entry["model"] = response["model"]
                entry["latex"] = response["latex"]
                entry["alternatives"] = [
                    {k: alt.get(k) for k in ("model", "latex", "sha256")} for alt in response["alternatives"]
                ]
                for alt in entry["alternatives"]:
                    if alt["sha256"]:
                        assert alt["sha256"] == digest
                if page == 3:
                    entry["attention_features"] = {
                        "softmax": "softmax" in response["latex"].lower(),
                        "fraction": bool(re.search(r"\\[cdt]?frac", response["latex"])),
                        "root": r"\sqrt" in response["latex"],
                        "factor_after_root": "V" in response["latex"].split(r"\sqrt")[-1],
                    }
            else:
                entry["review"] = result.status_code
        info.append(entry)
    return info


def main(port, transcribe):
    (OUT / "crops").mkdir(exist_ok=True, parents=True)
    report = {
        "scope": "2 public-sample inputs, 10 targeted pages each, no aggregate OCR accuracy",
        "papers": [],
    }
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=480, trust_env=False) as client:
        docs = checked(client.get("/api/documents?compact=true"))
        for name in NAMES:
            doc = next(p for p in docs if p["filename"] == name)
            assert doc["page_count"] == 15
            info = {
                "file": name,
                "sha256": hashlib.sha256((ROOT / "data-national/samples" / name).read_bytes()).hexdigest(),
                "pages": [],
            }
            for page in (3, 4, 5, 6, 7, 8, 9, 13, 14, 15):
                start = perf_counter()
                data = checked(client.get(f"/api/documents/{doc['id']}/pages/{page}/structures"))
                record = {
                    "page": page,
                    "elapsed": round(perf_counter() - start, 3),
                    "scan": data["scan"],
                    "figures": len(data["figures"]),
                    "warnings": data["warnings"],
                    "tables": [
                        {
                            "n": t.get("printed_number"),
                            "rows": t["row_count"],
                            "columns": t["col_count"],
                            "mode": t["mode"],
                        }
                        for t in data["tables"]
                    ],
                }
                if page == 9:
                    assert [t["n"] for t in record["tables"]] == ["3", "4"], record
                if page == 8:
                    table = next(t for t in data["tables"] if t.get("printed_number") == "2")
                    rows = [
                        i for i, r in enumerate(table["rows"]) if re.match("Transformer", r[0] or "", re.I)
                    ]
                    scores = [table["rows"][n][1:3] for n in rows]
                    assert scores == [["27.3", "38.1"], ["28.4", "41.0"]], scores
                    record["bleu"] = scores
                    boxes = [table["cell_boxes"][n][1:3] for n in rows]
                    assert all(b and len(b) == 4 for r in boxes for b in r)
                    record["positions"] = boxes
                    record["costs_flagged"] = [table["uncertain_cells"][n][3] for n in rows]
                    if data["scan"]:
                        assert all(record["costs_flagged"])
                    else:
                        record["costs"] = [table["rows"][n][3] for n in rows]
                        assert all("10¹" in v for v in record["costs"])
                if page in (3, 4, 5, 7):
                    record["formula"] = check_formula(
                        client, name, data["formula_candidates"], page, transcribe
                    )
                    if page == 3:
                        assert len(record["formula"]) == 1
                if page in (3, 4, 13, 14, 15):
                    assert record["figures"] >= 1
                info["pages"].append(record)
                print(name, page, len(data["formula_candidates"]), record["tables"], flush=True)
            report["papers"].append(info)
    dest = "tables-formulas.json" if transcribe else "tables.json"
    (OUT / dest).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", default=8775, type=int)
    cli.add_argument("--transcribe", action="store_true")
    args = cli.parse_args()
    main(args.port, args.transcribe)
