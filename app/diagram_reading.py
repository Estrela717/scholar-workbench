"""A conservative, image-derived check of vertical arrow direction in research figures.

No layout is accepted from the VLM alone. Only OCR-aligned labels in a single
column and two or more consistent triangular arrowheads are used. Horizontal,
branching, and visually ambiguous paths are left for the reader to inspect.
"""

from __future__ import annotations

import re
import unicodedata
from io import BytesIO

import numpy as np
from PIL import Image


def compact(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def arrow(ink, x, start, end, height):
    """Triangular heads widen away from the tip and taper abruptly to the shaft."""
    radius = max(8, min(34, int(height * 0.58)))
    y1, y2 = max(0, round(start)), min(ink.shape[0], round(end))
    cx = round(x)
    if y2 - y1 < 8 or cx < radius or cx + radius >= ink.shape[1]:
        return 0
    col = ink[y1:y2, cx - radius : cx + radius]
    # Reject filled borders, text, circles, and lines not near the common axis.
    widths = col.sum(axis=1).astype(float)
    widths[(widths > radius * 1.56) | (~col[:, radius - 2 : radius + 2].any(axis=1))] = 0
    outcomes = []
    for span in {max(6, int(height * s)) for s in (0.28, 0.38, 0.46, 0.53, 0.61)}:
        if len(widths) < span + 3:
            continue
        for sign, vals in [(1, widths), (-1, widths[::-1])]:
            # In raster order, increasingly broad strokes followed by a sharp
            # drop represent a tip pointing upward.
            windows = np.lib.stride_tricks.sliding_window_view(vals, span + 3)
            possible = windows[
                (windows[:, -4] >= height * 0.29) & (windows[:, -4] - windows[:, -1] >= height * 0.14)
            ]
            for row in possible:
                ramp = row[:-3]
                if ramp.min() < 1 or ramp[-1] - ramp[0] < max(4, span * 0.44):
                    continue
                diff = np.diff(ramp)
                if diff.min() < -1 or diff.max() > max(3, span * 0.33) or np.sum(diff > 0) < 3:
                    continue
                outcomes.append(sign)
    return outcomes[0] if outcomes and len(set(outcomes)) == 1 else 0


def label_boxes(boxes, labels):
    allowed = {compact(label) for label in labels}
    out = []
    for points, text, p in boxes:
        code = compact(text)
        if p < 0.55 or len(code) < 2 or not any(code == a or (len(code) > 2 and code in a) for a in allowed):
            continue
        x, y = zip(*points)
        out.append(
            {"text": text, "x": float(min(x) + max(x)) / 2, "top": float(min(y)), "bottom": float(max(y))}
        )
    lines = []
    for item in sorted(out, key=lambda b: b["top"]):
        last = lines[-1] if lines else None
        if (
            last
            and abs(last["x"] - item["x"]) <= item["bottom"] - item["top"]
            and item["top"] - last["bottom"] <= (item["bottom"] - item["top"]) * 0.65
            and compact(last["text"] + item["text"]) in allowed
        ):
            last.update(text=last["text"] + " " + item["text"], bottom=item["bottom"])
        else:
            lines.append(item.copy())
    return lines


def order(image, boxes, labels, task):
    ink = np.asarray(Image.open(BytesIO(image)).convert("L")) < 115
    lines = label_boxes(boxes, labels)
    if re.search("左|left", task, re.I):
        lines = [line for line in lines if line["x"] < ink.shape[1] * 0.5]
    if re.search("右|right", task, re.I):
        lines = [line for line in lines if line["x"] > ink.shape[1] * 0.5]
    if not 3 <= len(lines) <= 14:
        return None
    h = float(np.median([line["bottom"] - line["top"] for line in lines]))
    if h < 10 or max(b["x"] for b in lines) - min(b["x"] for b in lines) > h * 3.5:
        return None
    marks = []
    for a, b in zip(lines, lines[1:]):
        if b["top"] - a["bottom"] < h:
            return None
        tests = {
            arrow(ink, x, a["bottom"] + 1, b["top"] - 1, h) for x in (a["x"], b["x"], (a["x"] + b["x"]) / 2)
        }
        tests.discard(0)
        if len(tests) > 1:
            return None
        if tests:
            marks.extend(tests)
    if len(set(marks)) != 1 or len(marks) < max(2, len(lines) - 2):
        return None
    if marks[0] > 0:
        lines.reverse()
    return {
        "direction": "自下而上" if marks[0] > 0 else "自上而下",
        "arrow_count": len(marks),
        "labels": [line["text"] for line in lines],
    }
