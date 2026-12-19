import json

import pytest

from app import answer_scope, grounding, llm


@pytest.mark.parametrize(
    "question,claim,source,invalid",
    [
        (
            "How many humans did the evaluation?",
            "人类评估了700个样例",
            "Humans evaluated 700 examples.",
            True,
        ),
        (
            "How many human evaluators participated?",
            "共700位评审",
            "Three evaluators saw 700 examples.",
            True,
        ),
        ("多少名标注员？", "700 名标注员", "700 examples rated by three annotators.", True),
        ("一共多少人？", "参与者有三人。", "700 examples rated by three annotators.", False),
        ("How many participants?", "调查对象为二十一人。", "We recruited 21 adult participants.", False),
        ("How many samples were annotated?", "共 1,700 个样本。", "A set of 1,700 examples.", False),
        ("训练样本有多少？", "共计 700 个样本。", "There are 700 users and 2,000 samples.", True),
        ("How many languages?", "共覆盖两种语言。", "Two distinct languages.", False),
        ("How many human judgments?", "有 89 条打分记录", "There were 89 ratings.", False),
        ("How many GPUs did the researchers use?", "已训练 4 次", "4 runs.", False),
        ("使用了多少个数据集？", "使用四个数据集", "We used four datasets.", False),
        ("筛选多少篇论文？", "共36篇论文", "We included 36 papers.", False),
        ("多少篇论文，多少个数据集？", "3个数据集", "3 datasets.", False),
        ("How many training examples?", "共200个样本", "100 training examples and 200 test examples.", True),
        ("训练集有多少个样本？", "共有 48 条样本", "We use 48 samples in the test set.", True),
        ("测试样本有多少？", "有200个样本", "100 training examples and 200 test examples.", False),
    ],
)
def test_target_binds_to_number(question, claim, source, invalid):
    assert bool(answer_scope.issue(question, claim, [{"text": source}])) == invalid


def test_cannot_borrow_an_uncited_count():
    claims = grounding.inspect_claims(
        "有 5 名评审 [1]。",
        [{"text": "The judges evaluated 5 samples."}, {"text": "Five judges."}],
        "How many judges?",
    )
    assert claims[0]["status"] == "uncertain"
    assert "5" not in json.dumps(grounding.public_claims(claims), ensure_ascii=False)


@pytest.mark.parametrize(
    "claim",
    ["总量未在文中明确说明 [1]。", "训练集大小未明确给出。", "The language is not explicitly specified [1]."],
)
def test_negative_replies_are_not_credited_as_supported_facts(claim):
    c = grounding.inspect_claims(claim, [{"text": "A study."}])[0]
    assert c["status"] == "abstain" and not c["refs"]


def test_scope_checked_in_second_pass(monkeypatch):
    question = "Which model performs best?"
    src = [{"text": "We also train a baseline."}]
    claims = grounding.inspect_claims("作者训练了一个基线模型 [1]。", src)

    def review(prompt, text, *args, **kwargs):
        assert "relation" in kwargs["json_mode"]["properties"]["items"]["items"]["required"]
        assert json.loads(text)["question"] == question
        return '{"items":[{"id":1,"verdict":"uncertain","ref":1,"quote":""}]}'

    monkeypatch.setattr(llm, "generate", review)
    assert grounding.review(claims, src, question) == 1
    assert claims[0]["status"] == "uncertain"


def test_topical_fact_fails_even_when_quote_matches(monkeypatch):
    question = "How many test examples?"
    src = [{"text": "Our baseline uses logistic regression."}]
    claims = grounding.inspect_claims("基线使用逻辑回归 [1]。", src)

    def reply(prompt, text, *a, json_mode):
        props = json_mode["properties"]["items"]["items"]
        assert "relation" in props["required"]
        return json.dumps(
            {
                "items": [
                    {
                        "id": 1,
                        "relation": "background",
                        "ref": 1,
                        "verdict": "supported",
                        "quote": src[0]["text"],
                    }
                ]
            }
        )

    monkeypatch.setattr(llm, "generate", reply)
    assert grounding.review(claims, src, question) == 1
    assert "claim" not in grounding.public_claims(claims)[0]
    assert claims[0]["status"] == "uncertain"


def test_mixed_answer_retains_only_proven_facts():
    claims = [{"status": state} for state in ["supported", "anchored", "abstain"]]
    grounding.guard_partial(claims)
    assert [c["status"] for c in claims] == ["supported", "uncertain", "abstain"]
    single = [{"status": "anchored"}]
    grounding.guard_partial(single)
    assert single[0]["status"] == "anchored"


def test_repair_includes_only_validated_original_text():
    from app.agent import repair_prompt

    prompt = repair_prompt(
        "Which language?",
        "scope",
        [
            dict(status="supported", quote="All examples are in Finnish.", quote_ref=2, claim="转述内容"),
            dict(status="uncertain", quote="Wrong language", quote_ref=3, claim="误导内容"),
        ],
        ["无关的背景"],
    )
    assert "[2] All examples are in Finnish." in prompt
    assert "Wrong language" not in prompt
    assert "转述内容" not in prompt and "误导内容" not in prompt


def test_does_not_infer_component_removal_from_an_architecture_definition():
    text = "该模型未使用编码器与自回归解码器配对的结构 [1]。"
    source = [{"text": "The architecture consists of a stack of layers in the encoder."}]
    claim = grounding.inspect_claims(text, source, "采用什么结构？")[0]
    assert claim["status"] == "abstain"
    assert "配对结构" in claim["claim"] and not claim["refs"]
    assert not answer_scope.unstated_omission("该模型采用了编码器。", source)
    assert not answer_scope.unstated_omission(
        "没有使用解码器。", [{"text": "We build an encoder-only system."}]
    )
    assert not answer_scope.unstated_omission("We removed the bias.", [{"text": "We omit the bias term."}])
    assert (
        answer_scope.unstated_omission("没有使用归一化。", [{"text": "We use attention and embeddings."}])
        == "归一化"
    )
