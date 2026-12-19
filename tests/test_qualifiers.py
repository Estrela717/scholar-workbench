"""Minimal contrast pairs. Most words or even all the nouns stay the same."""

import pytest

from app import grounding, qualifiers

STRONG = "Our model outperforms the baseline on the test set."
WEAK = "The proposed method is competitive with existing methods."
LITERAL = "Nova outperformed Atlas in both experiments."


@pytest.mark.parametrize(
    "source,claim,ok",
    [
        (STRONG, "本文模型在测试集上优于基线", True),
        (STRONG, "基线在测试集上优于本文模型", False),
        (STRONG, "基线不如本文模型", True),
        (STRONG, "Our model is outperformed by the baseline", False),
        (WEAK, "该方法优于已有方法", False),
        (WEAK, "既有方法优于本文方法", False),
        (WEAK, "本文方法与既有方法具有竞争力", True),
        (
            "Our approach performs favorably against recent neural network-based methods.",
            "近期神经网络方法优于该方法",
            False,
        ),
        (LITERAL, "Nova 优于 Atlas", True),
        (LITERAL, "Atlas 优于 Nova", False),
        (LITERAL, "Atlas is outperformed by Nova", True),
        (LITERAL, "Nova is outperformed by Atlas", False),
        # Mixed results need semantic review. Do not infer a global ranking.
        ("Nova is better than Atlas on time. Atlas is better than Nova on memory.", "Nova 优于 Atlas", True),
    ],
)
def test_direction(source, claim, ok):
    why = qualifiers.issue("比较两者的实验表现", claim, [{"text": source}])
    assert bool(why) == (not ok)


@pytest.mark.parametrize(
    "question,claim,source,ok",
    [
        ("是否仅用德语？", "只用了德语", "All experiments use German text.", True),
        ("是否仅用德语？", "只用了德语", "We tested a German sentence.", False),
        ("是否仅用德语？", "并非只用了德语", "We tested a German sentence.", False),
        ("是否仅用德语？", "不限于德语", "We tested German and French speakers.", True),
        ("是否仅用德语？", "还考虑了俄语", "We tested German and French speakers.", False),
        ("是否仅用德语？", "只用了德语", "The data include German. Only the labels are public.", False),
        (
            "是否仅用德语？",
            "我们还用了其他语言",
            "This study includes several multilingual experiments.",
            True,
        ),
        ("English data only?", "而非仅限于英语", "We used two open databases.", False),
        ("English data only?", "是的", "We used an English corpus.", False),
        ("English data only?", "We use English only", "The dataset is English-only.", True),
        ("只依据摘要，英语测试的结果如何？", "准确性有提升", "Accuracy improved.", True),
        (
            "How does it compare to the state of the art?",
            "优于当时最优",
            "Our system beats the previous best.",
            True,
        ),
        (
            "How does it compare to the state of the art?",
            "优于当时最优",
            "Our system beats a baseline.",
            False,
        ),
        ("作者是否超过了SOTA？", "本文模型优于已有系统", "Our model outperforms recent systems.", False),
        ("Which method leads?", "本文方法达到 SOTA", "We compare several models.", False),
        ("Which method leads?", "本文方法达到 SOTA", "We set a new state-of-the-art result.", True),
    ],
)
def test_unsupported_qualifiers(question, claim, source, ok):
    why = qualifiers.issue(question, claim, [{"text": source}])
    assert bool(why) == (not ok)


def test_keep_subset_and_distinguish_missing_overall_answer():
    claim = "第一批包含英文邮件 [1]。"
    rows = [{"text": "The first batch includes English emails."}]
    claims = grounding.inspect_claims(claim, rows, "Do all batches contain English only?")
    assert [c["status"] for c in claims] == ["anchored", "abstain"]
    assert claims[1]["refs"] == []
    assert len(grounding.inspect_claims(claim, rows, "What is in the first batch?")) == 1


def test_unrelated_passage_does_not_override_wrong_direction():
    rows = [{"text": LITERAL}, {"text": "Atlas is better than Nova on recall."}]
    claim = grounding.inspect_claims("Atlas 优于 Nova [1]。", rows, "哪一个表现更好？")[0]
    assert claim["status"] == "uncertain"
    assert "比较方向" in claim["reason"]
    assert "claim" not in grounding.public_claims([claim])[0]


def test_a_proposed_extension_cannot_settle_current_coverage():
    rows = [{"text": "We test in German. We intend to include Italian in future work."}]
    assert qualifiers.issue("只测试了德语吗？", "还包括意大利语", rows)
