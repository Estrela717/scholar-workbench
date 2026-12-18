"""Compare OCR against the text layer of the same public PDF. Bag-of-words F1 is not reading order."""

import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[1]
os.environ["SCHOLAR_DATA_DIR"] = str(ROOT / "data-national")
sys.path.insert(0, str(ROOT))
from app import parser, scan
from app.db import now


def words(text):
    return Counter(re.findall(r"[a-z]{2,}|\d+(?:\.\d+)?", unicodedata.normalize("NFKC", text).casefold()))


def check():
    if not scan.enabled():
        raise RuntimeError("Run tools/install_ocr.py first")
    ref = ROOT / "data-national/samples/1706.03762v1.pdf"
    copy = ref.with_name("attention-v1-scan-local.pdf")
    data = {
        "tested": now(),
        "source": ref.name,
        "scan": copy.name,
        "model_sha256": scan.EXPECTED,
        "pages": [],
    }
    sums = Counter()
    with fitz.open(ref) as native, fitz.open(copy) as scanned:
        assert len(native) == len(scanned)
        for i, page in enumerate(scanned):
            assert not page.get_text().strip()
            source = words(native[i].get_text())
            t = time.perf_counter()
            rapid = parser.rapid_blocks(page)
            a = time.perf_counter()
            eng = scan.english_blocks(page)
            b = time.perf_counter()
            choose = scan.select_english(rapid, eng)
            row = {
                "page": i + 1,
                "rapid_s": round(a - t, 3),
                "english_s": round(b - a, 3),
                "route": "english" if choose else "rapid",
            }
            for key, blocks in [("rapid", rapid), ("english", eng), ("selected", eng if choose else rapid)]:
                recognized = words(" ".join(r["text"] for r in blocks))
                shared = sum((source & recognized).values())
                total = sum(recognized.values()) + sum(source.values())
                row[key] = round(2 * shared / max(total, 1), 4)
                sums[key + "_correct"] += shared
                sums[key + "_denominator"] += total
            data["pages"].append(row)
            print(row, flush=True)
    data["token_f1"] = {
        k: round(2 * sums[k + "_correct"] / max(sums[k + "_denominator"], 1), 4)
        for k in ("rapid", "english", "selected")
    }
    print(data["token_f1"], flush=True)
    (ROOT / "artifacts/national/ocr.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    check()
