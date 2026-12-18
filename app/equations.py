"""Group text/OCR fragments of display mathematics without changing indexed text.

Returns the stable chunk ID of the main expression, joined bounds for the
original PDF crop and fragment IDs for inspection. The raw PDF always wins.
"""

from __future__ import annotations

import json
import re

# Operators, relation symbols and function notation are language independent.
MATH = re.compile(r"[∑∏∫√∂∇∞≈≠∝≤≥≡⇒→⊕∈±×÷=]|[A-Za-z]\s*[\^_]\s*\w")
TAG = re.compile(r"^\s*[\[(]\s*\d+(?:\.\d+)*[a-z]?\s*[\])]\s*$", re.I)
WORDS = re.compile(r"\b[A-Za-z]{4,}\b")
SKIP = {"heading", "reference", "caption", "title"}


def compact(row):
    text = row["text"].strip()
    return (
        row["kind"] not in SKIP
        and 0 < len(text) <= 245
        and text.count("\n") <= 8
        and len(WORDS.findall(text)) <= 7
        and len(re.findall(r"[\u3400-\u9fff]", text)) <= 10
        and (len(text) <= 85 or len(WORDS.findall(text)) * 14 < len(text))
    )


def strength(row):
    if not compact(row):
        return 0
    text = row["text"]
    n = len(MATH.findall(text))
    if n == 0 or len(text.strip()) < 3 or re.search(r"(?:https?://|www\.|@)", text, re.I):
        return 0
    if not re.search(r"[∑∏∫√∂∇≈≤≥≡∝=]", text) and (
        len(text) < 8 or n < 2 or text.lstrip().startswith(("∈", "i\n∈"))
    ):
        return 0
    functional = bool(re.match(r"^\s*\w+\s*\([^)]{0,75}\)\s*=", text))
    if not functional and len(WORDS.findall(text)) > 3 and (n < 2 or not re.search(r"=|≈|≤|≥", text)):
        return 0
    if re.match(r"^(?:\w+\s+){3,}", text) and not re.search(r"=|≡|∝", text):
        return 0
    return n + 4 * int(bool(re.search(r"[=≈≤≥≡∝]", text))) + 2 * int("(" in text) + 2 * functional


def unpack(row):
    return json.loads(row["bbox"]) if isinstance(row["bbox"], str) else row["bbox"]


def intersects(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h > 0.65 * max(1, (a[2] - a[0]) * (a[3] - a[1]))


def region(row, neighbors):
    """Attach nearby numerator, denominator, right factors and number labels.

    Grow around the original expression by a fixed number of PDF points. The
    vertical window never expands recursively into later paragraphs.
    """
    x, y, r, b = unpack(row)
    base = max(8, min(15, b - y))
    near = []
    for other in neighbors:
        if row["id"] == other["id"] or not compact(other):
            continue
        left, top, right, bottom = unpack(other)
        if (
            bottom < y - base * 0.65
            or top > b + base * 0.90
            or bottom - top > 42
            or left > r + max(42, base * 3)
            or right < x - max(42, base * 3)
        ):
            continue
        if (
            top > b
            and strength(row) >= 5
            and strength(other) >= 5
            and re.match(r"\s*(?:where|with)\b", other["text"], re.I)
        ):
            near.append(other)
            continue
        if (bottom < y or top > b) and (
            len(WORDS.findall(other["text"])) > 2 or re.fullmatch(r"\d+", other["text"].strip())
        ):
            continue
        # Two independent equalities on adjacent lines get their own previews.
        if (
            (top >= b or bottom <= y)
            and strength(other) >= 5
            and strength(row) >= 5
            and not re.match(r"\s*(?:where|with)\b", other["text"], re.I)
        ):
            continue
        # A separate number label far from the expression need not enlarge its crop.
        if TAG.match(other["text"]) and left > r + 15:
            continue
        if len(WORDS.findall(other["text"])) > 3:
            continue
        near.append(other)
    items = sorted([row] + near, key=lambda q: (round(unpack(q)[1] / 6), unpack(q)[0]))
    boxes = [unpack(q) for q in items]
    region = [
        min(p[0] for p in boxes),
        min(p[1] for p in boxes),
        max(p[2] for p in boxes),
        max(p[3] for p in boxes),
    ]
    fragments = [q["id"] for q in items]
    # Preserve a margin for small unrecognised symbols without leaking the
    # previous or following equation into an otherwise independent crop.
    x0, y0, x1, y1 = region
    crop = [x0 - 8, y0 - 12, x1 + 8, y1 + 12]
    for other in neighbors:
        if other["id"] in fragments:
            continue
        left, t, r, b = unpack(other)
        if r <= x0 or left >= x1:
            continue
        if b <= y0:
            crop[1] = max(crop[1], (b + y0) / 2)
        if t >= y1:
            crop[3] = min(crop[3], (t + y1) / 2)
    return dict(
        id=row["id"],
        text=" ".join(q["text"].strip() for q in items),
        bbox=region,
        fragments=fragments,
        crop=crop,
    )


def candidates(rows, tables):
    """Retain explicit relations, avoid reference lists, prose and table cells."""
    options = []
    for row in rows:
        score = strength(row)
        if score and not any(intersects(unpack(row), t["bbox"]) for t in tables):
            options.append((-score, row["id"], row))
    output = []
    taken = set()
    for _, key, row in sorted(options):
        if key in taken:
            continue
        piece = region(row, rows)
        if any(intersects(piece["bbox"], p["bbox"]) for p in output):
            continue
        output.append(piece)
        taken.update(piece["fragments"])
        if len(output) >= 18:
            break
    return sorted(output, key=lambda p: (p["bbox"][1], p["bbox"][0]))
