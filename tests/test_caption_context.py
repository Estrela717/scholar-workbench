from app import visual

ROWS = [
    {"doc_id": "a", "text": "Table 4.1: Scores on an unrelated evaluation."},
    {"doc_id": "a", "text": "Figure 4.10: A different model in the same section."},
    {"doc_id": "a", "text": "Figure 4.1: Performance of our model as training progresses."},
    {"doc_id": "a", "text": "As shown in Fig. 4.1, the spatial error decreases."},
    {"doc_id": "a", "text": "Equation (4.1) defines a diagonal matrix."},
]


def test_disambiguates_numbered_objects_and_preserves_original_citation_ids():
    text, ids = visual.caption_context("图4.1的变化趋势？", ROWS)
    assert ids == [3, 4]
    assert "[3] Figure" in text and "spatial error" in text and "different model" not in text


def test_fallback_when_context_ambiguous_or_incomplete():
    assert visual.caption_context("图4.1和图4.10对比", ROWS) is None
    assert visual.caption_context("图4.1", ROWS[:3]) is None
    assert visual.caption_context("图4.1", ROWS[:3] + [{**ROWS[3], "doc_id": "b"}]) is None
    assert visual.caption_context("表4.1", ROWS) is None
    assert visual.caption_context("figure 4.1", ROWS[3:]) is None


def test_respects_named_panel_instead_of_just_the_figure_number():
    rows = [
        {
            "doc_id": "x",
            "text": "Figure 2: (left) Sensor response curves. (right) Calibration error distributions.",
        },
        {
            "doc_id": "x",
            "text": "The left-hand sensor response increases over time (Fig. 2).",
            "heading": "Sensor response",
        },
        {
            "doc_id": "x",
            "text": "The calibration error distributions (Figure 2) are skewed.",
            "heading": "Calibration",
        },
    ]
    prompt, ids = visual.caption_context("图 2 的左半部分", rows)
    assert ids == [1, 2] and "Calibration" not in prompt
    prompt, ids = visual.caption_context("Right side of Figure 2", rows)
    assert ids == [1, 3] and "Sensor" not in prompt
    assert visual.caption_context("图2的左图和右图", rows)[1] == [1, 2, 3]
