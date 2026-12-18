"""Optional equation specialist. Pinned Pix2Text-MFR-1.5, local CPU only.

The ONNX encoder consumes exactly the PNG shown in the reader. The decoder is
bounded by both token count and time. Server requests never download weights,
load a remote Python module, or execute TeX.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image

from .config import ROOT

REPO = "breezedeus/pix2text-mfr-1.5"
MODEL = "Pix2Text-MFR-1.5"
REVISION = "1cef9f0bdcd6a4c63df7de1311fb0894593340cc"
FILES = {
    "encoder_model.onnx": "080a3f660f08bc9ebcacdd96e34be6b6400f8c7e62d7cd0dd8251badc37f610b",
    "decoder_model.onnx": "917deb98e91a0453c5f234f58a0f32f9fb037de8527c7eb4ed394daf9e692f2a",
    "tokenizer.json": "4ffbeb2143e6a38324bb6111b7a8109530d38a076a8439aa5777535f0a32758a",
}
LOCK = Lock()


def directory():
    return Path(os.environ.get("SCHOLAR_MATH_DIR", ROOT / ".cache/mfr")).resolve()


def available():
    if os.environ.get("SCHOLAR_MATH_OCR", "auto").lower() in {"0", "off", "false"}:
        return False
    from importlib.util import find_spec

    return find_spec("tokenizers") is not None and all((directory() / name).is_file() for name in FILES)


def checked(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError("Formula model SHA-256 check failed for " + path.name)
    return str(path)


@lru_cache(maxsize=1)
def load(folder):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    files = {k: checked(folder / k, v) for k, v in FILES.items()}
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = min(4, os.cpu_count() or 1)
    opts.inter_op_num_threads = 1
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")

    def session(name):
        return ort.InferenceSession(files[name], sess_options=opts, providers=["CPUExecutionProvider"])

    return (
        session("encoder_model.onnx"),
        session("decoder_model.onnx"),
        Tokenizer.from_file(files["tokenizer.json"]),
    )


def decode(decoder, state, budget=384, timeout=32):
    start = time.monotonic()
    seq = [1]
    for _ in range(budget):
        if time.monotonic() - start >= timeout:
            break
        logits = decoder.run(
            None,
            {
                "input_ids": np.asarray([seq], np.int64),
                "encoder_hidden_states": state,
            },
        )[0][0, -1]
        if not np.isfinite(logits).all():
            raise ValueError("Invalid decoder output")
        k = int(logits.argmax())
        if k == 2:
            if len(seq) <= 1:
                raise ValueError("Empty equation")
            return seq
        if k in (0, 1, 3):
            raise ValueError("Unrecognized formula token")
        seq.append(k)
        if len(seq) >= 37 and seq[-12:] == seq[-24:-12] == seq[-36:-24]:
            break
    raise ValueError("Unfinished equation, do not use partial output")


def compact(tex):
    # Skip commands and explicit text spans. In math mode whitespace between
    # variables or digits has no semantic value. Keep a separator after a macro.
    parts = re.split(r"(\\(?:text|mbox)\s*\{[^{}]*\}|\\[A-Za-z]+\*? ?|\\.)", tex.strip())
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\s+", "", parts[i])
    tex = "".join(parts)
    tex = re.sub(r"\\(quad|qquad)\s*(?:\\q?quad\s*)+", r"\\qquad ", tex)
    return re.sub(r"\\([a-zA-Z]+)\s+(?=[^a-zA-Z])", r"\\\1", tex).strip()


def recognize(png):
    with LOCK:
        encoder, decoder, tokenizer = load(directory())
        with Image.open(io.BytesIO(png)) as im:
            rgb = im.convert("RGB").resize((384, 384), Image.Resampling.BICUBIC)
        pixels = np.asarray(rgb, dtype=np.float32).transpose(2, 0, 1)[None] / 127.5 - 1
        state = encoder.run(None, {"pixel_values": np.ascontiguousarray(pixels)})[0]
        return compact(tokenizer.decode(decode(decoder, state), skip_special_tokens=True))


def attempt(png):
    if not available():
        return None
    try:
        return recognize(png)
    except Exception as exc:
        # The optional runtime may raise provider-specific exceptions. Keep
        # PDF bytes, document IDs and local paths out of the diagnostic.
        logging.warning("Equation specialist unavailable (%s)", type(exc).__name__)
        return None
