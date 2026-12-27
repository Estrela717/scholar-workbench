"""Locate a reported score by the printed table, both header levels and a row.

The grid is reconstructed from the PDF by the reader, independently of the
paragraph index. Only accept a cell when it also has a corresponding, same-page
source in that index. No document names, fixed pages or expected scores enter
the lookup.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Translation directions are ordered. Reversing them changes the task.
_LANGS = {
    "EN": ("英", "english"),
    "DE": ("德", "german"),
    "FR": ("法", "french"),
    "ZH": ("中", "chinese"),
    "ES": ("西", "spanish"),
    "JA": ("日", "japanese"),
    "RU": ("俄", "russian"),
    "IT": ("意", "italian"),
    "PT": ("葡", "portuguese"),
    "KO": ("韩", "korean"),
    "AR": ("阿", "arabic"),
    "CS": ("捷", "czech"),
    "NL": ("荷", "dutch"),
    "FI": ("芬", "finnish"),
    "RO": ("罗", "romanian"),
    "TR": ("土", "turkish"),
}
_LANG_CODES = {name: code for code, words in _LANGS.items() for name in (*words, code.lower())}
_CHARS = "".join(words[0] for words in _LANGS.values())
_WORDS = "|".join(words[1] for words in _LANGS.values())
_PAIR = re.compile(
    rf"(?<![a-z])([a-z]{{2}})\s*(?:[-→/]|->|\bto\b)\s*([a-z]{{2}})(?![a-z])"
    rf"|(?<![a-z])({_WORDS})(?:[-\s]*(?:to|→)[-\s]*|[-/])({_WORDS})(?![a-z])"
    rf"|([{_CHARS}])(?:语|文)?\s*(?:翻译为|翻译成|译成|译为|翻译|译|到|至|转|→|->|[-/])?\s*([{_CHARS}])"
)
METRIC = re.compile(
    r"(?<![a-z])(?:sacrebleu|bleu(?:[- ]?\d(?![\d.]))?|chrf\+{0,2}|rouge[- ]?[12l]|meteor|comet|"
    r"f1(?:[- ]score)?|accuracy|precision|recall|perplexity|ppl|wer|cer|auc|acc)(?![a-z])|准确率|精确率|召回率|困惑度",
    re.I,
)
METRIC_NAMES = {
    "准确率": "accuracy",
    "acc": "accuracy",
    "精确率": "precision",
    "召回率": "recall",
    "困惑度": "ppl",
    "perplexity": "ppl",
    "f1score": "f1",
}
NUMBER = re.compile(r"[+−-]?\d+(?:[.,]\d+)?%?")
TABLE = re.compile(r"(?:表格?|(?<![a-z])table)\s*(?:第|no\.?|#)?\s*(\d+(?:\.\d+)*)", re.I)
PAGE = re.compile(r"(?:第\s*)?(\d{1,5})\s*页|(?<![a-z])(?:page|p\.)\s*(\d{1,5})(?!\d)", re.I)
CAPTION = re.compile(r"^\s*(?:table|表)\s*(\d+(?:\.\d+)*)\s*[:.：]", re.I)
BRACKET_REF = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]")
DASHES = str.maketrans("‐‑‒–—−", "------")


def plain(s):
    return unicodedata.normalize("NFKC", str(s or "")).casefold().translate(DASHES)


def key(s):
    return re.sub(r"[^a-z0-9+\u4e00-\u9fff]+", "", plain(s))


def metric_name(s):
    k = key(s)
    return METRIC_NAMES.get(k, k)


def directions(s):
    found = []
    for m in _PAIR.finditer(plain(s)):
        a, b = [x for x in m.groups() if x]
        if a not in _LANG_CODES or b not in _LANG_CODES:
            continue
        pair = _LANG_CODES[a] + "-" + _LANG_CODES[b]
        if pair not in found:
            found.append(pair)
    return found


def row_key(label):
    return key(re.sub(r"\bmodel\b", "", BRACKET_REF.sub("", plain(label))))


@dataclass(frozen=True)
class Request:
    text: str
    metric: str
    axes: tuple[str, ...]
    number: str | None
    page: int | None
    region: str
    same_page: bool
    years: tuple[str, ...]


def _localized_numbers(text):
    """Convert Chinese table and page labels without rewriting model names or scores."""
    digits = "零一二三四五六七八九"
    count = rf"([{digits}十]{{1,3}})"

    def substitute(m):
        label = m[1]
        if label.count("十") == 1:
            tens, ones = label.split("十")
            if len(tens) > 1 or len(ones) > 1:
                return label
            return str((digits.index(tens) if tens else 1) * 10 + (digits.index(ones) if ones else 0))
        return "".join(str(digits.index(x)) for x in label if x in digits) or label

    text = re.sub(r"(?<=表)" + count + "(?![零一二三四五六七八九十百])", substitute, text)
    return re.sub(count + r"(?=\s*页)", substitute, text)


def parse(query, history=""):
    text = _localized_numbers(plain(query).strip())
    metrics = {metric_name(m[0]) for m in METRIC.finditer(text)}
    # A follow-up can inherit the subject, never the previous file/page limit.
    if (
        history
        and not metrics
        and re.search(r"^(?:那|那么|再|改|只|换|请|表|第|对照|比较|正文|摘要|what about)", text)
    ):
        prior = parse(history)
        if prior and not re.search(r"训练时间|耗时|功耗|作者|参数量|费用|成本|flops|time|cost", text):
            subject = PAGE.sub("", TABLE.sub("", prior.text))
            subject = re.sub(
                r"\b(?:abstract|body|table|prose)\b|摘要|正文|只看|同一?页|表格|段落", "", subject
            )
            if directions(text):
                subject = _PAIR.sub("", subject)
            if re.search(r"\b(?:big|base|large|small)\b", text):
                subject = re.sub(r"\b(?:big|base|large|small)\b", "", subject)
            text += " " + subject
            metrics = {metric_name(m[0]) for m in METRIC.finditer(text)}
    tables = {m[1] for m in TABLE.finditer(text)}
    pages = {int(m[1] or m[2]) for m in PAGE.finditer(text)}
    axes = directions(text)
    if not metrics and tables and axes and re.search(r"成绩|分数|得分|得了几分|\bscore\b", text):
        if not re.search(r"训练|费用|成本|flops|time|cost|loss|损失|速度", text):
            metrics = {"score"}
    if not metrics or not (axes or tables):
        return None
    if not tables and not re.search(
        r"多少|得分|成绩|分数|报告|结果|给出|列出|是多少|what|how (?:many|much)|score|report|[?？]", text
    ):
        return None
    if re.search(r"如何计算|怎么计算|为什么|定义|评估方法|计算方法|what is (?:the )?definition|why\b", text):
        return None
    # Preserve the ordinary research workflow for questions about methods.
    if not tables and not re.search(r"[a-z]{3,}", METRIC.sub("", _PAIR.sub("", text))):
        return None
    prose = bool(re.search(r"正文|结果段|段落|同页文字|正文描述|body|prose|paragraph|main text", text))
    summary = bool(re.search(r"摘要|abstract", text))
    tab = bool(tables or re.search(r"表格|表中|表内|表里|表与|表和|表的|只看表|原表|\btable\b", text))
    region = "auto"
    if tab:
        region = (
            "all" if prose and summary else "compare" if prose else "table_abstract" if summary else "table"
        )
    elif prose or summary:
        region = "text" if prose and summary else "body" if prose else "abstract"
    if len(pages) > 1 or len(tables) > 1 or len(metrics) > 1:
        region = "ambiguous"
    return Request(
        text,
        next(iter(metrics)),
        tuple(axes),
        next(iter(tables), None),
        next(iter(pages), None),
        region,
        bool(pages or re.search(r"同页|同一页|same page", text)),
        tuple(re.findall(r"wmt\s*['-]?(\d{2,4})", text)),
    )


def intersects(box, other):
    return bool(
        box
        and other
        and len(box) == len(other) == 4
        and min(box[2], other[2]) > max(box[0], other[0])
        and min(box[3], other[3]) > max(box[1], other[1])
    )


def cell_box(grid, r, c):
    boxes = grid.get("cell_boxes") or []
    return boxes[r][c] if r < len(boxes) and c < len(boxes[r]) else None


def marked(grid, r, c):
    flags = grid.get("uncertain_cells") or []
    return bool(r < len(flags) and c < len(flags[r]) and flags[r][c])


def is_value(s):
    return bool(NUMBER.fullmatch(str(s or "").strip()))


def _headers(rows, first):
    """Build a path per column, using spans only above the leaf labels.

    Row headers like 'Model' on an otherwise empty line do not cancel the
    parent label. Never fill blank leaf cells from the preceding column.
    """
    relevant = [r for r in range(first) if any(key(s) for s in rows[r][1:])]
    if not relevant:
        return
    for c in range(1, len(rows[0])):
        path = []
        for r in relevant:
            col = c
            if r != relevant[-1]:
                while col > 1 and not key(rows[r][col]):
                    col -= 1
            if key(rows[r][col]):
                path.append((r, col, str(rows[r][col]).strip()))
        if path and path[-1][:2] == (relevant[-1], c):
            yield c, path


def _row_matches(rows, first, query):
    q = plain(query).replace("大模型", " big ").replace("基础模型", " base ")
    q = re.sub(r"\bmodel\b", "", q)
    candidates = []
    for i, row in enumerate(rows[first:], first):
        label = BRACKET_REF.sub("", str(row[0] or "")).strip()
        tag = row_key(label)
        if not tag or len(label) > 115 or label.isdecimal() or len(tag) < 2:
            continue
        words = [x for x in re.findall(r"[a-z0-9+]+|[\u4e00-\u9fff]+", plain(label)) if x != "model"]
        if not words:
            continue
        if any(not re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", q) for w in words):
            if len(words) < 2 or tag not in key(q):
                continue
        candidates.append((len(tag), i, label))
    if not candidates:
        return []
    # A short, otherwise identical prefix is not a separate target.
    return [
        (i, label)
        for n, i, label in candidates
        if not any(row_key(label) in row_key(other) and n < k for k, _, other in candidates)
    ]


def _column_matches(rows, first, request):
    candidates = []
    q = key(request.text)
    for c, path in _headers(rows, first):
        labels = [t for _, _, t in path]
        metrics = {metric_name(m[0]) for t in labels for m in METRIC.finditer(t)}
        if len(metrics) != 1 or (request.metric != "score" and metrics != {request.metric}):
            continue
        axes = {a for t in labels for a in directions(t)}
        if request.axes:
            if len(axes) != 1 or not axes.issubset(request.axes):
                continue
            name = next(iter(axes))
        else:
            if axes:
                continue
            extra = [t for t in labels if not METRIC.search(t)]
            if extra and any(key(t) not in q for t in extra):
                continue
            name = " / ".join(extra)
        candidates.append((c, path, name))
    return candidates


def _match_source(raw, box, content, grid, numeric=False):
    matches = []
    for item in raw:
        if not intersects(box or grid["bbox"], item["bbox"]):
            continue
        if numeric:
            valid = bool(re.search(r"(?<![\d.])" + re.escape(content) + r"(?![\d.])", item["text"]))
        else:
            valid = key(content) in key(item["text"])
        if valid:
            hits = item["bbox"]
            area = max(0, hits[2] - hits[0]) * max(0, hits[3] - hits[1])
            matches.append((area, item))
    return min(matches, key=lambda m: m[0])[1] if matches else None


def matches_printed_words(words, box, text, numeric):
    """Read the native glyph run in this box, independently of the table extractor.

    Blocks can span several columns. A value merely present elsewhere in that
    block cannot validate the requested cell.
    """
    candidates = [
        w for w in words if box[0] <= (w[0] + w[2]) / 2 <= box[2] and box[1] <= (w[1] + w[3]) / 2 <= box[3]
    ]
    by_line = sorted(candidates, key=lambda w: (round((w[1] + w[3]) / 6), w[0]))
    printed = "".join(w[4] for w in by_line)
    if numeric:
        return plain(printed) == plain(text)
    return bool(key(text)) and key(printed) == key(text)


def resolve_cells(grid, raw, request, words=None):
    """Return (proofs, warnings). Unclear, empty or duplicated fields stay unresolved."""
    rows = grid.get("rows") or []
    if not rows or not grid.get("bbox") or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
        return [], ["表格的行列数不一致"]
    first = next((i for i, r in enumerate(rows) if r[0] and any(is_value(s) for s in r[1:])), None)
    if not first:
        return [], ["无法区分表头和数值行"]
    matches = _row_matches(rows, first, request.text)
    if not matches:
        return [], ["没有唯一匹配的模型行，请写明行名和版本"]
    columns = _column_matches(rows, first, request)
    output = []
    warnings = []
    for axis in request.axes or ("",):
        cols = [p for p in columns if p[2] == axis or not request.axes]
        if len(cols) != 1:
            warnings.append(f"{axis or request.metric} 的指标列缺失或不唯一")
            continue
        c, headers, direction = cols[0]
        for i, label in matches:
            if sum(row_key(n) == row_key(label) for _, n in matches) > 1:
                warnings.append("同一行名在表中出现多次")
                continue
            value = str(rows[i][c] or "").strip()
            indices = [(i, c), (i, 0), *((r, j) for r, j, _ in headers)]
            if not is_value(value) or any(marked(grid, r, j) for r, j in indices):
                warnings.append("目标单元格为空、读数异常或需要人工校订")
                continue
            coords = [cell_box(grid, r, j) for r, j in indices]
            if not all(coords):
                warnings.append("没有完整的单元格坐标")
                continue
            col_box = coords[-1]
            value_box = coords[0]
            if max(value_box[0], col_box[0]) >= min(value_box[2], col_box[2]) or min(
                value_box[3], coords[1][3]
            ) <= max(value_box[1], coords[1][1]):
                warnings.append("数值与行名或末级表头的坐标未对齐")
                continue
            if words is not None and not all(
                matches_printed_words(words, box, str(rows[r][j]).strip(), k == 0)
                for k, ((r, j), box) in enumerate(zip(indices, coords))
            ):
                warnings.append("原页文字的位置与解析出的单元格不一致")
                continue
            anchors = [
                _match_source(raw, box, str(rows[r][j]).strip(), grid, k == 0)
                for k, ((r, j), box) in enumerate(zip(indices, coords))
            ]
            if not all(anchors):
                warnings.append("原文索引无法同时核准表头、行名和读数")
                continue
            output.append(
                dict(
                    row=i + 1,
                    column=c + 1,
                    name=label,
                    value=value,
                    axis=direction,
                    headers=[name for _, _, name in headers],
                    boxes=coords,
                    bbox=grid["bbox"],
                    region_bbox=grid.get("region_bbox"),
                    metric=next(metric_name(m[0]) for _, _, name in headers for m in METRIC.finditer(name)),
                    table=grid.get("printed_number"),
                    mode=grid.get("mode"),
                    # Give the reviewer the whole row with grouped field names, not just
                    # an unlabelled list of numbers. Preserve empty neighbouring cells.
                    review_fields=[
                        {"position": j + 1, "field": [h[2] for h in path], "content": rows[i][j]}
                        for j, path in _headers(rows, first)
                    ],
                    anchors=anchors,
                )
            )
    return output, list(dict.fromkeys(warnings))
