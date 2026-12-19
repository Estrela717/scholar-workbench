"""Small, version-bound reading windows for procedural questions.

A strong title or model name match may be a result table or a description of
earlier work. Check for a passage that actually defines the requested field.
Keep the original search hits, never rewrite a source and never assign a
multi-page quote to just one of its pages.
"""

from __future__ import annotations

import re

from .db import connect, index_terms
from .retrieval import FIELDS, source, sparse

LIMITED = re.compile(
    r"第\s*[一二三四五六七八九十百\d]+\s*[页章节]|摘要|只(?:看|用|据|依据|根据|限)|限于|"
    r"\b(?:abstract|page|chapter|section|pp?\.\s*\d|solely|exclusively)\b",
    re.I,
)
COLLECTION = re.compile(
    r"构造|构建|收集|采集|编写|标注|创建|生成|编制|"
    r"\b(?:creat|construct|collect|annotat|generat|gather)(?:e|es|ed|d|ing|ion|ions)?\b",
    re.I,
)
DATA = re.compile(
    r"语料|数据集|训练数据|样本|问题|问答对|标注者|"
    r"\b(?:data ?sets?|corpus|corpora|examples?|samples?|questions?|annotators?)\b",
    re.I,
)
DIMENSIONS = re.compile(r"维度|哪些方面|哪几个方面|\b(?:dimensions?|aspects?|criteria)\b", re.I)
EVALUATE = re.compile(r"评估|评判|评价|评测|衡量|\b(?:assess\w*|evaluat\w*|judg\w*|measur\w*)\b", re.I)
ARCH = re.compile(r"子层|注意力|残差|网络层|transformer|sub[- ]?layer|attention|residual", re.I)
NORMALIZE = re.compile(r"归一化|规范化|\bnormali[sz]\w*\b", re.I)
ABILITY = re.compile(
    r"(?:模型|系统|读者|算法).{0,22}(?:能力|必须|需要|要求|具备)|"
    r"\b(?:capabilit(?:y|ies)|abilit(?:y|ies)|(?:models?|systems?) (?:need|have to|must)|must (?:a )?(?:model|system))\b",
    re.I,
)
SOURCE_COUNT = re.compile(
    r"来源.{0,8}(?:数量|多少|数目)|(?:几|多少).{0,5}(?:网站|来源|渠道)|"
    r"\b(?:how many|number of)\s+(?:source )?(?:sites|websites|sources)\b",
    re.I,
)
REQUIRED = re.compile(
    r"\b(?:models?|systems?|readers?|algorithms?)\s+(?:must|need to|have to|are required to)\b"
    r"|\b(?:forces?|requires?) (?:the |a )?(?:models?|systems?) to\b"
    r"|(?:模型|系统|读者|算法)(?:必须|需要|应当)",
    re.I,
)
METHOD = re.compile(
    r"(?:data(?:set)?|corpus|sample|question|example|annotation)[s ]{0,2}(?:creat|collect|construct|acquisit|annotat|prepar|gather|generat)|"
    r"(?:creat|collect|construct|annotat|gather)\w*\s+(?:the |our )?(?:data|corpus|question|examples)|"
    r"\b(?:collection|annotation|construction)\s+(?:details|procedure|process|protocol|guidelines)|"
    r"数据.{0,3}(?:构建|采集|收集|标注)|标注流程|语料构建",
    re.I,
)
AUTHOR = re.compile(
    r"\bwe (?:ask|instruct|hir|employ|creat|recruit|collect|construct|obtain|sample|annotat|generat|gather|used)\w*"
    r"|(?:annotators|workers|participants) were (?:asked|instructed)|我们(?:要求|收集|招募|构建|标注|邀请)",
    re.I,
)
PREVIOUS = re.compile(
    r"\brelated work|existing (?:data|corpora|methods)|prior work|references|bibliography|相关工作|既有数据|参考文献",
    re.I,
)
LIST = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|several|following|[2-9])\s+(?:\w+\s+){0,2}(?:dimensions|aspects|criteria)\b"
    r"|(?:dimensions|aspects|criteria)\s*(?:are|:)|(?:两|[二三四五六七八九\d])个?(?:维度|方面|评价标准)",
    re.I,
)
LAYER = re.compile(
    r"(?:pre|post)[ -]?normali[sz]|(?:normali[sz]\w*|归一化|规范化).{0,55}(?:input|output|sub[ -]?layer|before|after|输入|输出|之前|之后)",
    re.I,
)
TERMS = {
    "collection": "workers annotators participants crowdworkers construct constructed collected create created instructed asked 标注 构建 采集".split(),
    "dimensions": "dimensions dimension criteria aspects 维度 方面".split(),
    "normalization": "normalization normalisation normalize normalise normalizing normalising 归一 一化 规范".split(),
    "requirement": "must need required requires forces 必须 需要 应当".split(),
}
LABELS = {
    "collection": "数据构造方法",
    "dimensions": "评价维度定义",
    "normalization": "模型归一化位置",
    "continuation": "断词后的相邻页",
    "requirement": "任务对模型的要求",
}
HINTS = {
    "collection": "只讲本研究的操作，不要把相关工作或对照组的方法写成作者的做法。按每个子问题分别作答，先写作者让谁做什么、有什么约束，再回答其他问题。不要补充题目未要求的工时、报酬或成绩。",
    "dimensions": "先核对原文明确列出的评价维度，再说明其下属指标。不要把某一个维度的子指标当成全部维度。",
    "normalization": "根据方法原文，分别核实所用方法的名称和位置，区分输入与输出。",
}
VERSIONED = re.compile(
    r"(?<![a-zA-Z0-9])([A-Za-z][A-Za-z0-9_-]{1,28}[ -][vV]?\d{1,3}\.\d{1,3})(?![\da-zA-Z]|\.\d)"
)


def version_mentions(query, sources):
    """A dataset identifier can appear in a naming passage, separate from a method.

    Keep this passage visible as a location, not as proof of the entire claim.
    Do not exempt version numbers from ordinary quantity checks.
    """
    rows = [" ".join(s["text"][:1150].split()) for s in sources]
    result = {}
    for label in dict.fromkeys(VERSIONED.findall(query)):
        base, number = re.split(r"[ -][vV]?(?=\d+\.\d+$)", label)
        if base.upper() in {"F1", "BLEU", "ROUGE", "SCORE", "EM", "USD", "GPU", "HIT", "ACC"}:
            continue
        prefix = r"(?<![a-z0-9])" + re.escape(base)
        names = re.compile(prefix + r"(?![a-z0-9])", re.I)
        occurrences = {m[0] for row in rows for m in names.finditer(row)}
        # A lowercased request may refer to an acronym. Avoid matching
        # generic text such as "using 2.5 million examples".
        if not occurrences or not any(sum(c.isupper() for c in name) >= 2 for name in occurrences | {base}):
            continue
        pattern = re.compile(prefix + r"[ -]v?" + re.escape(number) + r"(?![a-z0-9]|\.\d)", re.I)
        result[label] = [i for i, row in enumerate(rows, 1) if pattern.search(row)]
        if len(result) == 3:
            break
    return result


def intent(query):
    if LIMITED.search(query):
        return None
    if DIMENSIONS.search(query) and EVALUATE.search(query):
        return "dimensions"
    if COLLECTION.search(query) and DATA.search(query):
        return "collection"
    if ARCH.search(query) and NORMALIZE.search(query):
        return "normalization"
    return None


def relevance(kind, text, heading):
    clean = " ".join(text.split())[:1000]
    if PREVIOUS.search(heading):
        return 0
    if kind == "requirement":
        if not REQUIRED.search(clean):
            return 0
        return 3 + 2 * int(bool(re.search(r"\babstract\b|摘要", heading, re.I)))
    if kind == "dimensions":
        if not LIST.search(clean) or not EVALUATE.search(heading + " " + clean):
            return 0
        return 3 + int(bool(re.search(r"(?:dimensions|criteria|aspects)\s*[:：]", clean, re.I)))
    if kind == "normalization":
        return 4 if LAYER.search(clean) and ARCH.search(clean + " " + heading) else 0
    if not AUTHOR.search(clean):
        return 0
    return 5 if METHOD.search(heading) else 2 if METHOD.search(clean) else 0


def primary(db, kind, first, query):
    """Limit the definition search to one known file and one SHA. FTS supplies candidates only."""
    did = first["doc_id"]
    candidates = sparse(db, TERMS[kind], [did], 48)
    if not candidates:
        return None
    sql = FIELDS + " WHERE c.doc_id=? AND d.sha256=? AND c.kind='paragraph' AND c.id IN ("
    rows = db.execute(
        sql + ",".join("?" for _ in candidates) + ") ORDER BY c.ordinal",
        (did, first["sha256"], *(k for k, _ in candidates)),
    )
    terms = set(index_terms(query))
    best = None
    high = 0.0
    for row in rows:
        score = relevance(kind, row["text"], row["heading"] or "")
        if not score:
            continue
        score += min(8, len(terms.intersection(index_terms(row["text"])))) / 10
        if score > high:
            best = source(row)
            high = score
    return best


def page_tail(db, hit):
    """A page-final hyphen can be followed by a footnote, page number and imprint.

    Do not cross a body paragraph, table, caption or a new section. Retrieve
    the possible continuation as a separate candidate, not a stitched quote.
    """
    if (
        hit.get("kind") != "paragraph"
        or hit.get("ordinal") is None
        or not hit.get("page")
        or not re.search(r"[a-z]{3,}[-‐]$", hit["text"].strip())
    ):
        return None
    rows = db.execute(
        FIELDS + " WHERE c.doc_id=? AND d.sha256=? AND c.ordinal>? ORDER BY c.ordinal LIMIT 7",
        (hit["doc_id"], hit["sha256"], hit["ordinal"]),
    )
    last = hit["ordinal"]
    footnote_seen = imprint_seen = False
    heading = hit.get("heading") or ""
    for row in rows:
        if row["ordinal"] != last + 1 or row["kind"] not in ("paragraph", "heading"):
            return None
        last = row["ordinal"]
        text = " ".join(row["text"].split())
        if row["page"] == hit["page"]:
            # A numbered title can be an actual section. Allow just one
            # numbered note, with its marker in the preceding text and
            # an identifiable imprint below it.
            note = re.match(r"^(\d{1,2})\s+\S", text)
            if (
                row["kind"] == "heading"
                and note
                and not footnote_seen
                and not imprint_seen
                and len(text.split()) >= 5
                and len(text) < 100
                and re.search(r"[,.]\s?" + note[1] + r"\b", hit["text"])
            ):
                footnote_seen = True
                heading = row["heading"] or ""
                continue
            if re.fullmatch(r"\d{1,5}", text):
                continue
            if len(text) > 240 or not re.search(r"^Proceedings of |©|c⃝|\bcopyright\b", text, re.I):
                return None
            imprint_seen = True
            continue
        if (
            row["page"] == hit["page"] + 1
            and (not footnote_seen or imprint_seen)
            and (row["heading"] or "") == heading
            and row["kind"] == "paragraph"
            and re.match(r"[a-z]{2,16}\b", text)
            and 35 <= len(text) <= 1300
        ):
            return source(row)
        return None
    return None


def extend(query, scope, sources):
    """At most one match per role per work and two possible continuations in total."""
    kind = intent(query)
    if not kind or not sources or not 1 <= len(scope) <= 4:
        return sources, []
    first = {}
    for row in sources:
        key = row.get("doc_id")
        if key in scope and row.get("sha256"):
            first.setdefault(key, row)
    if not first:
        return sources, []
    notes = []
    front = []
    tails = []
    selected = {s["id"]: s for s in sources if s.get("id") is not None}
    if len(selected) != len(sources):
        return sources, []
    roles = [kind]
    if kind == "collection" and ABILITY.search(query):
        roles.append("requirement")
    with connect() as db:
        for role in roles:
            for item in first.values():
                row = primary(db, role, item, query)
                if row:
                    if not any(p["id"] == row["id"] for p in front):
                        existing = selected.pop(row["id"], row)
                        front.append(
                            {**existing, "signals": {**existing.get("signals", {}), "section_probe": role}}
                        )
                    notes.append({"kind": role, "id": row["id"]})
        if kind == "collection":
            for hit in sources:
                if hit.get("doc_id") not in first or hit.get("sha256") != first[hit["doc_id"]]["sha256"]:
                    continue
                neighbor = page_tail(db, hit)
                if (
                    neighbor
                    and neighbor["id"] not in selected
                    and not any(r["id"] == neighbor["id"] for r in front + tails)
                ):
                    tails.append({**neighbor, "signals": {"continuation_of": hit["id"]}})
                    notes.append({"kind": "continuation", "id": neighbor["id"], "from_id": hit["id"]})
                if len(tails) >= 2:
                    break
    if not notes:
        return sources, []
    return front + tails + list(selected.values()), notes


def describe_checks(probes, sources):
    """Number entries only after context truncation. Never refer to an absent page."""
    refs = {s["id"]: i for i, s in enumerate(sources, 1) if s.get("id") is not None}
    checks = []
    for p in probes:
        if p["id"] not in refs or ("from_id" in p and p["from_id"] not in refs):
            continue
        check = {"kind": p["kind"], "ref": refs[p["id"]]}
        if "from_id" in p:
            check["from_ref"] = refs[p["from_id"]]
        checks.append(check)
    return checks


def hint(query, checks, labels):
    """Only point at passages. Do not add facts, equate aliases or supply answers."""
    lines = [HINTS[intent(query)]]
    for kind in dict.fromkeys(c["kind"] for c in checks):
        if kind == "continuation":
            continue
        refs = "、".join(f"[{c['ref']}]" for c in checks if c["kind"] == kind)
        lines.append(f"{LABELS[kind]}的候选段落 {refs}，需与所问对象和条件逐项吻合。")
    for c in checks:
        if "from_ref" in c:
            lines.append(f"[{c['from_ref']}] 的最后一个词可能接续到 [{c['ref']}]。两段为独立证据。")
    for label, refs in labels.items():
        if refs:
            lines.append(f"{label} 版本标记见 " + "、".join(f"[{i}]" for i in refs) + "。")
    if labels:
        lines.append(
            "用“作者”作为第一句的主语，具体写出数据准备的方法和要求。方法段未写明版本号时，不要复述问题中的版本名。"
        )
    if any(c["kind"] == "requirement" for c in checks):
        lines.append("对模型的能力要求单独写一句，只引直接陈述任务要求的段落，完整保留各个条件和相应动作。")
    if intent(query) == "collection" and SOURCE_COUNT.search(query):
        lines.append(
            "区分数据来源数与数据条目数。把来源类型与来源数量写在同一句中，省略未被问到的筛选和总样本数。"
        )
    return "\n" + "\n".join(lines)
