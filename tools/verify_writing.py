"""Exercise writing, translations and diagram exports against real local paper IDs and inference."""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / "data-national")
sys.path.insert(0, str(ROOT))
from app import db, frontier, grounding, llm, writing

EXAMPLES = {
    "outline": (
        "将句级证据回查引入多文献检索增强生成，研究它能否减少跨文献归因错误。",
        ["2005.11401v4", "2004.04906v3", "1810.04805v2"],
    ),
    "review": (
        "从序列建模到预训练语言模型的表示与学习目标",
        ["1706.03762v7", "1810.04805v2", "gpt-1", "gpt-2", "1907.11692v1"],
    ),
    "future": ("", []),
    "translate": (
        "我们提出一项研究计划，考察多文献问答中原文引用能否约束数值错误。我们将在 3 个公开数据集上比较两种检索方法，并报告准确率和延迟。"
        "\n\n为保持可比性，设 $L = \\sum_i w_i L_i$，固定阈值为 0.85。暂未观察到可以支持因果推断的证据 [11]。",
        [],
    ),
    "diagram": (
        "用户上传论文，解析文字与图片。文字分别进入关键词索引与向量索引，再融合排序并回到原文复核。图像先经 OCR 后进入同一复核模块。最后输出带引用的报告。",
        [],
    ),
}
OUT = ROOT / "artifacts/national/writing"


def run(key):
    topic, selection = EXAMPLES[key]
    db.init_db()
    with db.connect() as c:
        index = {r[0].removesuffix(".pdf"): r[1] for r in c.execute("SELECT filename,id FROM documents")}
    opts = {}
    ids = [index[data] for data in selection]
    if key == "future":
        snapshot = frontier.snapshot()
        idea = next(
            r
            for r in snapshot["ideas"]
            if r["status"] == "progress" and r["candidates"][0].get("check", {}).get("question")
        )
        candidate = next(c for c in idea["candidates"] if (c.get("check") or {}).get("status") == "progress")
        ids = [idea["origin"]["doc_id"], candidate["paper"]["doc_id"]]
        topic = candidate["check"]["question"]
        opts = {"idea_key": idea["key"], "pair_key": candidate["key"]}
    print(key, topic[:50], flush=True)
    started = time.perf_counter()
    result = writing.compose(key, topic, ids, lambda s: print(s, flush=True), **opts)
    info = {
        "topic": topic,
        "ids": ids,
        "tested": db.now(),
        "elapsed": round(time.perf_counter() - started, 3),
        "result": result,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / (key + ".json")).write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    if key in ("outline", "review", "future"):
        if key != "review":
            assert all(
                h in result["text"]
                for h in ["## Abstract", "## Introduction", "## Related Work", "## References"]
            )
        with db.connect() as con:
            for r, s, e in zip(result["references"], result["sources"], result["evidence"], strict=True):
                assert r["doc_id"] == s["doc_id"] and r["doc_id"] in ids
                assert r["sha256"] == s["sha256"]
                block = con.execute(
                    "SELECT text FROM chunks WHERE doc_id=? AND id=? AND page=?",
                    (s["doc_id"], s["id"], s["page"]),
                ).fetchone()
                assert block and grounding.normalize(e["quote"].removesuffix("…")) in grounding.normalize(
                    block["text"]
                )
                assert r["text"] in result["text"]
                assert r["key"] in result["bibtex"]
    elif key == "translate":
        for token in ["$L = \\sum_i w_i L_i$", "0.85", "[11]"]:
            assert token in result["text"]
        assert re.search(r"\b(?:no|not|insufficient|lack)\b", result["text"], re.I)
    else:
        assert set(result["scripts"]) == {"mermaid", "tikz", "python", "graphviz"}
        for k, ext in [("mermaid", "mmd"), ("graphviz", "dot"), ("tikz", "tex"), ("python", "py")]:
            (OUT / ("method." + ext)).write_text(result["scripts"][k], encoding="utf8")
        compile(result["scripts"]["python"], "method.py", "exec")
    print("OK", key, result.get("audit"), info["elapsed"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("keys", nargs="*")
    keys = cli.parse_args().keys or list(EXAMPLES)
    if llm.API_BASE:
        raise SystemExit("Only run this check with local inference.")
    failed = []
    for key in keys:
        try:
            run(key)
        except Exception as exc:
            print(key, "ERROR", type(exc).__name__, str(exc)[:250], flush=True)
            failed.append(key)
    if failed:
        raise SystemExit("Unfinished checks: " + ", ".join(failed))
