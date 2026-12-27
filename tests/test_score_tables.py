"""Adversarial fixtures use invented papers, scores and page numbers.

Exercise the real PDF reader, paragraph index, agent, citations and HTTP path.
The answer must track the labels, even when their physical order changes.
"""

import hashlib
import json
from copy import deepcopy

import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app import agent, llm, parser, reading, reported_scores, score_tables
from app.config import FILES
from app.db import connect, now
from app.main import app

QUESTION = "只看第 3 页表 5，DeltaNet (large) 的英译法 BLEU 得分是多少？"
TOGETHER = "比较 DeltaNet (large) 的英译法 BLEU，分别列出第 3 页表 5 与同页正文。"


def fixture_pdf(columns, scores, table="5", metric="BLEU", same_page=True):
    doc = fitz.open()
    for j in range(3):
        page = doc.new_page()
        page.insert_text((80, 50), f"Test study of DeltaNet models for translation. Page {j + 1}.")
        if j == 0:
            page.insert_text((80, 100), "Abstract")
            page.insert_text(
                (80, 128), "English-to-French translation with our model achieves a BLEU score of 66.2."
            )
        if j == 1:
            page.insert_text(
                (80, 100), "For English-to-French, the large model achieves a BLEU score of 90.6."
            )

    def write(x, y, t):
        page.insert_text((x, y), t, fontname="tiro", fontsize=10)

    write(92, 110, f"Table {table}: Translation scores with different decoders on newstest2020.")
    for y in (120, 160, 243):
        page.draw_line((90, y), (520, y), width=0.7)
    write(105, 141, "Model")
    write(259, 133, metric)
    write(411, 133, "Cost")
    starts = [224, 304, 384, 464]
    for x, t in zip(starts, columns * 2):
        write(x, 152, t)
    for i, (model, values) in enumerate(
        [
            ("FirstNet", ["57.8", "47.4", "22.9", "18.1"]),
            ("DeltaNet (base)", ["28.9", "23.5", "40.2", "32.9"]),
            ("OtherNet", ["16.4", "46.5", "34.9", "24.6"]),
            ("DeltaNet (large)", [*scores, "83.9", "12.6"]),
        ]
    ):
        write(105, 177 + 18 * i, model)
        for x, t in zip(starts, values):
            if t:
                write(x + 4, 177 + 18 * i, t)
    write(94, 280, "For English-to-German, the large model achieves a BLEU score of 13.7.")
    if same_page:
        write(94, 300, "For English-to-French, the large model achieves a BLEU score of 65.1.")
    binary = doc.tobytes()
    doc.close()
    return binary


@pytest.fixture(scope="module")
def corpus():
    names = []
    for name, headers, values, same_page in [
        ("normal", ["EN-DE", "EN-FR"], ["13.7", "66.2"], True),
        ("swapped", ["EN-FR", "EN-DE"], ["66.2", "13.7"], True),
        ("relabeled", ["EN-FR", "EN-DE"], ["13.7", "66.2"], True),
        ("changed", ["EN-DE", "EN-FR"], ["13.7", "50.4"], True),
        ("badheader", ["EN-FR", "EN-FR"], ["13.7", "66.2"], True),
        ("empty", ["EN-DE", "EN-FR"], ["13.7", ""], True),
        ("otherpage", ["EN-DE", "EN-FR"], ["13.7", "66.2"], False),
    ]:
        identifier = "test-score-" + name
        names.append(identifier)
        data = fixture_pdf(headers, values, same_page=same_page)
        path = FILES / (identifier + ".pdf")
        path.write_bytes(data)
        with connect() as db, fitz.open(path) as doc:
            db.execute(
                "INSERT INTO documents(id,filename,title,sha256,created_at,status,page_count) VALUES(?,?,?,?,?,'ready',3)",
                (identifier, path.name, "DeltaNet", hashlib.sha256(data).hexdigest(), now()),
            )
            order = 0
            for p, page in enumerate(doc, 1):
                for b in parser.page_blocks(page):
                    text = b["text"]
                    kind = "caption" if text.startswith("Table ") else "paragraph"
                    db.execute(
                        "INSERT INTO chunks(doc_id,page,ordinal,text,bbox,kind,heading) VALUES (?,?,?,?,?,?,?)",
                        (
                            identifier,
                            p,
                            order,
                            text,
                            json.dumps(b["bbox"]),
                            kind,
                            "Abstract" if p == 1 else "Results",
                        ),
                    )
                    order += 1
    yield {name.removeprefix("test-score-"): name for name in names}
    with connect() as db:
        for name in names:
            db.execute("DELETE FROM documents WHERE id=?", (name,))
            (FILES / (name + ".pdf")).unlink(missing_ok=True)


def lookup(corpus, name, query=QUESTION):
    return agent.run(query, [corpus[name]], False, owner=None)


@pytest.mark.parametrize(
    "name,expected,column",
    [("normal", "66.2", 3), ("swapped", "66.2", 2), ("relabeled", "13.7", 2), ("changed", "50.4", 3)],
)
def test_paper_changes_column_order_labels_or_numbers(corpus, name, expected, column):
    result = lookup(corpus, name)
    assert result["validated"], result["answer"]
    (cell,) = result["table_evidence"]["cells"]
    assert cell["headers"] == ["BLEU", "EN-FR"] and cell["column"] == column
    assert cell["value"] == expected and cell["name"] == "DeltaNet (large)"
    assert cell["notes"] == [] and expected in result["answer"]
    assert all(s["page"] == 3 and s["doc_id"] == corpus[name] for s in result["sources"])
    text = " ".join(result["sources"][ref - 1]["text"] for ref in cell["refs"])
    assert all(term in text for term in ("BLEU", "EN-FR", expected, "DeltaNet"))
    assert "English-to-" not in text


@pytest.mark.parametrize(
    "paper,query",
    [
        ("empty", QUESTION),
        ("badheader", QUESTION),
        ("normal", QUESTION.replace("表 5", "表 9")),
        ("normal", QUESTION.replace("第 3 页", "第 2 页")),
        ("normal", QUESTION.replace("第 3 页", "第 0 页")),
        ("normal", QUESTION.replace("英译法", "法译英")),
        ("normal", QUESTION.replace("英译法", "英译韩")),
        ("normal", QUESTION.replace("英译法", "")),
        ("normal", QUESTION.replace("large", "huge")),
        ("normal", QUESTION.replace("DeltaNet", "Unknown")),
        ("normal", QUESTION.replace("BLEU", "Accuracy")),
        ("normal", QUESTION.replace("英译法", "WMT 2023 英译法")),
    ],
)
def test_missing_or_unresolvable_scope_never_falls_back_to_other_columns(corpus, paper, query):
    reply = lookup(corpus, paper, query)
    assert reply["mode"] == "insufficient" and not reply["validated"], reply["answer"]
    assert not reply["claims"] and not reply["sources"] and "13.7" not in reply["answer"]


def test_compare_keeps_the_correct_task_page_and_both_readings(corpus):
    r = lookup(corpus, "normal", TOGETHER)
    assert r["validated"], r["answer"]
    (item,) = r["table_evidence"]["cells"]
    assert item["conflict"]
    assert item["value"] == "66.2"
    (n,) = item["notes"]
    assert (n["kind"], n["page"], n["value"]) == ("body", 3, "65.1")
    assert "English-to-French" in n["quote"]
    assert "不一致" in r["answer"] and "13.7" not in r["answer"] and "90.6" not in r["answer"]
    assert {s["page"] for s in r["sources"]} == {3}


def test_no_same_page_paragraph_is_not_filled_from_abstract(corpus):
    result = lookup(corpus, "otherpage", TOGETHER)
    assert result["mode"] == "partial" and not result["validated"]
    assert "66.2" in result["answer"] and "90.6" not in result["answer"]
    assert "正文" in result["answer"] and "不足" in result["answer"]
    assert all(s["page"] == 3 for s in result["sources"])


def test_invented_text_and_model_misreads_cannot_override_a_coordinate(corpus, monkeypatch):
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: json.dumps({"r1": {"value": "13.7"}}))
    r = agent.run(QUESTION, [corpus["normal"]], True, owner=None)
    assert r["audit"]["model_review"]["state"] == "disagrees"
    assert "66.2" in r["answer"] and "13.7" not in r["answer"]
    assert not any(c["status"] == "supported" for c in r["claims"])
    assert "relation" not in reported_scores.review_schema({"r1": {}})["properties"]["r1"]["properties"]


@pytest.mark.parametrize(
    "q,axes",
    [
        ("What BLEU score did DeltaNet (large) obtain on English-to-French, Table 5?", ("EN-FR",)),
        ("表5中 DeltaNet (large) 的 BLEU 英→德和英→法各多少？", ("EN-DE", "EN-FR")),
        ("表 5，DeltaNet (large) EN–FR BLEU?", ("EN-FR",)),
        ("英法翻译，DeltaNet large 的 BLEU 分数？", ("EN-FR",)),
        ("第3页表5，DeltaNet (large) 英文翻译成法文 BLEU", ("EN-FR",)),
    ],
)
def test_direction_aliases(q, axes):
    assert score_tables.parse(q).axes == axes


def test_conflicting_documents_maintain_their_own_citations(corpus):
    papers = [corpus["normal"], corpus["changed"]]
    r = agent.run(QUESTION, papers, False, owner=None)
    assert r["validated"] and [t["value"] for t in r["table_evidence"]["cells"]] == ["66.2", "50.4"]
    for item in r["table_evidence"]["cells"]:
        assert all(r["sources"][i - 1]["doc_id"] == item["doc_id"] for i in item["refs"])
    assert all(c["cited"] for c in r["coverage"])


def test_reject_marked_ocr_or_wrong_value_location(corpus, monkeypatch):
    t = deepcopy(reading.structures(corpus["normal"], 3))
    g = t["tables"][0]
    g["uncertain_cells"] = [[False] * len(r) for r in g["rows"]]
    g["uncertain_cells"][-1][2] = True
    monkeypatch.setattr(reading, "structures", lambda *a: t)
    for issue in ("marked", "wrong_col", "unanchored"):
        if issue == "wrong_col":
            g["uncertain_cells"][-1][2] = False
            g["cell_boxes"][-1][2] = g["cell_boxes"][-1][1]
        if issue == "unanchored":
            g["cell_boxes"][-1][2] = [306, 220, 319, 238]
            g["rows"][-1][2] = "93.8"
        r = lookup(corpus, "normal")
        assert r["mode"] == "insufficient", issue


def test_record_reopens_in_the_same_session_and_reports_abstention(corpus, monkeypatch):
    def down(*a, **kw):
        raise llm.ModelUnavailable("offline")

    monkeypatch.setattr(llm, "generate", down)
    with TestClient(app) as client:
        params = {"query": TOGETHER, "doc_ids": [corpus["normal"]], "agent": True}
        headers = {"x-research-space": "4" * 32}
        r = client.post("/api/ask/stream", json=params, headers=headers)
        assert r.status_code == 200
        events = [json.loads(x) for x in r.text.splitlines() if x.strip()]
        result = events[-1]["result"]
        assert events[-1]["type"] == "result" and result["table_evidence"]["cells"][0]["conflict"]
        assert "13.7" not in "".join(x["text"] for x in events if x["type"] == "delta")
        assert result["model"] is None and result["audit"]["model_review"]["state"] == "unavailable"
        url = "/api/runs/" + result["run_id"]
        reopened = client.get(url, headers=headers).json()
        assert reopened["table_evidence"] == result["table_evidence"]
        assert client.get(url, headers={"x-research-space": "5" * 32}).status_code == 404
        assert client.delete(url, headers=headers).is_success


@pytest.mark.parametrize(
    "question,source,value,page",
    [
        ("那只看第 3 页正文呢？", "body", "65.1", 3),
        ("那只看第二页正文呢？", "body", "90.6", 2),
        ("那摘要呢？", "abstract", "66.2", 1),
    ],
)
def test_followup_switches_to_one_source_without_importing_other_values(
    corpus, question, source, value, page
):
    owner = "score-followup"
    try:
        a = agent.run(QUESTION, [corpus["normal"]], False, owner=owner)
        b = agent.run(question, [corpus["normal"]], False, owner=owner, parent=a["run_id"])
        assert b["mode"] == "text_evidence" and b["validated"], b["answer"]
        assert b["table_evidence"]["cells"] == []
        assert len(b["sources"]) == 1 and b["sources"][0]["page"] == page
        assert b["claims"][0]["extraction"] == source
        assert value in b["claims"][0]["quote"] and value in b["answer"]
        assert all(v not in b["answer"] for v in {"65.1", "66.2", "90.6", "13.7"} - {value})
        if source == "abstract":
            assert "未注明" in b["answer"]
    finally:
        with connect() as db:
            db.execute("DELETE FROM research_runs WHERE owner=?", (owner,))


@pytest.mark.parametrize(
    "query",
    [
        QUESTION.replace("第 3 页表 5", "第三页表五"),
        QUESTION.replace("第 3 页表 5", "第３页表５"),
        QUESTION.replace("BLEU 得分", "分数"),
        "Table 5, page 3: what BLEU score did DeltaNet (large) have on English-to-French?",
    ],
)
def test_label_synonyms_and_scopes(corpus, query):
    result = lookup(corpus, "normal", query)
    assert result["validated"] and "66.2" in result["answer"], result["answer"]
    assert all(s["page"] == 3 for s in result["sources"])


@pytest.mark.parametrize(
    "query",
    [
        QUESTION.replace("表 5", "表 5 和表 9"),
        QUESTION.replace("第 3 页", "第 3 页和第 4 页"),
        QUESTION.replace("BLEU", "BLEU 与 Accuracy"),
    ],
)
def test_multi_scope_requests_require_disambiguation(corpus, query):
    result = lookup(corpus, "normal", query)
    assert result["mode"] == "insufficient" and not result["claims"]


def test_normal_explanations_still_use_the_main_qa_workflow():
    for q in ("请解释英译法 BLEU 的定义", "表 2 的 BLEU 是如何计算的？", "论文使用了什么 BLEU 评估方法？"):
        assert score_tables.parse(q) is None


@pytest.mark.parametrize("target", ["value", "heading"])
def test_neighboring_text_inside_the_same_block_is_not_a_cell_match(corpus, monkeypatch, target):
    data = deepcopy(reading.structures(corpus["normal"], 3))
    g = data["tables"][0]
    if target == "value":
        # This number does exist on the same PDF row and in the same indexed paragraph.
        g["rows"][-1][2] = g["rows"][-1][1]
    else:
        h = next(row for row in g["rows"] if "EN-FR" in row)
        h[1], h[2] = h[2], h[1]
    monkeypatch.setattr(reading, "structures", lambda *a: data)
    r = lookup(corpus, "normal")
    assert r["mode"] == "insufficient" and not r["sources"], r["answer"]


def test_reviewer_receives_all_labeled_fields_without_preselecting_a_value(corpus, monkeypatch):
    def inspect(system, prompt, **kwargs):
        rec = json.loads(prompt)["entries"]["r1"]
        assert "sentence1" not in rec and "value" not in rec
        assert rec["fields"] == [
            {"position": 2, "field": ["BLEU", "EN-FR"], "content": "66.2"},
            {"position": 3, "field": ["BLEU", "EN-DE"], "content": "13.7"},
            {"position": 4, "field": ["Cost", "EN-FR"], "content": "83.9"},
            {"position": 5, "field": ["Cost", "EN-DE"], "content": "12.6"},
        ]
        return json.dumps({"r1": {"value": "66.2"}})

    monkeypatch.setattr(llm, "generate", inspect)
    r = agent.run(QUESTION, [corpus["swapped"]], True, owner=None)
    assert r["audit"]["model_review"]["state"] == "agrees"
    assert "review_fields" not in r["table_evidence"]["cells"][0]


def test_transcribe_body_and_table_separately_before_comparison(corpus, monkeypatch):
    def inspect(system, prompt, **kwargs):
        rec = json.loads(prompt)["entries"]["r1"]
        assert "65.1" in rec["sentence1"] and "relation" not in rec
        return json.dumps({"r1": {"value": "66.2", "body1": "66.2"}})

    monkeypatch.setattr(llm, "generate", inspect)
    r = agent.run(TOGETHER, [corpus["normal"]], True, owner=None)
    review = r["audit"]["model_review"]
    assert review["state"] == "disagrees" and review["checks"] == [{"value_match": True, "body_match": False}]
    assert "65.1" in r["answer"] and "66.2" in r["answer"] and "不一致" in r["answer"]


def test_model_context_is_separate_per_file(corpus, monkeypatch):
    observed = []

    def inspect(system, prompt, **kwargs):
        entries = json.loads(prompt)["entries"]
        assert len(entries) == 1
        value = entries["r1"]["fields"][1]["content"]
        observed.append(value)
        assert 0 < kwargs["timeout"] <= 18
        return json.dumps({"r1": {"value": value}})

    monkeypatch.setattr(llm, "generate", inspect)
    docs = [corpus["normal"], corpus["changed"]]
    r = agent.run(QUESTION, docs, True, owner=None)
    assert observed == ["66.2", "50.4"]
    assert r["audit"]["passes"] == 2
    assert r["audit"]["model_review"]["state"] == "agrees"
