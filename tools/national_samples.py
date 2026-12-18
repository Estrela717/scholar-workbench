"""Rebuild the public reading corpus from its source URLs. No user files are copied."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from xml.etree import ElementTree

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data-national" / "samples"
META = ROOT / "docs" / "corpus.json"
FINGERPRINTS = json.loads((ROOT / "docs/sample-fingerprints.json").read_text(encoding="utf8"))
LEGACY_SCAN = "23cb1c843f1f86b845a25d2b0aed2a9e560cac5daf9d001f72150c9e2410aeab"
SEEDS = (
    "1706.03762 1810.04805 2005.14165 1907.11692 1906.08237 1909.11942 "
    "1909.10351 1910.10683 2003.10555 2005.11401 2004.04906 2001.04451 "
    "1901.02860 1909.08053 2010.11929 2106.09685 2101.00190 2004.05150 "
    "2003.05997 2101.03961 2109.01652 2112.04426 2203.02155 2205.14135 "
    "2302.13971 2307.09288"
).split()
API = "https://export.arxiv.org/api/query?id_list=" + ",".join(SEEDS) + "&max_results=30"


def catalog(xml):
    root = ElementTree.parse(xml)
    entries = {}
    for entry in root.findall("{*}entry"):
        key = entry.findtext("{*}id").split("/")[-1]
        entries[key.split("v")[0]] = {
            "id": key,
            "title": " ".join(entry.findtext("{*}title").split()),
            "authors": [a.findtext("{*}name") for a in entry.findall("{*}author")],
            "year": entry.findtext("{*}published")[:4],
            "url": "https://arxiv.org/pdf/" + key,
        }
    if set(entries) != set(SEEDS):
        raise ValueError("Incomplete arXiv metadata")
    docs = [
        entries[SEEDS[0]],
        {**entries[SEEDS[0]], "id": "1706.03762v1", "url": "https://arxiv.org/pdf/1706.03762v1"},
    ]
    docs.extend(entries[k] for k in SEEDS[1:])
    docs.extend(
        [
            {
                "id": "gpt-1",
                "year": "2018",
                "title": "Improving Language Understanding by Generative Pre-Training",
                "authors": ["Alec Radford", "Karthik Narasimhan", "Tim Salimans", "Ilya Sutskever"],
                "url": "https://cdn.openai.com/research-covers/language-unsupervised/language_understanding_paper.pdf",
            },
            {
                "id": "gpt-2",
                "year": "2019",
                "title": "Language Models are Unsupervised Multitask Learners",
                "authors": [
                    "Alec Radford",
                    "Jeffrey Wu",
                    "Rewon Child",
                    "David Luan",
                    "Dario Amodei",
                    "Ilya Sutskever",
                ],
                "url": "https://cdn.openai.com/better-language-models/language_models_are_unsupervised_multitask_learners.pdf",
            },
            {
                "id": "UnderstandingDeepLearning_02_09_26_C",
                "year": "2023",
                "title": "Understanding Deep Learning",
                "authors": ["Simon J. D. Prince"],
                "url": "https://github.com/udlbook/udlbook/releases/download/v5.0.3/UnderstandingDeepLearning_02_09_26_C.pdf",
            },
        ]
    )
    META.write_text(
        json.dumps({"metadata_api": API, "papers": docs}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def valid(path, key):
    expected = FINGERPRINTS[key]
    return path.is_file() and path.stat().st_size == expected["bytes"] and digest(path) == expected["sha256"]


def download(only=None):
    SAMPLES.mkdir(parents=True, exist_ok=True)
    rows = []
    previous = 0
    for paper in json.loads(META.read_text(encoding="utf-8"))["papers"]:
        key = paper["id"]
        target = SAMPLES / (key + ".pdf")
        if only and key not in only:
            continue
        legacy = {
            "UnderstandingDeepLearning_02_09_26_C": "UnderstandingDeepLearning",
            "1810.04805v2": "1810.04805",
            "2005.11401v4": "2005.11401",
        }.get(key, key)
        cached = ROOT / "data" / "samples" / (legacy + ".pdf")
        try:
            if not target.exists():
                if valid(cached, key):
                    shutil.copyfile(cached, target)
                else:
                    time.sleep(max(0, 3.2 - (time.monotonic() - previous)))
                    previous = time.monotonic()
                    partial = target.with_suffix(".transfer")
                    subprocess.run(
                        [
                            "curl.exe" if os.name == "nt" else "curl",
                            "-L",
                            "--fail",
                            "--max-time",
                            "2400",
                            "--connect-timeout",
                            "35",
                            "--speed-limit",
                            "256",
                            "--speed-time",
                            "130",
                            "--retry",
                            "2",
                            "--retry-delay",
                            "8",
                            "--continue-at",
                            "-",
                            "-sS",
                            "-A",
                            "ScholarWorkbench/2.0 (public benchmark)",
                            paper["url"],
                            "-o",
                            str(partial),
                        ],
                        check=True,
                    )
                    if not valid(partial, key):
                        raise ValueError(
                            "Unexpected PDF fingerprint. Check the publisher's version before importing."
                        )
                    with pymupdf.open(partial, filetype="pdf") as doc:
                        if not len(doc) or not doc.is_pdf or doc.is_repaired:
                            raise ValueError("Not a PDF")
                    partial.replace(target)
            if not valid(target, key):
                raise ValueError(
                    "Different local PDF with this name. Keep it separate from the sample directory."
                )
            with pymupdf.open(target) as doc:
                rows.append(
                    {
                        "id": key,
                        "pages": len(doc),
                        "bytes": target.stat().st_size,
                        "sha256": FINGERPRINTS[key]["sha256"],
                    }
                )
            print("Ready", key, rows[-1]["pages"], flush=True)
        except Exception as exc:
            print("Failed", key, str(exc), flush=True)
    if not only:
        (SAMPLES.parent / "sources.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    if len(rows) != (len(only) if only else len(SEEDS) + 4):
        raise SystemExit("Some source PDFs are missing. Rerun to retry.")


def scan():
    """Rasterize a public paper for an OCR stress test, clearly distinct from the organizer file."""
    source = SAMPLES / "1706.03762v1.pdf"
    if not valid(source, "1706.03762v1"):
        raise ValueError("The verified public v1 PDF is required.")
    dest = SAMPLES / "attention-v1-scan-local.pdf"
    if dest.exists() and digest(dest) == LEGACY_SCAN:
        print("Keeping the existing verified raster sample.")
        return
    with pymupdf.open(source) as pdf, pymupdf.open() as result:
        for page in pdf:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
            target = result.new_page(width=page.rect.width, height=page.rect.height)
            target.insert_image(target.rect, stream=pix.tobytes("jpeg", jpg_quality=92))
        result.set_metadata(
            {
                "title": "Attention Is All You Need (rasterized OCR test)",
                "subject": "Public v1 rasterized locally at 144 dpi. Not an official test file.",
            }
        )
        # Random trailer IDs would create an additional logical copy on
        # every setup run, despite all page images being identical.
        content = result.tobytes(deflate=True, no_new_id=True)
    if dest.exists():
        if digest(dest) != hashlib.sha256(content).hexdigest():
            raise ValueError("Existing scan differs from this renderer. Keep it in a separate folder first.")
        print("Keeping the existing verified raster sample.")
        return
    with dest.open("xb") as f:
        f.write(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--scan", action="store_true")
    args = parser.parse_args()
    if args.catalog:
        catalog(args.catalog)
    if args.download:
        download(args.only)
    if args.scan:
        scan()
