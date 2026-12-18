"""Durable, per-browser subscriptions. While the app is running, refresh due topics locally."""

from __future__ import annotations

import json
import threading
import time

from . import catalog
from .catalog import arxiv_search
from .db import connect, now

RUN_LOCK = threading.Lock()


def refresh_due(force=False, owner=None):
    if not RUN_LOCK.acquire(blocking=False):
        return {"busy": True, "topics": 0, "new": 0, "errors": 0}
    checked = added = failed = 0
    try:
        with connect() as db:
            topics = [
                dict(x)
                for x in db.execute(
                    "SELECT * FROM subscriptions WHERE enabled=1 AND (next_run<=? OR ?) AND (owner=? OR ? IS NULL) "
                    "ORDER BY next_run LIMIT 24",
                    (time.time(), int(force), owner, owner),
                )
            ]
        for item in topics:
            key = (item["owner"], item["topic"])
            with connect() as db:
                if not db.execute(
                    "UPDATE subscriptions SET next_run=? WHERE owner=? AND topic=? AND enabled=1",
                    (time.time() + item["interval_hours"] * 3600, *key),
                ).rowcount:
                    continue
            try:
                results = arxiv_search(item["topic"], limit=12, newest=True)
                count = 0
                with connect() as db:
                    if not db.execute(
                        "SELECT 1 FROM subscriptions WHERE owner=? AND topic=? AND enabled=1", key
                    ).fetchone():
                        continue
                    for p in results:
                        count += db.execute(
                            "INSERT OR IGNORE INTO topic_papers(owner,topic,arxiv_id,payload,found_at) "
                            "VALUES(?,?,?,?,?)",
                            (*key, p["id"], json.dumps(p, ensure_ascii=False), now()),
                        ).rowcount
                    db.execute(
                        "UPDATE subscriptions SET last_run=?,error='' WHERE owner=? AND topic=?",
                        (now(), *key),
                    )
                    db.execute(
                        "DELETE FROM topic_papers WHERE rowid IN (SELECT rowid FROM topic_papers WHERE "
                        "owner=? AND topic=? ORDER BY found_at DESC LIMIT -1 OFFSET 180)",
                        key,
                    )
                added += count
                checked += 1
            except Exception as error:
                msg = (
                    str(error)[:180]
                    if isinstance(error, (catalog.Unavailable, RuntimeError, ValueError))
                    else "本次刷新失败，稍后重试"
                )
                with connect() as db:
                    db.execute(
                        "UPDATE subscriptions SET error=?,next_run=? WHERE owner=? AND topic=?",
                        (msg, time.time() + 900, *key),
                    )
                failed += 1
        return {"busy": False, "topics": checked, "new": added, "errors": failed}
    finally:
        RUN_LOCK.release()


def loop(stop):
    while not stop.wait(30):
        refresh_due()


def snapshot(owner="local"):
    with connect() as db:
        topics = [
            dict(r)
            for r in db.execute(
                "SELECT topic,enabled,interval_hours,next_run,last_run,error FROM subscriptions WHERE owner=? ORDER BY topic",
                (owner,),
            )
        ]
        rows = db.execute(
            "SELECT * FROM topic_papers WHERE owner=? ORDER BY found_at DESC LIMIT 150", (owner,)
        ).fetchall()
    return {
        "topics": topics,
        "results": [
            {
                **json.loads(r["payload"]),
                "topic": r["topic"],
                "found_at": r["found_at"],
                "is_new": bool(r["is_new"]),
            }
            for r in rows
        ],
    }
