"""Inspect only public repository metadata mentioned by a paper. Never fetch or run code."""

from __future__ import annotations

import json
import re
import threading
import time

import httpx

from .catalog import AGENT, Unavailable, read_limited
from .db import connect, now

URL = re.compile(
    r"(?<![\w./@-])(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/"
    r"([A-Za-z0-9_.-]{1,100})(?![\w@-])",
    re.I,
)
DEPS = {
    "requirements.txt",
    "requirements-dev.txt",
    "environment.yml",
    "environment.yaml",
    "setup.cfg",
    "setup.py",
    "pyproject.toml",
    "dockerfile",
    "package.json",
    "pom.xml",
    "cargo.toml",
    "pixi.toml",
    "uv.lock",
}
CODE = {".py", ".jupyter", ".ipynb", ".sh", ".cpp", ".c", ".rs", ".jl", ".r", ".m", ".go", ".js", ".ts"}
LOCK = threading.Lock()
MAX_AGE = 86400


def repositories(paper):
    text = paper.get("abstract", "") + " " + paper.get("comment", "")
    seen = {}
    for m in URL.finditer(text):
        name = re.sub(r"\.git$", "", m[2].rstrip("."), flags=re.I)
        if (
            not name
            or name in (".", "..")
            or m[1].lower() in {"orgs", "topics", "search", "marketplace", "collections", "settings", "users"}
        ):
            continue
        repo = m[1] + "/" + name
        seen.setdefault(repo.lower(), repo)
    return list(seen.values())[:4]


def github(path):
    with httpx.stream(
        "GET",
        "https://api.github.com/repos/" + path,
        headers={"Accept": "application/vnd.github+json", "User-Agent": AGENT},
        timeout=18,
    ) as r:
        return json.loads(read_limited(r, 2 * 1024 * 1024))


def summarize(repo, info, files):
    if not isinstance(info, dict) or info.get("private") is not False or not isinstance(files, list):
        raise ValueError("不是可公开核查的仓库")
    names = [f["name"] for f in files if f.get("type") == "file" and isinstance(f.get("name"), str)]
    names = [n for n in names if len(n) < 150]
    readme = next((n for n in names if re.fullmatch(r"readme(?:\.\w+)?", n, re.I)), "")
    dependencies = [n for n in names if n.lower() in DEPS][:6]
    license_id = (info.get("license") or {}).get("spdx_id") or ""
    if license_id in ("NOASSERTION", "OTHER"):
        license_id = ""
    code = [n for n in names if any(n.lower().endswith(ext) for ext in CODE)][:4]
    return {
        "repo": repo,
        "url": "https://github.com/" + repo,
        "license": license_id,
        "readme": readme,
        "files": dependencies,
        "code": code,
        "archived": bool(info.get("archived") or info.get("disabled")),
        "pushed_at": (info.get("pushed_at") or "")[:10],
        "checked_at": now(),
        "language": info.get("language") or "",
        "stars": int(info.get("stargazers_count", 0)),
        "scope": "仅检查 GitHub 的公开元数据和根目录，未执行代码。缺项可能位于子目录。",
    }


def stored():
    with connect() as db:
        return {
            r["repo"]: dict(json.loads(r["result"]), stale=time.time() - r["fetched"] > MAX_AGE)
            for r in db.execute("SELECT * FROM repo_checks")
        }


def inspect(paper, index=0, refresh=False):
    valid = repositories(paper)
    if not 0 <= index < len(valid):
        raise ValueError("该条目没有可核查的 GitHub 地址")
    repo = valid[index]
    key = repo.lower()
    with LOCK:
        saved = stored().get(key)
        if saved and not saved["stale"] and not refresh:
            return {**saved, "cached": True}
        try:
            info = github(repo)
            files = github(repo + "/contents")
            result = summarize(repo, info, files)
        except (KeyError, httpx.HTTPError, ValueError, TypeError) as exc:
            if saved:
                return {
                    **saved,
                    "cached": True,
                    "stale": True,
                    "warning": "GitHub 暂不可用，显示历史核验结果。",
                }
            raise Unavailable("GitHub 暂不可用或仓库无法访问。没有将链接视为已验证的源码。") from exc
        with connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO repo_checks VALUES(?,?,?)",
                (key, json.dumps(result, ensure_ascii=False), time.time()),
            )
        return {**result, "cached": False, "stale": False}
