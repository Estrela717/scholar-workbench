import pytest
from fastapi.testclient import TestClient

from app import language
from app.db import connect, now
from app.main import app

client = TestClient(app)
DOC = "translation-audit"
BASE = "/api/documents/" + DOC
SOURCE = "We applied $x^2$ and $x^2$ to 30 observations in the experiment [7]."
FIXED = "实验中将 $x^2$ 和 $x^2$ 用于 30 条观测记录 [7]。"


@pytest.fixture
def page():
    with connect() as db:
        db.execute(
            "INSERT INTO documents(id,filename,title,sha256,created_at,status,page_count,metadata) "
            "VALUES(?,?,?,?,?,'ready',1,?)",
            (DOC, "sample.pdf", "Field notes", "8" * 64, now(), '{"page_sizes":[[400,500]]}'),
        )
        idx = db.execute(
            "INSERT INTO chunks(doc_id,page,ordinal,text,bbox) VALUES(?,1,0,?,'[1,2,3,4]')", (DOC, SOURCE)
        ).lastrowid
        db.execute(
            "INSERT INTO translations(chunk_id,text,model,created_at) VALUES(?,?,?,?)",
            (idx, "bad output", "model", "initial"),
        )
    yield idx
    with connect() as db:
        db.execute("DELETE FROM documents WHERE id=?", (DOC,))


def test_report_and_visible_translation_must_agree(page):
    audit = client.get(BASE + "/translation/audit").json()
    assert audit["total"] == audit["counts"]["review"] == 1
    assert audit["issues"][0]["id"] == page
    chunk = client.get(BASE + "/pages/1").json()["chunks"][0]
    assert chunk["translation_model"] == language.REVIEW
    assert chunk["translation"] == SOURCE
    assert "bad output" not in client.get(BASE + "/translation/export").text
    assert language.classify("BERT 30 BLEU", "BLEU 30", "model") == ("BERT 30 BLEU", language.ORIGINAL)
    assert language.classify(SOURCE, FIXED, "model") == (FIXED, "model")


def test_manual_protection_and_revision(page):
    current = client.get(BASE + "/pages/1").json()["chunks"][0]
    revision = current["translation_revision"]
    path = BASE + "/translation/" + str(page)

    def update(value):
        return client.put(path, json=dict(text=value, revision=revision))

    for wrong in (FIXED.replace("30", "31"), FIXED.replace("x^2", "p^2", 1), FIXED.replace("[7]", "7")):
        assert update(wrong).status_code == 422
    actual = update(FIXED)
    assert actual.status_code == 200
    assert actual.json()["revision"] != revision
    assert update(FIXED).status_code == 409
    assert client.post("/api/translate", json={"chunk_id": page, "force": True}).status_code == 422
    assert client.get(BASE + "/translation/audit").json()["counts"]["manual"] == 1
    exported = client.get(BASE + "/translation/export").text
    assert "读者校订" in exported and "8" * 64 in exported and FIXED in exported
    assert language.translate_chunk(page)["text"] == FIXED


def test_temporary_preview_cannot_modify_shared_data(page, monkeypatch):
    monkeypatch.setattr(language, "translate", lambda text: FIXED)
    preview = language.translate_chunk(page, True, persist=False)
    assert preview["preview"] and preview["text"] == FIXED
    with connect() as db:
        assert (
            db.execute("SELECT text FROM translations WHERE chunk_id=?", (page,)).fetchone()[0]
            == "bad output"
        )


def test_flagged_passages_get_a_strict_retry(monkeypatch):
    monkeypatch.setattr(language, "one", lambda text, target, strict: FIXED if strict else "")
    assert language.retry_short(SOURCE) == FIXED
    with pytest.raises(ValueError):
        language.retry_short("Some values 0 1 2 3 4 5 6 7 8")
    with pytest.raises(ValueError):
        language.retry_short("Answer: {{item.question}}")
    assert not language.intact("Open $T$ and $T$ at 2 km", "2 km $T$")
