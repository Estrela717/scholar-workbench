"""Coordinate small, isolated read-only PDF workers.

PyMuPDF explicitly rules out concurrent threads in a process. Long OCR imports
are serialized by parser.py. Interactive page operations run in separate spawned
processes. The FastAPI event loop never owns a document or pixmap.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import re
import threading
from collections import OrderedDict
from concurrent.futures import Future, ProcessPoolExecutor, TimeoutError
from concurrent.futures.process import BrokenProcessPool

from fastapi import HTTPException

from . import pdfworker
from .config import FILES

logger = logging.getLogger(__name__)
_LOCK = threading.RLock()
_POOL = None
_PENDING: dict[tuple, Future] = {}
_CACHE: OrderedDict[tuple, bytes] = OrderedDict()
_MEMORY = 0
_CAPACITY = 32 * 1024 * 1024


def _pool():
    global _POOL
    if _POOL is None:
        n = max(1, min(4, int(os.environ.get("SCHOLAR_RENDER_WORKERS", "2"))))
        _POOL = ProcessPoolExecutor(max_workers=n, mp_context=multiprocessing.get_context("spawn"))
    return _POOL


def shutdown(pool=None):
    global _POOL, _MEMORY
    with _LOCK:
        if pool is not None and pool is not _POOL:
            return
        old = _POOL
        _POOL = None
        _PENDING.clear()
        _CACHE.clear()
        _MEMORY = 0
    if old is not None:
        old.shutdown(wait=False, cancel_futures=True)


def _completed(key, job):
    global _MEMORY
    with _LOCK:
        if _PENDING.get(key) is not job:
            return
        _PENDING.pop(key)
        if job.cancelled() or job.exception() is not None:
            return
        data = job.result()
        if not isinstance(data, bytes) or len(data) > _CAPACITY // 4:
            return
        # Cap both the number of keys and actual compressed bytes. Never keep
        # document handles, uncompressed bitmaps or untrusted filenames here.
        while _CACHE and (_MEMORY + len(data) > _CAPACITY or len(_CACHE) >= 160):
            _, removed = _CACHE.popitem(last=False)
            _MEMORY -= len(removed)
        _CACHE[key] = data
        _MEMORY += len(data)


def run(doc_id, page, operation, *, box=None, revision=None, rows=None):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", doc_id) or page < 1:
        raise HTTPException(404, "文献或页码不存在")
    if operation not in (
        "page",
        "thumbnail",
        "words",
        "passage",
        "region",
        "formula",
        "structures",
        "visual",
    ):
        raise ValueError("Unsupported rendering task")
    path = FILES / (doc_id + ".pdf")
    if not path.is_file():
        raise HTTPException(404, "文献文件已移除")
    key = (doc_id, page, operation, tuple(box or ()), revision)
    for attempt in range(2):
        pool = None
        try:
            with _LOCK:
                if key in _CACHE:
                    _CACHE.move_to_end(key)
                    return _CACHE[key]
                pool = _pool()
                job = _PENDING.get(key)
                if job is None:
                    if len(_PENDING) >= 48:
                        raise HTTPException(429, "页面渲染排队中，请稍后重试。")
                    job = pool.submit(pdfworker.render, str(path), page, operation, box, rows)
                    _PENDING[key] = job
                    job.add_done_callback(lambda future: _completed(key, future))
            return job.result(timeout=90 if operation == "structures" else 38)
        except BrokenProcessPool as exc:
            shutdown(pool)
            if attempt:
                raise HTTPException(503, "页面渲染服务暂时不可用，请稍后重试。") from exc
        except (TimeoutError, RuntimeError) as exc:
            raise HTTPException(503, "页面较复杂，请稍后重试或打开原 PDF。") from exc
        except (FileNotFoundError, IndexError, ValueError, OSError) as exc:
            raise HTTPException(404, "找不到可读取的原文区域") from exc
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("PDF rendering failed for %s page %s", operation, page)
            raise HTTPException(422, "页面未能正常呈现，请查看原 PDF。") from exc
