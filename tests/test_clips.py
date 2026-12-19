"""Research notes must never become evidence merely by being written by a reader."""

import pytest
from fastapi.testclient import TestClient

from app import writing
from app.db import connect, now
from app.main import app

client = TestClient(app)
A = {"X-Research-Space": "d1" * 16}
B = {"X-Research-Space": "d2" * 16}
KEY = "clip-test-1"
BODY = "The observation period was seven weeks and we observed ten independent sites."


@pytest.fixture
def passage():
    with connect() as db:
        db.execute(
            "INSERT INTO documents(id,filename,title,authors,sha256,created_at,status,page_count) "
            "VALUES(?,?,?,?,?,?,'ready',2)",
            (KEY, "ecology.pdf", "Field observations on ten sites", "Test Author", "c" * 64, now()),
        )
        ident = db.execute(
            "INSERT INTO chunks(doc_id,page,ordinal,text,bbox) VALUES(?,2,10,?,'[1,2,3,4]')",
            (KEY, BODY),
        ).lastrowid
    yield dict(doc_id=KEY, chunk_id=ident, page=2, text=BODY)
    with connect() as db:
        db.execute("DELETE FROM documents WHERE id=?", (KEY,))


def save(p):
    r = client.post("/api/clips", headers=A, json=p)
    assert r.status_code == 200, r.text
    return r.json()


def accept(item, actor=A):
    return client.put(
        "/api/clips/" + item["id"],
        headers=actor,
        json={
            "revision": item["revision"],
            "status": "include",
            "note": "My hypothesis is false, 904 sites.",
        },
    )


def test_save_validates_original_keeps_personal_state_and_cannot_leak(passage):
    for overrides in ({"text": "Fake passage"}, {"page": 1}, {"doc_id": "wrong"}):
        res = client.post("/api/clips", headers=A, json={**passage, **overrides})
        assert res.status_code == 409
    item = save(passage)
    assert item["source"]["text"] == BODY
    assert item["status"] == "pending"
    assert save(passage)["id"] == item["id"]
    assert client.get("/api/clips", headers=B).json() == []
    assert accept(item, B).status_code == 404
    assert accept(item).status_code == 200
    assert accept(item).status_code == 409
    restored = save(passage)
    assert restored["status"] == "include" and "904" in restored["note"]
    url = "/api/clips/" + item["id"]
    assert client.delete(url + "?revision=2", headers=B).status_code == 404
    assert client.delete(url + "?revision=1", headers=A).status_code == 409
    assert client.delete(url + "?revision=2", headers=A).status_code == 200
    assert not client.get("/api/clips", headers=A).json()


def test_writing_uses_only_confirmed_original_never_notes(passage, monkeypatch):
    item = save(passage)
    draft = dict(kind="review", topic="Sampling", clip_ids=[item["id"]])

    def write(actor=A, **kw):
        return client.post("/api/write", json={**draft, **kw}, headers=actor)

    assert write().status_code == 422
    assert accept(item).status_code == 200
    assert write(B).status_code == 422
    assert write(doc_ids=[KEY]).status_code == 422
    assert write(kind="future").status_code == 422
    assert write(clip_ids=[item["id"], item["id"]]).status_code == 422

    def check(topic, group):
        assert group[0]["text"] == BODY and len(group) == 1
        assert "904" not in str(group)
        return group[0], {}, False

    monkeypatch.setattr(writing, "evidence", check)
    monkeypatch.setattr(writing, "synthesis", lambda *a: {"观察方法": [1]})
    monkeypatch.setattr(writing, "select", lambda *a: pytest.fail("No library search in clip mode"))
    result = write()
    assert result.status_code == 200, result.text
    assert result.json()["sources"][0]["text"] == BODY
    assert "My hypothesis" not in result.text
    assert result.json()["method"] == "clips"
    assert result.json()["references"][0]["title"] == "Field observations on ten sites"
    with connect() as db:
        db.execute("UPDATE chunks SET text='Changed source' WHERE id=?", (passage["chunk_id"],))
    assert client.get("/api/clips", headers=A).json()[0]["archived"]
    assert write().status_code == 422


def test_clips_do_not_survive_requested_document_deletion(passage):
    save(passage)
    with connect() as db:
        db.execute("DELETE FROM documents WHERE id=?", (KEY,))
    assert not client.get("/api/clips", headers=A).json()
