"""Extract first-page author groups with geometric and explicit marker evidence."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from .db import connect
from .retrieval import FIELDS, source

MARK = r"†‡∗⋆*✝§¶#♣♢♦♠★※+"
PREFIX = re.compile(r"^([\d" + MARK + r"]+)\s*")
TRAILING = re.compile(r"\s*([,\d" + MARK + r"]+)\s*$")
AUTHOR_REQUEST = re.compile(
    r"作者(?:都有|包括|是|有谁|都有谁|姓名|名单|信息|列表|来自|的?机构|的?单位|分别|及|和|与)|"
    r"(?:列出|有哪些|哪几位|哪位|第一|第[一二三四五六七八九十\d]+|通讯|共同).{0,6}作者|"
    r"署名|隶属|所属(?:的)?机构|任职|机构(?:有|信息|是)|单位(?:有|是)|"
    r"\b(?:authors?|affiliations?|institutions?)\b.*(?:list|affiliation|institut|who|names?)|"
    r"\b(?:who (?:are|wrote|authored)|list (?:the )?authors|affiliations?)\b",
    re.I,
)
ORG = re.compile(
    r"(?:\b(?:Universit\w*|College|Institut\w*|Department|School|Lab(?:orator(?:y|ies))?s?|"
    r"Research|Academy|Academia|Centre|Center|Faculty|Corporation|Foundation|Polytechnic|"
    r"DeepMind|Google|OpenAI|Meta AI|Microsoft|Anthropic|Mila|FAIR|Facebook|Hugging Face|NVIDIA|"
    r"MIT|CMU|GenAI|Stanford|Oxford|Berkeley|Alibaba|Tencent|Amazon|Baidu|Huawei|ETH Zurich)\b|"
    r"大学|研究院|研究所|学院|研究中心|实验室|工程中心|集团|有限公司)",
    re.I,
)
NOISE = re.compile(
    r"arxiv|preprint|proceedings|copyright|correspondence|contribution|contributed|"
    r"provided proper|manuscript|journal|conference|[a-z]@|www\.|https?://|@|work (?:done|performed)|"
    r"published (?:in|as)|technical report|^[\[(]?(?:19|20)\d{2}|^[^\w]*$",
    re.I,
)
ABSTRACT = re.compile(r"^(?:abstract|摘\s*要)(?=$|[.\s:：—-])\s*[.:：—-]?\s*", re.I | re.M)
END = re.compile(
    r"^(?:[1I]\s*[\.\s]?\s*)?(?:Introduction|Key\s*words|Index terms|Motivation|引言|关键词|绪论)\b", re.I
)


def normalized(s):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", s).casefold())


def stripped(line):
    return unicodedata.normalize("NFKC", line).strip(" \t,;，。•")


def title_cutoff(rows, title, max_y):
    key = normalized(title)
    matched = [
        r["bbox"][3]
        for r in rows
        if r["bbox"][1] < max_y and len(normalized(r["text"])) >= 7 and normalized(r["text"]) in key
    ]
    return max(matched, default=0) - 1


def split_names(text):
    """Return only name-like spans. Keep author symbols for explicit affiliation mapping."""
    text = re.sub(r"(?<=[A-Za-z])\s+([\u0300-\u036f])", r"\1", text)
    text = stripped(text)
    text = re.sub(r"([" + MARK + r"])\s+(?=\d)", r"\1", text)
    text = re.sub(r"([\w.])\s*([" + MARK + r" ]*\d{1,2})\s+(?=[A-ZÀ-Þ])", r"\1\2, ", text)
    for part in re.split(r",\s*(?!\d)|\s+(?:and|&)\s+|[;，、]|(?<=\d)\s+(?=[A-Z])", text):
        part = re.sub(r"^(?:and |& )", "", part.strip().strip("!"))
        marks = TRAILING.search(part)
        name = TRAILING.sub("", part).strip(" · ")
        if not name or NOISE.search(name) or ORG.search(name) or len(name) > 84:
            continue
        if re.fullmatch(r"[\u3400-\u9fff·]{2,6}", name):
            pass
        elif (
            not 2 <= len(name.split()) <= 7
            or not name[0].isupper()
            or not re.fullmatch(r"[^\W\d_][\w\- '’.À-ž]+", name)
        ):
            continue
        elif sum(w[0].isupper() for w in name.split()) < 2 or name.lower().startswith(
            ("the ", "this ", "we ", "in ")
        ):
            continue
        yield name, set(marks[1].replace(",", "")) if marks else set()


def extract_abstract(rows):
    # Long publisher blocks are split for retrieval but keep one PDF bbox.
    # Group contiguous pieces locally without mutating any citation anchors.
    grouped = []
    for r in rows:
        if grouped and r["bbox"] == grouped[-1]["bbox"] and r.get("kind") == grouped[-1].get("kind"):
            grouped[-1]["text"] += "\n" + r["text"]
        else:
            grouped.append(dict(r))
    rows = grouped
    marker = next((r for r in rows if ABSTRACT.search(r["text"][:105])), None)
    if not marker:
        # Some publishers place one unlabelled summary between the byline and Introduction.
        intro = next((r["bbox"][1] for r in rows if END.match(r["text"].strip())), 0)
        lead = [
            r
            for r in rows
            if r["bbox"][1] < intro
            and len(r["text"]) > 330
            and re.match(r"^(?:We |In this (?:paper|work)|This paper|本文)", r["text"])
        ]
        return " ".join(lead[0]["text"].split())[:2300] if len(lead) == 1 else ""
    parts = []
    x0, y0, x1, _ = marker["bbox"]
    center = (x0 + x1) / 2
    # Only blocks on the column carrying the Abstract marker, aligned below it.
    for r in rows:
        a, b, c, _ = r["bbox"]
        text = r["text"]
        if r is marker:
            text = ABSTRACT.split(text, maxsplit=1)[-1]
        elif b < y0 + 2:
            continue
        elif a < center + 12 and (
            END.match(text.strip())
            or (r.get("kind") == "ocr" and any(END.match(x.strip()) for x in text.splitlines()[:4]))
            or (parts and r.get("kind") in ("caption", "heading") and len(text.strip()) < 100)
        ):
            break
        elif not a - 18 <= center <= c + 18:
            continue
        elif parts and len(" ".join(parts)) > 280 and len(text) < 65 and not text[:1].islower():
            break
        lines = []
        for line in text.splitlines():
            line = line.strip()
            if END.match(line):
                return " ".join(" ".join([*parts, *lines]).split())[:5200]
            if "arxiv:" in line.casefold() or "@" in line:
                continue
            if r.get("kind") == "ocr" and len(line) <= 3 and line.isascii():
                continue
            if line:
                lines.append(line)
        if lines:
            parts.extend(lines)
        if sum(len(x) for x in parts) > 4800:
            break
    return " ".join(" ".join(parts).split())[:5200]


def layout(blocks, title, known=""):
    rows = sorted(blocks, key=lambda r: (round(r["bbox"][1] / 3), r["bbox"][0]))
    start = min((r["bbox"][1] for r in rows if ABSTRACT.search(r["text"][:105])), default=345)
    lower = title_cutoff(rows, title, start)
    names = []
    inst = []
    for r in rows:
        a, b, c, d = r["bbox"]
        foot = b >= start
        if b < lower or (foot and not re.search(r"(?m)^[\d" + MARK + r"]{1,5}\s*[A-Z]", r["text"])):
            continue
        for line in r["text"].splitlines():
            clean = stripped(line)
            if clean.startswith("All authors from "):
                clean = clean.removeprefix("All authors from ").split(",")[0]
            if not clean or NOISE.search(clean) or len(clean) > 370:
                continue
            if ORG.search(PREFIX.sub("", clean)) and len(clean) < 220:
                for part in re.split(r"[;；]|,\s*(?=\d[A-Z])", clean):
                    item = part.strip()
                    marker = PREFIX.match(item)
                    name = PREFIX.sub("", item).strip(" ,.")
                    if (foot and not marker) or not ORG.search(name) or not 2 <= len(name) < 130:
                        continue
                    if (
                        name.endswith((" work", " methods"))
                        or len(name.split()) > 13
                        or re.search(r"\b(?:we|these|our|which|using|used|have|that|can)\b", name, re.I)
                    ):
                        continue
                    inst.append(
                        {
                            "text": name,
                            "marks": set(marker[1]) if marker else set(),
                            "row": r,
                            "cx": (a + c) / 2,
                        }
                    )
            elif not foot and len(clean) >= 2:
                parsed = list(split_names(clean))
                if not parsed and len(clean.split()) > 7 and known:
                    candidates = [
                        x.strip() for x in known.split(",") if 4 < len(x.strip()) < 70 and " " in x.strip()
                    ]
                    matched = [x for x in candidates if x in clean]
                    if len(matched) >= 2:
                        parsed = [(x, set()) for x in sorted(matched, key=lambda v: clean.index(v))]
                for name, marks in parsed:
                    names.append({"name": name, "marks": marks, "row": r, "cx": (a + c) / 2})
    result = []
    seen = set()
    for person in names:
        r = person["row"]
        if person["name"] in seen:
            continue
        seen.add(person["name"])
        exact = [i for i in inst if i["marks"] & person["marks"]]
        same = [i for i in inst if i["row"] is r]
        nearby = [
            i
            for i in inst
            if -2 <= i["row"]["bbox"][1] - r["bbox"][3] <= 14
            and abs(i["cx"] - person["cx"]) < 26
            and i["row"] is not r
        ]
        if exact:
            matches, how = exact, "marker"
        elif same and len({i["text"] for i in same}) == 1 and not same[0]["marks"]:
            matches, how = same[:1], "block"
        elif len(nearby) == 1 and not nearby[0]["marks"] and r.get("kind") != "ocr":
            matches, how = nearby, "column"
        else:
            matches, how = [], "unassigned"
        result.append(
            {
                "name": person["name"],
                "affiliations": list(dict.fromkeys(i["text"] for i in matches)),
                "method": how,
                "ordinal": r["ordinal"],
                "anchor_ordinals": list(
                    dict.fromkeys([r["ordinal"], *(i["row"]["ordinal"] for i in matches)])
                ),
            }
        )
    return {
        "byline": result[:140],
        "affiliations": list(dict.fromkeys(i["text"] for i in inst))[:35],
        "abstract": extract_abstract(rows),
    }


def first_page(doc_id):
    with connect() as db:
        return [
            source(row)
            for row in db.execute(
                FIELDS + "WHERE c.doc_id=? AND c.page=1 ORDER BY ordinal LIMIT 280", (doc_id,)
            )
        ]


def header(doc_id, title, known=""):
    return layout(first_page(doc_id), title, known)


def authors_answer(query, scope):
    """Only answer a direct byline request. Avoid treating 'what did the authors do' as one."""
    if (
        len(scope) != 1
        or not AUTHOR_REQUEST.search(query)
        or re.search(
            r"为什么|如何|怎么|提出|贡献|采用|发现|结论|认为|目的|任务|实验|训练|资助|邮箱|电子邮件|通讯作者|第一作者|"
            r"第[一二三四五六七八九十\d]+作者|共同作者|who .*propos|what (?:did|was|is the method)",
            query,
            re.I,
        )
    ):
        return None
    rows = first_page(scope[0])
    if not rows or rows[0].get("kind") == "ocr":
        return None
    with connect() as db:
        known = db.execute("SELECT authors FROM documents WHERE id=?", (scope[0],)).fetchone()
    data = layout(rows, rows[0]["title"], known[0] if known else "")
    if (
        not data["byline"]
        or len(data["byline"]) > 90
        or (known and known[0].count(", ") >= len(data["byline"]) + 1)
    ):
        return None
    grouped = defaultdict(list)
    for person in data["byline"]:
        grouped[tuple(person["affiliations"])].append(person)
    evidence = []
    index = {}
    blocks = {r["ordinal"]: r for r in rows}
    claims = []
    for labs, authors in grouped.items():
        refs = []
        for person in authors:
            for o in person["anchor_ordinals"]:
                if o not in index:
                    item = {**blocks[o], "signals": {"byline": True}, "score": 1.0, "heading": "首页署名区"}
                    # Respect contact privacy. The local source jump still shows the unmodified PDF.
                    item["text"] = "\n".join(t for t in item["text"].splitlines() if "@" not in t)
                    index[o] = len(evidence) + 1
                    evidence.append(item)
                refs.append(index[o])
        refs = list(dict.fromkeys(refs))
        names = "、".join(p["name"] for p in authors)
        label = " / ".join(labs) if labs else "未能可靠匹配机构"
        cite = "".join("[" + str(i) + "]" for i in refs)
        claims.append(
            {
                "claim": label + " · " + names + " " + cite,
                "refs": refs,
                "status": "anchored",
                "missing": [],
                "reason": "首页姓名与机构按脚注、同块或相邻署名列匹配。机构缺失时不推断。",
            }
        )
    return evidence, claims
