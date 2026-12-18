"""Verify the public discovery workflow. No account, private PDFs or persistent personal votes are used."""

import argparse
import hashlib
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / "data-national")
sys.path.insert(0, str(ROOT))
import pymupdf as fitz

from app import catalog, db, recommend, triage
from app import reproducibility as git


def sample_catalog(xml):
    if xml:
        stamp = datetime.fromtimestamp(xml.stat().st_mtime, timezone.utc).isoformat()
        feed = catalog.parse_feed(xml.read_bytes())
    else:
        data = json.loads((ROOT / "docs/corpus.json").read_text(encoding="utf8"))
        keys = list(
            dict.fromkeys(
                catalog.base_id(c["id"]) for c in data["papers"] if catalog.ARXIV.fullmatch(c["id"])
            )
        )
        with catalog.LOCK:
            feed = catalog.fetch_feed({"id_list": ",".join(keys), "max_results": 30})
        stamp = db.now()
    catalog.store(feed, stamp, True)
    return feed


def run():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--xml", type=Path, help="Previously captured arXiv Atom response from the public corpus query"
    )
    cli.add_argument("--offline", action="store_true", help="Do not issue any new network request")
    args = cli.parse_args()
    db.init_db()
    if args.offline and not args.xml:
        feed = catalog.public_samples()["results"]
    else:
        feed = sample_catalog(args.xml)
    if not feed:
        raise SystemExit("No sample metadata. Run without --offline to retrieve the public Atom feed.")
    folder = ROOT / "artifacts/national"
    folder.mkdir(parents=True, exist_ok=True)
    report = {
        "tested": db.now(),
        "samples": len(feed),
        "network": not args.offline,
        "queries": [],
        "repositories": [],
        "references": [],
    }
    checks = git.stored()
    for paper in feed:
        repos = git.repositories(paper)
        if not repos:
            continue
        try:
            check = checks.get(repos[0].lower(), {}) if args.offline else git.inspect(paper)
            report["repositories"].append(
                {
                    "id": paper["id"],
                    "repo": repos[0],
                    **{
                        k: check.get(k)
                        for k in ("checked_at", "readme", "license", "archived", "files", "code", "pushed_at")
                    },
                }
            )
        except catalog.Unavailable as e:
            report["repositories"].append({"id": paper["id"], "error": str(e)})
    print("Metadata", len(feed), "repositories", len(report["repositories"]), flush=True)
    for target in ("1706.03762v1", "1810.04805v2"):
        with db.connect() as con:
            row = con.execute("SELECT id FROM documents WHERE arxiv_id=?", (target,)).fetchone()
        if not row:
            continue
        data = triage.citation_report(row[0])
        refs = data["items"]
        report["references"].append(
            {
                "id": target,
                "count": len(refs),
                "core": data["core"],
                "unmatched": data["unmatched"],
                "ids": sum(r["by_id"] for r in refs),
                "with_query": sum(bool(r["query"]) for r in refs),
                "top_labels": [r["label"] for r in refs[:5]],
                "contexts": sum(r["count"] for r in refs),
            }
        )
        print("References", report["references"][-1], flush=True)
        if target == "1706.03762v1":
            assert any(r["label"] == "11" and r["count"] for r in refs)
            drill = next(r["query"] for r in refs if r["label"] == "1")
            assert drill == "1607.06450"
    who = "test-" + secrets.token_hex(12)
    second = "test-" + secrets.token_hex(12)
    try:
        previous = recommend.rank(feed, who)
        chosen = previous[0]["id"]
        with db.connect() as con:
            con.execute("INSERT INTO preferences VALUES(?,?,?,?)", (who, chosen, -1, db.now()))
        modified = recommend.rank(feed, who)
        assert previous == recommend.rank(feed, second)
        report["feedback"] = {
            "isolated": True,
            "before": 1,
            "after": next(i + 1 for i, r in enumerate(modified) if r["id"] == chosen),
            "neighbors": sum(x["adaptation"] != 0 for x in modified if x["id"] != chosen),
        }
    finally:
        with db.connect() as con:
            con.execute("DELETE FROM preferences WHERE owner=?", (who,))
    if not args.offline:
        for q, mode in [
            ("Attention Is All You Need", "title"),
            ("sparse attention", "latest"),
            ("2106.09685", "topic"),
            ("1607.06450", "reference"),
        ]:
            try:
                hit = catalog.search(q, newest=mode == "latest", title=mode == "title")
                ids = [p["id"] for p in hit["results"]]
                if mode == "title":
                    assert "1706.03762v7" in ids
                report["queries"].append(
                    {
                        "query": q,
                        "mode": mode,
                        "at": hit["retrieved_at"],
                        "source": hit["source"],
                        "offline": hit["offline"],
                        "count": len(ids),
                        "first": ids[:2],
                    }
                )
                if mode == "reference" and ids:
                    pdf = catalog.fetch_pdf(ids[0])
                    with fitz.open(stream=pdf, filetype="pdf") as doc:
                        report["download"] = {
                            "key": ids[0],
                            "pages": len(doc),
                            "sha256": hashlib.sha256(pdf).hexdigest(),
                            "title_match": "layer normalization" in doc[0].get_text().lower(),
                        }
            except Exception as error:
                report["queries"].append({"query": q, "mode": mode, "error": type(error).__name__})
            print("Query", report["queries"][-1], flush=True)
    target = folder / ("discovery-offline.json" if args.offline else "discovery.json")
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(report.get("download"), report["feedback"])


if __name__ == "__main__":
    run()
