"""Check chronological candidate retrieval and paired quotes against the local public corpus."""

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / "data-national")
sys.path.insert(0, str(ROOT))
from app import db, frontier, llm


def main():
    db.init_db()
    started = time.perf_counter()
    result = frontier.snapshot()
    elapsed = time.perf_counter() - started
    items = result["ideas"]
    print(
        "Time",
        round(elapsed, 2),
        "papers",
        result["papers"],
        "ideas",
        len(items),
        "dedup",
        result["duplicates"],
        flush=True,
    )
    for i, item in enumerate(items[:10]):
        print(
            i,
            item["origin"]["filename"],
            item["origin"]["page"],
            item["origin"]["text"][:65],
            ",".join(c["paper"]["filename"][:12] for c in item["candidates"]),
            flush=True,
        )
    size = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if not size:
        return
    if llm.API_BASE:
        raise RuntimeError("For the public test use a local model")
    keys = [i["candidates"][n]["key"] for n in range(3) for i in items if len(i["candidates"]) > n][:size]
    data = {
        "tested": db.now(),
        "papers": result["papers"],
        "idea_count": len(items),
        "dedup": result["duplicates"],
        "seconds": round(elapsed, 3),
        "chronology_checks": sum(len(i["candidates"]) for i in items),
        "pairs": [],
    }
    for item in items:
        for c in item["candidates"]:
            assert item["origin"]["year"] < c["paper"]["year"]
    by_key = {c["key"]: (i["origin"], c["paper"]) for i in items for c in i["candidates"]}
    for idx in range(0, len(keys), 5):
        results = frontier.verify(frontier.Check(keys=keys[idx : idx + 5]))["checks"]
        for key, entry in results.items():
            source, paper = by_key[key]
            row = {
                "before": source["filename"],
                "p": source["page"],
                "after": paper["filename"],
                "q": paper["page"],
                "status": entry["status"],
                "matched": entry["quote_match"],
                "key": key,
                "reason": entry["reason"],
                "question": entry["question"],
            }
            assert not entry["question"] or frontier.anchored_question(entry["question"], source["text"])
            print(key, entry["status"], entry["quote_match"], entry["question"], flush=True)
            data["pairs"].append(row)
        data["statuses"] = Counter(p["status"] for p in data["pairs"])
        (ROOT / "artifacts/national/frontier.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    main()
