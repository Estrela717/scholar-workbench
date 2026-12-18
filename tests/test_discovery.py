import httpx
import pytest
from fastapi.testclient import TestClient

from app import catalog, recommend, tracking, triage
from app import reproducibility as git
from app.db import connect
from app.main import app

client = TestClient(app)
A = {"x-research-space": "a" * 32}
B = {"x-research-space": "b" * 32}


def item(n, title="Robust sparse retrieval", text="tests on sparse retrieval and robust retrieval"):
    return {
        "id": f"2310.002{n:02d}v1",
        "title": title,
        "abstract": text,
        "authors": "Example",
        "url": "https://arxiv.org/abs/test",
        "published": "2023-10-01",
    }


def test_catalog_validates_origin_and_parse():
    for text in ["1706.03762v7", "arXiv:1706.03762v7", "https://arxiv.org/pdf/1706.03762v7.pdf"]:
        assert catalog.identifier(text) == "1706.03762v7"
        assert catalog.parameters(text) == {"id_list": "1706.03762v7"}
    assert not catalog.identifier("https://arxiv.org.evil.com/pdf/1706.03762")
    assert catalog.parameters('A "safe" phrase', title=True)["search_query"] == 'ti:"A safe phrase"'
    assert catalog.parameters("Neural network", newest=True)["sortBy"] == "submittedDate"
    assert catalog.parameters("cat:cs.CL")["search_query"] == "cat:cs.CL"
    with pytest.raises(ValueError):
        catalog.parse_feed(b"<!DOCTYPE root []><root/>")
    xml = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/1607.06450v1</id><title>Layer  normalization</title></entry><entry><id>http://example.com/</id></entry></feed>'
    rows = catalog.parse_feed(xml)
    assert len(rows) == 1 and rows[0]["title"] == "Layer normalization"
    with pytest.raises(ValueError):
        catalog.fetch_pdf("../private")


def test_cache_fallback_and_outage_not_fresh(monkeypatch):
    monkeypatch.setattr(catalog, "fetch_feed", lambda params: [item(6)])
    result = catalog.search("Specific query")

    def offline(params):
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(catalog, "fetch_feed", offline)
    assert catalog.search("Specific query")["fresh"]
    with connect() as db:
        db.execute("UPDATE catalog_queries SET fetched=0")
    recovered = catalog.search("Specific query")
    assert result["results"] == recovered["results"] and recovered["offline"] and not recovered["fresh"]
    with pytest.raises(catalog.Unavailable):
        catalog.arxiv_search("Specific query")
    with pytest.raises(catalog.Unavailable):
        catalog.search("Unseen query")


def test_recommend_feedback_reaches_similar_unseen_papers_in_one_space():
    docs = [item(1), item(2), item(3, "Geometry of pooling", "a short transform with stable distances")]
    catalog.store(docs, sample=True)

    def result(h):
        return client.post("/api/discover", headers=h, json={"mode": "samples"}).json()["results"]

    def score(h):
        return next(p for p in result(h) if p["id"] == docs[1]["id"])["score"]

    original = score(B)
    for vote, multiplier in [(1, 1), (-1, -1), (0, 0)]:
        assert (
            client.put(
                "/api/discover/feedback", headers=A, json={"arxiv_id": docs[0]["id"], "vote": vote}
            ).status_code
            == 200
        )
        assert score(B) == original
        if multiplier:
            assert (score(A) - original) * multiplier > 0
        else:
            assert score(A) == original
    assert (
        client.put("/api/discover/feedback", headers=A, json={"arxiv_id": "invalid", "vote": 1}).status_code
        == 404
    )


def test_repository_must_be_mentioned_and_no_remote_execution(monkeypatch):
    p = item(
        4,
        text="Code at https://github.com/test-organization/paper.code/tree/main. Also https://github.com/test-organization/paper.code.git.",
    )
    assert git.repositories(p) == ["test-organization/paper.code"]
    assert not git.repositories(
        {"abstract": "https://badgithub.com/xx/xx https://github.com/topics/abc https://github.com/../bad"}
    )
    info = {"private": False, "license": {"spdx_id": "MIT"}}
    files = [
        {"type": "file", "name": s} for s in ("README.md", "pyproject.toml", "experiment.py", "untrusted.sh")
    ]
    calls = []

    def fake(path):
        calls.append(path)
        return files if path.endswith("/contents") else info

    monkeypatch.setattr(git, "github", fake)
    catalog.store([p])
    first = git.inspect(p)
    assert first["license"] == "MIT" and first["files"] == ["pyproject.toml"]
    assert git.inspect(p)["cached"]
    assert calls == ["test-organization/paper.code", "test-organization/paper.code/contents"]
    assert recommend.signals(p, git.stored())[2] > 0.08
    assert client.post("/api/discover/code", json={"arxiv_id": p["id"], "index": 2}).status_code == 400
    assert (
        client.post("/api/discover/code", json={"arxiv_id": "https://internal-host/test"}).status_code == 404
    )


def test_reference_triage_keeps_unmatched_entries_and_contexts():
    assert (
        triage.title_of("[2] James Allen and Robert Miller. Sequence models. CoRR, 2018.")
        == "Sequence models"
    )
    assert triage.title_of("Jane Doe. 2018. Dynamic classifiers. CoRR.") == "Dynamic classifiers"
    assert triage.author_key("Jane Doe and Robert Miller. 2018. Dynamic classifiers.") == ("doe", "2018")
    assert triage.ARXIV_KEY.search("preprint arXiv: 2310.12345v2, 2023.")[1] == "2310.12345v2"
    assert triage.matching_title("A: brief survey!", "A brief survey") == 1
    context = {"page": 2, "grouped": True, "adopted": True, "method": False, "background": True}
    assert triage.priority([context])[1] == "context"
    assert triage.priority([{**context, "grouped": False, "method": True}])[1] == "core"
    assert triage.priority([])[1] == "unknown"


def test_subscriptions_private_and_deletable(monkeypatch):
    monkeypatch.setattr(tracking, "arxiv_search", lambda *a, **kwargs: [item(5)])
    data = {"topic": "quiet example", "interval_hours": 24}
    assert client.put("/api/tracking", headers=A, json=data).status_code == 200
    assert client.post("/api/tracking/refresh", headers=A).json()["new"] == 1
    assert client.get("/api/tracking", headers=A).json()["results"][0]["is_new"]
    assert not client.get("/api/tracking", headers=B).json()["topics"]
    client.post("/api/tracking/read", headers=B)
    assert client.get("/api/tracking", headers=A).json()["results"][0]["is_new"]
    assert client.request("DELETE", "/api/tracking", headers=A, json=data).status_code == 200
    assert not client.get("/api/tracking", headers=A).json()["results"]
