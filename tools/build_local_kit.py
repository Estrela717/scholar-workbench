"""Build a Windows x64 recovery archive for the author's own machine.

Do not put this binary kit in the code repository or the competition upload.
It contains prebuilt wheels, runtime and the licensed sample collection. The
source ZIP and Git history are packaged separately. Ollama and its two local
LLM/embedding checkpoints remain on the user's computer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(
    SCHOLAR_DATA_DIR=str(ROOT / "data-review"), PUBLIC_REVIEW_TOKEN="", LLM_BASE_URL="", LLM_API_KEY=""
)
from app import db, language, math_ocr, rerank, review_access, scan

KIT_TITLE = "Zhiyan"
SEED_TABLES = ("documents", "chunks", "paper_references", "translations", "translation_jobs")


def sha(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def snapshot(folder):
    review_access.verify_library()
    active = db.DATA
    # Build an empty DB and insert only the allowlisted records, rebuilding
    # the FTS index using normal triggers. Avoid copying free SQLite pages,
    # request traces, browser IDs, votes, settings, passwords and user drafts.
    try:
        db.DATA = folder
        db.init_db()
        with db.connect() as dst:
            dst.execute("ATTACH DATABASE ? AS licensed", (str(active / "library.sqlite3"),))
            for table in SEED_TABLES:
                dst.execute(f"INSERT INTO main.{table} SELECT * FROM licensed.{table}")
            assert dst.execute("SELECT COUNT(*) FROM main.documents").fetchone()[0] == len(
                review_access.review_sources()
            )
            totals = dst.execute("SELECT COUNT(*),COUNT(embedding) FROM main.chunks").fetchone()
            assert (
                totals[0] == totals[1] == dst.execute("SELECT COUNT(*) FROM main.passage_index").fetchone()[0]
            )
            assert totals[0] == dst.execute("SELECT COUNT(*) FROM main.translations").fetchone()[0]
            assert not dst.execute(
                "SELECT 1 FROM main.translations WHERE model=? LIMIT 1", (language.MANUAL,)
            ).fetchone(), "Cannot distribute personal translation edits"
            assert not dst.execute("SELECT 1 FROM main.clips LIMIT 1").fetchone()
            assert dst.execute("PRAGMA main.foreign_key_check").fetchone() is None
            assert (
                dst.execute("SELECT COUNT(*) FROM main.translation_jobs WHERE status<>'done'").fetchone()[0]
                == 0
            )
            sources = [r["id"] + ".pdf" for r in dst.execute("SELECT id FROM main.documents")]
    finally:
        db.DATA = active
    path = folder / "library.sqlite3"
    with sqlite3.connect(path, isolation_level=None) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("PRAGMA journal_mode=DELETE")
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()
    return {
        "runtime/offline/seed/library.sqlite3": path,
        **{"runtime/offline/seed/files/" + k: active / "files" / k for k in sources},
    }


def ingredients():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf8").split("\0")
    sources = {name: ROOT / name for name in tracked if name}
    if any(
        n.startswith(("runtime/", ".cache/", "data-", "output/", "artifacts/"))
        or n.endswith((".sqlite3", ".pdf", ".env"))
        for n in sources
    ):
        raise ValueError("Unexpected file in tracked source tree")
    wheels = sorted((ROOT / "runtime/offline/wheels").glob("*.whl"))
    assert len(wheels) >= 48
    for path in wheels:
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
    paths = [*wheels, ROOT / ".cache/python312.tar.gz", ROOT / "runtime/tessdata/eng.traineddata"]
    assert sha(paths[-1]) == scan.EXPECTED
    assert sha(paths[-2]) in (ROOT / "tools/bootstrap_windows.ps1").read_text(encoding="utf8")
    for name, (_, digest) in rerank.FILES.items():
        path = ROOT / ".cache" / name
        assert sha(path) == digest
        paths.append(path)
    for name, digest in math_ocr.FILES.items():
        path = ROOT / ".cache/mfr" / name
        assert sha(path) == digest
        paths.append(path)
    assert (ROOT / "dist/index.html").is_file()
    paths.extend(p for p in (ROOT / "dist").rglob("*") if p.is_file())
    sources.update({p.relative_to(ROOT).as_posix(): p for p in paths})
    return sources


def build(dest):
    dest = dest.resolve()
    if not dest.is_relative_to(ROOT / "output") or dest.suffix != ".zip":
        raise ValueError("Use a .zip path inside output")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_suffix(".part.zip")
    with tempfile.TemporaryDirectory(dir=ROOT / ".cache") as folder:
        items = ingredients() | snapshot(Path(folder))
        print(len(items), "files including only licensed papers", flush=True)
        entries = []
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as zipout:
            for name, file in sorted(items.items()):
                if file.is_symlink() or not file.resolve().is_relative_to(ROOT):
                    raise ValueError("Unexpected link in source")
                entries.append({"file": name, "sha256": sha(file)})
                mode = zipfile.ZIP_STORED if file.suffix in (".whl", ".pdf", ".gz") else zipfile.ZIP_DEFLATED
                zipout.write(file, KIT_TITLE + "/" + name, compress_type=mode)
            zipout.writestr(KIT_TITLE + "/runtime/offline/manifest.json", json.dumps(entries, indent=1))
    with zipfile.ZipFile(temp) as archive:
        assert archive.testzip() is None
    temp.replace(dest)
    print(dest.name, dest.stat().st_size, sha(dest))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    build(cli.parse_args().destination)
