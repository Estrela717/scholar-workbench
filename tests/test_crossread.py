"""Synthetic adversarial pairs to make sure cross-reading works without paper-specific IDs."""

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from app import agent, crossread, diagram_reading, grounding, visual


@pytest.mark.parametrize("query", ["参考文献 [10] 的完整书目信息", "引用信息 [AB21]", "[3]", "Reference #5"])
def test_biblio_intent(query):
    assert agent.requests_entry(query)


@pytest.mark.parametrize(
    "query",
    [
        "图 3 里的 [11] 为什么被引用？",
        "基于 [14] 对应的假设，作者怎样训练？",
        "哪里引用了参考文献 [3]？",
        "比较 [1] 和 [2] 的书目",
    ],
)
def test_incidental_reference_is_not_a_lookup(query):
    assert not agent.requests_entry(query)


def test_measurements_are_bound_to_the_right_role():
    p = {
        "kind": "paragraph",
        "text": "We expand the context window for Model 9 from 256 tokens to 8192 tokens.",
    }
    assert grounding.wrong_endpoint("模型的上下文为 256 个 token [1]。", [p])
    assert grounding.wrong_endpoint("将窗口由 8192 调到 256 个 token。", [p])
    assert not grounding.wrong_endpoint("原先的窗口长度为 256 个 token。", [p])
    assert not grounding.wrong_endpoint("调整后窗口为 8192 个 token。", [p])
    claims = grounding.inspect_claims("上下文长度为 256 个 token [1]。", [p])
    assert claims[0]["status"] == "mismatch"
    fixed = crossread.preserve_measurements("比较参数量和上下文长度", [1], [p], claims)
    # Cover both requested fields without inferring a parameter count from a token length.
    assert len(fixed) == 2 and fixed[0]["extraction"] == "direction"
    assert fixed[1]["status"] == "abstain" and fixed[1]["refs"] == []
    assert "未给出模型参数" in fixed[1]["claim"]
    assert "从 256 调整到 8192" in fixed[0]["claim"]


def test_unqualified_weaker_claim_does_not_support_disappearance():
    src = [{"text": "The output magnitude decreases when the problem becomes harder."}]
    assert grounding.inspect_claims("输出会消失 [1]。", src)[0]["status"] == "overclaim"
    assert grounding.inspect_claims("输出减弱 [1]。", src)[0]["status"] == "anchored"
    item = grounding.inspect_claims("证据不足，同时系统能够完美预测所有样本。", src)[0]
    assert item["status"] == "abstain" and "完美" not in item["claim"]


def test_model_alias_requires_unique_author_assigned_label():
    q = "比较 River-1 和 River-2 的参数"
    one = {"text": "The larger model, which we call River-2, uses two layers."}
    assert crossread.model_name(q, [one]) == "River-2"
    assert crossread.model_name(q, [one, {"text": "The other model we call River-1."}]) == ""
    assert crossread.model_name(q, [{"text": "We compare with River-2."}]) == ""
    assert crossread.model_name(q + "x", [{"text": "We call the model River-2."}]) == ""


def table():
    row = {
        "doc_id": "random",
        "page": 34,
        "ordinal": 17,
        "kind": "table",
        "table_header": "Layers\nParameters",
    }
    row["text"] = row["table_header"] + "\n11\n96M\n30\n1.1B\n15\n204M"
    return row


def test_equivalence_must_have_same_table_page_and_entity():
    entry = table()
    assert crossread.extremes(entry) == {"smallest": "96M", "largest": "1.1B"}
    labels = {**entry, "ordinal": 18, "text": "Table 7: Parameter settings of our models."}
    mention = {
        **entry,
        "ordinal": 20,
        "text": "See Table 7. The smallest model is equivalent to the original Lantern.",
    }
    valid = "Lantern 与 Lantern-2 的参数量变化"
    relation = crossread.join_equivalent(valid, entry, [labels, mention])
    assert relation[3:5] == ("96M", "Lantern")
    for changed in (
        {"page": 37},
        {"doc_id": "other"},
        {"text": mention["text"].replace("7", "8")},
        {"text": mention["text"].replace("is equivalent", "is not equivalent")},
        {"text": mention["text"].replace("Lantern", "TableTop")},
    ):
        assert crossread.join_equivalent(valid, entry, [labels, {**mention, **changed}]) is None
    for wrong in (
        entry["text"] + "\n17",
        entry["text"].replace("96M", "bad"),
        entry["text"].replace("96M", "204M"),
    ):
        assert crossread.extremes({**entry, "text": wrong}) is None


def test_visual_metadata_filters_inline_mentions_and_drops_unverifiable_values():
    assert visual.strict_caption("Figure 2.4: Overview")
    assert visual.strict_caption("表 2 结构变化")
    assert visual.tag("参见 Fig. 15.7 的含义") == ("figure", "15.7")
    assert not visual.strict_caption("Table 2 summarizes our conclusions.")
    data = {"labels": ["embedding"], "flow": [], "observation": "项目在测试中获得 99 分。"}
    with pytest.raises(ValueError):
        visual.parse(data, [("Embedding", 0.91)])
    with pytest.raises(ValueError):
        visual.parse({**data, "observation": "并行运算"}, [("Source", 0.91)])
    assert visual.parse({**data, "observation": "并行运算"}, [("EmBedding", 0.91)])["matched"] == [
        "embedding"
    ]


def synthetic_arrow_heads(signs):
    im = Image.new("L", (210, 350), 255)
    draw = ImageDraw.Draw(im)
    labels = ["Left", "Middle", "Final"]
    boxes = []
    for j, label in enumerate(labels):
        y = j * 115 + 20
        boxes.append(([(70, y), (140, y + 26)], label, 0.98))
        if j:
            sign = signs[j - 1]
            draw.line((105, y - 85, 105, y - 7), fill=0, width=2)
            if sign:
                top = y - 47
                draw.polygon([(105, top), (99, top + sign * 14), (111, top + sign * 14)], fill=0)
    buf = BytesIO()
    im.save(buf, format="PNG")
    return diagram_reading.order(buf.getvalue(), boxes, labels, "")


def test_occlusion_and_contradictory_arrows_never_become_a_path():
    assert synthetic_arrow_heads([1, 1])["labels"] == ["Final", "Middle", "Left"]
    assert synthetic_arrow_heads([-1, -1])["labels"] == ["Left", "Middle", "Final"]
    assert synthetic_arrow_heads([1, -1]) is None
    assert synthetic_arrow_heads([0, 1]) is None
