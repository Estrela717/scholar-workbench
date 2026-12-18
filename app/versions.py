"""Version ordering and citation-preserving, content-based revision summaries."""

from __future__ import annotations

import difflib
import re
from collections import Counter

from .db import connect


def version_pair(a, b):
    def parse(item):
        m = re.fullmatch(r"(.+?)v(\d+)", item.get("arxiv_id", ""), re.I)
        return (m[1], int(m[2])) if m else ("", 0)

    key, av = parse(a)
    other, bv = parse(b)
    if not key or key != other or av == bv:
        return {"newer_id": None, "recommendation": "版本先后不明确，建议先对照正文再决定。"}
    chosen = a if av > bv else b
    return {
        "newer_id": chosen["id"],
        "old_version": min(av, bv),
        "new_version": max(av, bv),
        "recommendation": f"建议保留 v{max(av, bv)}。"
        + ("当前文献是较新版本。" if av > bv else "库中已有较新版本。"),
    }


def compare(a, b):
    order = version_pair(a, b)
    before, after = (b, a) if order["newer_id"] == a["id"] else (a, b)
    if not order["newer_id"] and before["created_at"] > after["created_at"]:
        before, after = after, before

    def text_key(text):
        text = re.sub(r"\[\d+(?:[\s,–-]+\d+)*\]", " ", text)
        return re.sub(r"[^\w]+", "", text.casefold())

    def blocks(item):
        with connect() as db:
            rows = db.execute(
                "SELECT id,doc_id,text,page,kind,heading FROM chunks WHERE doc_id=? AND kind!='reference' "
                "AND length(text)>45 ORDER BY ordinal LIMIT 4001",
                (item["id"],),
            ).fetchall()
            refs = db.execute(
                "SELECT count(*) FROM paper_references WHERE doc_id=?", (item["id"],)
            ).fetchone()[0]
        clean = [
            {**dict(r), "text": " ".join(r["text"].split())}
            for r in rows[:4000]
            if len(text_key(r["text"])) > 30
        ]
        return clean, refs, len(rows) > 4000

    left, n1, limited1 = blocks(before)
    right, n2, limited2 = blocks(after)
    align = difflib.SequenceMatcher(
        None, [text_key(x["text"]) for x in left], [text_key(x["text"]) for x in right], autojunk=False
    )
    counts = Counter()
    changes = []
    for op, i, j, k, end in align.get_opcodes():
        if op == "equal":
            counts["equal"] += j - i
            continue
        counts["removed"] += j - i
        counts["added"] += end - k
        for offset in range(max(j - i, end - k)):
            old = left[i + offset] if i + offset < j else None
            new = right[k + offset] if k + offset < end else None
            if len(changes) >= 80:
                break
            if old and new:
                matcher = difflib.SequenceMatcher(
                    None, old["text"].split(), new["text"].split(), autojunk=False
                )
                ratio = matcher.ratio()
                kind = "edit" if ratio >= 0.4 else "reflow"
                if kind == "edit":
                    old["mark"] = [
                        [a, b] for op, a, b, _, _ in matcher.get_opcodes() if op != "equal" and b > a
                    ]
                    new["mark"] = [
                        [a, b] for op, _, _, a, b in matcher.get_opcodes() if op != "equal" and b > a
                    ]
            else:
                ratio = 0
                kind = "add" if new else "remove"
            changes.append({"before": old, "after": new, "type": kind, "similarity": round(ratio, 3)})

    def info(item, refs):
        return {k: item[k] for k in ("id", "title", "arxiv_id", "page_count", "sha256", "filename")} | {
            "references": refs
        }

    changes.sort(key=lambda c: (c["type"] != "edit", c["type"] == "reflow", c["similarity"]))
    delta = after["page_count"] - before["page_count"]
    affected = Counter(
        c["after"]["heading"] for c in changes if c["type"] == "edit" and c["after"]["heading"]
    )
    paragraphs = [
        f"页数由 {before['page_count']} 变为 {after['page_count']}" if delta else "两份文档页数相同",
        f"识别到的参考条目由 {n1} 变为 {n2}" if n1 != n2 else f"均识别到 {n1} 条参考文献",
    ]
    if affected:
        paragraphs.append(
            "可直接对照的文字修订主要出现在 " + "、".join(h[:65] for h, _ in affected.most_common(3))
        )
    return {
        **order,
        "before": info(before, n1),
        "after": info(after, n2),
        "summary": "。".join(paragraphs) + "。",
        "counts": {k: counts[k] for k in ("equal", "added", "removed")},
        "changes": changes[:24],
        "limited": limited1 or limited2,
        "description": "按段落对齐，忽略空格、大小写及引用重编号。修改计为旧段移出和新段加入，版式拆分也可能产生差异。",
    }
