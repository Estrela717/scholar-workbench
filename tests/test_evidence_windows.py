"""Synthetic regression cases for supplementary retrieval. No public demo papers are required."""

import pytest

from app import agent, db, grounding
from app import evidence_windows as windows
from app.retrieval import FIELDS, source


@pytest.mark.parametrize(
    "question,expected",
    [
        ("问答对的标注者如何收集问题？", "collection"),
        ("How was the corpus constructed?", "collection"),
        ("What aspects did the authors use for evaluation?", "dimensions"),
        ("子层的归一化在哪个位置？", "normalization"),
        ("Where does normalization occur in the attention layer?", "normalization"),
        ("How many examples are there?", None),
        ("如何构建模型？", None),
        ("问答对如何收集？只看摘要", None),
        ("问答对如何收集？只限第二章", None),
        ("How did annotators collect questions on page 4?", None),
        ("只根据第 5 页的内容，问答对如何收集？", None),
        ("Which dimensions are evaluated in Section 3?", None),
    ],
)
def test_avoid_overriding_restricted_scope(question, expected):
    assert windows.intent(question) == expected


@pytest.fixture
def article():
    db.init_db()
    key = "survey-procedures"
    note = "2 Glossary for the supplementary survey"
    chunks = [
        (
            1,
            "Abstract",
            "paragraph",
            "Systems must extract spans and report the confidence of the prediction.",
        ),
        (1, "Introduction", "paragraph", "We publish FieldQA 4.2, a revision of our existing data."),
        (1, "Introduction", "paragraph", "The appendix,2 includes full instructions for all our anno-"),
        (1, note, "heading", note),
        (1, note, "paragraph", "751"),
        (1, note, "paragraph", "Proceedings of the Symposium, 1992."),
        (
            2,
            note,
            "paragraph",
            "tators in more than one language, using examples from many different fields.",
        ),
        (
            2,
            "Related work",
            "paragraph",
            "We collected other datasets. Workers were asked to label examples.",
        ),
        (
            2,
            "2 Dataset construction",
            "paragraph",
            "We instructed workers to write new questions for each passage.",
        ),
        (3, "3 Evaluation", "paragraph", "We evaluate three criteria: specificity, novelty and clarity."),
        (4, "4 Analysis", "paragraph", "We normalize the inputs to all attention sublayers."),
    ]
    with db.connect() as c:
        c.execute(
            "INSERT INTO documents(id,filename,title,sha256,created_at,status,page_count)"
            " VALUES(?,?,?,?,?,'ready',4)",
            (key, "survey.pdf", "Survey methods", "revision-one", db.now()),
        )
        for n, (page, heading, kind, body) in enumerate(chunks):
            c.execute(
                "INSERT INTO chunks(doc_id,page,ordinal,heading,kind,text,bbox) VALUES(?,?,?,?,?,?,?)",
                (key, page, n, heading, kind, body, "[10,12,15,20]"),
            )
        items = [source(r) for r in c.execute(FIELDS + " WHERE c.doc_id=? ORDER BY c.ordinal", (key,))]
    try:
        yield items
    finally:
        with db.connect() as c:
            c.execute("DELETE FROM documents WHERE id=?", (key,))


QUESTION = "FieldQA 4.2 如何收集问题？系统需要什么能力？"


def test_recall_methods_and_requirements_without_rewriting(article):
    initial = article[1:3]
    rows, probes = windows.extend(QUESTION, [article[0]["doc_id"]], initial)
    assert [r["ordinal"] for r in rows] == [8, 0, 6, 1, 2]
    assert all(r["text"] == article[r["ordinal"]]["text"] for r in rows)
    assert all(r["page"] == article[r["ordinal"]]["page"] for r in rows)
    assert [s["ordinal"] for s in initial] == [1, 2]
    checks = windows.describe_checks(probes, rows)
    assert checks == [
        {"kind": "collection", "ref": 1},
        {"kind": "requirement", "ref": 2},
        {"kind": "continuation", "ref": 3, "from_ref": 5},
    ]
    assert windows.describe_checks(probes, rows[:4]) == checks[:2]
    labels = windows.version_mentions(QUESTION, rows)
    assert labels == {"FieldQA 4.2": [4]}
    assert "FieldQA 4.2 版本标记见 [4]" in windows.hint(QUESTION, checks, labels)
    # A location for the name must not automatically validate an uncited number.
    assert grounding.quantity_gaps("FieldQA 4.2 收集问题 [1]", [rows[0]]) == ["4.2"]


@pytest.mark.parametrize("q,pos", [("用什么维度评估？", 9), ("子层的归一化在哪里？", 10)])
def test_promote_existing_once(article, q, pos):
    given = [article[1], {**article[pos], "signals": {"rank": 5}}]
    found, checks = windows.extend(q, [article[0]["doc_id"]], given)
    assert [r["id"] for r in found] == [article[pos]["id"], article[1]["id"]]
    assert found[0]["signals"]["rank"] == 5
    assert len(checks) == 1


def test_no_cross_paper_no_version_drift_or_missing_ids(article):
    key = article[0]["doc_id"]
    for scope, change in [
        ([], {}),
        (["different"], {}),
        ([key], {"sha256": "revised"}),
        ([key], {"id": None}),
    ]:
        hits = [{**article[2], **change}]
        assert windows.extend(QUESTION, scope, hits) == (hits, [])
    assert windows.version_mentions("FieldQA 4.20 如何收集问题？", article) == {"FieldQA 4.20": []}
    assert windows.version_mentions("FieldQA 4.2 与 FieldQA 2.0 如何构建问题？", article) == {
        "FieldQA 4.2": [2],
        "FieldQA 2.0": [],
    }
    assert windows.version_mentions("BLEU 3.5 得分是多少？", [{"text": "BLEU"}]) == {}


def test_version_spelling_does_not_relax_the_number(article):
    assert windows.version_mentions("fieldqa v4.2", article) == {"fieldqa v4.2": [2]}
    assert windows.version_mentions("fieldqa-4.7", article) == {"fieldqa-4.7": []}
    assert not windows.version_mentions("using 2.5 million examples", [{"text": "using examples"}])
    assert windows.version_mentions("CQA 4.2", [{"text": "CQA 4.2.1"}]) == {"CQA 4.2": []}


@pytest.mark.parametrize(
    "ord,field,value",
    [
        (3, "text", "2 Methods"),
        (3, "kind", "caption"),
        (4, "text", "A different body paragraph."),
        (5, "text", "752"),
        (6, "page", 3),
        (6, "heading", "3 Results"),
        (6, "text", "New section and more than thirty-five characters."),
    ],
)
def test_never_skip_unrelated_content(article, ord, field, value):
    with db.connect() as c:
        c.execute(f"UPDATE chunks SET {field}=? WHERE id=?", (value, article[ord]["id"]))
        assert windows.page_tail(c, article[2]) is None


def test_unverified_version_blocks_generation(monkeypatch, article):
    monkeypatch.setattr(agent, "evidence_text", lambda *a: (article[1:3], "keyword", {}))
    monkeypatch.setattr(agent, "generate_part", lambda *a: pytest.fail("unsupported version"))
    r = agent.run(QUESTION.replace("4.2", "4.7"), [article[1]["doc_id"]], agent=True, owner=None)
    assert r["mode"] == "insufficient" and r["audit"]["passes"] == 0
    assert r["audit"]["version_mentions"] == {"FieldQA 4.7": []}
