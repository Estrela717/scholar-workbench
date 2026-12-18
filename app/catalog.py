"""Public metadata, with a bounded Atom parser, serialized requests and dated offline records."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit

import httpx

from .db import connect, now

ID = r"(?:\d{4}\.\d{4,5}|[A-Za-z][A-Za-z.-]{1,35}/\d{7})(?:v\d{1,4})?"
ARXIV = re.compile(ID)
ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
AGENT = "ScholarWorkbench/2.0 (+https://github.com/Estrela717/scholar-workbench)"
API = "https://export.arxiv.org/api/query"
LOCK = threading.Lock()
_last = 0.0
CACHE_HOURS = 6
LIMIT_BYTES = 3 * 1024 * 1024


class Unavailable(RuntimeError):
    """Do not include URLs containing a user's query in the exception."""


def identifier(text):
    value = re.sub(r"^(?:arXiv:\s*|https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/)", "", text.strip(), flags=re.I)
    value = re.sub(r"\.pdf$", "", value, flags=re.I)
    return value if ARXIV.fullmatch(value) else ""


def base_id(text):
    return re.sub(r"v\d+$", "", text.strip().lower())


def parse_feed(raw):
    if len(raw) > LIMIT_BYTES or re.search(rb"<!DOCTYPE|<!ENTITY", raw, re.I):
        raise ValueError("不支持的目录响应")
    root = ET.fromstring(raw)
    if root.tag != "{" + ATOM["a"] + "}feed":
        raise ValueError("目录格式异常")
    papers = []
    seen = set()
    for entry in root.findall("a:entry", ATOM)[:100]:

        def get(key, length=10000, record=entry):
            return " ".join(record.findtext(key, "", ATOM).split())[:length]

        if get("a:title") == "Error" and "api/errors" in get("a:id"):
            raise ValueError("arXiv 拒绝了查询，请精简检索词")
        key = identifier(get("a:id").rsplit("/abs/", 1)[-1])
        if not key or key in seen or not get("a:title"):
            continue
        seen.add(key)
        papers.append(
            {
                "id": key,
                "title": get("a:title", 600),
                "abstract": get("a:summary", 7000),
                "authors": ", ".join(a.findtext("a:name", "", ATOM) for a in entry.findall("a:author", ATOM))[
                    :4000
                ],
                "comment": get("x:comment", 1300),
                "published": get("a:published", 10),
                "updated": get("a:updated", 10),
                "category": next((a.attrib.get("term", "") for a in entry.findall("a:category", ATOM)), "")[
                    :80
                ],
                "doi": get("x:doi", 200),
                "url": "https://arxiv.org/abs/" + key,
                "pdf_url": "https://arxiv.org/pdf/" + key,
            }
        )
    return papers


def store(papers, stamp=None, sample=False):
    stamp = stamp or now()
    with connect() as db:
        db.executemany(
            "INSERT INTO catalog_papers(id,payload,retrieved_at,sample) VALUES(?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,retrieved_at=excluded.retrieved_at,"
            "sample=max(catalog_papers.sample,excluded.sample)",
            [(p["id"], json.dumps(p, ensure_ascii=False), stamp, int(sample)) for p in papers],
        )
    return stamp


def install_samples():
    """Install the dated arXiv directory on first launch, preserving fresher network records."""
    from .config import ROOT

    path = ROOT / "docs" / "sample-catalog.json"
    if not path.is_file():
        return 0
    data = json.loads(path.read_text(encoding="utf8"))
    rows = [
        (d["id"], json.dumps(d, ensure_ascii=False), data["retrieved_at"])
        for d in data["papers"]
        if identifier(d["id"]) == d["id"] and d["url"] == "https://arxiv.org/abs/" + d["id"]
    ]
    with connect() as db:
        db.executemany(
            "INSERT INTO catalog_papers(id,payload,retrieved_at,sample) VALUES(?,?,?,1) "
            "ON CONFLICT(id) DO UPDATE SET sample=1 WHERE sample=0",
            rows,
        )
    return len(rows)


def lookup(key):
    with connect() as db:
        row = db.execute("SELECT payload FROM catalog_papers WHERE id=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def parameters(query, limit=12, newest=False, title=False):
    if not query.strip() or len(query) > 300:
        raise ValueError("检索词须为 1 至 300 个字符")
    key = identifier(query)
    if key:
        return {"id_list": key}
    cleaned = " ".join(re.sub(r'["\\\x00-\x1f]', " ", query).split())
    if not cleaned:
        raise ValueError("请提供有效检索词")
    if title:
        expression = f'ti:"{cleaned}"'
    elif cleaned.startswith("cat:") and re.fullmatch(r"cat:[a-z][a-z.\-A-Z0-9]{0,25}", cleaned):
        expression = cleaned
    else:
        words = re.findall(r"[\w]+(?:[-.][\w]+)*", cleaned)
        if not words:
            raise ValueError("检索词没有可识别的词项")
        expression = " AND ".join(f'all:"{w}"' for w in words[:7])
    return {
        "search_query": expression,
        "start": 0,
        "max_results": min(max(limit, 1), 24),
        "sortBy": "submittedDate" if newest else "relevance",
        "sortOrder": "descending",
    }


def read_limited(response, limit):
    response.raise_for_status()
    raw = bytearray()
    for buf in response.iter_bytes(65536):
        raw.extend(buf)
        if len(raw) > limit:
            raise ValueError("来源返回的文件超出大小限制")
    return bytes(raw)


def wait_turn():
    global _last
    delay = 3.1 - (time.monotonic() - _last)
    if delay > 0:
        time.sleep(delay)
    _last = time.monotonic()


def fetch_feed(params):
    wait_turn()
    with httpx.stream("GET", API, params=params, headers={"User-Agent": AGENT}, timeout=24) as r:
        return parse_feed(read_limited(r, LIMIT_BYTES))


def cached(key, newest=False):
    with connect() as db:
        row = db.execute("SELECT * FROM catalog_queries WHERE key=?", (key,)).fetchone()
    if not row:
        return None
    return {
        "results": json.loads(row["results"]),
        "source": "arXiv 查询缓存",
        "retrieved_at": row["retrieved_at"],
        "fresh": time.time() - row["fetched"] < (3300 if newest else CACHE_HOURS * 3600),
        "offline": False,
        "age": max(0, time.time() - row["fetched"]),
    }


def search(query, limit=12, newest=False, title=False, refresh=False):
    params = parameters(query, limit, newest, title)
    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    with LOCK:
        previous = cached(key, newest)
        if previous and previous["fresh"] and (not refresh or previous["age"] < 60):
            return previous
        try:
            papers = fetch_feed(params)
        except (ValueError, httpx.HTTPError, ET.ParseError) as exc:
            if previous:
                return {
                    **previous,
                    "fresh": False,
                    "offline": True,
                    "warning": "arXiv 暂时不可用，显示上次成功的同一查询。",
                }
            raise Unavailable("arXiv 暂时不可用。可查看公开样本目录或稍后重试。") from exc
        stamp = store(papers)
        with connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO catalog_queries VALUES(?,?,?,?)",
                (key, json.dumps(papers, ensure_ascii=False), time.time(), stamp),
            )
            db.execute(
                "DELETE FROM catalog_queries WHERE key IN (SELECT key FROM catalog_queries ORDER BY fetched DESC LIMIT -1 OFFSET 250)"
            )
        return {
            "results": papers,
            "source": "arXiv API",
            "retrieved_at": stamp,
            "fresh": True,
            "offline": False,
        }


def arxiv_search(query, limit=8, newest=False):
    result = search(query, limit, newest)
    if result.get("offline"):
        raise Unavailable("arXiv 暂不可用，未刷新追踪时间。")
    return result["results"]


def public_samples(query=""):
    query = query.strip()
    key = identifier(query)
    words = set(re.findall(r"\w+", query.lower()))
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM catalog_papers WHERE sample=1 ORDER BY retrieved_at DESC,id LIMIT 300"
        ).fetchall()
    hits = []
    for row in rows:
        p = json.loads(row["payload"])
        if key:
            if base_id(p["id"]) != base_id(key) or (re.search(r"v\d+$", key) and key != p["id"]):
                continue
        elif words:
            total = set(
                re.findall(r"\w+", (p["title"] + " " + p["abstract"] + " " + p.get("authors", "")).lower())
            )
            if len(words & total) < max(1, len(words) * 0.64):
                continue
        hits.append(p)
    return {
        "results": hits,
        "source": "公开样本目录",
        "retrieved_at": rows[-1]["retrieved_at"] if rows else "",
        "offline": True,
        "fresh": False,
        "warning": "离线样本只供检索和排序演示，不能反映最新投稿。",
        "available": len(rows),
    }


def fetch_pdf(key):
    if not ARXIV.fullmatch(key):
        raise ValueError("不支持的 arXiv 编号")
    url = "https://arxiv.org/pdf/" + key
    with LOCK:
        for _ in range(3):
            wait_turn()
            with httpx.stream("GET", url, headers={"User-Agent": AGENT}, timeout=80) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    target = urlsplit(url)
                    if (
                        target.scheme != "https"
                        or target.netloc not in ("arxiv.org", "www.arxiv.org", "export.arxiv.org")
                        or not target.path.startswith("/pdf/")
                    ):
                        raise ValueError("来源发生了未授权跳转")
                    continue
                raw = read_limited(response, 60 * 1024 * 1024)
                if not raw.startswith(b"%PDF-"):
                    raise ValueError("来源没有返回有效 PDF")
                return raw
    raise ValueError("超过下载跳转限制")
