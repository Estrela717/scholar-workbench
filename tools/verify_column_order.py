"""Test that the printed label, not its usual ordinal, controls the answer.

Generate only temporary derivatives of a local public v7 PDF. This is a
test fixture. No modified PDF is kept in the library or submitted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pymupdf as fitz
from verify_table_evidence import DOCS, PROMPTS, ROOT, V7, backend, load, require

sys.path.insert(0, str(ROOT))


def variant(pdf, mode):
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        page = doc[7]
        # Coordinates describe only this fixed regression fixture. The application
        # must find the caption, headers and cell from the resulting PDF again.
        words = [w for w in page.get_text("words") if 282 < w[0] < 363 and 112 < w[1] < 235 and w[2] < 365]
        require({w[4] for w in words} >= {"EN-DE", "EN-FR", "28.4", "41.8"}, "Unexpected PDF geometry")
        replacements = []
        for left, top, right, bottom, word, *_ in words:
            header = word in ("EN-FR", "EN-DE")
            if mode == "original" or (mode == "headers" and not header) or (mode == "values" and header):
                continue
            require(header or word.replace(".", "").isdigit(), f"Unexpected token {word}")
            center = 344.94 if (left + right) / 2 < 324 else 303.66
            page.add_redact_annot(fitz.Rect(left + 0.5, top + 1.2, right - 0.5, bottom - 1.2), fill=False)
            replacements.append((center, bottom, word))
        if replacements:
            page.apply_redactions(images=0, graphics=0)
            for center, bottom, word in replacements:
                width = fitz.get_text_length(word, fontname="tiro", fontsize=9.96)
                page.insert_text((center - width / 2, bottom - 2.16), word, fontname="tiro", fontsize=9.96)
            page.insert_text(
                (38, 35), "TEST FIXTURE - ALTERED TABLE - DO NOT CITE", fontsize=10, color=(0.8, 0, 0)
            )
            return doc.tobytes(garbage=3, deflate=True)
        return pdf


def test_order(pdf):
    from app import agent, parser, render
    from app.config import FILES
    from app.db import connect, init_db, now

    init_db()
    runs = []
    try:
        for mode, column, expected in [
            ("original", 3, "41.8"),
            ("swapped", 2, "41.8"),
            ("headers", 2, "28.4"),
            ("values", 3, "28.4"),
        ]:
            data = variant(pdf, mode)
            name = "fixture-" + mode
            (FILES / (name + ".pdf")).write_bytes(data)
            with connect() as db:
                db.execute(
                    "INSERT INTO documents(id,filename,title,sha256,created_at,status) VALUES(?,?,?,?,?,?)",
                    (
                        name,
                        name + ".pdf",
                        "Local regression fixture",
                        hashlib.sha256(data).hexdigest(),
                        now(),
                        "parsing",
                    ),
                )
            parser.parse_document(name)
            with connect() as db:
                row = db.execute("select error,status from documents where id=?", (name,)).fetchone()
                require(row["status"] != "error", str(row["error"]))
                db.execute("UPDATE documents SET status='ready' WHERE id=?", (name,))
            reply = agent.run(PROMPTS[2], [name], False, owner=None, allow_external=False)
            print(mode, reply["answer"].replace("\n", " "), flush=True)
            require(reply["validated"], "Cell or body not found")
            (cell,) = reply["table_evidence"]["cells"]
            (body,) = cell["notes"]
            require(
                cell["axis"] == "EN-FR" and cell["column"] == column and cell["value"] == expected,
                "Wrong cell",
            )
            require(body["kind"] == "body" and body["page"] == 8 and body["value"] == "41.0", "Prose changed")
            require(
                cell["conflict"] and all(s["page"] == 8 and s["doc_id"] == name for s in reply["sources"]),
                "Invalid provenance",
            )
            runs.append(
                dict(
                    mode=mode,
                    header=cell["headers"],
                    column=cell["column"],
                    value=cell["value"],
                    body=body["value"],
                )
            )
        return runs
    finally:
        render.shutdown()


def run(folder):
    with sqlite3.connect((folder.resolve() / "library.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        sha = load(DOCS / "public-samples.json")["corpus"][V7]["sha256"]
        doc = db.execute("SELECT id FROM documents WHERE sha256=?", (sha,)).fetchone()
        require(doc is not None, "Import the public arXiv v7 PDF first")
        source = folder / "files" / (doc[0] + ".pdf")
    pdf = source.read_bytes()
    require(hashlib.sha256(pdf).hexdigest() == sha, "Unexpected version")
    (ROOT / ".cache").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="columns-", dir=ROOT / ".cache") as dest:
        os.environ.update(
            SCHOLAR_DATA_DIR=dest, LLM_BASE_URL="", LLM_API_KEY="", OLLAMA_URL="http://127.0.0.1:1"
        )
        checks = test_order(pdf)
    require(hashlib.sha256(source.read_bytes()).hexdigest() == sha, "Original file changed")
    output = ROOT / "artifacts/national/column-order.json"
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_bytes(
        (
            json.dumps(dict(input_sha256=sha, python_sha256=backend(), model=False, checks=checks), indent=2)
            + "\n"
        ).encode()
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, default=ROOT / "data-national")
    run(ap.parse_args().data)
