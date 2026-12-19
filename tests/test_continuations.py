"""A page break may split an explanation. The original page anchors must survive."""

import pytest

from app import crossread, focus, grounding
from app.db import connect, now
from app.retrieval import FIELDS, source


def split():
    a = {
        "doc_id": "two-leaf",
        "sha256": "same",
        "page": 7,
        "ordinal": 33,
        "kind": "paragraph",
        "heading": "Method",
        "text": "We compare the estimates with the original survey, evaluating the same",
    }
    b = {**a, "page": 8, "ordinal": 34, "text": "subset of respondents selected for both evaluations."}
    return a, b


@pytest.mark.parametrize(
    "change",
    [
        {"doc_id": "other"},
        {"page": 9},
        {"sha256": "new-version"},
        {"kind": "reference"},
        {"ordinal": 50},
        {"heading": "New section"},
        {"text": "We use a different survey for the final report."},
    ],
)
def test_split_respects_pages_and_file_identity(change):
    a, b = split()
    assert crossread.likely_split(a, b)
    assert not crossread.likely_split(a, {**b, **change})
    assert not crossread.likely_split({**a, "text": a["text"] + "."}, b)


def test_chinese_sentence_across_pages():
    a, b = split()
    a["text"] = "研究人员再次检查了每一年的图表和数字，为了比较相同限定条件下两种调查的差异，"
    b["text"] = "他们在两组资料中使用逐年匹配的方法筛选符合条件的对象，尽量减少年龄差异。"
    assert crossread.likely_split(a, b)
    assert not crossread.likely_split({**a, "text": a["text"].rstrip("，") + "。"}, b)


@pytest.fixture
def pair():
    a, b = split()
    key = a["doc_id"]
    with connect() as db:
        db.execute(
            "INSERT INTO documents(id,filename,title,sha256,created_at,status,page_count) "
            "VALUES(?,?,?,?,?,'ready',10)",
            (key, "two-leaf.pdf", "Cohorts", a["sha256"], now()),
        )
        for entry in (a, b):
            db.execute(
                "INSERT INTO chunks(doc_id,page,ordinal,text,bbox,heading,kind) VALUES(?,?,?,?,?,?,?)",
                (
                    key,
                    entry["page"],
                    entry["ordinal"],
                    entry["text"],
                    "[1,2,3,4]",
                    entry["heading"],
                    entry["kind"],
                ),
            )
        items = [source(row) for row in db.execute(FIELDS + " WHERE c.doc_id=? ORDER BY c.ordinal", (key,))]
    try:
        yield items
    finally:
        with connect() as db:
            db.execute("DELETE FROM documents WHERE id=?", (key,))


@pytest.mark.parametrize("hit,links", [(0, [[1, 2]]), (1, [[2, 1]])])
def test_forward_reverse_retain_original_ids(pair, hit, links):
    current = [pair[hit]]
    assert crossread.expand_page_breaks(current) == links
    assert current[0] == pair[hit]
    assert current[1]["id"] == pair[1 - hit]["id"] and current[1]["signals"]["page_neighbor"] == 1
    assert crossread.expand_page_breaks(current) == []
    assert len(current) == 2
    prompt, refs, body = focus.paper_prompt("比较两次实验的样本", [1, 2], current)
    assert "跨页接续" in prompt and refs == [1, 2]
    assert all(x["text"] in body for x in pair)


def test_budget_and_revision_guard(pair):
    assert crossread.expand_page_breaks([pair[0]], budget=4) == []
    assert crossread.expand_page_breaks([{**pair[1], "sha256": "edited"}]) == []


def test_missing_field_only_reported_once():
    src = [{"kind": "paragraph", "text": "We train the model on contiguous sequences of 128 tokens."}]
    claims = grounding.inspect_claims("LN 位置证据不足。", src)
    answer = crossread.preserve_measurements("LN 位置、参数量、序列长度", [1], src, claims)
    assert len([r for r in answer if "归一化" in r["claim"]]) == 1
