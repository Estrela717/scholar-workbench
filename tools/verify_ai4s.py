"""Reproduce a worked example with two astronomy preprints and literal, page-anchored numbers.

Run --download, then --index, then --agent. The default directory is independent
of the user's library. No measurements, reference answers or paper text are fed
to the application. The values below are checks only, executed after extraction.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TEMP = ROOT / ".cache" / "ai4s"
FOLDER = TEMP / "pdf"
os.environ.update(
    SCHOLAR_DATA_DIR=str(TEMP / "library"),
    LLM_BASE_URL="",
    LLM_API_KEY="",
    OLLAMA_URL="http://127.0.0.1:11434",
)
PAPERS = {
    "1807.06209v4": "8e172730faf07c9f4ff3fdcc7043f76ed67df6f76066d47df30d693025b6ce77",
    "2112.04510v3": "572e5d2c0f32bf6e80a118eec13ed0107e1e2830f9ebe90b5bc4e9d1b7fa5df1",
}


def download():
    FOLDER.mkdir(exist_ok=True, parents=True)
    for id, digest in PAPERS.items():
        path = FOLDER / (id + ".pdf")
        if not path.exists():
            time.sleep(3.2)
            response = httpx.get(
                "https://arxiv.org/pdf/" + id,
                timeout=180,
                follow_redirects=True,
                headers={"User-Agent": "ScholarWorkbench/2.0 public reproducibility example"},
            )
            response.raise_for_status()
            if hashlib.sha256(response.content).hexdigest() != digest:
                raise ValueError(f"Public PDF checksum mismatch for {id}, inspect version before using.")
            path.write_bytes(response.content)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Local PDF checksum mismatch for {id}.")
        print("Verified", id)


def check(use_agent):
    from app import agent
    from app import measurements as m
    from app.db import connect

    dest = ROOT / "artifacts" / "national"
    dest.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        docs = {
            d["arxiv_id"]: dict(d)
            for d in db.execute(
                "SELECT id,arxiv_id,sha256,page_count,chunk_count FROM documents WHERE status='ready'"
            )
        }
    assert all(i in docs and docs[i]["sha256"] == digest for i, digest in PAPERS.items())
    ids = [docs[x]["id"] for x in PAPERS]
    question = "比较这两篇论文摘要给出的哈勃常数 H0 的基准测量值及其不确定度，列出数值与单位。"
    ranked = m.find_candidates(ids, question)
    picks = [p["items"][0] for p in ranked]
    a, b = [m.Anchor(chunk=p["chunk"], key=p["key"]) for p in picks]
    comparison = m.compare(
        m.Comparison(
            first=a,
            second=b,
            quantity="H0",
            unit=picks[0]["unit"],
            comparable=True,
            standard_uncertainty=True,
            rho=0,
        )
    )
    assert [(p["value"], p["uncertainty"], p["page"]) for p in picks] == [(67.4, 0.5, 1), (73.04, 1.04, 1)]
    assert math.isclose(comparison["delta"], 5.64, abs_tol=1e-9)
    assert math.isclose(comparison["combined"], math.sqrt(0.5**2 + 1.04**2))
    assert math.isclose(comparison["ratio"], 4.88756, abs_tol=0.00001)
    report = {
        "papers": [docs[k] for k in PAPERS],
        "raw_counts": [p["total"] for p in ranked],
        "example": comparison,
    }
    if use_agent:
        result = agent.run(
            question,
            ids,
            True,
            owner=None,
            emit=lambda e: print(e["step"]["tool"], flush=True) if e["type"] == "step" else None,
        )
        report["agent"] = result
        print(result["answer"], flush=True)
    (dest / ("ai4s-agent.json" if use_agent else "ai4s.json")).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    if use_agent:
        accepted = [c for c in result["claims"] if c["status"] in ("anchored", "supported")]
        assert len(accepted) == 2
        for p in picks:
            assert any(
                c.get("doc_id") == p["doc_id"]
                and str(p["value"]) in c["claim"]
                and str(p["uncertainty"]) in c["claim"]
                and any(result["sources"][i - 1]["id"] == p["chunk"] for i in c["refs"])
                for c in accepted
            )
    print("Originals verified, conditional ratio =", round(comparison["ratio"], 4))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--download", action="store_true")
    cli.add_argument("--index", action="store_true")
    cli.add_argument("--agent", action="store_true")
    args = cli.parse_args()
    if args.download:
        download()
    if args.index:
        from import_folder import import_folder

        import_folder(FOLDER, True)
    if not args.download or args.index or args.agent:
        check(args.agent)
