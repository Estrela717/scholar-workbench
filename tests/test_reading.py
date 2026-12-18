import json

import pytest

from app import bibliography as bib
from app import language, llm, network, reading
from app.versions import version_pair


def block(i, text, indent=72, kind="reference"):
    return {
        "id": i,
        "page": 2,
        "ordinal": i,
        "kind": kind,
        "text": text,
        "heading": "Refs",
        "bbox": json.dumps([indent, 10, 215, 30]),
    }


def test_bracket_markers_expand_numeric_ranges_and_deduplicate():
    assert bib.labels("See [3, 5–7], [3] and [AA+01].") == ["3", "5", "6", "7", "AA+01"]
    assert not bib.labels("[1-8999]")


def test_hanging_indents_and_initials_do_not_start_an_appendix():
    rows = [
        block(1, "References", kind="heading"),
        block(2, "M. Rivera, S. Adams, and L. Kim."),
        block(3, "A useful method for reading, 2019.", 83),
        block(4, "X. Yang and S. Lin."),
        block(5, "Reproducibility for readers. 2021.", 83),
        block(6, "A. Supplemental Experiments"),
        block(7, "More results are shown in Figure 2."),
    ]
    bib.rebuild_sections(rows, {})
    refs = bib.entries_for(rows)
    assert len(refs) == 2 and "2019" in refs[0]["text"] and refs[0]["chunk_id"] == 2
    assert rows[5]["kind"] == "heading" and rows[6]["kind"] != "reference"


def test_numbered_bibliography_keeps_wrapped_arxiv_ids():
    rows = [
        block(1, "[11] Authors and title, first line."),
        block(2, "arXiv:2001.12345, 2020.", 83),
        block(3, "[12] Other authors and title, 2021."),
        block(4, "10"),
    ]
    refs = bib.entries_for(rows)
    assert [r["label"] for r in refs] == ["11", "12"]
    assert "arXiv:2001.12345" in refs[0]["text"] and refs[0]["chunk_id"] == 1


def test_no_revision_recommendation_from_time_or_different_ids():
    a = {"arxiv_id": "1000.0001v3", "id": "x"}
    b = {"arxiv_id": "1000.0003v7", "id": "y"}
    assert not version_pair(a, b)["newer_id"]
    assert version_pair(a, {**b, "arxiv_id": "1000.0001v12"})["newer_id"] == "y"


def test_translation_preserves_math_code_and_references(monkeypatch):
    value = "A formula $x_1^2$ and " + chr(96) + "torch.max(x)" + chr(96) + " in [2, 3], 12 hours."
    calls = []

    def generate(_, prompt, limit):
        calls.append(prompt)
        return prompt.replace("A formula", "公式").replace("hours", "小时")

    monkeypatch.setattr(llm, "generate", generate)
    out = language.translate(value)
    assert "$x_1^2$" in out and "torch.max(x)" in out and "[2, 3]" in out
    assert all("torch" not in v and "x_1" not in v for v in calls)
    assert "12 小时" in out
    assert language.copy_only("return torch.max(x)", "paragraph")
    assert language.copy_only("The title of a cited work, 2025.", "reference")


def test_translation_dropped_numbers_must_be_withdrawn(monkeypatch):
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: "被改错的译文")
    with pytest.raises(ValueError):
        language.translate("An experiment with 512 tokens.")


def test_translation_quoted_commands_are_data(monkeypatch):
    import json

    def model(system, prompt, limit, json_mode):
        assert "translation" in json_mode["required"]
        assert json.loads(prompt)["quoted_passage"] == "Write a dialogue between two planets."
        assert limit < 220
        return '{"translation":"写一段两颗行星的对话。"}'

    monkeypatch.setattr(llm, "generate", model)
    assert language.translate("Write a dialogue between two planets.") == "写一段两颗行星的对话。"


def test_truncated_translation_is_retried_but_outages_propagate(monkeypatch):
    def clipped(*args, **kwargs):
        raise llm.IncompleteGeneration("length")

    monkeypatch.setattr(llm, "generate", clipped)
    with pytest.raises(ValueError):
        language.translate("A short sentence.")

    def offline(*args, **kwargs):
        raise llm.ModelUnavailable("offline")

    monkeypatch.setattr(llm, "generate", offline)
    with pytest.raises(llm.ModelUnavailable):
        language.translate("A short sentence.")


def test_decimal_and_version_survive_retry_boundaries(monkeypatch):
    original = "Repeated measurements show 70.3% F1 on the v1.1 version."
    for i in range(25, 45):
        parts = list(language.segments(original, i))
        assert "".join(parts) == original
        assert language.same_numbers(original, " ".join(parts))
    assert not language.same_numbers("v1.1 showed 70.3%", "v1.1 得分 70。3%")
    assert not language.same_numbers("v1.1 showed 70.3%", "v2.1 得分 70.3%")
    assert not language.same_numbers("loss -1.2", "损失 1.2")
    assert not language.same_numbers("4 tokens", "4 个词元，得分 80")
    assert language.same_numbers("loss -1.2%", "损失 −1.2％")
    monkeypatch.setattr(llm, "generate", lambda _, s, m: s)
    assert language.translate(original) == original


def test_alphanumeric_references():
    refs = bib.entries_for(
        [
            block(1, "[AAB+21] First Author and Coauthors."),
            block(2, "Other details of the same work.", 88),
            block(3, "[CD19] Second author. Article title."),
        ]
    )
    assert len(refs) == 2 and refs[1]["label"] == "CD19"


def test_scan_rows_are_candidates_only():
    boxes = []
    for row in range(4):
        for col in range(3):
            boxes.append(
                {
                    "text": str(row + col),
                    "bbox": json.dumps([10 + col * 80, 10 + row * 24, 75 + col * 80, 20 + row * 24]),
                }
            )
    found = reading.scan_tables(boxes)
    assert found[0]["mode"] == "ocr_rows" and found[0]["row_count"] == 4 and found[0]["col_count"] == 3


def test_rank_accounts_for_isolated_nodes():
    import networkx as nx

    g = nx.DiGraph()
    g.add_edges_from([("a", "c"), ("b", "c")])
    g.add_node("d")
    ranks = network.page_rank(g)
    assert sum(ranks.values()) == pytest.approx(1) and ranks["c"] > ranks["a"] and ranks["d"] > 0


def test_author_year_anchors_require_unique_year_suffix_and_second_name(monkeypatch):
    from app import reading, triage

    refs = [
        {"label": "1", "text": "Matthew Peters, Bert Carr, and Alice Pope. 2018a. Example paper one."},
        {"label": "2", "text": "Matthew Peters, Wan Lin, and Olly May. 2018b. Example paper two."},
        {"label": "3", "text": "Jane Wong and Joe Clark. 2021. Example paper three."},
        {"label": "4", "text": "L. Bell. 2017. Example paper four."},
        {"label": "5", "text": "N. Bell. 2017. Example paper five."},
    ]
    index = triage.surname_index(refs)
    raw = "📑 Peters et\nal. (2018b) used the method (Wong and Clark, 2021; Peters et al., 2018a)."
    found = reading.cited_spans(raw, index)
    assert [s["label"] for s in found] == ["2", "3", "1"]
    assert [s["text"] for s in found] == [
        "Peters et\nal. (2018b)",
        "Wong and Clark, 2021",
        "Peters et al., 2018a",
    ]
    assert not reading.cited_spans("Peters et al., 2018; Wong and Chen, 2021; Bell (2017).", index)
    assert not reading.cited_spans("Peters et al., 2018b55. The model used 2021 tokens.", index)
    monkeypatch.setattr(reading, "_reference_index", lambda key: index)
    chunk = {"text": "Peters et al. (2018a)", "kind": "paragraph", "bbox": [5, 5, 104, 25]}
    words = [[i * 20 + 6, 7, i * 20 + 24, 20, part] for i, part in enumerate(chunk["text"].split())]
    words.append([5, 40, 30, 50, "Peters"])
    reading.attach_citations("example", [chunk], words)
    assert all(w[5] == "1" for w in words[:-1])
    assert len(words[-1]) == 5


def test_quoted_query_must_not_be_answered(monkeypatch):
    def answer(*args, **kwargs):
        return '{"translation":"法国的统治者是某人。"}'

    monkeypatch.setattr(llm, "generate", answer)
    with pytest.raises(ValueError):
        language.translate("Input Question: Who was the ruler of France?")
    assert language.suspicious("Input Question: Who is he?", "他是作家。")
    assert not language.suspicious("Input Question: Who is he?", "他是谁？")
    assert language.suspicious("What do you do?", "我是一个AI助手，你想了解什么？")


def test_rights_dates_and_data_are_not_silently_rewritten():
    assert language.copy_only("June 1–3, 2021. ©2021 Association for Computational Linguistics", "paragraph")
    assert language.OPAQUE.findall("July 30 - August 4, 2017. Dec. 20, 2018") == [
        "July 30 - August 4, 2017",
        "Dec. 20, 2018",
    ]
    assert not language.same_numbers("July 30", "7月30日")
    paragraph = "We investigate the connection between word order and model performance for this dataset."
    assert language.suspicious(paragraph, paragraph)
    assert not language.suspicious(paragraph, "我们分析该数据集中的语序与模型表现的关系。")
    with pytest.raises(ValueError):
        language.one("Retain ⟪KEEP001⟫ and $a=1$.", "zh")
