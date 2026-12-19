"""Conservative checks for counts, qualifiers and asymmetric comparisons.

Only bind counts for explicit count requests. Ambiguous, multi-target and
qualitative questions still go through model review. A match is necessary, not
proof of entailment. We only use cited passages, never the entire retrieval set.
"""

from __future__ import annotations

import re
import unicodedata

from . import qualifiers

_TERMS = {
    "人数": (
        r"\b(?:annotators?|evaluators?|participants?|subjects?|respondents?|assessors?|"
        r"raters?|judges?|crowd[- ]?workers?|workers?|volunteers?|reviewers?|readers?|"
        r"users?|people|persons?|humans?(?!\s+(?:judg|evaluat(?:ion|ions)\b|ratings?|labels?)))\b"
        r"|标注(?:者|员|人员)|评分(?:者|员|人员)|评(?:估|审|测)(?:者|员|人员|专家)?|"
        r"参与者|受访者|调查对象|志愿者|被试|受试者|用户|人数|个人|人(?=[，,。.、？?\s参为做进完负的]|$)"
    ),
    "样本数": r"\b(?:examples?|instances?|samples?|data points?)\b|样(?:本|例)|实例|示例|数据点",
    "语言数": r"\blanguages?\b|语言|语种",
    "数据集数": r"\b(?:datasets?|data sets?|corpora)\b|数据集|语料库",
    "文档数": r"\b(?:documents?|articles?|papers?)\b|论文|文档|文献",
}
# Keep modifiers short so "700 examples evaluated by three raters" binds
# three to raters even if both numbers occur within a single sentence.
_MOD = (
    r"(?:(?:independent|different|unique|separate|additional|randomly|selected|"
    r"trained|native|expert|human|professional|english|crowd|adult|test|training|"
    r"train|validation|evaluation|gold|labeled|labelled|annotated|parallel|"
    r"distinct|other|new|public|large|source|target|natural|text)\s+){0,4}"
    r"(?:名|位|个|条|种|篇|份|组)?(?:不同的?|人工|独立的?|专业的?|随机抽取的?|"
    r"随机选择的?|英语|评估用|训练(?:集)?|测试(?:集)?|验证(?:集)?|标注的?|文本){0,3}"
)
_QUERY = r"(?:\b(?:how many|(?:the )?(?:total )?(?:number|count) of)\s+|多少|几(?=[名位个条种篇份组人]))"
_ASK = {
    label: re.compile(
        _QUERY + _MOD + rf"(?:{term})" + rf"|(?:{term})\s*(?:的)?(?:总?数(?:量)?|人数)?(?:是|为|有)?多少",
        re.I,
    )
    for label, term in _TERMS.items()
}
_WORDS = {
    w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())
}
_HAN = {w: i for i, w in enumerate("零一二三四五六七八九")}
_HAN["两"] = 2
_N = (
    r"(?P<n>(?<![.\d,\w-])(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"|(?<=[\u4e00-\u9fff])(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"|\b(?:" + "|".join(_WORDS) + r")\b|(?<![零一二两三四五六七八九十百千万亿])"
    r"(?:[零一二两三四五六七八九]?十[一二三四五六七八九]?|[零一二两三四五六七八九])(?![百千万亿]))"
)
_BIND = {
    label: (
        re.compile(_N + r"\s*" + _MOD + rf"(?:{term})", re.I),
        re.compile(
            rf"(?:{term})" + r"\s*(?:[:]|\b(?:n\s*=|total(?:ed)?|numbered|was|were|is|are)\b|"
            r"(?:的)?(?:总?数(?:量)?|人数)?(?:共计|一共|达到|有|是|为))\s*"
            + _N
            + r"(?![a-z\d,]\d|[a-z\d]|\.\d)",
            re.I,
        ),
    )
    for label, term in _TERMS.items()
}


def _value(s):
    if s.isascii():
        return _WORDS[s] if s in _WORDS else int(s.replace(",", ""))
    if "十" in s:
        a, b = s.split("十")
        return 10 * _HAN.get(a, 1) + _HAN.get(b, 0)
    return _HAN[s]


_SPLITS = {
    "训练": re.compile(r"\btrain(?:ing)?\b|训练", re.I),
    "验证": re.compile(r"\b(?:dev(?:elopment)?|valid(?:ation)?)\b|验证|开发集", re.I),
    "测试": re.compile(r"\btest(?:ing)?\b|测试", re.I),
}


def _splits(text):
    return {label for label, regex in _SPLITS.items() if regex.search(text)}


def _values(text, target, required=()):
    text = unicodedata.normalize("NFKC", re.sub(r"\[\d+\]", " ", text)).casefold()
    for pattern in _BIND[target]:
        for match in pattern.finditer(text):
            if required:
                # Disallow explicit split conflicts. With no local qualifier,
                # leave the broader context for the semantic check.
                found = _splits(match[0])
                if not found:
                    left, right = match.span()
                    before = re.split(r"[，,；;。.]|\band\b", text[max(0, left - 28) : left])[-1]
                    after = re.split(r"[，,；;。.]|\band\b", text[right : right + 28])[0]
                    found = _splits(before + " " + after)
                if found and not found.intersection(required):
                    continue
            yield _value(match["n"])


def issue(question, claim, passages):
    """Check explicit qualifiers, then counts for single-target questions."""
    if reason := qualifiers.issue(question, claim, passages):
        return reason
    targets = [key for key, pattern in _ASK.items() if pattern.search(question)]
    if len(targets) != 1 or len(re.findall(_QUERY, question, re.I)) > 1:
        return ""
    target = targets[0]
    splits = _splits(question) if target == "样本数" else set()
    answer = set(_values(claim, target, splits))
    if not answer:
        return f"问题询问{target}，回答须直接给出该对象的数量，无法确认请写证据不足"
    supported = {v for passage in passages for v in _values(passage["text"], target, splits)}
    if not answer <= supported:
        return f"所引原文未能将这个数与{target}直接对应，请核对计数对象"
    return ""


_COMPONENTS = (
    ("解码器", r"(?:解码器|\bdecoder(?:s)?\b)", r"\bencoder[- ]only\b|仅含编码器|纯编码器"),
    ("编码器", r"(?:编码器|\bencoder(?:s)?\b)", r"\bdecoder[- ]only\b|仅含解码器|纯解码器"),
    ("归一化", r"(?:归一化|\b(?:layer[- ]?)?norm(?:ali[sz]ation)?\b)", r"norm[- ]free"),
    ("偏置项", r"(?:偏置项?|\bbias(?:es)?\b)", r"bias[- ]free"),
)
_NEGATION = (
    r"(?:未(?:使用|搭配|包含|采用|接入|引入)|不(?:再)?(?:含|使用|搭配|包含|采用|需要)|"
    r"没有(?:使用|搭配|包含|采用|引入)?|(?:移除|删去|去除|舍弃|抛弃|取消)了?|"
    r"\b(?:without|omits?|removed?|removing|no|not (?:use|employ|include|need|have)(?:d)?)\b)"
)


def unstated_omission(claim, passages):
    """Do not report absence from a component list as an explicit design decision."""
    if not re.search(_NEGATION, claim, re.I):
        return None
    for name, term, equivalent in _COMPONENTS:
        # Negation cannot cross a clause boundary or jump across another named component.
        action = re.compile(
            _NEGATION
            + r"(?:(?!(?:编码器|解码器|归一化|偏置|\bencoder|\bdecoder))[^。；;，,.]){0,26}?"
            + term,
            re.I,
        )
        if not action.search(claim):
            continue
        explicit = re.compile(
            term + r"(?:(?![。；;，,.]).){0,30}(?:omitted|removed|not (?:used|included)|被移除|未采用)", re.I
        )
        for passage in passages:
            text = " ".join(passage["text"].split())
            if action.search(text) or explicit.search(text) or re.search(equivalent, text, re.I):
                break
        else:
            if re.search(r"编码器.{0,14}解码器.{0,8}(?:搭配|配对|组合|结构)|encoder.decoder", claim, re.I):
                return "编码器与解码器的配对结构"
            return name
    return None
