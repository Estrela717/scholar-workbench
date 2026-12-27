"""Pure page operations. Each spawned process touches at most one PDF at a time."""

from __future__ import annotations

import json
import re

import pymupdf as fitz

from . import equations, page_layout


def render(filename, page, operation, box=None, rows=None):
    try:
        with fitz.open(filename) as document:
            sheet = document[page - 1]
            if operation == "words":
                if sheet.rotation:
                    return []
                return [
                    [*(round(v, 2) for v in w[:4]), w[4]]
                    for w in sheet.get_text("words")[:3500]
                    if w[4].strip()
                ]
            if operation == "structures":
                return structures(sheet, rows)
            limits = {
                "page": (2400, 1.75, 0, 0),
                "thumbnail": (360, 1, 0, 0),
                "visual": (1850, 5, 4, 4),
                "passage": (1500, 3, 7, 6),
                "region": (1600, 3, 5, 5),
                "formula": (2350, 3, 0, 0),
            }
            side, max_scale, dx, dy = limits[operation]
            clip = sheet.rect
            if box is not None:
                x0, y0, x1, y1 = box
                clip = fitz.Rect(x0 - dx, y0 - dy, x1 + dx, y1 + dy) & sheet.rect
            if clip.is_empty or clip.is_infinite:
                raise ValueError("Invalid crop")
            scale = min(max_scale, side / max(1, clip.width, clip.height))
            pix = sheet.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
            return pix.tobytes("jpeg", jpg_quality=84) if operation == "thumbnail" else pix.tobytes("png")
    except (RuntimeError, TypeError, AttributeError) as err:
        raise ValueError("Page could not be decoded") from err
    finally:
        # Release glyph and image caches between independent requests.
        fitz.TOOLS.store_shrink(65)


def pictures(page, tables):
    """Combine raster objects with connected drawing groups, excluding page-sized scan backgrounds."""
    output = []
    rect = page.rect

    def add(box, kind):
        region = fitz.Rect(box) & rect
        area = region.get_area()
        if (
            not area
            or min(region.width, region.height) < 28
            or area < 0.004 * rect.get_area()
            or area > 0.86 * rect.get_area()
        ):
            return
        if any((fitz.Rect(t["bbox"]) & region).get_area() > area * 0.62 for t in [*output, *tables]):
            return
        output.append({"bbox": list(region), "kind": kind})

    for img in page.get_image_info()[:120]:
        add(img["bbox"], "raster")
    try:
        if len(output) < 18:
            for region in page.cluster_drawings(x_tolerance=6, y_tolerance=6)[:140]:
                add(region, "vector")
    except (ValueError, RuntimeError, AttributeError, TypeError):
        pass
    return output[:18]


def scan_tables(rows):
    """Conservative row reconstruction for image-only pages, kept separate from vector tables."""
    lines = []
    for r in sorted(rows, key=lambda item: json.loads(item["bbox"])[1]):
        box = json.loads(r["bbox"])
        center = (box[1] + box[3]) / 2
        if not lines or center - lines[-1][0] > max(3, (box[3] - box[1]) * 0.6):
            lines.append((center, []))
        lines[-1][1].append((box, r["text"]))
    candidates = []
    band = []

    def finish():
        if len(band) < 3:
            return
        flat = [v for line in band for v in line]
        if sum(bool(re.search(r"\d", t)) for _, t in flat) < 3:
            return
        bbox = fitz.Rect(flat[0][0])
        for box, _ in flat[1:]:
            bbox |= fitz.Rect(box)
        data = [[text for _, text in sorted(row, key=lambda v: v[0][0])] for row in band]
        candidates.append(
            {
                "bbox": list(bbox),
                "rows": data,
                "row_count": len(data),
                "col_count": max(map(len, data)),
                "mode": "ocr_rows",
            }
        )

    for y, row in lines:
        if len(row) >= 2 and all(len(t) < 100 for _, t in row):
            band.append(row)
        else:
            finish()
            band = []
    finish()
    return candidates[:5]


def structures(current, rows):
    tables = []
    warnings = []
    # Captions, references and headings may replace the original OCR kind.
    scan = any(r["kind"] == "ocr" for r in rows) or (bool(rows) and not current.get_text("text").strip())
    try:
        detected = current.find_tables()
        for t in detected.tables[:12]:
            if t.row_count >= 2 and t.col_count >= 2:
                tables.append(
                    {
                        "bbox": list(t.bbox),
                        "rows": t.extract()[:160],
                        "cell_boxes": [
                            [list(box) if box else None for box in row.cells] for row in t.rows[:160]
                        ],
                        "row_count": t.row_count,
                        "col_count": t.col_count,
                        "mode": "vector",
                    }
                )
    except Exception:
        warnings.append("表格自动解析未完成，请查看原图。")
    captions = [
        {"id": r["id"], "text": r["text"], "bbox": json.loads(r["bbox"])}
        for r in rows
        if r["kind"] == "caption"
    ]
    estimates = []
    try:
        estimates, tables = page_layout.recover(current, rows, captions, scan, tables)
    except Exception:
        warnings.append("版面补充分析未完成，可在原页核对图表。")
    if scan:
        if not tables and not estimates:
            tables = scan_tables(rows)
        warnings.append("扫描页按图注、表线及 OCR 位置还原。请复核列对齐、小数点和上下标。")
    if any(t["mode"] == "text_grid" for t in tables):
        warnings.append("按原表间距推断行列。跨列标题与合并单元格须对照原图。")
    # Page-local order is not a paper's printed table number. Match nearby,
    # numbered title lines, preferring a preceding caption in the same column.
    hits = []
    for index, table in enumerate(tables):
        x, y, r, b = table["bbox"]
        table["region_bbox"] = list(fitz.Rect(x - 5, y - 5, r + 5, b + 5) & current.rect)
        for item in captions:
            m = re.match(r"^\s*(?:Table|表)\s*(\d+(?:\.\d+)*)\s*[:.：]", item["text"], re.I)
            if not m:
                continue
            left, top, right, bottom = item["bbox"]
            if min(right, r) - max(left, x) <= 0:
                continue
            if bottom <= y + 4 and y - bottom < 70:
                hits.append((max(0, y - bottom), index, item["id"], m[1]))
            elif top >= b - 3 and top - b < 25:
                hits.append((top - b + 22, index, item["id"], m[1]))
    # A multi-line OCR caption may only cover the first line. Resolve matches
    # across the entire page so a following caption cannot label two tables.
    used = set()
    for _, index, caption_id, number in sorted(hits):
        if "caption_id" in tables[index] or caption_id in used:
            continue
        tables[index].update(caption_id=caption_id, printed_number=number)
        used.add(caption_id)
    figures = estimates or pictures(current, tables)
    formulas = equations.candidates(rows, tables)
    return {
        "figures": figures,
        "tables": tables,
        "formula_candidates": formulas,
        "captions": captions,
        "warnings": warnings,
        "scan": scan,
        "note": "表格、图片和公式均由本页识别。请对照坐标与原图校正。",
    }
