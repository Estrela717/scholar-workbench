"""Restore section boundaries and hanging-indent bibliographies without changing passage IDs."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter

from .db import connect

REF_TITLE = re.compile(r"^(?:\d+\.?\s+)?(?:references|bibliography|参考文献)\s*[:：]?$", re.I)
APPENDIX = re.compile(
    r"^(?:\d+\.*\s*)?(?:appendi(?:x|ces)\b|supplementary material\b|附录|补充材料|index\b|索引)", re.I
)
SUPPLEMENT = re.compile(r"^(?:[A-Z]|[A-Z]\.\d+(?:\.\d+)?\.?|A\.)\s+[A-Z][A-Za-z]{2,}\b(?!.*(?:,|[A-Z]\.\s))")
SECTION = re.compile(
    r"^(\d{1,2}(?:\.\d{1,2}){0,2}|[A-Z]\.\d+(?:\.\d+)?)\.?\s+(?:[A-Z][a-zA-Z]{1,}|[\u4e00-\u9fff]{2,})"
)
ENTRY = re.compile(r"^\[([0-9]{1,4}|[A-Za-z][A-Za-z+\d-]{1,14}\d{2}[a-z]?)\]\s*")
YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")
MARKERS = re.compile(
    r"\[\s*((?:\d{1,4}\s*(?:[,，、;–—-]\s*\d{1,4}\s*)*)|(?:[A-Za-z][A-Za-z+\d-]{1,14}\d{2}[a-z]?))\s*\]"
)
JUNK = re.compile(
    r"^(?:arxiv\s*:\s*\d{4}\.\d+(?:v\d+)?\s*\[|published as (?:a |an )?conference paper\b|(?:\d+\s*)?(?:bibliography|index)\s*\d+|\d+\s*(?:bibliography|index)$|\d+$)",
    re.I,
)


def labels(text):
    """Numeric groups, bounded ranges and compact alphanumeric tags are legitimate markers."""
    seen = {}
    for match in MARKERS.finditer(text):
        for val in re.split(r"\s*[,，、;]\s*", match[1].strip()):
            span = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", val)
            if span and 0 <= int(span[2]) - int(span[1]) < 50:
                for n in range(int(span[1]), int(span[2]) + 1):
                    seen[str(n)] = None
            elif not span:
                seen[val] = None
    return list(seen)


def flat(s):
    return " ".join(unicodedata.normalize("NFKC", s).split())


def merge_text(tail, addition):
    if tail.endswith("-") and addition[:1].islower():
        return tail[:-1] + addition
    return tail + "\n" + addition


def rebuild_sections(rows, meta):
    original = meta.get("headings", [])
    outlines = {(h["page"], re.sub(r"\W+", "", h["title"]).lower()): h for h in original}
    in_refs = False
    after_refs = False
    found = []
    changed = []
    parent = ""
    indices = set(h["page"] for h in original if h["title"].strip().lower() in ("index", "索引"))
    for r in rows:
        s = flat(r["text"])
        page, kind = r["page"], r["kind"]
        level = None
        if (
            JUNK.match(s)
            or ("⊤" in s and kind == "heading")
            or (kind == "heading" and re.match(r"^\d\s*[∑Σ√−+\[]", s))
        ):
            kind = "paragraph" if kind == "heading" else kind
        elif REF_TITLE.match(s):
            in_refs = True
            kind = "heading"
            level = 1
        elif in_refs and (
            page in indices
            or (
                len(s) < 140
                and (
                    APPENDIX.match(s)
                    or (
                        SUPPLEMENT.match(s)
                        and not YEAR.search(s)
                        and not s.endswith((".", ";"))
                        and len(s.split()) <= 15
                    )
                    or (kind == "heading" and not re.search(r"\d|\[|⟨", s) and 5 < len(s) < 75)
                )
            )
        ):
            after_refs = True
            in_refs = False
            kind = "heading"
            level = 1
        elif in_refs and re.match(r"^(?:Table|Figure|Fig\.|表|图)\s*\d", s, re.I):
            in_refs = False
            after_refs = True
            kind = "caption"
        elif (
            not in_refs
            and len(s) < 135
            and (m := SECTION.match(s))
            and not re.search(r"⊤|···|^[0-9]+\s*(?:MB|GB)\b", s)
        ):
            kind = "heading"
            level = min(3, 1 + m[1].count("."))
        elif after_refs and len(s) < 120 and SUPPLEMENT.match(s) and not s.endswith("."):
            kind = "heading"
            level = min(3, 1 + s.split()[0].rstrip(".").count("."))
        elif kind == "heading":
            level = 1
        if in_refs and kind != "heading":
            kind = "reference"
        elif not in_refs and kind == "reference":
            kind = "caption" if re.match(r"^(?:Figure|Table|Fig\.|图|表)\s*\d", s) else "paragraph"
        if level and kind == "heading":
            key = (page, re.sub(r"\W+", "", s).lower())
            parent = s
            if key in outlines:
                outlines[key]["ordinal"] = r["ordinal"]
                outlines[key]["bbox"] = json.loads(r["bbox"])
            found.append(
                {
                    "title": s,
                    "page": page,
                    "ordinal": r["ordinal"],
                    "level": level,
                    "bbox": json.loads(r["bbox"]),
                }
            )
        if (kind, parent) != (r["kind"], r["heading"]):
            changed.append((kind, parent, r["id"]))
        r.update(kind=kind, heading=parent)
    # Prefer the PDF's outline, extending it only with clear missing chapter or end matter anchors.
    if len(original) >= 3:
        keep = [
            h
            for h in original
            if not JUNK.match(h["title"])
            and not re.search(r"⊤|···", h["title"])
            and not re.match(r"^\d+\s+[A-Z]\d+\b", h["title"])
        ]

        def canonical(t):
            return re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", t).strip().casefold()

        keys = {(h["page"], canonical(h["title"])) for h in keep}
        for h in found:
            t = h["title"]
            if (h["page"], canonical(t)) not in keys and (
                REF_TITLE.match(t)
                or APPENDIX.match(t)
                or (SUPPLEMENT.match(t) and not YEAR.search(t))
                or SECTION.match(t)
                or t in ("Abstract", "摘要")
            ):
                keep.append(h)
                keys.add((h["page"], canonical(t)))
        if len(keep) < 1400 and len(original) < 120:
            meta["headings"] = sorted(keep, key=lambda h: (h["page"], h.get("ordinal") or 0))
    else:
        meta["headings"] = found
    return changed


def entries_for(rows):
    rows = [
        r for r in rows if r["kind"] == "reference" and flat(r["text"]) and not JUNK.match(flat(r["text"]))
    ]
    starts = sum(bool(ENTRY.match(r["text"].lstrip())) for r in rows)
    explicit = starts >= 2 or (starts == 1 and len(rows) <= 5)
    common = Counter(flat(r["text"]) for r in rows if len(flat(r["text"])) < 100)
    left = Counter(round(json.loads(r["bbox"])[0]) for r in rows)
    indents = {
        x for x, count in left.items() if count >= 2 and any(5 <= x - y <= 23 and left[y] >= 2 for y in left)
    }
    current = None
    entries = []
    for r in rows:
        s = flat(r["text"])
        if len(s) < 2 or (common[s] >= 3 and len(s) < 100):
            continue
        parts = re.split(r"(?<=\.)\s+(?=\[\d{1,4}\]\s)", s) if explicit else [s]
        for part in parts:
            m = ENTRY.match(part)
            if explicit:
                if not m and not current:
                    continue
                start = bool(m)
            else:
                indent = round(json.loads(r["bbox"])[0]) in indents
                continuation = (
                    bool(current)
                    and len(current["text"]) < 1800
                    and (
                        (
                            indent
                            and (
                                "year" not in current
                                or not YEAR.search(part)
                                or not re.search(r"[.!?]\s*(?:\d{1,3})?$", current["text"])
                            )
                        )
                        or (
                            not YEAR.search(current["text"])
                            and len(current["text"]) < 100
                            and (
                                part[:1].islower()
                                or re.match(r"^\(?\d{4}", part)
                                or current["text"].endswith((",", "-"))
                            )
                        )
                    )
                )
                start = not continuation
            if start:
                if current:
                    entries.append(current)
                current = {
                    "label": m[1] if m else str(len(entries) + 1),
                    "text": part,
                    "page": r["page"],
                    "chunk_id": r["id"],
                }
            elif current and len(current["text"]) < 3200:
                current["text"] = merge_text(current["text"], part)
            if current and YEAR.search(part):
                current["year"] = True
    if current:
        entries.append(current)
    if not explicit and len(entries) > 8:
        # Some proceedings place a table from the appendix above its section title.
        while (
            entries
            and not YEAR.search(entries[-1]["text"])
            and not re.search(
                r"(?:arxiv:|doi\.org/|http[s]?://|in press|forthcoming)", entries[-1]["text"], re.I
            )
        ):
            if not any(YEAR.search(e["text"]) for e in entries[-6:]):
                break
            entries.pop()
    return [r for r in entries if len(r["text"]) >= 12 and (explicit or len(r["text"]) >= 25)]


def extract(doc_id):
    with connect() as db:
        result = db.execute("SELECT metadata FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not result:
            return
        meta = json.loads(result[0])
        rows = [
            dict(row)
            for row in db.execute(
                "SELECT id,ordinal,page,text,bbox,kind,heading FROM chunks WHERE doc_id=? ORDER BY ordinal",
                (doc_id,),
            )
        ]
        changed = rebuild_sections(rows, meta)
        entries = entries_for(rows)
        db.executemany("UPDATE chunks SET kind=?,heading=? WHERE id=?", changed)
        db.execute(
            "UPDATE documents SET metadata=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), doc_id)
        )
        db.execute("DELETE FROM paper_references WHERE doc_id=?", (doc_id,))
        db.executemany(
            "INSERT INTO paper_references(doc_id,label,text,page,chunk_id) VALUES(?,?,?,?,?)",
            [(doc_id, e["label"], e["text"], e["page"], e["chunk_id"]) for e in entries],
        )
