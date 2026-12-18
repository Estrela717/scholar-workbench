"""Optional local English OCR for image-only pages. RapidOCR remains the multilingual fallback."""

from __future__ import annotations

import hashlib
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from .config import ROOT

EXPECTED = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
TESSDATA = Path(os.environ.get("SCHOLAR_TESSDATA", str(ROOT / "runtime" / "tessdata"))).resolve()


@lru_cache(maxsize=3)
def valid(path, stamp):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() == EXPECTED


def enabled():
    data = TESSDATA / "eng.traineddata"
    return (
        os.getenv("SCHOLAR_OCR", "auto") != "rapidocr"
        and data.is_file()
        and valid(str(data), data.stat().st_mtime_ns)
    )


def english_blocks(page):
    if not enabled():
        return []
    try:
        dpi = min(195, max(72, int(2800 * 72 / max(page.rect.width, page.rect.height, 1))))
        if max(page.rect.width, page.rect.height) > 3500:
            return []
        tp = page.get_textpage_ocr(dpi=dpi, language="eng", tessdata=str(TESSDATA), full=True)
        results = []
        for x0, y0, x1, y1, raw, *_ in page.get_text("blocks", textpage=tp):
            text = unicodedata.normalize("NFKC", raw).strip()
            if not text or not any(c.isalnum() for c in text):
                continue
            text = re.sub(r"(?<=\w)-\n(?=[a-z])", "", text)
            text = re.sub(r"^[^a-zA-Z]*\b(Abstract|References|Bibliography|Conclusion)$", r"\1", text)
            text = re.sub(r"^[^\w]{1,5}\s*(?=\d+(?:\.\d+)*\s+[A-Z])", "", text)
            text = re.sub(r"^[|I]\s+(?=\d+\s+[A-Z])", "", text)
            text = re.sub(r"^\[(\d{1,3})[})lI]\s+", r"[\1] ", text)
            results.append({"text": text, "bbox": [x0, y0, x1, y1], "kind": "ocr", "size": 10})
        return results
    except (RuntimeError, ValueError, AttributeError, TypeError):
        return []


def quality(rows):
    raw = " ".join(r["text"] for r in rows)
    word = re.findall(r"\b[a-zA-Z]{2,18}\b", raw)
    common = sum(
        w.lower()
        in ("the", "of", "and", "to", "for", "we", "on", "in", "that", "is", "with", "our", "attention")
        for w in word
    )
    fused = sum(len(w) for w in re.findall(r"[A-Za-z]{19,}", raw))
    return len(word) + common * 1.5 - 0.28 * fused


def prefer_english(rows):
    text = " ".join(b["text"] for b in rows)
    return (
        len(re.findall(r"[\u3400-\u9fff]", text)) <= max(3, len(text) * 0.018)
        and len(re.findall(r"[a-zA-Z]", text)) >= 65
    )


def select_english(rapid, english):
    if not english:
        return False
    if not rapid:
        return True
    # Dense charts with isolated short labels require geometric line detection.
    short = sum(len(r["text"].strip()) <= 13 for r in rapid)
    if len(rapid) >= 25 and short / len(rapid) > 0.68:
        return False
    return prefer_english(rapid) and quality(english) > quality(rapid) * 1.025
