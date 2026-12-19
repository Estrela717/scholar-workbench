"""Small evidence joins, kept distinct from facts explicitly attributed to a single paper.

Only join an extreme row to a written equivalence if the header, table number
and referring sentence all come from the same nearby page. A relation inferred
from another article is not a claim made by the paper being compared.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from . import focus, grounding
from .db import connect
from .retrieval import FIELDS, source

BINDING = re.compile(
    r"\b[Tt]he (smallest|largest) model is equivalent to the original ([A-Z][a-zA-Z0-9-]{1,28})(?=[,.;\s]|$)",
    re.ASCII,
)
SCALES = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
UNIT_VALUE = re.compile(r"^(\d{1,6}(?:\.\d{1,6})?)\s*([KMBT])$")
TABLE = re.compile(r"^Table\s+([0-9]{1,3})[.:]\s", re.I)


def extremes(entry):
    """Only accept a single unambiguous Parameters column, including the header."""
    header = entry.get("table_header", "").strip()
    if not header or not entry["text"].startswith(header + "\n"):
        return None
    columns = [c.strip().casefold() for c in header.splitlines() if c.strip()]
    if not 2 <= len(columns) <= 10 or columns.count("parameters") != 1:
        return None
    index = columns.index("parameters")
    cells = [t.strip() for t in entry["text"][len(header) :].splitlines() if t.strip()]
    stride = len(columns)
    if len(cells) % stride or not 2 * stride <= len(cells) <= 30 * stride:
        return None
    values = []
    for i in range(index, len(cells), stride):
        match = UNIT_VALUE.fullmatch(cells[i])
        if not match:
            return None
        values.append((float(match[1]) * SCALES[match[2]], cells[i]))
    if len({v for v, _ in values}) != len(values):
        return None
    return {"smallest": min(values)[1], "largest": max(values)[1]}


def nearby(entry):
    with connect() as db:
        rows = db.execute(
            FIELDS + " WHERE c.doc_id=? AND c.page=? AND c.ordinal BETWEEN ? AND ? "
            "AND d.sha256=? AND c.kind NOT IN ('reference','heading') ORDER BY c.ordinal",
            (entry["doc_id"], entry["page"], entry["ordinal"] - 3, entry["ordinal"] + 12, entry["sha256"]),
        )
        return [source(r) for r in rows]


def join_equivalent(query, entry, rows):
    values = extremes(entry)
    if not values:
        return None
    captions = []
    for r in rows:
        if (
            r["doc_id"] != entry["doc_id"]
            or r["page"] != entry["page"]
            or abs(r["ordinal"] - entry["ordinal"]) > 3
        ):
            continue
        match = TABLE.match(focus.tidy(r["text"]))
        if match:
            captions.append((r, match[1]))
    if len(captions) != 1:
        return None
    caption, number = captions[0]
    for r in rows:
        if r["doc_id"] != entry["doc_id"] or r["page"] != entry["page"]:
            continue
        text = focus.tidy(r["text"])
        binding = BINDING.search(text)
        if not binding or not re.search(
            r"\bTable\s+" + number + r"\b", text[max(0, binding.start() - 200) : binding.start()], re.I
        ):
            continue
        if not re.search(r"(?:^|[.!?])\s*$", text[: binding.start()]):
            continue
        target = binding[2]
        if not re.search(r"(?<![A-Za-z0-9])" + re.escape(target) + r"(?![A-Za-z])", query, re.I):
            continue
        val = values[binding[1]]
        which = "最小" if binding[1] == "smallest" else "最大"
        return caption, r, which, val, target, binding[0]
    return None


def add(sources, p):
    for i, s in enumerate(sources, 1):
        if (p["doc_id"], p["id"]) == (s["doc_id"], s["id"]):
            return i
    sources.append({**p, "signals": {"proof": True}})
    return len(sources)


def likely_split(first, second):
    """Recognize a sentence broken at a PDF page boundary, never splice its text."""
    if not first.get("sha256") or first.get("kind") != "paragraph" or second.get("kind") != "paragraph":
        return False
    if any(first.get(k) != second.get(k) for k in ("doc_id", "sha256", "heading")):
        return False
    if first["page"] < 1 or second["page"] != first["page"] + 1 or second["ordinal"] != first["ordinal"] + 1:
        return False
    left, right = first["text"].strip(), second["text"].strip()
    # Conservative on formulae, numbered lists, headings and OCR pages.
    if min(len(left), len(right)) < 30:
        return False
    if re.search(r"[a-z]{2,}[-‐]?$", left) and re.match(r"[a-z]{2,}\b", right):
        return True
    return bool(re.search(r"[\u4e00-\u9fff][，、]?$", left) and re.match(r"[\u4e00-\u9fff]", right))


def expand_page_breaks(sources, budget=2400):
    """At most one extra page fragment per compared work, with its own original anchor."""
    seen = {(s.get("doc_id"), s.get("ordinal")) for s in sources}
    extended = set()
    links = []
    for i, hit in enumerate(list(sources), 1):
        if (
            hit.get("kind") != "paragraph"
            or not hit.get("sha256")
            or hit.get("ordinal") is None
            or not hit.get("page")
            or hit["doc_id"] in extended
        ):
            continue
        clean = hit["text"].strip()
        candidates = []
        if re.search(r"[a-z]{2,}[-‐]?$|[\u4e00-\u9fff][，、]?$", clean):
            candidates.append(1)
        if hit["page"] > 1 and re.match(r"[a-z]{2,}\b|[\u4e00-\u9fff]", clean):
            candidates.append(-1)
        for step in candidates:
            key = (hit["doc_id"], hit["ordinal"] + step)
            if key in seen:
                continue
            with connect() as db:
                row = db.execute(
                    FIELDS
                    + " WHERE c.doc_id=? AND c.ordinal=? AND d.sha256=? AND c.page=? AND c.kind='paragraph'",
                    (*key, hit["sha256"], hit["page"] + step),
                ).fetchone()
            if row is None:
                continue
            neighbor = source(row)
            first, second = (hit, neighbor) if step == 1 else (neighbor, hit)
            if not likely_split(first, second) or len(neighbor["text"]) > min(budget, 1450):
                continue
            budget -= len(neighbor["text"])
            seen.add(key)
            extended.add(hit["doc_id"])
            sources.append({**neighbor, "signals": {"page_neighbor": i}})
            links.append([i, len(sources)] if step == 1 else [len(sources), i])
            break
    return links


def preserve_measurements(query, ids, sources, rows):
    """Bind before/after values and strict extrema before using free-form paraphrases.

    This is applied only to per-paper comparisons of parameter scale and context.
    The values and ranges are parsed entirely from retrieved evidence.
    """
    if not focus.SIZE.search(query) or not focus.WINDOW.search(query):
        return rows
    direct = []

    def extract(text, i, quote, method):
        direct.append(
            {
                "claim": f"{text} [{i}]。",
                "refs": [i],
                "quote_ref": i,
                "quote": quote,
                "status": "anchored",
                "extraction": method,
                "reason": "按原文明确的方向或表头取值，需复核适用对象",
                "missing": [],
            }
        )

    changes = []
    tables = []
    training = []
    body = []
    for i in ids:
        src = sources[i - 1]
        if src.get("kind") in ("reference", "heading"):
            continue
        text = focus.tidy(src["text"])
        body.append(text)
        for m in grounding.CONTEXT_CHANGE.finditer(text):
            changes.append((i, m))
        for m in focus.TRAINING_SEQUENCE.finditer(text):
            if "train" in text[: m.end()].lower():
                training.append((i, m))
        bound = extremes(src)
        if bound:
            tables.append((i, bound))
    if len(changes) == 1:
        i, m = changes[0]
        extract(f"文中将上下文长度从 {m[1]} 调整到 {m[2]} 个 token", i, m[0], "direction")
        rows = [r for r in rows if not focus.WINDOW.search(r["claim"])]
    elif len(training) == 1 and not any(
        re.search(r"context (?:size|length|window).{0,50}\d+ tokens?", t, re.I) for t in body
    ):
        i, m = training[0]
        extract(f"原文报告的训练序列为 {m[1]} 个 token，单凭此处无法确认最大窗口", i, m[0], "sequence")
        rows = [r for r in rows if not re.search(r"上下文|窗口|序列|tokens?", r["claim"], re.I)]
    if len(tables) == 1 and not re.search(r"最小|smallest|minimum|每种|所有规模", query, re.I):
        i, values = tables[0]
        raw = sources[i - 1]["text"]
        extract(f"该表 Parameters 列的最大值为 {values['largest']}", i, raw, "maximum")
        rows = [r for r in rows if not focus.SIZE.search(r["claim"])]
    elif not tables and not any(
        focus.COUNT.search(t)
        or re.search(r"\d[\d,]{4,}\s*(?:trainable )?parameters?|\d+(?:\.\d+)?\s*[mbt]\b", t, re.I)
        for t in body
    ):
        rows = [r for r in rows if not re.search(r"参数|parameter|模型规模", r["claim"], re.I)]
        rows.append(
            {
                "claim": "所引段落未给出模型参数总量。",
                "status": "abstain",
                "reason": "无直接规模数值",
                "refs": [],
            }
        )
    if focus.NORM.search(query) and not any(focus.NORM_POSITION.search(t) for t in body):
        rows = [r for r in rows if not focus.NORM.search(r["claim"]) and "归一化层的位置" not in r["claim"]]
        rows.append(
            {
                "claim": "所引文字未明确归一化层的位置。",
                "status": "abstain",
                "reason": "缺少位置说明",
                "refs": [],
            }
        )
    if tables or any(focus.COUNT.search(t) for t in body):
        if any(
            r["status"] in ("supported", "anchored") and focus.SIZE.search(r["claim"]) for r in direct + rows
        ):
            rows = [
                r
                for r in rows
                if r["status"] != "abstain"
                or not (focus.SIZE.search(r["claim"]) or r["claim"].startswith("这部分问题"))
            ]
    return direct + rows


def joins(query, sources):
    proofs = []
    if focus.SIZE.search(query):
        for i, entry in enumerate(list(sources), 1):
            if not extremes(entry):
                continue
            found = join_equivalent(query, entry, nearby(entry))
            if not found:
                continue
            cap, row, which, value, target, quote = found
            c = add(sources, cap)
            n = add(sources, row)
            proofs.append(
                {
                    "title": "参数规模 · 间接证据",
                    "kind": "table_equivalence",
                    "doc_id": entry["doc_id"],
                    "subject": target,
                    "value": value,
                    "refs": [i, c, n],
                    "chain": [{"ref": i, "text": value}, {"ref": n, "text": quote}],
                    "text": f"《{entry['title']}》表中{which}规模为 {value} [{i}][{c}]。同页说明{which}模型与原始 {target} 等价 [{n}]。"
                    f"由此可把 {value} 作为原始 {target} 的间接规模线索，不能标作早期论文直接报告的数值。",
                }
            )
            break
    if focus.ENCODER.search(query) and re.search(r"承袭|沿用|继承|舍弃|解码器|抛弃|decoder", query, re.I):
        full = next(
            (
                (i, s)
                for i, s in enumerate(sources, 1)
                if re.search(r"for both the encoder and decoder", focus.tidy(s["text"]), re.I)
            ),
            None,
        )
        enc = next(
            (
                (i, s)
                for i, s in enumerate(sources, 1)
                if re.search(
                    r"model architecture is a multi.layer bidirectional (?:\w+ )?encoder based on",
                    focus.tidy(s["text"]),
                    re.I,
                )
            ),
            None,
        )
        if full and enc and full[1]["doc_id"] != enc[1]["doc_id"]:
            first, second = full[0], enc[0]
            name = re.search(
                r"([a-zA-Z][\w-]{1,30})[’']s model architecture", focus.tidy(enc[1]["text"]), re.I
            )
            who = name[1] if name else "后者"
            proofs.append(
                {
                    "title": "架构取舍 · 原文对读",
                    "kind": "architecture",
                    "refs": [first, second],
                    "text": f"前一处同时描述编码器和解码器 [{first}]。{who} 将自己的主干定义为多层双向编码器 [{second}]。"
                    "两处描述的差别在于保留编码器主干，未沿用完整的编码器与生成式解码器组合。这个判断仅针对论文定义的主干。",
                }
            )
    for proof in proofs:
        raw = "\n".join(sources[i - 1]["text"] for i in proof["refs"])
        proof["evidence_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    return proofs


def model_name(query, items):
    """A name explicitly assigned in the text is a safer label than a guessed paper alias."""
    names = set()
    for entry in items:
        for match in re.finditer(
            r"(?:we call|we (?:refer to|denote) as|we name)\s+([A-Z][A-Za-z0-9-]{1,24})(?=[.,\s]|$)",
            focus.tidy(entry["text"]),
        ):
            if re.search(r"(?<![A-Za-z0-9-])" + re.escape(match[1]) + r"(?![A-Za-z0-9-])", query, re.I):
                names.add(match[1])
    return next(iter(names)) if len(names) == 1 else ""


def fields(query, claims, sources):
    """Map eligible observations to columns without generating new cell values."""
    dimensions = [
        (
            "上下文或训练序列",
            focus.WINDOW,
            r"上下文|窗口|序列长度|[0-9]\s*(?:个\s*)?tokens?|context (?:size|window)",
        ),
        (
            "模型参数量",
            focus.SIZE,
            r"参数量|参数规模|模型规模|参数个数|参数数量|[MBT亿万]\s*参数|parameters?",
        ),
        ("归一化位置", focus.NORM, focus.NORM.pattern),
        ("编码器与解码器", focus.ENCODER, r"编码器|解码器|encoder|decoder|自注意力"),
        ("学习目标与上下文", re.compile("学习|掩码|双向|预训练|继承|承袭"), r"预训练|上下文|双向|掩码|MLM"),
    ]
    columns = [(name, match) for name, trigger, match in dimensions if trigger.search(query)]
    if len(columns) < 2:
        return None
    by_doc = defaultdict(list)
    for c in claims:
        if c["status"] in ("anchored", "supported") and c.get("doc_id"):
            by_doc[c["doc_id"]].append(c)
    data = []
    for doc_id, items in by_doc.items():
        src = next(s for s in sources if s["doc_id"] == doc_id)
        cells = []
        for _, match in columns:
            hits = [c for c in items if re.search(match, c["claim"], re.I)]
            cells.append([{"text": c["claim"], "refs": c["refs"], "status": c["status"]} for c in hits])
        alias = model_name(query, [s for s in sources if s["doc_id"] == doc_id and s["kind"] != "reference"])
        data.append(
            {
                "id": doc_id,
                "file": src["filename"],
                "title": src["title"],
                "alias": alias,
                "year": src.get("year", ""),
                "cells": cells,
            }
        )
    if len(data) < 2 or not any(sum(bool(c) for c in row["cells"]) >= 2 for row in data):
        return None
    return {"columns": [name for name, _ in columns], "rows": data}
