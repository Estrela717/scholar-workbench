"""Cache public arXiv rights links for exact versions. Never infer rights from an abstract."""

import argparse
import json
import os
import re
import subprocess
import time
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "rights"


class LicenseLink(HTMLParser):
    href = None

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "a" and data.get("title") == "Rights to this article":
            self.href = data.get("href")


def audit(ids):
    CACHE.mkdir(parents=True, exist_ok=True)
    output = {}
    last = 0
    for key in ids:
        if not re.fullmatch(r"\d{4}\.\d{4,5}v\d+", key):
            continue
        url = "https://arxiv.org/abs/" + key
        dest = CACHE / (key + ".html")
        if not dest.exists():
            time.sleep(max(0, 3.6 - (time.monotonic() - last)))
            last = time.monotonic()
            data = subprocess.run(
                [
                    "curl.exe" if os.name == "nt" else "curl",
                    "-L",
                    "--fail",
                    "--max-time",
                    "35",
                    "-sS",
                    "-A",
                    "ScholarWorkbench/2 (version license check)",
                    url,
                ],
                capture_output=True,
            )
            if data.returncode != 0:
                print(key, "unavailable", data.returncode, flush=True)
                continue
            if b"Rights to this article" not in data.stdout:
                print(key, "no explicit license", flush=True)
                continue
            dest.write_bytes(data.stdout)
        info = LicenseLink()
        info.feed(dest.read_text(encoding="utf8"))
        print(key, info.href, flush=True)
        if info.href:
            output[key] = {"source": url, "license": info.href}
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ids", nargs="*")
    a = p.parse_args()
    docs = json.loads((ROOT / "docs" / "corpus.json").read_text(encoding="utf8"))["papers"]
    result = audit(a.ids or [k["id"] for k in docs])
    (CACHE / "checks.json").write_text(json.dumps(result, indent=2), encoding="utf8")
