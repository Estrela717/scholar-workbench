"""Checks for geometric recovery independent of any downloaded benchmark paper."""

import json

import numpy as np

from app import equations, page_layout


def block(idx, text, box, kind="paragraph"):
    return dict(id=idx, text=text, bbox=json.dumps(box), kind=kind)


def test_fragmented_fraction_keeps_right_factor_but_not_adjacent_column():
    rows = [
        block(1, "h(q) = softmax(x", [120, 70, 239, 88]),
        block(2, "√d", [217, 80, 240, 99]),
        block(3, ")W", [243, 78, 250, 89]),
        block(4, "(4)", [300, 78, 320, 89]),
        block(5, "y = z", [375, 80, 427, 92]),
        block(6, "Another sentence about a denominator", [100, 107, 460, 123]),
    ]
    pieces = equations.candidates(rows, [])
    assert len(pieces) == 2
    p = pieces[0]
    assert p["id"] == 1 and set(p["fragments"]) == {1, 2, 3}
    assert p["bbox"] == [120, 70, 250, 99] and p["crop"][3] < 107


def test_neighbor_equations_and_prose():
    rows = [
        block(1, "a(x) = sin(y)", [95, 100, 205, 112]),
        block(2, "b(x) = cos(y)", [95, 115, 205, 128]),
        block(3, "The numbers are equal when a = b and the following is true.", [15, 140, 370, 166]),
        block(4, "a@b = c", [40, 168, 208, 192]),
        block(5, "=", [90, 201, 94, 210]),
        block(6, "x=y", [60, 244, 110, 254], "reference"),
        block(7, "z=3", [100, 279, 150, 290]),
    ]
    items = equations.candidates(rows, [{"bbox": [0, 270, 305, 300]}])
    assert [p["id"] for p in items] == [1, 2]
    assert items[0]["crop"][3] <= items[1]["crop"][1]


def test_ruling_lines_not_just_repeated_text():
    ink = np.zeros((380, 600), dtype=np.uint8)
    ink[25:26, 45:432] = 1
    ink[70:72, 44:431] = 1
    ink[148:149, 44:431] = 1
    ink[175:180, 116:187] = 1
    assert len(page_layout.groups(ink, 1)) == 1
    assert not page_layout.groups(np.zeros_like(ink), 1)
    ink[:, :] = 0
    for y in [25, 45, 67, 91]:
        for x in [22, 120, 250]:
            ink[y : y + 6, x : x + 50] = 1
    assert len(page_layout.column_boundaries(ink, 1, 20)) == 2


def test_empty_cells_and_superscripts_not_new_columns():
    words = [
        ([0, 0, 14, 10], "X"),
        ([30, 0, 45, 10], "Y"),
        ([70, 0, 85, 10], "Z"),
        ([0, 12, 10, 20], "1"),
        ([70, 12, 85, 20], "4.5"),
        ([0, 26, 10, 34], "2"),
        ([42, 26, 54, 34], "1.5"),
        ([56, 26, 60, 34], "×"),
        ([62, 26, 76, 34], "10²⁰"),
    ]
    vals, boxes = page_layout.rows_of_words(words, [24, 65], 90, 50, 1)
    assert vals == [["X", "Y", "Z"], ["1", "", "4.5"], ["2", "1.5 × 10²⁰", ""]]
    assert boxes[1][1] is None and boxes[2][1] == [42, 26, 76, 34]


def test_place_scanned_figure_on_page():
    mask = np.zeros((400, 600), dtype=np.uint8)
    mask[18:77, 320:490] = 1
    mask[20:71, 112:204] = 1
    data = page_layout.figures(mask, 1, [dict(id=1, text="Figure 7: diagram", bbox=[312, 87, 494, 112])])
    assert data == [dict(bbox=[320.0, 18.0, 490.0, 77.0], kind="scan", caption_id=1)]
