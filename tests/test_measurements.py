import hashlib
import uuid

import pytest
from fastapi.testclient import TestClient

from app import agent
from app import measurements as m
from app.db import connect, now
from app.main import app


def block(text):
    return {
        "text": text,
        "id": 1,
        "doc_id": "d",
        "sha256": "0" * 64,
        "title": "T",
        "page": 1,
        "ordinal": 1,
        "kind": "paragraph",
        "arxiv_id": "",
    }


def test_literal_signed_quantities_and_unit_normalization():
    first, second = list(m.measurements(block("Rate H₀ = (67.4±0.5) km s−1Mpc−1, Δx=−1.2 ± 0.07 ms.")))
    assert first["value"] == 67.4 and first["unit"] == "km s⁻¹ Mpc⁻¹"
    assert first["match"] == "67.4±0.5" and first["symbol"] == "H₀"
    assert second["value"] == -1.2 and second["unit"] == "ms"
    assert not first["warnings"] and not second["warnings"]
    assert m.unit_after("km/s/Mpc")[0] == first["unit"]
    assert m.unit_after("km s⁻¹ Mpc⁻¹")[0] == first["unit"]
    assert m.unit_after("m/s²")[1]
    assert list(m.measurements(block("X = 4 ± 0.0"))) == []
    assert list(m.measurements(block("X = 0.2 ± 0.1 ± 0.05")))[0]["warnings"]
    assert list(m.measurements(block("95% CI = 1 ± 0.4")))[0]["warnings"]


def test_formula_preserves_correlation_and_sign():
    out = m.difference(8, 6, 3, 4, 0)
    assert out == {"delta": -2, "combined": 5, "ratio": 0.4}
    assert m.difference(8, 6, 3, 4, 1)["combined"] == 1
    assert m.difference(8, 6, 3, 4, -1)["combined"] == 7
    with pytest.raises(ValueError):
        m.difference(8, 6, 3, 3, 1)


def test_pairwise_validation_rejects_swapped_errors_and_unit_substitution():
    src = [{"text": "r = 8 ± 0.1 Hz and r = 9 ± 0.4 Hz."}]
    assert m.consistent_pairs("基准结果为 8 ± 0.1 Hz [1]。", src)
    assert not m.consistent_pairs("结果为 8 ± 0.4 Hz [1]。", src)
    assert not m.consistent_pairs("结果为 8 ± 0.1 kHz [1]。", src)


def test_ranking_is_driven_by_quantity_not_first_number():
    picks, n = m.ranked(
        [block("Initial velocity v = 20 ± 1 m/s. Time t = 6.03 ± 0.02 ms.")], "请问 t 的测量值"
    )
    assert n == 2 and picks[0]["value"] == 6.03
    assert agent.constrain_calls([{"name": "find_measurements", "arguments": {"rho": 0}}]) == ([], 1)
    assert agent.constrain_calls([{"name": "find_measurements", "arguments": {}}])[0] == [
        ("find_measurements", "")
    ]


@pytest.fixture
def docs():
    ids = [uuid.uuid4().hex for _ in range(3)]
    with connect() as db:
        for k, doc in enumerate(ids):
            text = [
                "Our measured rate r = 7 ± 0.4 Hz.",
                "The new rate r = 8 ± 0.3 Hz.",
                "Rate r = 8 ± 0.3 kHz.",
            ][k]
            db.execute(
                "insert into documents(id,title,filename,status,created_at,sha256) values(?,?,?,'ready',?,?)",
                (doc, "paper", "article.pdf", now(), hashlib.sha256(doc.encode()).hexdigest()),
            )
            db.execute("insert into chunks(doc_id,page,ordinal,text,bbox) values(?,2,1,?,'[]')", (doc, text))
    yield ids
    with connect() as db:
        db.executemany("delete from documents where id=?", [(d,) for d in ids])


def test_anchored_endpoint_refuses_override_missing_assumptions_and_stale_ids(docs):
    client = TestClient(app)
    found = client.post("/api/measurements", json={"doc_ids": docs, "query": "r"})
    assert found.status_code == 200
    anchors = [{k: p["items"][0][k] for k in ("chunk", "key")} for p in found.json()["papers"]]
    assert len(m.evidence(docs, "r")) == 3
    data = dict(
        first=anchors[0],
        second=anchors[1],
        comparable=True,
        standard_uncertainty=True,
        unit="Hz",
        quantity="r",
        rho=0,
    )

    def run(**edits):
        return client.post("/api/measurements/compare", json={**data, **edits})

    assert run().json()["ratio"] == pytest.approx(2)
    for change in [
        dict(comparable=False),
        dict(standard_uncertainty=False),
        dict(unit="kHz"),
        dict(second=anchors[2]),
        dict(rho=2),
        dict(second=anchors[0]),
        dict(value=97),
        dict(first={**anchors[0], "value": 20}),
    ]:
        assert run(**change).status_code == 422
    with connect() as db:
        db.execute("update chunks set text=? where id=?", ("Replaced r = 4 ± 1 Hz.", anchors[0]["chunk"]))
    assert run().status_code == 409
