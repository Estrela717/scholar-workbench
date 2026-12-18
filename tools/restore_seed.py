"""Populate empty local datasets from the licensed offline starter, never overwrite a library."""

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "runtime/offline/seed"


def inspect():
    # The release contains only the tables needed for reading and retrieval.
    meta = json.loads((ROOT / "docs/review-catalog.json").read_text(encoding="utf8"))["papers"]
    fingerprints = {
        item["sha256"]: item
        for item in meta
        if item["license"] == "https://creativecommons.org/licenses/by/4.0/"
    }
    with sqlite3.connect((SOURCE / "library.sqlite3").as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Sample database failed integrity check")
        for table in (
            "notes",
            "drafts",
            "research_runs",
            "subscriptions",
            "preferences",
            "settings",
            "activity",
            "discoveries",
        ):
            if db.execute("SELECT count(*) FROM " + table).fetchone()[0]:
                raise ValueError("Unexpected records in sample database")
        rows = db.execute("SELECT sha256,id,filename,source_url FROM documents").fetchall()
        if not rows or len(rows) != len(meta) or {r[0] for r in rows} != set(fingerprints):
            raise ValueError("Unexpected sample collection")
        for digest, key, filename, url in rows:
            item = fingerprints[digest]
            if (
                len(key) != 32
                or not key.isalnum()
                or url != item["source"]
                or filename != item["id"] + ".pdf"
            ):
                raise ValueError("Unexpected sample metadata")
            with (SOURCE / "files" / (key + ".pdf")).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError("Unexpected file content")


def restore(name):
    dest = ROOT / name
    if dest.is_symlink() or (dest / "library.sqlite3").exists() or any((dest / "files").glob("*")):
        print("Existing library left unchanged:", name)
        return False
    dest.mkdir(exist_ok=True)
    # Copy only into an empty location. Ensure an interrupted copy cannot
    # become an active database. Old user files are never overwritten.
    with tempfile.TemporaryDirectory(dir=dest) as staging:
        temp = Path(staging)
        for file in (SOURCE / "files").glob("*.pdf"):
            shutil.copyfile(file, temp / file.name)
        shutil.copyfile(SOURCE / "library.sqlite3", temp / "library.partial")
        (dest / "files").mkdir(exist_ok=True)
        for file in temp.glob("*.pdf"):
            target = dest / "files" / file.name
            if target.exists():
                raise FileExistsError(target)
            file.rename(target)
        (temp / "library.partial").rename(dest / "library.sqlite3")
    print("Installed licensed reader samples:", name)
    return True


def main():
    if not SOURCE.is_dir():
        print("This kit does not contain the optional paper collection.")
        return
    inspect()
    restore("data-national")
    if restore("data-review"):
        os.environ.update(SCHOLAR_DATA_DIR=str(ROOT / "data-review"), PUBLIC_REVIEW_TOKEN="")
        path = ROOT / "runtime/national-review.json"
        if not path.exists():
            with path.open("x", encoding="utf8") as f:
                json.dump({"account": "reviewer", "password": secrets.token_urlsafe(24)}, f, indent=2)
            path.chmod(0o600)
        print("Local review credentials are in runtime/national-review.json.")


if __name__ == "__main__":
    main()
