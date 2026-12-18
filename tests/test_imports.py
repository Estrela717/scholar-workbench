import concurrent.futures
import io
from pathlib import Path

import pytest
from fastapi import BackgroundTasks, HTTPException

from app import db, main
from tools.import_folder import sort_key


@pytest.fixture
def short_path(request):
    # Keep staged UUIDs under Windows' legacy path limit even in per-app sandboxes.
    folder = db.DATA / ("io-" + request.node.name[:16])
    folder.mkdir()
    return folder


def test_version_order_is_numeric_and_input_never_modified():
    files = [Path(n) for n in ("paper-v1.pdf", "other.PDF", "paper-v19.pdf", "paper-v2.pdf")]
    assert [p.name for p in sorted(files, key=sort_key)] == [
        "other.PDF",
        "paper-v19.pdf",
        "paper-v2.pdf",
        "paper-v1.pdf",
    ]


def test_import_uses_bounded_reads_and_atomic_deduplication(short_path, monkeypatch):
    tmp_path = short_path
    monkeypatch.setattr(main, "FILES", tmp_path)

    class Bounded(io.BytesIO):
        def read(self, size):
            assert 0 < size <= 1024 * 1024
            return super().read(size)

    payload = b"%PDF-1.7\n" + b"a" * (2 * 1024 * 1024) + b"\n%%EOF"

    def create(n):
        return main.save_pdf_stream(
            Bounded(payload), "../folder/example" + str(n) + ".pdf", BackgroundTasks()
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(create, range(4)))
    assert sum(not p["duplicate"] for p in reports) == 1
    key = reports[0]["document"]["id"]
    assert all(x["document"]["id"] == key and "/" not in x["document"]["filename"] for x in reports)
    assert list(tmp_path.iterdir()) == [tmp_path / (key + ".pdf")]
    assert (tmp_path / (key + ".pdf")).read_bytes() == payload
    with db.connect() as conn:
        conn.execute("DELETE FROM documents WHERE id=?", (key,))


def test_failed_stream_does_not_leave_files_or_rows(monkeypatch, short_path):
    tmp_path = short_path
    monkeypatch.setattr(main, "FILES", tmp_path)
    monkeypatch.setattr(main, "MAX_PDF_BYTES", 55)
    with db.connect() as conn:
        initial = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    for item, expected in [(b"", 400), (b"html", 400), (b"%PDF-1.7\n" + b"#" * 54, 413)]:
        with pytest.raises(HTTPException) as raised:
            main.save_pdf_stream(io.BytesIO(item), "empty.pdf", BackgroundTasks())
        assert raised.value.status_code == expected
        assert not list(tmp_path.iterdir())
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == initial
