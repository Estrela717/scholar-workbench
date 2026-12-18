"""End-to-end check for a disposable loopback Docker or Windows deployment.

Imports two public inputs into the selected service. Use a test instance.
"""

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "national" / "container.json"


def run(port, formulas=False):
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=180, trust_env=False) as c:

        def get(url):
            return c.get("/api/" + url).raise_for_status().json()

        def post(url, payload):
            return c.post("/api/" + url, json=payload).raise_for_status().json()

        info = get("status")
        alive = get("health")
        assert alive.get("local_only") and alive.get("version", "").startswith("2.")
        counts = info["documents"]
        report = {
            "tested_at": datetime.now(timezone.utc).isoformat(),
            "health": alive,
            "port": port,
            "initial_count": counts,
            "model": {k: v for k, v in info["model"].items() if k != "models"},
        }
        docs = {}
        start = time.monotonic()
        for v in ("v7", "v1"):
            name = "1706.03762" + v + ".pdf"
            raw = (ROOT / "data-national" / "samples" / name).read_bytes()
            reply = (
                c.post("/api/documents", files={"file": (name, raw, "application/pdf")})
                .raise_for_status()
                .json()
            )
            doc = reply["document"]["id"]
            while True:
                data = get("documents/" + doc)
                if data["status"] == "ready" and (
                    not info["model"]["embedding_available"] or data["indexed_chunks"] == data["chunk_count"]
                ):
                    break
                if data["status"] == "error" or data["error"] or time.monotonic() - start > 240:
                    raise RuntimeError(f"Cannot finish {name}: {data['status']} {data['error']}")
                time.sleep(0.65)
            docs[v] = doc
            report[v] = {
                "exact_duplicate": reply["duplicate"],
                "parsed_version": data["arxiv_id"],
                "pages": data["page_count"],
                "chunks": data["chunk_count"],
                "embedded": data["indexed_chunks"],
            }
        report["import_s"] = round(time.monotonic() - start, 3)
        changes = get("documents/" + docs["v1"] + "/compare/" + docs["v7"])
        report["recommends_latest"] = changes["newer_id"] == docs["v7"]
        report["comparison"] = changes["counts"]
        assert report["recommends_latest"] and changes["changes"]
        img = c.get("/api/documents/" + docs["v1"] + "/pages/4/image").raise_for_status()
        assert img.headers["content-type"].startswith("image/") and len(img.content) > 5000
        report["image_bytes"] = len(img.content)
        charts = get("documents/" + docs["v1"] + "/pages/8/structures")
        table = next(t for t in charts["tables"] if t["printed_number"] == "2")
        rows = [r[1:3] for r in table["rows"] if (r[0] or "").startswith("Transformer")]
        assert rows == [["27.3", "38.1"], ["28.4", "41.0"]]
        report["bleu"] = rows
        if formulas:
            parts = get("documents/" + docs["v1"] + "/pages/4/structures")
            url = "formulas/" + str(parts["formula_candidates"][0]["id"])
            ans = post(url, {})
            originals = [r for r in ans["alternatives"] if not r["reviewed"]]
            assert len(originals) == 2 and originals[0]["sha256"] == originals[1]["sha256"]
            assert all("MultiHead" in r["latex"] for r in originals)
            report["formula_models"] = [r["model"] for r in originals]
        prompt = {
            "query": "Transformer 的 base 和 big 模型各用多少块 GPU、什么型号，分别训练了多久？",
            "doc_ids": [docs["v1"]],
        }
        result = post("search", prompt)
        report["search"] = {
            "mode": result["mode"],
            "hits": len(result["sources"]),
            "hardware": any("P100" in a["text"] for a in result["sources"]),
        }
        assert report["search"]["hardware"]
        if info["model"]["available"]:
            answer = post("ask", {**prompt, "agent": True})
            report["agent"] = {
                "validated": answer.get("validated"),
                "p100": "P100" in answer["answer"],
                "cited_pages": sorted(
                    {answer["sources"][i - 1]["page"] for claim in answer["claims"] for i in claim["refs"]}
                ),
            }
            assert report["agent"]["p100"] and report["agent"]["validated"]
        assert len(post("discover", {"mode": "samples"})["results"]) > 10
        report["catalog_ready"] = True
        OUT.parent.mkdir(exist_ok=True, parents=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8780)
    cli.add_argument(
        "--formulas", action="store_true", help="Check both engines after installing the optional weights"
    )
    cli.add_argument("--profile", choices=("container", "restore", "rerun"), default="container")
    options = cli.parse_args()
    if options.profile != "container":
        OUT = OUT.with_name(options.profile + "-check.json")
    run(options.port, options.formulas)
