"""Necessary evidence for a few high-risk qualifiers in bilingual answers.

These checks are intentionally narrow. They can flag a stronger claim, never
create one. Matching a cue does not prove entailment. The independent review
still has to consider the full task, dataset, split, conditions and direction.
"""

from __future__ import annotations

import re

# Use only explicitly mentioned languages. A country or a corpus name is
# not evidence about the languages in which an evaluation was performed.
LANGUAGES = {
    "en": r"英语|英文|\bEnglish\b",
    "zh": r"中文|汉语|\bChinese\b|\bMandarin\b",
    "de": r"德语|德文|\bGerman\b",
    "fr": r"法语|法文|\bFrench\b",
    "es": r"西班牙语|\bSpanish\b",
    "pt": r"葡萄牙语|\bPortuguese\b",
    "ru": r"俄语|俄文|\bRussian\b",
    "ja": r"日语|日文|\bJapanese\b",
    "it": r"意大利语|\bItalian\b",
    "ar": r"阿拉伯语|\bArabic\b",
    "ko": r"韩语|韩文|\bKorean\b",
    "hi": r"印地语|\bHindi\b",
    "fi": r"芬兰语|\bFinnish\b",
    "nl": r"荷兰语|\bDutch\b",
    "tr": r"土耳其语|\bTurkish\b",
    "pl": r"波兰语|\bPolish\b",
}
ONLY = re.compile(
    r"仅|限于|只有|只(?:在|涉及|使用|用|报告|考虑|包含|覆盖|测试|评估|验证|训练)|\b(?:only|exclusively|solely|restricted to|limited to)\b",
    re.I,
)
NEGATIVE = re.compile(
    r"不(?:是|只|仅|局限|限)|并非|而非|除.{1,18}以外|(?:还有|包括).{0,8}其他语|"
    r"\b(?:no|not|other than|besides|additional languages?|also)\b|(?:多|跨)语",
    re.I,
)
MULTIPLE = re.compile(
    r"多语|双语|其他语(?:言|种)|多(?:种|个)语(?:言|种)|"
    r"\b(?:bilingual|multilingual|additional languages?|other languages?|multiple languages?|"
    r"(?:two|three|four|five|six|seven|eight|nine|\d{2,}|[2-9]) languages?)\b",
    re.I,
)
# Do not infer an exhaustive study design from a single incidental mention.
ALL = re.compile(
    r"\b(?:all|every)\b.{0,42}\b(?:data|datasets?|evaluations?|experiments?|texts?|results?|examples?)\b"
    r"|(?:全部|所有).{0,24}(?:数据|评测|实验|样本|文章|结果)",
    re.I,
)
AFFIRM = re.compile(r"^\s*(?:是的|是[。。，,]|yes\b)|全为|全是|均为|均是", re.I)
FUTURE = re.compile(
    r"\bfuture (?:work|research|studies)\b|\b(?:intend|plan|aim|hope) to\b|\bwill (?:extend|include|test)\b"
    r"|计划|未来|今后|有待|打算|后续将",
    re.I,
)
BEST = re.compile(
    r"(?<![a-z0-9])sota(?![a-z0-9])|\bstate[- ]of[- ]the[- ]art\b|当时最优|当前最优|业界最佳|当时最佳|此前最佳|此前最优",
    re.I,
)
PRIOR_BEST = re.compile(
    r"\b(?:previous(?:ly)?|earlier|prior|current|then)\s+(?:reported |known )?best\b"
    r"|\bbest (?:previous|prior|reported|known|published|performing)\b"
    r"|已有最好|已发表的最佳|当时最强|此前最高",
    re.I,
)


def languages(text):
    return {key for key, expr in LANGUAGES.items() if re.search(expr, text, re.I)}


def target_language(question):
    if not ONLY.search(question) or re.search(
        r"仅依据|仅根据|只依据|只根据|只看|仅限第|仅看|\busing only (?:the |this )?(?:paper|abstract|section)\b",
        question,
        re.I,
    ):
        return ""
    named = languages(question)
    if len(named) != 1 or len(re.findall(r"[?？]", question)) > 1:
        return ""
    key = next(iter(named))
    # If the language is merely part of a paper title or in another
    # question, do not try to decide what the word "only" modifies.
    lang = LANGUAGES[key]
    if not any(re.search(lang, s, re.I) and ONLY.search(s) for s in re.split(r"[?？。;.；,，]", question)):
        return ""
    return key


def language_subset(key, claim):
    """A named subset may be useful, as long as its extent is not generalized."""
    return languages(claim) == {key} and not any(
        pattern.search(claim) for pattern in [NEGATIVE, ONLY, AFFIRM, ALL, MULTIPLE]
    )


def language_issue(question, claim, lines):
    key = target_language(question)
    if not key:
        return ""
    named = {key}
    lang = LANGUAGES[key]
    lines = [s for line in lines for s in re.split(r"\.\s+|[;；。]", line)]
    requested = languages(claim)
    if language_subset(key, claim) and any(re.search(lang, s, re.I) for s in lines):
        return ""
    negative = NEGATIVE.search(claim) or (requested - named) or MULTIPLE.search(claim)
    if negative:
        # A planned extension is not evidence of a completed experiment.
        lines = [s for s in lines if not FUTURE.search(s)]
        available = set()
        for s in lines:
            available.update(languages(s))
        if requested - named - available:
            return "回答中列出的其他语言未在所引原文中出现，请核实语言与实验的对应关系"
        if not available - named and not any(
            MULTIPLE.search(s) or (re.search(lang, s, re.I) and ONLY.search(s) and NEGATIVE.search(s))
            for s in lines
        ):
            return "资料库或实验的数量不能证明覆盖了其他语言，请核对原文报告的语言范围"
    elif not any(
        re.search(lang, s, re.I) and (ONLY.search(s) or ALL.search(s)) and not NEGATIVE.search(s)
        for s in lines
    ):
        return "原文需明确限定语言范围。只看到一种语言不能证明只使用了这一种"
    return ""


# Pair explicit subjects on opposite sides of a simple directional predicate.
# Do not infer an order from raw metric values or combine statements across
# sentences. Named systems are matched literally, never via fuzzy aliases.
PREDICATE = re.compile(
    r"(?P<win>优于|胜过|好于|强于|\boutperform(?:s|ed)?\b|\b(?:performs?|performed) better than\b|"
    r"\bis better than\b)|"
    r"(?P<loss>劣于|不如|逊于|\b(?:performs?|performed) worse than\b|\bis worse than\b|\bis outperformed by\b)|"
    r"(?P<weak>\bperform(?:s|ed)? (?:favou?rably|competitively) (?:against|with)\b|"
    r"\bcompetitive with\b|\bcomparable (?:with|to)\b|相当于|媲美)",
    re.I,
)
OUR = re.compile(
    r"(?:本文|所提|作者提出|该|我们)(?:提出)?的?(?:模型|方法|系统|方案|算法)|"
    r"\b(?:our|(?:the )?proposed|this) (?:proposed )?(?:model|method|system|approach|algorithm)\b",
    re.I,
)
OTHER = re.compile(
    r"基线|对照组|(?:先前|既有|近期|已有|现有|其他|以往|传统).{0,16}(?:系统|模型|方法|算法)|"
    r"\bbaselines?\b|\b(?:previous|baseline|earlier|prior|other|recent|existing|traditional)\s+"
    r"(?:[a-z-]+ ){0,4}(?:systems?|models?|methods?|approaches|algorithms?)\b",
    re.I,
)
NAME = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Za-z0-9_-]{1,36}(?![A-Za-z0-9])")
IGNORE = {"the", "our", "this", "in", "for", "we", "on", "of", "and", "from", "its"}


def subject(text, last):
    candidates = [
        (m.start(), role) for role, pat in [("paper", OUR), ("other", OTHER)] for m in pat.finditer(text)
    ]
    if candidates:
        return sorted(candidates)[-1 if last else 0][1]
    names = [m[0].casefold() for m in NAME.finditer(text) if m[0].casefold() not in IGNORE]
    return "name:" + names[-1 if last else 0] if names else ""


def orders(s):
    for clause in re.split(r"[,，;；。！？!?]|\.\s+", s):
        verbs = list(PREDICATE.finditer(clause))
        if len(verbs) != 1 or re.search(
            r"不(?:优|好|强)|未能|并未|没有|\b(?:not|never|fails? to)\b", clause, re.I
        ):
            continue
        verb = verbs[0]
        left = subject(clause[: verb.start()], True)
        right = subject(clause[verb.end() :], False)
        if left and right and left != right:
            if verb.lastgroup == "loss":
                left, right = right, left
            yield left, right, verb.lastgroup == "weak"


def issue(question, claim, passages):
    relevant = bool(
        ONLY.search(question) or BEST.search(question) or BEST.search(claim) or PREDICATE.search(claim)
    )
    if not relevant:
        return ""
    lines = [" ".join(p["text"].split()) for p in passages]
    if message := language_issue(question, claim, lines):
        return message
    rank_request = BEST.search(question) and len(re.findall("[?？]", question)) <= 1
    if (rank_request or BEST.search(claim)) and not any(
        BEST.search(s) or PRIOR_BEST.search(s) for s in lines
    ):
        return "所引原文没有明确说明此前最佳水平，不能把普通基线或近期方法当成当时最优"
    for a, b, weak in orders(claim):
        if weak:
            continue
        proof = [item for line in lines for item in orders(line) if {item[0], item[1]} == {a, b}]
        if proof and (a, b, False) not in proof:
            if (b, a, False) in proof:
                return "原文的比较方向与陈述相反，请逐项核对比较双方"
            return "原文仅说明表现相近或具有竞争力，无法证明一方严格优于另一方"
    return ""
