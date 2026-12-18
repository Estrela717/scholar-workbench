"""Sort local references by explicit use in the paper, keeping the contexts inspectable."""

from __future__ import annotations

import difflib
import re
from collections import defaultdict
from functools import lru_cache

from . import bibliography as bib
from . import catalog
from .db import connect

USE = re.compile(
    r"\b(?:use[ds]?|using|adopt\w*|follow\w*|based on|as in|according to|propos\w*|"
    r"outperform\w*|build\w* on|baseline|compar\w*|extend\w*|similar to|introduced|implemented|trained|"
    r"modify|inspired|replaced|apply|rely on|employ\w*)\b|基于|参照|采用|相比|借鉴|沿用|超过|改进|扩展|按照|使用",
    re.I,
)
METHOD = re.compile(
    r"model|approach|method|architecture|experiment|baseline|results|train|evaluation|analysis|ablation|"
    r"模型|方法|架构|实验|结果|训练|评估|分析|消融",
    re.I,
)
SURVEY = re.compile(
    r"(?:related (?:work|literature)|background|introduction|previous work|相关工作|引言|研究背景|文献综述)",
    re.I,
)
FAMILY = re.compile(
    r"(?<![\w.])([A-ZÀ-Þ][\wÀ-ž'’\-]{1,35})"
    r"(?:\s+et\s+al[.]?|\s+(?:and|&)\s+[A-ZÀ-Þ][\w'’\-]+)?"
    r"(?:\s*,\s*|\s*[(]\s*|\s+)((?:19|20)\d{2}[a-z]?)(?!\w|[.]\d)"
)
ARXIV_KEY = re.compile(r"(?i)(?:arxiv\s*:?\s*|abs/|pdf/)\s*(" + catalog.ID + r")(?![\d.]\d)")


def title_of(text):
    t = bib.ENTRY.sub("", bib.flat(text))
    t = re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", t)
    match = re.search(r"[“\"]([^”\"]{8,240})[”\"]", t)
    if match:
        return match[1].strip("., ")
    # Separate initials (A. B.) from sentence boundaries without editing stored references.
    t = re.sub(r"(?<!\w)([A-Z])\.\s+(?=[A-Z])", r"\1 ", t)
    parts = re.split(r"(?<=[.?!。])\s+(?=[A-Za-z0-9“\u4e00-\u9fff])", t)
    year_first = next(
        (i for i, p in enumerate(parts[:3]) if re.fullmatch(r"(?:19|20)\d{2}[a-z]?[.]", p)), None
    )
    start = year_first + 1 if year_first is not None else 1
    title = parts[start] if len(parts) > start else ""
    title = re.sub(r"(?:,?\s+(?:19|20)\d\d[a-z]?[.]?|,?\s+arXiv[: ].*)$", "", title).strip(" ,.，。")
    if not 6 <= len(title) <= 240 or re.match(
        r"^(?:In |Proceedings |https?://|CoRR\b|arXiv\b|[\[(])", title, re.I
    ):
        return ""
    return title


def author_key(text):
    if bib.ENTRY.match(text):
        return None
    full = bib.flat(text)
    year = bib.YEAR.search(full)
    if not year:
        return None
    names = re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", full[: year.start()]).strip(" (.,")
    words = re.split(r",| and | & | et al[.]?", names)[0].strip().strip(".").split()
    if not words:
        return None
    name = words[-1].strip(".,")
    if len(name) < 2 or len(name) > 34:
        return None
    return name.casefold(), year[0]


def surname_index(refs):
    """Unsuffixed citations cannot disambiguate two same-year papers by the same first author."""
    index = defaultdict(list)
    for r in refs:
        if name := author_key(r["text"]):
            block = bib.flat(r["text"])
            index[name].append((r["label"], block[: bib.YEAR.search(block).start()].casefold()))
    return {k: labels[0] for k, labels in index.items() if len(labels) == 1}


def surname_matches(text, index):
    if not index or not bib.YEAR.search(text):
        return
    for match in FAMILY.finditer(text):
        pair = index.get((match[1].casefold(), match[2]))
        if pair is None:
            continue
        label, authors = pair
        other = re.search(r"(?:\band|&)\s+([A-ZÀ-Þ][\w'’\-]+)", match[0])
        if other and not re.search(r"(?<!\w)" + re.escape(other[1].casefold()) + r"(?!\w)", authors):
            continue
        yield label, match


def make_hit(row, m, count):
    excerpt = bib.flat(row["text"][max(0, m.start() - 125) : m.end() + 92])
    return {
        "id": row["id"],
        "doc_id": row["doc_id"],
        "page": row["page"],
        "heading": row["heading"][:120],
        "quote": excerpt,
        "marker": m[0].strip()[:80],
        "grouped": count >= 3,
        "adopted": bool(USE.search(excerpt)),
        "method": bool(METHOD.search(row["heading"])),
        "background": bool(SURVEY.search(row["heading"])),
    }


def priority(hits):
    n = len(hits)
    pages = len({x["page"] for x in hits})
    score = min(3, n) + min(2, max(0, pages - 1))
    reasons = [f"正文 {n} 处 · {pages} 页"] if n else ["未可靠定位正文标记"]
    if any(x["adopted"] and not x["grouped"] for x in hits):
        score += 3
        reasons.append("存在采用、对比或扩展措辞")
    if any(x["method"] and not x["grouped"] for x in hits):
        score += 2
        reasons.append("出现在方法或实验章节")
    if hits and all(x["grouped"] for x in hits):
        score -= 2
        reasons.append("只在并列引文中出现")
    if hits and all(x["background"] for x in hits) and n < 2:
        score -= 1
        reasons.append("仅见于背景段落")
    bucket = "core" if score >= 3 else "context" if hits else "unknown"
    return score, bucket, reasons


def matching_title(query, title):
    def normalized(t):
        return "".join(re.findall(r"\w+", t.casefold()))

    a, b = normalized(query), normalized(title)
    if min(len(a), len(b)) < 6:
        return 0
    return round(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 3)


def citation_report(doc_id):
    with connect() as db:
        source = db.execute(
            "SELECT title,(SELECT max(id) FROM paper_references WHERE doc_id=d.id) AS last_ref,"
            "(SELECT max(id) FROM chunks WHERE doc_id=d.id) AS last_block,(SELECT group_concat(coalesce(target_doc_id,'')) FROM paper_references WHERE doc_id=d.id) AS links FROM documents d WHERE id=?",
            (doc_id,),
        ).fetchone()
    if not source:
        raise LookupError("找不到来源文献")
    return _report(doc_id, *source)


@lru_cache(maxsize=6)
def _report(doc_id, source_title, ref_stamp, block_stamp, links):
    with connect() as db:
        refs = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM paper_references WHERE doc_id=? ORDER BY id LIMIT 3000", (doc_id,)
            )
        ]
        labels = {r["label"] for r in refs if bib.ENTRY.match(r["text"])}
        alphabetic = surname_index(refs)
        contexts = defaultdict(list)
        for row in db.execute(
            "SELECT id,doc_id,page,heading,text FROM chunks WHERE doc_id=? AND kind NOT IN "
            "('reference','heading','formula') ORDER BY ordinal",
            (doc_id,),
        ):
            if labels and "[" in row["text"]:
                for m in bib.MARKERS.finditer(row["text"]):
                    group = bib.labels(m[0])
                    for label in set(group) & labels:
                        contexts[label].append(make_hit(row, m, len(group)))
            if alphabetic:
                for label, m in surname_matches(row["text"], alphabetic):
                    contexts[label].append(make_hit(row, m, 1))
    output = []
    for r in refs:
        hits = contexts.get(r["label"], [])
        score, bucket, reasons = priority(hits)
        key = ARXIV_KEY.search(bib.flat(r["text"]))
        query = key[1] if key else title_of(r["text"])
        output.append(
            {
                **r,
                "text": bib.flat(r["text"])[:1050],
                "query": query,
                "by_id": bool(key),
                "priority": score,
                "bucket": bucket,
                "reasons": reasons,
                "count": len(hits),
                "contexts": sorted(hits, key=lambda h: (h["grouped"], not h["adopted"], not h["method"]))[:6],
            }
        )
    output.sort(key=lambda r: (-r["priority"], -r["count"], r["id"]))
    return {
        "title": source_title,
        "items": output,
        "core": sum(r["bucket"] == "core" for r in output),
        "unmatched": sum(not r["count"] for r in output),
        "method": "参考正文频次、跨页、方法章节和采用措辞，降低单次背景及成组引文的优先级。作者年份只在唯一匹配时计入。未定位的条目保留供手动核对。",
    }
