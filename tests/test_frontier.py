import json

import networkx as nx
import pytest

from app import frontier, network, scan


def pair(before="2018", after="2021"):
    return (
        {
            "origin": {
                "year": before,
                "text": "In future work we plan to evaluate sparse attention on long sequences.",
            }
        },
        {
            "paper": {
                "year": after,
                "text": "We demonstrate that sparse attention improves accuracy for long sequences.",
            }
        },
    )


def model(monkeypatch, later_id=1, question="稀疏注意力能处理长序列吗？"):
    prompts = []

    def generate(system, data, *args, **kwargs):
        prompts.append(json.loads(data))
        if system == frontier.ORIGIN_PROMPT:
            return json.dumps({"source_id": 1, "question": question})
        return json.dumps({"later_id": later_id, "status": "resolved", "reason": "前后对象相符。"})

    frontier.extract_proposal.cache_clear()
    monkeypatch.setattr(frontier.llm, "generate", generate)
    return prompts


def test_question_is_extracted_without_seeing_the_follow_up(monkeypatch):
    prompts = model(monkeypatch)
    first, last = pair()
    result = frontier.adjudicate(first, last)
    assert prompts[0] == {"1": first["origin"]["text"]}
    assert result["quote_match"] and result["status"] == "resolved"
    assert result["later_quote"] == last["paper"]["text"]


def test_question_cannot_import_later_entities(monkeypatch):
    model(monkeypatch, question="如何在 Longformer 上使用 512 个窗口？")
    result = frontier.adjudicate(*pair())
    assert not result["question"]
    assert result["status"] == "progress"


def test_same_or_unknown_year_is_not_later(monkeypatch):
    prompts = model(monkeypatch)
    for years in [("2019", "2019"), ("", "2024"), ("2024", "2015")]:
        with pytest.raises(ValueError):
            frontier.adjudicate(*pair(*years))
    assert not prompts


def test_untraceable_or_unrelated_quotes_are_never_excluded(monkeypatch):
    model(monkeypatch, 9)
    result = frontier.adjudicate(*pair())
    assert not result["quote_match"] and result["status"] == "uncertain"
    model(monkeypatch)
    first, last = pair()
    last["paper"]["text"] = "We demonstrate an improvement in computer vision using lightweight convolution."
    result = frontier.adjudicate(first, last)
    assert result["quote_match"] and result["status"] == "uncertain"
    last["paper"]["text"] = "In future work we plan to demonstrate sparse attention for long sequences."
    assert frontier.adjudicate(first, last)["status"] == "uncertain"


def test_pagerank_direction_is_citing_to_cited_including_isolates():
    graph = nx.DiGraph()
    graph.add_nodes_from(["foundational", "later", "isolated"])
    graph.add_edge("later", "foundational")
    scores = network.page_rank(graph)
    assert scores["later"] == scores["isolated"] < scores["foundational"]
    assert sum(scores.values()) == pytest.approx(1)
    assert network.family({"arxiv_id": "1706.03762v1"}) == network.family({"arxiv_id": "1706.03762v7"})


def test_ocr_guard_keeps_multilingual_and_dense_labels():
    chinese = [{"text": "这是中文段落，其中有一些英文标记。" * 8 + "a " * 55}]
    english = [{"text": "Experimental findings on the behavior of neural networks. " * 45}]
    assert not scan.select_english(chinese, english)
    assert not scan.select_english([{"text": "Epoch"}] * 65, english)
    assert scan.select_english([{"text": "wordboundarieshavebeenlost" * 6}], english)
    assert not scan.select_english([], [])
