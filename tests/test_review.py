import secrets
import time

import pytest
from fastapi.testclient import TestClient

from app import review_access
from app.main import app

SPACE = {"x-research-space": "a" * 32}


@pytest.fixture
def protected(monkeypatch):
    review_access.WINDOWS.clear()
    secret = secrets.token_urlsafe(24)
    monkeypatch.setenv("PUBLIC_REVIEW_TOKEN", secret)
    monkeypatch.setenv("SCHOLAR_REVIEW_HOST", "review.example")
    server = TestClient(app, base_url="https://review.example")
    yield server, {"account": "reviewer", "password": secret}
    review_access.WINDOWS.clear()


def sign_in(server, data):
    res = server.post("/review", data=data, follow_redirects=False)
    assert res.status_code == 303
    return res


def test_expiring_signature_does_not_embed_password(protected, monkeypatch):
    server, data = protected
    assert server.get("/api/documents").status_code == 401
    assert server.get("/", follow_redirects=False).headers["location"] == "/review"
    assert server.post("/review", data={**data, "password": "错的口令"}).status_code == 401
    reply = sign_in(server, data)
    cookie = reply.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "samesite=strict" in cookie.lower()
    assert data["password"] not in cookie
    assert server.get("/api/documents").status_code == 200
    value = server.cookies[review_access.COOKIE]
    assert not review_access.valid("changed password", value)
    assert not review_access.valid(data["password"], value[:-1] + ("a" if value[-1] != "a" else "b"))
    assert review_access.valid(data["password"], value)
    future = time.time() + review_access.TTL + 2
    monkeypatch.setattr(review_access.time, "time", lambda: future)
    assert not review_access.valid(data["password"], value)


def test_origin_logout_and_hardening(protected):
    client, data = protected
    foreign = {"origin": "https://different.example"}
    assert client.post("/review", data=data, headers=foreign).status_code == 403
    sign_in(client, data)
    res = client.get("/api/status")
    assert "no-store" in res.headers["cache-control"]
    assert res.headers["x-frame-options"] == "DENY"
    assert res.json()["activity"] == [] and "models" not in res.json()["model"]
    assert client.post("/api/graph", json={}, headers={**foreign, **SPACE}).status_code == 403
    assert (
        client.post(
            "/api/graph", json={}, headers={**SPACE, "origin": "https://review.example:9021"}
        ).status_code
        == 403
    )
    assert client.post("/review/logout", data={"confirm": "1"}, follow_redirects=False).status_code == 303
    assert client.get("/api/status").status_code == 401


def test_no_remote_access_without_exact_https_host(protected, monkeypatch):
    server, data = protected
    for address in ["http://review.example", "https://someone-else.example"]:
        assert TestClient(app, base_url=address).get("/review").status_code == 403
    assert (
        server.get("/api/status", headers={"Authorization": "Bearer " + data["password"]}).status_code == 401
    )
    monkeypatch.delenv("PUBLIC_REVIEW_TOKEN")
    assert server.get("/api/status").status_code == 403


def test_prevent_library_changes_and_excessive_input(protected):
    server, data = protected
    sign_in(server, data)
    for method, path in [
        ("POST", "documents"),
        ("POST", "documents/test/parse"),
        ("POST", "documents/test/index"),
        ("POST", "documents/test/star"),
        ("POST", "documents/test/resolve-duplicate"),
        ("POST", "documents/test/translation"),
        ("PUT", "formulas/33"),
        ("DELETE", "documents/test"),
        ("POST", "discover/import"),
        ("POST", "anything-new"),
    ]:
        assert server.request(method, "/api/" + path, json={}, headers=SPACE).status_code == 403
    assert server.post("/api/ask", headers=SPACE, json={"query": "x" * 850010}).status_code == 413
    assert server.post("/api/ask", json={"query": "hello"}).status_code == 400
    assert server.get("/api/review/sources").status_code == 200
    assert server.get("/openapi.json").status_code == 404
    assert server.get("/api/runs", headers=SPACE).status_code == 200
    assert server.delete("/api/runs/" + "b" * 32, headers=SPACE).status_code == 404


def test_login_limits(protected):
    server, _ = protected
    for i in range(15):
        assert (
            server.post("/review", data={"account": "reviewer", "password": "incorrect"}).status_code == 401
        )
    assert server.post("/review", data={"password": "incorrect"}).status_code == 429


def test_no_reviewer_server_from_a_private_database():
    with pytest.raises(RuntimeError, match="isolated"):
        review_access.verify_library()


def test_new_local_installation_has_a_dated_catalog():
    from app import catalog

    assert catalog.install_samples() >= 26
    assert catalog.public_samples("1706.03762")["results"]
    first = catalog.lookup("1706.03762v7")
    catalog.store([{**first, "title": "Live data should win"}])
    catalog.install_samples()
    assert catalog.lookup("1706.03762v7")["title"] == "Live data should win"
    catalog.store([first])
