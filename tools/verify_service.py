"""Local HTTP checks with a new, disposable research space. Only targets loopback."""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from math import ceil
from pathlib import Path
from time import perf_counter

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/national"
ATT = "1706.03762v1.pdf"
TRIALS = [
    "Transformer 的 base 和 big 模型各用多少块 GPU、什么型号，分别训练了多久？",
    "论文中的 Adam 优化器，β1 和 β2 分别如何设置？",
    "WMT 2014 英德和英法两项翻译中，Transformer big 的 BLEU 分数各是多少？",
    "请给出参考文献 [11] 的完整书目信息。",
]


def stats(values):
    values = sorted(values)
    return {
        "n": len(values),
        "median_ms": round(values[(len(values) - 1) // 2], 2),
        "p95_ms": round(values[ceil(0.95 * len(values)) - 1], 2),
        "max_ms": round(max(values), 2),
    }


async def rendering(client, docs):
    capacity = 12
    lock = asyncio.Semaphore(capacity)
    urls = []
    for filename, item in docs.items():
        key = item["id"]
        urls.append(("thumbnail", f"/api/documents/{key}/pages/1/thumbnail"))
        urls.append(("page", f"/api/documents/{key}/pages/{item['page_count']}/image"))
        if filename in (ATT, "attention-v1-scan-local.pdf") or filename.startswith("UnderstandingDeep"):
            pages = [3, 7, 8] if filename.endswith(".pdf") and item["page_count"] < 50 else [9, 297, 541]
            for page in pages:
                url = f"/api/documents/{key}/pages/{page}"
                urls.extend([("text", url + "?words=true"), ("objects", url + "/structures")])
                info = await client.get(url)
                for block in info.raise_for_status().json()["chunks"][:2]:
                    urls.append(("crop", f"/api/passages/{block['id']}/crop"))
    codes = Counter()
    times = defaultdict(list)
    versions = defaultdict(set)

    async def one(group, url, iteration):
        async with lock:
            start = perf_counter()
            response = await client.get(url)
            times[(iteration, group)].append(1000 * (perf_counter() - start))
            codes[response.status_code] += 1
            response.raise_for_status()
            if group in ("crop", "page", "thumbnail"):
                with Image.open(io.BytesIO(response.content)) as image:
                    assert 0 < max(image.size) <= dict(crop=1501, page=2401, thumbnail=361)[group]
                    image.verify()
            else:
                assert response.json()
            versions[url].add(sha256(response.content).hexdigest())

    start = perf_counter()
    for iteration in range(3):
        await asyncio.gather(*(one(g, u, iteration) for g, u in urls))
    same = sum(1 for v in versions.values() if len(v) == 1)
    assert same == len(versions)
    return {
        "requests": sum(codes.values()),
        "concurrency_limit": capacity,
        "codes": dict(codes),
        "urls": len(versions),
        "identical_across_passes": same,
        "seconds": round(perf_counter() - start, 3),
        "rounds": [{g: stats(v) for (iteration, g), v in times.items() if iteration == i} for i in range(3)],
    }


async def asks(client, key):
    health = []

    async def poll():
        while True:
            start = perf_counter()
            (await client.get("/api/health")).raise_for_status()
            health.append(1000 * (perf_counter() - start))
            await asyncio.sleep(0.18)

    async def trial(index, stop=False):
        timings = {}
        counts = Counter()
        start = perf_counter()
        async with client.stream(
            "POST", "/api/ask/stream", json={"query": TRIALS[index], "doc_ids": [key], "agent": True}
        ) as r:
            r.raise_for_status()
            assert "application/x-ndjson" in r.headers["content-type"]
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                kind = event["type"]
                counts[kind] += 1
                timings.setdefault(kind, round((perf_counter() - start) * 1000, 2))
                if stop and kind == "step":
                    return
                if kind == "error":
                    raise RuntimeError(event["message"])
                if kind == "result":
                    item = event["result"]
                    assert item["validated"] and item["sources"]
                    return {
                        "query": TRIALS[index],
                        "first_ms": timings,
                        "events": dict(counts),
                        "id": item["run_id"],
                        "mode": item["mode"],
                        "elapsed_ms": item["elapsed_ms"],
                    }
        raise RuntimeError("Stream stopped prematurely")

    await trial(0, True)
    await asyncio.sleep(3)
    poller = asyncio.create_task(poll())
    try:
        results = await asyncio.gather(*(trial(i) for i in range(4)))
    finally:
        poller.cancel()
        await asyncio.gather(poller, return_exceptions=True)
    saved = (await client.get("/api/runs")).raise_for_status().json()
    assert {r["id"] for r in saved} == {r["id"] for r in results}
    for row in results:
        rid = row.pop("id")
        url = "/api/runs/" + rid
        assert (await client.get(url, headers={"X-Research-Space": secrets.token_hex(16)})).status_code == 404
        (await client.delete(url)).raise_for_status()
    return {"streams": results, "health": stats(health), "isolated": True, "aborted_task_saved": False}


async def verify(args):
    OUT.mkdir(exist_ok=True, parents=True)
    options = dict(
        base_url=f"http://127.0.0.1:{args.port}",
        trust_env=False,
        timeout=130,
        headers={"X-Research-Space": secrets.token_hex(16)},
    )
    async with httpx.AsyncClient(**options) as client:
        info = (await client.get("/api/documents?compact=true")).raise_for_status().json()
        docs = {d["filename"]: d for d in info if d["status"] == "ready"}
        assert docs
        r = {"tested_at": datetime.now(timezone.utc).isoformat(), "papers": len(docs)}
        if args.kind == "pages":
            r.update(await rendering(client, docs))
        elif args.kind == "stream":
            r.update(await asks(client, docs[ATT]["id"]))
        print(r, flush=True)
        (OUT / ("service-" + args.kind + ".json")).write_text(
            json.dumps(r, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("kind", choices=("pages", "stream"))
    cli.add_argument("--port", default=8795, type=int)
    asyncio.run(verify(cli.parse_args()))
