"""Access boundary for the read-only sample corpus and per-browser workspaces.
Never forward an unprotected instance to a review URL. A reviewer may run
inference and edit their own drafts, but never replace a PDF or model setting.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import time
from collections import OrderedDict, deque
from hashlib import sha256
from urllib.parse import parse_qs

from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .config import ROOT

COOKIE = "scholar_review_v2"
TTL = 12 * 60 * 60
LOCAL = {"localhost", "127.0.0.1", "::1"}
POST = re.compile(
    r"/api/(?:ask(?:/stream)?|search|clips|measurements(?:/compare)?|write(?:/stream)?|translate|csv|graph|frontier(?:/check)?|formulas/[0-9]+|discover(?:/code)?|tracking/(?:read|refresh))"
)
PUT = re.compile(r"/api/(?:notes/[a-f0-9]{32}(?:/topology)?|clips/[a-f0-9]{32}|discover/feedback|tracking)")
DELETE = re.compile(r"/api/(?:(?:notes|runs|clips)/[a-f0-9]{32}|tracking)")
WINDOWS = OrderedDict()
LOGIN_PAGE = (ROOT / "app" / "review.html").read_text(encoding="utf8")


def review_sources():
    return json.loads((ROOT / "docs" / "review-catalog.json").read_text(encoding="utf8"))["papers"]


def verify_library():
    """Fail closed if the reviewer process is pointed at another workspace or a changed PDF."""
    from .config import DATA, FILES
    from .db import connect

    if DATA.name != "data-review" or DATA.resolve() in {
        (ROOT / "data-national").resolve(),
        (ROOT / "data").resolve(),
    }:
        raise RuntimeError("The review instance requires its isolated data-review directory")
    items = review_sources()
    expected = {
        item["sha256"]: item
        for item in items
        if item["license"] == "https://creativecommons.org/licenses/by/4.0/"
    }
    with connect() as db:
        rows = db.execute(
            "SELECT id,sha256,source_url,title,status,authors,filename FROM documents"
        ).fetchall()
    if not items or len(expected) != len(items) or {r["sha256"] for r in rows} != set(expected):
        raise RuntimeError("Sample set differs from the CC BY manifest. Run tools/prepare_review.py.")
    for r in rows:
        item = expected[r["sha256"]]
        if (
            not re.fullmatch("[0-9a-f]{32}", r["id"])
            or r["status"] != "ready"
            or r["source_url"] != item["source"]
            or r["filename"] != item["id"] + ".pdf"
            or r["title"] != item["title"]
            or r["authors"] != ", ".join(item["authors"])
        ):
            raise RuntimeError("Unexpected metadata in sample library")
        path = FILES / (r["id"] + ".pdf")
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != r["sha256"]:
            raise RuntimeError("Local sample file differs from the published checksum")


def allow(key, limit, period=60):
    """In-process sliding window for the single-instance review server."""
    now = time.monotonic()
    events = WINDOWS.setdefault(key, deque())
    WINDOWS.move_to_end(key)
    while len(WINDOWS) > 1024:
        WINDOWS.popitem(last=False)
    while events and events[0] <= now - period:
        events.popleft()
    if len(events) >= limit:
        return False
    events.append(now)
    return True


def signature(token, value):
    return hmac.new(token.encode(), ("session-v2:" + value).encode(), sha256).hexdigest()


def ticket(token):
    value = str(int(time.time()) + TTL) + "." + secrets.token_hex(24)
    return value + "." + signature(token, value)


def valid(token, cookie):
    m = re.fullmatch(r"([0-9]{10})\.([a-f0-9]{48})\.([a-f0-9]{64})", cookie)
    if not m or not time.time() < int(m[1]) <= time.time() + TTL + 1:
        return False
    return secrets.compare_digest(m[3], signature(token, m[1] + "." + m[2]))


def harden(reply, secure=False):
    reply.headers.update(
        {
            "Cache-Control": "private, no-store, no-transform",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            # A stripped referrer makes a browser send Origin: null on a native form POST.
            "Referrer-Policy": "same-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' blob: data:; worker-src 'self' blob:; connect-src 'self' blob: data:; "
                "font-src 'self' data:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'self'"
            ),
        }
    )
    if secure:
        reply.headers["Strict-Transport-Security"] = "max-age=86400"
    return reply


def host_policy(request, protected):
    """Reject foreign Host headers by default, including on local-only installs."""
    host = request.url.hostname or ""
    local = host in LOCAL or (host == "testserver" and request.client and request.client.host == "testclient")
    if not local:
        remote = os.environ.get("SCHOLAR_REVIEW_HOST", "").lower().strip()
        if not protected or not remote or host != remote or request.url.scheme != "https":
            return False
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin.lower() != f"{request.url.scheme}://{request.url.netloc}".lower():
            return False
        if request.headers.get("sec-fetch-site") == "cross-site":
            return False
    return True


def deny(status, message):
    return harden(JSONResponse({"detail": message}, status_code=status))


def login(error="", status=200):
    return HTMLResponse(LOGIN_PAGE.replace("{{warning}}", error), status_code=status)


async def protect(request, call_next):
    token = os.environ.get("PUBLIC_REVIEW_TOKEN", "")
    if not host_policy(request, bool(token)):
        return deny(403, "当前地址或请求来源未获允许")
    if not token:
        return await call_next(request)
    path = request.url.path
    secure = request.url.scheme == "https"
    method = request.method
    if method not in ("GET", "HEAD", "DELETE") or "content-length" in request.headers:
        limit = 4096 if path == "/review" else (2_100_000 if path == "/api/csv" else 850_000)
        size = request.headers.get("content-length", "")
        if method not in ("GET", "HEAD") and (not size.isdecimal() or len(size) > 9):
            return deny(411, "请提供有效的请求长度")
        if size.isdecimal() and (len(size) > 9 or int(size) > limit):
            return deny(413, "请求过大，请缩小输入范围")
    if path == "/review":
        if method == "GET":
            return harden(login(), secure)
        if method != "POST":
            return deny(405, "请通过登录页访问")
        if not allow("login", 15):
            return harden(login("尝试过于频繁，请稍后再试。", 429), secure)
        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            return deny(415, "请通过登录表单提交")
        form = parse_qs((await request.body()).decode("utf8", errors="replace"))
        password = form.get("password", [""])[0]
        if form.get("account", [""])[0] == "reviewer" and secrets.compare_digest(
            password.encode(), token.encode()
        ):
            reply = RedirectResponse("/", status_code=303)
            reply.set_cookie(
                COOKIE, ticket(token), httponly=True, secure=secure, samesite="strict", max_age=TTL, path="/"
            )
            return harden(reply, secure)
        return harden(login("账号或口令不正确，请核对提交材料。", 401), secure)
    bearer = request.headers.get("authorization", "")
    key = request.cookies.get(COOKIE, "")
    via_local = request.url.hostname in LOCAL | {"testserver"} and secrets.compare_digest(
        bearer.encode(), ("Bearer " + token).encode()
    )
    if not (valid(token, key) or via_local):
        if path.startswith("/api/"):
            return deny(401, "请先进入评审登录页")
        return harden(RedirectResponse("/review", status_code=303), secure)
    if path == "/review/logout" and method == "POST":
        reply = RedirectResponse("/review", status_code=303)
        reply.delete_cookie(COOKIE, path="/", secure=secure, httponly=True, samesite="strict")
        return harden(reply, secure)
    if method not in ("GET", "HEAD"):
        paths = {"POST": POST, "PUT": PUT, "DELETE": DELETE}
        if method not in paths or not paths[method].fullmatch(path):
            return deny(403, "示例库已保护。可在本机版管理 PDF、编辑公式和运行整篇翻译。")
        if not re.fullmatch(r"[0-9a-f]{32,64}", request.headers.get("x-research-space", "")):
            return deny(400, "请从工作台打开研究空间")
        if not allow(("actions", key), 120) or not allow("all-actions", 420):
            return deny(429, "当前请求较多，请稍后重试")
    if path in {"/docs", "/openapi.json", "/redoc", "/docs/oauth2-redirect"}:
        return deny(404, "请通过评审工作台使用功能")
    return harden(await call_next(request), secure)
