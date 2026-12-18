import hashlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from app import db, formulas, math_ocr
from app.llm import ModelUnavailable


@pytest.fixture
def chunk(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    db.init_db()
    with db.connect() as c:
        c.execute(
            "INSERT INTO documents(id,filename,title,sha256,created_at) VALUES('m','m.pdf','m','m','now')"
        )
        key = c.execute(
            "INSERT INTO chunks(doc_id,page,ordinal,text,bbox) VALUES('m',2,1,'a(x)=5','[10,12,46,30]')"
        ).lastrowid
    monkeypatch.setattr(formulas, "preview", lambda key, source: b"same")
    monkeypatch.setattr(math_ocr, "available", lambda: True)
    return key


def test_latest_capture_uses_identical_input_and_keeps_reviewed_copy(chunk, monkeypatch):
    calls = []

    def engine(img):
        calls.append(img)
        return "x_1"

    monkeypatch.setattr(math_ocr, "attempt", engine)
    monkeypatch.setattr(formulas, "vision", engine)
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(formulas.transcribe, [chunk] * 3))
    assert calls == [b"same", b"same"]
    assert len(rows[0]["alternatives"]) == 2 and not rows[0]["can_compare"]
    assert all(r["sha256"] == hashlib.sha256(b"same").hexdigest() for r in rows[0]["alternatives"])
    with db.connect() as c:
        c.execute("INSERT INTO formulas VALUES(?,?,?,1,'now')", (chunk, "x_2", "user-reviewed"))
    assert formulas.transcribe(chunk)["latex"] == "x_2"
    # Changing selection geometry invalidates the old machine transcriptions.
    new = formulas.current(chunk, ("m", 2, [0, 0, 60, 35]))
    assert len(new["alternatives"]) == 1 and new["reviewed"] and new["can_compare"]
    with db.connect() as c:
        c.execute("DELETE FROM documents WHERE id='m'")
        assert c.execute("SELECT COUNT(*) FROM formula_readings").fetchone()[0] == 0
    with pytest.raises(ValueError):
        formulas.current(chunk)


def test_delayed_vlm_and_no_optional_weights(chunk, monkeypatch):
    def unready(png):
        raise ModelUnavailable("offline")

    monkeypatch.setattr(formulas, "vision", unready)
    monkeypatch.setattr(math_ocr, "attempt", lambda _: "a=1")
    first = formulas.transcribe(chunk)
    assert first["warning"] == "offline" and first["can_compare"]
    monkeypatch.setattr(formulas, "vision", lambda _: "a=2")
    recovered = formulas.transcribe(chunk)
    assert {r["latex"] for r in recovered["alternatives"]} == {"a=1", "a=2"}
    monkeypatch.setattr(math_ocr, "available", lambda: False)
    assert not formulas.current(chunk)["can_compare"]


def test_disabled_specialist_does_not_require_network(chunk, monkeypatch):
    monkeypatch.setattr(math_ocr, "available", lambda: False)
    monkeypatch.setattr(formulas, "vision", lambda _: "a=x")
    assert formulas.current(chunk) is None
    assert formulas.transcribe(chunk)["latex"] == "a=x"
    assert math_ocr.attempt(b"bad") is None


def test_decoder_rejects_incomplete_and_unknown_tokens():
    class Stub:
        def __init__(self, ids):
            self.ids = iter(ids)

        def run(self, outputs, inputs):
            return [np.eye(8)[next(self.ids)].reshape(1, 1, 8)]

    assert math_ocr.decode(Stub([6, 7, 2]), None) == [1, 6, 7]
    for ids in [[2], [4, 0], [4, 1], [4, 3], [7] * 38, [7, 5, 4]]:
        with pytest.raises(ValueError):
            math_ocr.decode(Stub(ids), None, budget=len(ids))
    assert math_ocr.compact(r"\cos x + \mathrm { A B } _ { j } = 1") == r"\cos x+\mathrm{AB}_{j}=1"
