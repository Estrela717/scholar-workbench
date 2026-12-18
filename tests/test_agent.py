import json

import pytest
from fastapi.testclient import TestClient

from app import agent, grounding, llm, streaming
from app.db import connect, now
from app.main import app
from app.retrieval import retrieve

client = TestClient(app)
A = "a" * 32
B = "b" * 32
DOC = "scoped-paper"


@pytest.fixture(scope="module", autouse=True)
def paper():
    with connect() as db:
        db.execute(
            "INSERT INTO documents(id,filename,title,sha256,created_at,status,page_count) "
            "VALUES(?,?,?,?,?,'ready',2)",
            (DOC, "sample.pdf", "Long context", "test-scoped", now()),
        )
        for idx, text in enumerate(
            [
                "In the final evaluation we used 16 GPUs and trained for 48 hours.",
                "The preliminary experiment used 2 GPUs and ran for 30 minutes.",
            ]
        ):
            db.execute(
                "INSERT INTO chunks(doc_id,page,ordinal,text,bbox) VALUES(?,?,?,?,?)",
                (DOC, idx + 1, idx, text, "[1,2,3,4]"),
            )
    yield
    with connect() as db:
        db.execute("DELETE FROM documents WHERE id=?", (DOC,))


def test_same_number_different_source():
    p = [{"text": "The hardware included 8 GPUs."}, {"text": "Training lasted 21 days."}]
    cases = grounding.inspect_claims(
        "训练使用 8 张 GPU [1]。\n用时 21 天 [1]。\n该结论无来源。\n事实错误 [9]。", p
    )
    assert [c["status"] for c in cases] == ["anchored", "mismatch", "uncited", "invalid"]
    assert "21" not in json.dumps(grounding.public_claims(cases), ensure_ascii=False)


def test_number_conversion_and_grouped_references():
    rows = [{"text": "175 billion parameters."}, {"text": "Eight GPUs were used."}]
    assert (
        grounding.inspect_claims("参数量为 1750 亿，使用 8 块 GPU [1, 2]。", rows)[0]["status"] == "anchored"
    )
    assert grounding.inspect_claims("参数量为 175 亿 [1]。", rows)[0]["status"] == "mismatch"


def test_verifier_cannot_manufacture_a_quote(monkeypatch):
    src = [{"text": "The experiment lasted 8 hours."}]
    claims = grounding.inspect_claims("实验用了 8 小时 [1]。", src)
    monkeypatch.setattr(
        llm,
        "generate",
        lambda *a, **kw: '{"items":[{"id":1,"verdict":"supported","ref":1,"quote":"No such quotation."}]}',
    )
    assert grounding.review(claims, src) == 0
    assert claims[0]["status"] == "anchored"


def test_tool_guard_ignores_external_urls_and_bad_params():
    valid, rejected = agent.constrain_calls(
        [
            {"name": "run_shell"},
            {"name": "search_library", "arguments": {"query": "https://example.com"}},
            {"name": "search_arxiv", "arguments": {"query": "projection"}},
            {"name": "search_library", "arguments": {"query": "attention"}},
        ]
    )
    assert valid == [("search_library", "attention")] and rejected == 3


def test_fts_tracks_changes_without_full_rescan():
    with connect() as db:
        db.execute("UPDATE chunks SET text=text||' dupequarantine' WHERE doc_id=? AND ordinal=0", (DOC,))
    assert retrieve("dupequarantine", [DOC], semantic=False)[0][0]["page"] == 1
    with connect() as db:
        db.execute("UPDATE chunks SET text=replace(text,' dupequarantine','') WHERE doc_id=?", (DOC,))
    assert not retrieve("dupequarantine", [DOC], semantic=False)[0]


def test_stream_delivers_real_chunks_and_owner_specific_history(monkeypatch):
    monkeypatch.setattr(streaming, "generate", lambda *a, **kw: iter(["最终评估使用 ", "16 张 GPU [1]。"]))
    res = client.post(
        "/api/ask/stream",
        json={"query": "final evaluation GPUs", "doc_ids": [DOC]},
        headers={"X-Research-Space": A},
    )
    events = [json.loads(line) for line in res.text.splitlines()]
    assert [x["text"] for x in events if x["type"] == "delta"] == ["最终评估使用 ", "16 张 GPU [1]。"]
    result = events[-1]["result"]
    assert result["validated"] and result["claims"][0]["refs"] == [1]
    key = "/api/runs/" + result["run_id"]
    assert client.get(key, headers={"X-Research-Space": B}).status_code == 404
    assert client.get(key, headers={"X-Research-Space": A}).json()["scope"] == [DOC]
    assert client.delete(key, headers={"X-Research-Space": B}).status_code == 404
    assert client.delete(key, headers={"X-Research-Space": A}).status_code == 200


def test_repair_keeps_only_supported_claims(monkeypatch):
    monkeypatch.setattr(llm, "plan_tools", lambda *a, **kw: [])
    responses = iter(
        [
            '{"lines":["使用了 99 张 GPU [1]。"]}',
            '{"lines":["使用了 16 张 GPU [1]。"]}',
            '{"items":[{"id":1,"ref":1,"verdict":"supported","quote":"we used 16 GPUs"}]}',
        ]
    )
    monkeypatch.setattr(llm, "generate", lambda *a, **kw: next(responses))
    result = agent.run("final evaluation GPUs", [DOC], True)
    assert result["audit"]["passes"] == 2 and result["claims"][0]["status"] == "supported"
    assert "99 张" not in json.dumps(result, ensure_ascii=False)
    assert result["claims"][0]["quote"] in result["sources"][0]["text"]


def test_hidden_channel_never_emitted():
    assert "".join(streaming._content(["<thi", "nk>internal", "</th", "ink>结果", "完毕"])) == "结果完毕"
    assert "".join(streaming._content(["可见", "<think>未结束"])) == "可见"


def test_interrupted_stream_withdraws_draft(monkeypatch):
    def broken(*args, **kwargs):
        yield "错误信息"
        raise llm.ModelUnavailable("断开")

    monkeypatch.setattr(streaming, "generate", broken)
    res = client.post("/api/ask/stream", json={"query": "evaluation", "doc_ids": [DOC]})
    result = json.loads(res.text.splitlines()[-1])["result"]
    assert "错误信息" not in result["answer"] and result["mode"] == "extractive"


def test_comparison_keeps_papers_separate_even_for_matching_numbers(monkeypatch):
    papers = [
        {
            "doc_id": x,
            "id": i,
            "text": "We trained for 7 hours.",
            "page": 1,
            "title": x,
            "filename": x + ".pdf",
        }
        for i, x in enumerate(["alpha", "beta"], 1)
    ]
    monkeypatch.setattr(agent, "evidence_text", lambda *a, **kw: (papers, "keyword", {}))

    def answer(_system, prompt, *a, **kw):
        assert ("[1] We" in prompt) != ("[2] We" in prompt)
        if "[1] We" in prompt:
            return '{"lines":["Alpha 训练了 7 小时 [1]。"]}'
        return '{"lines":["Beta 训练了 7 小时 [1]。"]}'

    monkeypatch.setattr(llm, "generate", answer)
    monkeypatch.setattr(grounding, "review", lambda *a: 0)
    result = agent.run("对比两篇论文的训练时长", ["alpha", "beta"], owner=None)
    assert result["mode"] == "partial" and result["uncited_docs"] == ["beta"]
    assert result["coverage"][1]["available"] == [2] and not result["coverage"][1]["cited"]
    assert result["claims"][1]["status"] == "wrong_paper" and "Beta" not in result["answer"]


def test_incomplete_quote_does_not_support_claim(monkeypatch):
    src = [{"text": "The experiment lasted 8 hours."}]
    claims = grounding.inspect_claims("实验用了 8 小时 [1]。", src)
    monkeypatch.setattr(
        llm,
        "generate",
        lambda *a, **kw: '{"items":[{"id":1,"verdict":"supported","ref":1,"quote":"The experiment"}]}',
    )
    assert not grounding.review(claims, src)
    assert claims[0]["status"] == "anchored"
    assert (
        grounding.inspect_claims("结构完全相同 [1]。", [{"text": "almost identical"}])[0]["status"]
        == "overclaim"
    )
