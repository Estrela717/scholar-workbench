"""Generate bibliography entries from selected, stored documents only."""

from __future__ import annotations

import re
import unicodedata

from .catalog import ARXIV

LATEX = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "^": r"\textasciicircum{}",
    "~": r"\textasciitilde{}",
}


def plain(value):
    return " ".join(
        "".join(" " if unicodedata.category(c).startswith("C") else c for c in str(value or "")).split()
    )


def escape(s):
    return "".join(LATEX.get(c, c) for c in plain(s))


def reference(paper):
    p = dict(paper)
    arxiv = p.get("arxiv_id") if ARXIV.fullmatch(p.get("arxiv_id") or "") else ""
    doi = (p.get("doi") or "").rstrip(".,")
    if not re.fullmatch(r"10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+", doi):
        doi = ""
    year = p.get("year") if re.fullmatch(r"(?:19|20)\d\d", p.get("year") or "") else ""
    title = plain(p.get("title") or p.get("filename"))
    authors = plain(p.get("authors"))
    anchor = "arXiv:" + arxiv if arxiv else "doi:" + doi if doi else "本地 PDF · " + p["sha256"][:12]
    url = "https://arxiv.org/abs/" + arxiv if arxiv else "https://doi.org/" + doi if doi else ""
    ident = re.sub(r"\W+", "", arxiv) if arxiv else p["sha256"][:12]
    parts = authors.split(", ")
    lead = (parts[0] + (" 等" if len(parts) > 1 else "")) if authors else title[:50]
    rendered = f"{authors or '作者待核'} ({year or '年份待核'}). {title.rstrip('.')}. {anchor}."
    return {
        "key": "work" + ident,
        "authors": authors,
        "title": title,
        "year": year,
        "url": url,
        "label": lead,
        "doi": doi,
        "arxiv_id": arxiv,
        "text": rendered,
        "doc_id": p["id"],
        "sha256": p["sha256"],
    }


def bibtex(entries):
    output = []
    keys = set()
    for citation in entries:
        key = citation["key"]
        if key in keys:
            key += citation["sha256"][:8]
        keys.add(key)
        fields = {
            "title": citation["title"],
            "author": citation["authors"].replace(", ", " and "),
            "year": citation["year"],
        }
        if citation["arxiv_id"]:
            fields.update(eprint=citation["arxiv_id"], archivePrefix="arXiv")
        if citation["doi"]:
            fields["doi"] = citation["doi"]
        fields["url"] = citation["url"]
        lines = ["  " + field + " = {" + escape(value) + "}" for field, value in fields.items() if value]
        output.append("@misc{" + key + ",\n" + ",\n".join(lines) + "\n}")
    return "\n\n".join(output) + "\n"
