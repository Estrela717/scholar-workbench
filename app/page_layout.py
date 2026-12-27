"""Reconstruct printed tables and scan figures using geometry from one page.

This works on bounded grayscale images and existing PDF text without sending
anything to an external service. Keep uncertain OCR cells visible as such.
"""

from __future__ import annotations

import bisect
import json
import re

import numpy as np
import pymupdf as fitz

TABLE_TITLE = re.compile(r"^\s*(?:Table|表)\s*\d+(?:\.\d+)*\s*[:.：]", re.I)
FIGURE_TITLE = re.compile(r"^\s*(?:Fig(?:ure)?\.?|图)\s*\d+(?:\.\d+)*\s*[:.：]", re.I)


def rules(mask, minimum, horizontal=True):
    import cv2

    kernel = np.ones((1, minimum) if horizontal else (minimum, 1), np.uint8)
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)


def groups(mask, scale):
    """Match at least three long printed rules with aligned endpoints."""
    import cv2

    line = rules(mask, max(34, int(mask.shape[1] * 0.21)))
    boxes = []
    for x, y, w, h, _ in cv2.connectedComponentsWithStats(line)[2][1:240]:
        if h < max(5, scale * 2.5):
            boxes.append([int(x), int(y), int(x + w), int(y + h)])
    spans = []
    for x, y, r, b in sorted(boxes, key=lambda t: t[1]):
        group = next(
            (
                g
                for g in reversed(spans)
                if max(abs(g[0][0] - x), abs(g[0][2] - r)) < max(4 * scale, (r - x) * 0.025)
                and y - g[-1][3] < mask.shape[0] * 0.28
            ),
            None,
        )
        if group is None:
            spans.append([[x, y, r, b]])
        else:
            group.append([x, y, r, b])
    return [g for g in spans if len(g) >= 3 and g[-1][3] - g[0][1] >= 32 * scale]


def column_boundaries(marks, scale, header):
    # Printed labels can span several subcolumns in the header. Seek gutters
    # that persist through the data, then assign each subcolumn independently.
    body = marks[min(round(header), marks.shape[0] // 3) :]
    active = np.flatnonzero(body.sum(axis=0) > max(2, int(len(body) * 0.022)))
    candidates = [
        (int(n), int((x + y) / 2))
        for x, y, n in zip(active, active[1:], np.diff(active))
        if n >= max(6, 5.8 * scale)
    ]
    if not candidates:
        return []
    selected = []
    for width, center in candidates:
        if selected and center - selected[-1] < max(12, 14 * scale):
            selected[-1] = (selected[-1] + center) // 2
        else:
            selected.append(center)
    return sorted(selected[:23])


def recognize(gray, scale):
    """Get word positions after removing long rules. Use a bounded local OCR pass."""
    from . import scan

    if not scan.enabled() or gray.size > 2_300_000:
        return []
    import cv2

    magnify = 2 if max(gray.shape) < 1460 else 1
    pad = 30
    image = cv2.resize(gray, None, fx=magnify, fy=magnify, interpolation=cv2.INTER_CUBIC)
    image = cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
    rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
    pix = fitz.Pixmap(fitz.csRGB, image.shape[1], image.shape[0], rgb.tobytes(), False)
    dpi = round(72 * scale * magnify)
    pix.set_dpi(dpi, dpi)
    content = pix.pdfocr_tobytes(language="eng", tessdata=str(scan.TESSDATA))
    with fitz.open(stream=content, filetype="pdf") as document:
        tuples = document[0].get_text("words")[:2200]
        return [([float((coord * dpi / 72 - pad) / magnify) for coord in w[:4]], w[4]) for w in tuples]


DIGITS = str.maketrans("0123456789+-−", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻")


def native_words(page, rect, scale, x, y):
    """Preserve superscript digits instead of concatenating powers as integers."""
    flags = fitz.TEXT_PRESERVE_WHITESPACE | fitz.TEXT_PRESERVE_LIGATURES
    words = page.get_text("words", clip=rect)[:2200]
    data = page.get_text("dict", flags=flags, clip=rect)
    raised = {}
    for block in data["blocks"]:
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if not (span["flags"] & 1):
                    continue
                token = span["text"].strip()
                if not re.fullmatch(r"[+\-−]?\d{1,5}", token):
                    continue
                a, b, r, d = span["bbox"]
                raised.setdefault(int((b + d) / 2), []).append(((a + r) / 2, token))
    result = []
    for left, top, right, bottom, text, *_ in words:
        for n in range(int(top), int(bottom) + 1):
            for center, s in raised.get(n, []):
                if left <= center <= right and text.endswith(s):
                    text = text[: -len(s)] + s.translate(DIGITS)
        result.append(([left * scale - x, top * scale - y, right * scale - x, bottom * scale - y], text))
    return result


def rows_of_words(words, columns, width, height, scale):
    """Rebuild visual rows by baseline proximity. Preserve empty cells."""
    if not words or not columns:
        return [], []
    lines = []
    # Approximate the line centre of words using a median character height.
    normal = float(np.median([w[0][3] - w[0][1] for w in words]))
    margin = max(3.1 * scale, min(5.5 * scale, normal * 0.53))
    for box, text in sorted(words, key=lambda w: (w[0][1] + w[0][3], w[0][0])):
        x, y, r, b = box
        if b <= 0 or y >= height or r <= 0 or x >= width or not text.strip():
            continue
        center = (y + b) / 2
        if not lines or center > lines[-1][0] + margin:
            lines.append([center, []])
        col = bisect.bisect_right(columns, (x + r) / 2)
        lines[-1][1].append((col, x, y, r, b, text.strip()))
        lines[-1][0] = float(np.median([(i[2] + i[4]) / 2 for i in lines[-1][1]]))
    values = []
    bounds = []
    for _, words in lines[:160]:
        row = [""] * (len(columns) + 1)
        areas = [None] * len(row)
        # Labels and numbers spanning a gutter belong together. A superscript
        # split from 10 must never appear as a measurement in the next column.
        runs = []
        for col, x, y, r, b, token in sorted(words, key=lambda v: v[1]):
            if runs and x - runs[-1][2] < 4.2 * scale:
                part = runs[-1]
                part[1] = min(part[1], y)
                part[2] = max(part[2], r)
                part[3] = max(part[3], b)
                part[4] += ("" if token[0] in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻" else " ") + token
            else:
                runs.append([x, y, r, b, token])
        for x, y, r, b, token in runs:
            col = bisect.bisect_right(columns, x + min(2 * scale, (r - x) / 2))
            row[col] = (row[col] + " " + token).strip()
            if areas[col] is None:
                areas[col] = [x, y, r, b]
            else:
                left, top, right, bottom = areas[col]
                areas[col] = [min(x, left), min(top, y), max(r, right), max(b, bottom)]
        if any(row):
            values.append(row)
            bounds.append(areas)
    return values, bounds


def grid(page, gray, scale, group, scanned, rows):
    import cv2

    x, y, _, _ = group[0]
    _, _, r, b = group[-1]
    rect = fitz.Rect(x / scale, y / scale, r / scale, b / scale)
    crop = gray[y:b, x:r].copy()
    if not crop.size or crop.size > 2_300_000:
        return None
    ink = (crop < 205).astype("uint8")
    h = rules(ink, max(30, int((r - x) * 0.14)))
    v = rules(ink, max(24, int((b - y) * 0.17)))
    line = cv2.dilate(h | v, np.ones((3, 3), np.uint8)) > 0
    crop[line] = 255
    ink[line] = 0
    cols = column_boundaries(ink, scale, group[1][3] - y)
    if not cols:
        return None
    if not scanned:
        words = native_words(page, rect, scale, x, y)
    else:
        try:
            words = recognize(crop, scale)
        except (RuntimeError, ValueError, AttributeError, TypeError):
            words = []
        if not words:
            words = [
                (
                    [(v * scale) - (x if j % 2 == 0 else y) for j, v in enumerate(json.loads(piece["bbox"]))],
                    piece["text"],
                )
                for piece in rows
                if len(piece["text"]) < 100 and rect.contains(fitz.Rect(json.loads(piece["bbox"])))
            ]
    cells, boxes = rows_of_words(words, cols, r - x, b - y, scale)
    if len(cells) < 3 or sum(sum(bool(v) for v in row) >= 2 for row in cells) < 2:
        return None
    for row in boxes:
        for box in row:
            if box:
                box[:] = [round((q + (x if j % 2 == 0 else y)) / scale, 2) for j, q in enumerate(box)]
    return {
        "bbox": list(rect),
        "rows": cells,
        "cell_boxes": boxes,
        "uncertain_cells": [
            [
                bool(
                    scanned
                    and re.search(r"(?i)(?:\d\s*[·.×x*\-=]\s*10\S|[©°]|[!?]\d|\d[!?]|[a-z]\s*=\s*[^\d])", v)
                )
                for v in row
            ]
            for row in cells
        ],
        "row_count": len(cells),
        "col_count": len(cols) + 1,
        "mode": "ocr_grid" if scanned else "text_grid",
    }


def figures(mask, scale, captions):
    """Locate scan ink directly above a numbered figure caption."""
    output = []
    previous = 0
    for cap in sorted(captions, key=lambda c: c["bbox"][1]):
        x, y, r, b = cap["bbox"]
        floor = int(y * scale) - max(1, round(scale * 2))
        if not FIGURE_TITLE.match(cap["text"]) or floor <= previous:
            previous = max(previous, int(b * scale))
            continue
        # A caption wholly on one side of a page is likely in a single column.
        w = mask.shape[1]
        left, right = 0, w
        if r * scale < w * 0.49:
            right = w // 2
        elif x * scale > w * 0.51:
            left = w // 2
        part = mask[previous:floor, left:right]
        occupied = np.flatnonzero(part.sum(axis=1) > max(3, part.shape[1] * 0.0015))
        if len(occupied) < 20:
            continue
        # Do not split a figure into panels at the short gaps around its legend.
        cuts = [
            k
            for k, j in zip(occupied[1:], np.diff(occupied))
            if j > max(19 * scale, 0.045 * mask.shape[0]) and occupied[-1] - k >= 50 * scale
        ]
        top = int(cuts[-1] if cuts else occupied[0])
        end = int(occupied[-1] + 1)
        cols = np.flatnonzero(part[top:end].sum(axis=0) > 1)
        if (
            len(cols) > 0
            and end - top > 49 * scale
            and cols[-1] - cols[0] > 47 * scale
            and floor - previous - end < 50 * scale
        ):
            output.append(
                {
                    "bbox": [
                        round(float(v) / scale, 2)
                        for v in [left + cols[0], previous + top, left + cols[-1] + 1, previous + end]
                    ],
                    "kind": "scan",
                    "caption_id": cap["id"],
                }
            )
        previous = int(b * scale)
    return output[:12]


def prefer_grid(previous, proposal):
    """Watch for a PDF extractor splitting decimal points off onto their own line.

    A spanning heading can also create a phantom column. Only override the
    shape check if the replacement recovers the lost decimal cells.
    """

    def quality(table):
        vals = [str(s or "").strip() for row in table["rows"] for s in row]
        broken = sum(bool(re.fullmatch(r"[+-]?\d+\s*\n\s*[.,]|\.\s*\n\s*\d+", v)) for v in vals)
        intact = sum(bool(re.fullmatch(r"[+-]?\d+[.,]\d+%?", v)) for v in vals)
        return intact, broken

    old, bad = quality(previous)
    new, broken = quality(proposal)
    if broken > bad:
        return False
    if bad and not broken and new >= old + bad and proposal["row_count"] >= previous["row_count"]:
        return True
    return proposal["row_count"] >= previous["row_count"] and proposal["col_count"] >= previous["col_count"]


def recover(page, rows, captions, scanned, original):
    """Run only when numbered captions or known tables warrant image analysis."""
    scan_fig = scanned and any(FIGURE_TITLE.match(c["text"]) for c in captions)
    want_grid = any(TABLE_TITLE.match(c["text"]) for c in captions) or bool(original)
    if page.rotation or (not scan_fig and not want_grid):
        return [], original
    side = max(page.rect.width, page.rect.height, 1)
    if side > 3100:
        return [], original
    import cv2

    cv2.setNumThreads(1)
    scale = min(2, 1950 / side)
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
    gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    mask = (gray < 214).astype(np.uint8)
    pictures = figures(mask, scale, captions) if scan_fig else []
    tables = list(original)
    if want_grid:
        for group in groups(mask, scale)[:6]:
            proposal = grid(page, gray, scale, group, scanned, rows)
            if not proposal:
                continue
            region = fitz.Rect(proposal["bbox"])
            prev = next(
                (
                    t
                    for t in tables
                    if (fitz.Rect(t["bbox"]) & region).get_area()
                    > 0.64 * min(fitz.Rect(t["bbox"]).get_area(), region.get_area())
                ),
                None,
            )
            if prev:
                if not prefer_grid(prev, proposal):
                    continue
                tables.remove(prev)
            tables.append(proposal)
    return pictures, sorted(tables, key=lambda item: item["bbox"][1])
