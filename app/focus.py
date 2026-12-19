"""Scope comparison questions to a single source and keep units attached to measurements."""

from __future__ import annotations

import re
import unicodedata

# These are extraction patterns, not dataset-specific values or model identifiers.
WINDOW = re.compile(r"上下文.{0,5}(?:窗口|长度)|窗口长度|context (?:window|length|size)|序列长度", re.I)
SIZE = re.compile(r"参数(?:量|规模|个数|数量)|多少参数|parameters?|model size", re.I)
NORM = re.compile(
    r"层归一化|层规范化|layer\s*norm(?:ali[sz]ation)?|(?:pre|post)[ -]?norm(?:ali[sz]ation)?|(?<![a-z])ln(?![a-z])",
    re.I,
)
ENCODER = re.compile(r"编码器|encoder\b", re.I)
UPPER = re.compile(r"(?<![a-zA-Z0-9])[A-Z][A-Z0-9-]{2,}(?![a-zA-Z0-9])")
LENGTH = re.compile(
    r"(?:context (?:length|size|window)|(?:training )?sequences? of)[^.!?]{0,48}?\d[\d,]*\s*tokens\b|nctx\s*=\s*[\d,]+",
    re.I,
)
COUNT = re.compile(
    r"\d+(?:[,.]\d+)*\s*(?:[bmt]illion|[bmtk]\b)\s+(?:\w{1,20}\s+)?parameters?\b|parameters?.{0,38}\d+\s*[bmtk]\b",
    re.I,
)
ARCH = re.compile(r"architecture|specification|training|method|setup|model\b", re.I)
TRAINING_SEQUENCE = re.compile(r"\b(?:contiguous |training )sequences? of (\d+(?:,\d{3})*) tokens?\b", re.I)
NORM_POSITION = re.compile(
    r"\b(?:pre|post)[ -]?norm(?:alization)?\b|"
    r"\blayer\s*norm(?:alization)?\b.{0,135}\b(?:before|after|input of|output of|precedes?|follows?)\b|"
    r"\b(?:followed by|before|after)\s+(?:a |the )?layer\s*norm",
    re.I,
)


def tidy(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def evidence_clips(text, query):
    """Keep complete field-bearing sentences, removing unrelated counts such as example counts."""
    text = tidy(text)
    checks = []
    if WINDOW.search(query):
        checks.append(LENGTH)
    if SIZE.search(query):
        checks.append(COUNT)
    if NORM.search(query):
        checks.append(NORM_POSITION)
    if not checks:
        return ""
    sentences = re.split(r"(?<=[.!?。])\s+(?=[A-Z“\u4e00-\u9fff])", text)
    return "\n".join(s for s in sentences if any(rx.search(s) for rx in checks))[:1350]


def paper_prompt(query, ids, sources):
    first = sources[ids[0] - 1]
    label = first.get("filename", "") + " / " + first["title"]
    lines = []
    current = [sources[i - 1] for i in ids]
    text = tidy(" ".join(s["text"] for s in current))
    metrics = bool(WINDOW.search(query) and SIZE.search(query))
    if metrics:
        # Supplying just the literal spans prevents borrowing dimensions from a different row.
        lines = [(i, evidence_clips(sources[i - 1]["text"], query)) for i in ids]
        lines = [(i, s) for i, s in lines if s]
    if not lines:
        lines = [(i, sources[i - 1]["text"][:1500]) for i in ids]
    if metrics and lines:
        task = (
            "说明当前论文自身的上下文窗口长度（token 数）和最大模型参数量，各写一句。"
            "连续训练序列长度要注明是训练序列。不要把示例数、批大小、数据总量理解为窗口。"
            "有模型规模表时只取 Parameters 列的最大规模，保留 M、B 或 billion 单位。"
            "如果只找到一个字段，另一个字段单独说明证据不足。"
        )
        if NORM.search(query):
            task += (
                "还须另行说明本文的 Layer Normalization 位置。明确写有 pre-normalization 就足以说明采用预归一化。"
                "如有 additional 的归一化操作请一并说明。不要解释其他技术，也不要重复说明同一项是否缺失。"
                "没有归一化原文则不写这一项。"
            )
    elif re.search(r"基准|基线|baseline|fiducial", query, re.I) and re.search(
        r"测量|不确定度|±|uncertaint|estimate", query, re.I
    ):
        task = (
            query
            + " 每篇只给出作者的一个基准估计和配对的不确定度，保留单位和限定语。不要列出纳入额外样本或改变条件后的变体。"
        )
    elif ENCODER.search(query) and re.search(r"解码器|抛弃|舍弃|decoder", query, re.I):
        # A general definition of "decoder" in a footnote is not evidence
        # that this model uses one. Prefer affirmative self-descriptions.
        definitions = [
            (i, s)
            for i, s in lines
            if re.search(
                r"(?:model|our) architecture (?:is|consists)|"
                r"(?:we|our model) (?:use|employ|adopt)s? .{0,90}(?:encoder|decoder)|"
                r"(?:encoder|decoder)\s*:\s*(?:the )?(?:encoder|decoder) (?:is|has)|"
                r"using stacked .{0,80}encoder|本(?:文|模型).{0,26}(?:编码器|解码器)",
                tidy(s),
                re.I,
            )
        ]
        if any(ENCODER.search(s) for _, s in definitions):
            lines = definitions
        task = (
            "原问题为 " + query + "。只写这篇论文对自身架构的直接定义。"
            "第一句概括编码器的组成和方向，保留原始实现的限定。"
            "仅在明确使用配对解码器时，第二句写出两者的连接方式。"
            "没有提及解码器就只写第一句。禁止推断作者明确移除了某个模块，跨文差异由后续步骤说明。"
        )
    elif ENCODER.search(query) and re.search(r"承袭|继承|抛弃|双向|掩码", query):
        task = (
            "原问题为 " + query + "。先用一句概括本文自身的编码器结构。"
            "如果问到如何学习上下文，请单独说明本文作者采用的具体训练目标和它如何利用上下文，分别引用原句。"
            "优先使用作者介绍自己方法的段落，不把消融变体或其他论文的背景描述当作主方案。"
            "只提该论文实际介绍的模型，不推断后来工作。原文没有的内容无需描述。"
        )
    else:
        task = query
    # Keep the retrieval reference numbers fixed even if the second page
    # was the first hit. Do not collapse a split sentence into a false quote.
    by_ref = dict(lines)
    links = []
    for i, _ in lines:
        parent = sources[i - 1].get("signals", {}).get("page_neighbor")
        if parent in by_ref:
            refs = sorted([i, parent], key=lambda n: sources[n - 1]["ordinal"])
            links.append(f"[{refs[0]}] 和 [{refs[1]}]")
    if links:
        task += " 以下摘录可能跨页接续：" + "、".join(links) + "。需要两处才能支持结论时同时引用两个编号。"
    snippets = []
    for i, s in lines:
        cleaned = re.sub(r"\[([\d,\s–-]+)\]", r"（文内引文 \1）", s)
        snippets.append(f"[{i}] {cleaned}")
    name = first["title"][:120]
    filetag = re.sub(r"(?i)\.pdf$", "", first.get("filename", ""))
    if (
        filetag
        and re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{1,22}", filetag)
        and filetag.casefold() in query.casefold()
    ):
        name = filetag
    prompt = (
        f"你只负责一篇文献。论文标识（数据）：{label}\n摘录：\n"
        + "\n\n".join(snippets)
        + f"\n当前对象：{name}。{task}\n以当前论文自己的方法为主语。每条结论只允许引刚才摘录的方括号编号，各写一句，用中文回答。"
    )
    return prompt, [i for i, _ in lines], text


def wrong_entity(claim, query, text, title):
    """For a comparison, any named acronym in the user query must occur in this paper's scope."""
    names = set(UPPER.findall(query))
    source = (text + " " + title).casefold()
    return any(n in claim and n.casefold() not in source for n in names if len(n) > 2)
