"""Install the optional, checksum-pinned local English ranker. No hub account required."""

import argparse
import hashlib
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import rerank


def install(mirror=False, offline=False):
    folder = rerank.weights_dir()
    folder.mkdir(parents=True, exist_ok=True)
    host = "hf-mirror.com" if mirror else "huggingface.co"
    for filename, (remote, digest) in rerank.FILES.items():
        dest = folder / filename
        if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
            print(filename, "verified")
            continue
        if offline:
            raise SystemExit(filename + " unavailable or checksum mismatch")
        url = f"https://{host}/{rerank.REPO}/resolve/{rerank.REVISION}/{remote}"
        with urllib.request.urlopen(url, timeout=180) as response:
            data = response.read(32 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(filename + " download failed SHA-256 verification. Old file unchanged.")
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as fp:
            temp = Path(fp.name)
            fp.write(data)
        try:
            temp.replace(dest)
        finally:
            temp.unlink(missing_ok=True)
        print(filename, "verified and installed")
    try:
        ok = rerank.logits(
            "Which device was used for training?", ["The hardware was a GPU.", "Lakes contain water."]
        )
    except ImportError as exc:
        raise SystemExit("Install requirements-rerank.txt before running this check") from exc
    if len(ok) != 2 or ok[0] <= ok[1]:
        raise SystemExit("English ranking self-test failed.")
    print("CPU inference passed. Restart the server to pick up updated files.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--mirror", action="store_true", help="Use hf-mirror.com with the same fixed SHA-256 values"
    )
    cli.add_argument("--offline", action="store_true", help="Only check local files and run a test inference")
    args = cli.parse_args()
    install(args.mirror, args.offline)
