"""Optional installer for the SHA-256 pinned Apache-2.0 Tesseract English language file."""

import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import scan

URLS = [
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata",
    "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/eng.traineddata",
]


def install():
    output = scan.TESSDATA / "eng.traineddata"
    if output.is_file() and hashlib.sha256(output.read_bytes()).hexdigest() == scan.EXPECTED:
        print("English OCR data verified.")
        return
    for url in URLS:
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = r.read(5_000_000)
            if hashlib.sha256(data).hexdigest() != scan.EXPECTED:
                raise ValueError("Unverified file")
            output.parent.mkdir(parents=True, exist_ok=True)
            tmp = output.with_suffix(".partial")
            tmp.write_bytes(data)
            tmp.replace(output)
            print("English language data installed and verified.")
            return
        except Exception as exc:
            print(type(exc).__name__, "when fetching OCR language data.")
    raise SystemExit("Optional OCR data unavailable. RapidOCR remains usable.")


if __name__ == "__main__":
    install()
