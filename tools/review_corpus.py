"""Download and fingerprint only the CC BY papers used in the isolated reviewer library.

The default consumes the fixed manifest. --refresh-metadata is for maintainers
who have checked the attribution and publisher of every item before release.
Neither this tool nor the source archive redistributes PDFs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
from html.parser import HTMLParser
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "review-library"
MANIFEST = ROOT / "docs" / "review-catalog.json"
ACL = """N19-1423 N18-1202 D16-1264 P18-2124 D18-1259 P17-1171 D18-1241 P17-1147 D17-1215
D19-1410 D19-1371 P19-1285 2020.emnlp-main.550 2020.acl-main.703 2020.acl-main.747
2021.emnlp-main.552 2020.emnlp-demos.6 2020.acl-main.442 2021.eacl-main.74
2021.naacl-main.200 2020.acl-main.207 2021.naacl-main.365 2022.emnlp-main.566
2023.emnlp-main.398 2024.emnlp-main.353 2024.naacl-long.20 2024.emnlp-main.981
2024.findings-acl.415 2025.acl-long.1101 2024.emnlp-main.347""".split()
ARXIV = "1906.08237v2 1906.08237v1 2112.04426v3 2302.13971v1".split()
RIGHTS = "https://creativecommons.org/licenses/by/4.0/"
ACL_RIGHTS = "https://aclanthology.org/faq/copyright/"
last_request = 0


def fetch(url, dest):
    global last_request
    if dest.exists():
        return
    time.sleep(max(0, (3.5 if "arxiv.org" in url else 1.4) - (time.monotonic() - last_request)))
    last_request = time.monotonic()
    temp = dest.with_suffix(dest.suffix + ".partial")
    subprocess.run(
        [
            "curl.exe" if os.name == "nt" else "curl",
            "-L",
            "--fail",
            "--max-time",
            "110",
            "--retry",
            "2",
            "--retry-delay",
            "5",
            "--proto",
            "=https",
            "-sS",
            "-A",
            "ScholarWorkbench/2 (academic demo)",
            url,
            "-o",
            str(temp),
        ],
        check=True,
    )
    temp.replace(dest)


class Citation(HTMLParser):
    def __init__(self):
        super().__init__()
        self.authors = []
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        pairs = dict(attrs)
        name = pairs.get("name", "").removeprefix("citation_")
        value = pairs.get("content")
        if name == "author":
            self.authors.append(value)
        elif name:
            self.fields[name] = value


def acl_item(key):
    source = f"https://aclanthology.org/{key}/"
    dest = CACHE / (key + ".html")
    fetch(source, dest)
    page = dest.read_text(encoding="utf8")
    info = Citation()
    info.feed(page)
    meta = info.fields
    pdf = f"https://aclanthology.org/{key}.pdf"
    doi = "10.18653/v1/" + key
    year = meta["publication_date"][:4]
    if (
        int(year) < 2016
        or meta["pdf_url"] != pdf
        or meta.get("doi", "").lower() != doi.lower()
        or not info.authors
        or "Publisher:</dt><dd>Association for Computational Linguistics</dd>" not in page
    ):
        raise ValueError("Publisher/metadata requires manual verification for " + key)
    return {
        "id": key,
        "title": meta["title"],
        "year": year,
        "authors": info.authors,
        "doi": doi,
        "source": source,
        "url": pdf,
        "license": RIGHTS,
        "rights_source": ACL_RIGHTS,
        "credit": "Association for Computational Linguistics",
    }


def arxiv_items():
    import audit_licenses

    verified = audit_licenses.audit(ARXIV)
    papers = json.loads((ROOT / "docs" / "corpus.json").read_text(encoding="utf8"))["papers"]
    for key in ARXIV:
        if verified[key]["license"].replace("http://", "https://") != RIGHTS:
            raise ValueError("Unexpected arXiv license " + key)
        old = next(p for p in papers if p["id"].split("v")[0] == key.split("v")[0])
        yield {
            **old,
            "id": key,
            "url": "https://arxiv.org/pdf/" + key,
            "source": verified[key]["source"],
            "license": RIGHTS,
            "rights_source": verified[key]["source"],
            "credit": "Authors · arXiv",
        }


def local_path(key):
    if key not in ACL + ARXIV:
        raise ValueError("Unknown sample ID")
    return CACHE / (key + ".pdf")


def pdf(item, refresh=False):
    key = item["id"]
    expected = "https://arxiv.org/pdf/" + key if key in ARXIV else f"https://aclanthology.org/{key}.pdf"
    if item["url"] != expected or item.get("license") != RIGHTS:
        raise ValueError("Unknown source or unsupported license")
    path = local_path(key)
    if key in ARXIV:
        existing = ROOT / "data-national" / "samples" / path.name
        if not path.exists() and existing.is_file():
            path.write_bytes(existing.read_bytes())
    fetch(expected, path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not refresh and item.get("sha256") != digest:
        raise ValueError("Checksum changed. Review the updated source manually: " + item["source"])
    with pymupdf.open(path) as doc:
        if not len(doc) or not doc.is_pdf or doc.is_repaired or doc.needs_pass:
            raise ValueError("Review PDF validation failed")
        item.update(sha256=digest, pages=len(doc))
    print(key, item["pages"], item["title"][:89], flush=True)


def ensure(refresh=False):
    CACHE.mkdir(parents=True, exist_ok=True)
    if refresh:
        records = []
        pending = []
        for key in ACL:
            try:
                item = acl_item(key)
                pdf(item, True)
                records.append(item)
            except (ValueError, KeyError, subprocess.CalledProcessError) as e:
                pending.append(key)
                print(key, str(e)[:170], flush=True)
        for item in arxiv_items():
            pdf(item, True)
            records.append(item)
        if pending:
            raise SystemExit("Check ACL source manually: " + ", ".join(pending))
        doc = {
            "license": RIGHTS,
            "notes": "Original PDFs unchanged. OCR, navigation, translations and assistant analyses are generated locally.",
            "papers": records,
        }
        MANIFEST.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    else:
        records = json.loads(MANIFEST.read_text(encoding="utf8"))["papers"]
        if set(a["id"] for a in records) != set(ACL + ARXIV) or len(records) != len(ACL + ARXIV):
            raise ValueError("Review manifest does not match curated list")
        for item in records:
            pdf(item)
    return records


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refresh-metadata", action="store_true")
    ensure(p.parse_args().refresh_metadata)
