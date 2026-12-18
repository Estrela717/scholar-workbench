"""Optional English question–paragraph scoring with a fixed local ONNX model.

Nothing is fetched by the server. The tokeniser is loaded from JSON; model code
is never imported from a repository. No question or document leaves the host.
"""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from threading import Lock

import numpy as np

from .config import ROOT

REPO = "cross-encoder/ms-marco-MiniLM-L6-v2"
REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"
FILES = {
    "rerank-tokenizer.json": (
        "tokenizer.json",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
    "rerank-int8.onnx": (
        "onnx/model_quint8_avx2.onnx",
        "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",
    ),
}
LOCK = Lock()


def weights_dir():
    return Path(os.environ.get("SCHOLAR_RERANK_DIR", ROOT / ".cache")).resolve()


def eligible(query):
    # The MS MARCO checkpoint is English-only. Keep Chinese & mixed queries on
    # the multilingual retriever, even when they contain English model names.
    return len(re.findall(r"\b[a-zA-Z]{2,}\b", query)) >= 3 and not re.search(r"[\u3400-\u9fff]", query)


def checked(path, digest):
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Invalid checksum for " + path.name)
    return str(path)


@lru_cache(maxsize=1)
def load(folder):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    paths = [checked(folder / name, digest) for name, (_, digest) in FILES.items()]
    tokenizer = Tokenizer.from_file(paths[0])
    tokenizer.enable_truncation(max_length=256, strategy="longest_first")
    tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
    config = ort.SessionOptions()
    config.intra_op_num_threads = min(4, os.cpu_count() or 1)
    config.inter_op_num_threads = 1
    config.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    config.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(paths[1], sess_options=config, providers=["CPUExecutionProvider"])
    return tokenizer, session


def logits(query, texts):
    if not texts:
        return []
    with LOCK:
        tokenizer, session = load(weights_dir())
        # Similar-length batches reduce work on padding tokens.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        output = np.zeros(len(texts), dtype=np.float32)
        for start in range(0, len(order), 4):
            indices = order[start : start + 4]
            enc = tokenizer.encode_batch([(query, texts[i][:3500]) for i in indices])
            inputs = {
                k: np.asarray([getattr(e, attr) for e in enc], dtype=np.int64)
                for k, attr in [
                    ("input_ids", "ids"),
                    ("token_type_ids", "type_ids"),
                    ("attention_mask", "attention_mask"),
                ]
            }
            scores = session.run(None, {x.name: inputs[x.name] for x in session.get_inputs()})[0].reshape(-1)
            if len(scores) != len(indices) or not np.isfinite(scores).all():
                raise ValueError("Unexpected cross-encoder scores")
            output[indices] = scores
        return output.tolist()


def combine(dense, lexical, fraction=0.15):
    """Weighted reciprocal ranks; dense and lexical scores do not share a scale."""
    scores = {}
    for rank, (idx, _) in enumerate(dense, 1):
        scores[idx] = (1 - fraction) / (8 + rank)
    for rank, (idx, _) in enumerate(lexical, 1):
        scores[idx] = scores.get(idx, 0.0) + fraction / (8 + rank)
    return scores


def blend(indices, values, proportion=0.5):
    """Blend cross-encoder and original ranks, never append a novel passage."""
    if len(indices) != len(values):
        raise ValueError("Reranking score count mismatch")
    order = sorted(range(len(indices)), key=lambda i: -values[i])
    r = {indices[j]: i + 1 for i, j in enumerate(order)}
    scores = {k: (1 - proportion) / (8 + i) + proportion / (8 + r[k]) for i, k in enumerate(indices, 1)}
    return sorted(indices, key=lambda k: -scores[k])


def refine(query, passages, policy):
    """Only rescore 16 candidates. A missing optional model keeps retrieval usable."""
    if policy in ("weighted", "legacy") or len(passages) < 2:
        return passages
    if policy == "auto":
        if os.environ.get("SCHOLAR_RERANK", "auto").lower() in ("off", "0", "false"):
            return passages
        if not all((weights_dir() / name).is_file() for name in FILES):
            return passages
    pool = passages[:16]
    try:
        scores = logits(query, [p["text"] for p in pool])
        order = blend(list(range(len(pool))), scores)
    except Exception as exc:
        if policy == "required":
            raise
        # Some ONNX Runtime platform errors have separate native exception classes.
        logging.getLogger(__name__).warning(
            "CPU reranker unavailable (%s), using rank fusion", type(exc).__name__
        )
        return passages
    for pos, i in enumerate(order, 1):
        pool[i]["signals"]["cross_encoder"] = round(scores[i], 5)
        pool[i]["signals"]["refined_rank"] = pos
        pool[i]["score"] = round(1 / (8 + pos), 6)
    return [pool[i] for i in order] + passages[len(pool) :]
