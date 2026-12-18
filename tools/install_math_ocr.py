"""Install only the two ONNX graphs and tokenizer needed for formula checks."""

import argparse
import hashlib
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import math_ocr


def install(mirror=False, offline=False):
    folder = math_ocr.directory()
    folder.mkdir(parents=True, exist_ok=True)
    host = "hf-mirror.com" if mirror else "huggingface.co"
    for filename, digest in math_ocr.FILES.items():
        path = folder / filename
        try:
            math_ocr.checked(path, digest)
        except (OSError, ValueError):
            if offline:
                raise SystemExit("Missing or unexpected checksum for " + filename) from None
            url = f"https://{host}/{math_ocr.REPO}/resolve/{math_ocr.REVISION}/{filename}"
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                tmp = Path(f.name)
            try:
                sha = hashlib.sha256()
                with urllib.request.urlopen(url, timeout=180) as r, tmp.open("wb") as stream:
                    while data := r.read(1024 * 1024):
                        if stream.tell() + len(data) > 96 * 1024 * 1024:
                            raise SystemExit("Model file too large")
                        stream.write(data)
                        sha.update(data)
                if sha.hexdigest() != digest:
                    raise SystemExit("Checksum mismatch, old weights unchanged for " + filename)
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
        print(filename, "verified")
    try:
        math_ocr.load(folder)
    except ImportError as exc:
        raise SystemExit("Install requirements-rerank.txt for the ONNX tokenizer") from exc
    print("Local encoder and decoder initialized. Model card https://huggingface.co/" + math_ocr.REPO)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mirror", action="store_true", help="Use hf-mirror.com with identical SHA-256 checks")
    cli.add_argument("--offline", action="store_true", help="Verify and load existing weights only")
    opts = cli.parse_args()
    install(opts.mirror, opts.offline)
