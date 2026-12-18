"""Recompute a difference between symmetric measurements anchored to two source PDFs.

Only the original blocks can supply the numbers. A user must review the measured
quantity, units and uncertainty convention before the deterministic calculation.
References: NIST TN 1297, Appendix A, equations A-3 and A-4.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from .db import connect
from .retrieval import FIELDS, source

router = APIRouter()
INTENT = re.compile(
    r"±|不确定度|标准误差|标准不确定|测量值|误差范围|数值复算|\buncertaint(?:y|ies)\b|error bars?", re.I
)
ABSTRACT_ONLY = re.compile(r"摘要|(?:in|from|using|of)\s+(?:the\s+)?abstracts?\b", re.I)
NUM = r"(?:\d{1,13}(?:\.\d{1,14})?|\.\d{1,14})(?:[eE][+−-]?\d{1,2})?"
MATCH = re.compile(
    r"(?<![\w.,−+\-])(?P<v>[+−-]?" + NUM + r")\s*(?P<pct>[%％]?)\s*(?:±|\+\s*/\s*[-−])\s*"
    r"(?P<u>" + NUM + r")(?!\d|[eE][+−\d-]|\.\d)"
)
ASSIGN = re.compile(r"(?<!\w)([a-zA-Zα-ωΑ-Ω][a-zA-Zα-ωΑ-Ω0-9_₀-₉]{0,15})\s*(?:=|≈|:|：)\s*\(?\s*$")
WORD = re.compile(r"[a-zA-Zα-ωΑ-Ω][a-zA-Zα-ωΑ-Ω0-9_₀-₉]*|[\u4e00-\u9fff]{2,}")
CONFIDENCE = re.compile(
    r"\b(?:9[059]|68)\s*%\s*(?:C\.?I\.?|confidence|credible|C\.?L\.?)|置信区间|可信区间|"
    r"\b(?:standard deviation|std\.? dev\.?|s\.?d\.?)\b|标准差",
    re.I,
)
UNITS = [
    (r"km\s*(?:/\s*s\s*/\s*Mpc|s\s*[\-−]\s*1\s*Mpc\s*[\-−]\s*1)", "km s⁻¹ Mpc⁻¹"),
    (r"km\s*/\s*s|km\s*s\s*[\-−]\s*1", "km/s"),
    (r"m\s*/\s*s|m\s*s\s*[\-−]\s*1", "m/s"),
    (r"[%％]", "%"),
    (
        r"(?:k|M|G|T)?eV|(?:k|M|G|T)?Hz|(?:k|m|μ|n|p)?m|Mpc|kpc|pc|mag|K|°C|kg|mg|g|Pa|MPa|s|ms|μs|ns|min|h|d|yr|Gyr|Jy|mJy",
        None,
    ),
]
TRAILING_UNIT = re.compile(r"^\s*(?:[×·*/]|per\b|[−^-]\s*\d|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]|(?:s|m|pc|Mpc|kg|cm)\s*[-−]\s*\d)")


def tag(value):
    return unicodedata.normalize("NFKC", value).replace("_", "").casefold()


def number(value):
    return float(value.replace("−", "-"))


def consistent_pairs(claim, passages):
    """A value and its uncertainty must occur together with compatible units."""
    for pair in MATCH.finditer(claim):
        unit, _ = unit_after(claim[pair.end() : pair.end() + 45])

        def supports(p, pair=pair, unit=unit):
            text = p["text"]
            for candidate in MATCH.finditer(text):
                source_unit, _ = unit_after(text[candidate.end() : candidate.end() + 45])
                if (
                    number(pair["v"]) == number(candidate["v"])
                    and number(pair["u"]) == number(candidate["u"])
                    and (not unit or unit == source_unit)
                ):
                    return True
            return False

        if not any(supports(p) for p in passages):
            return False
    return True


def in_abstract(doc_id):
    from .frontmatter import extract_abstract, first_page

    rows = first_page(doc_id)
    abstract = " ".join(
        extract_abstract(sorted(rows, key=lambda r: (round(r["bbox"][1] / 3), r["bbox"][0]))).split()
    )
    return {
        r["id"]
        for r in rows
        if " ".join(r["text"].split())[:90] in abstract
        or (re.match(r"^(?:abstract|摘\s*要)\b", r["text"].strip(), re.I) and len(r["text"]) > 36)
    }


def unit_after(text):
    after = unicodedata.normalize("NFKC", text.lstrip(" \t\r\n)）]"))
    for pattern, name in UNITS:
        m = re.match(r"(?:" + pattern + r")(?![a-zA-Z])", after)
        if m:
            if TRAILING_UNIT.match(after[m.end() :]) or after[m.end() : m.end() + 1].isdigit():
                return "", True
            return name or m[0], False
    return "", bool(
        TRAILING_UNIT.match(after) or re.match(r"^[a-zA-Zμ]{1,7}(?:[/^−⁻]|\s+[a-zA-Z]{1,5}[-−])", after)
    )


def measurements(passage):
    """Candidate offsets refer to the immutable, unedited text indexed from a PDF."""
    text = passage["text"]
    for m in MATCH.finditer(text):
        left = text[: m.start()]
        right = text[m.end() :]
        before = left[-80:]
        after = right[:48]
        assigned = ASSIGN.search(before)
        symbol = assigned[1] if assigned else ""
        v, u = number(m["v"]), number(m["u"])
        if not math.isfinite(v) or not 1e-90 <= u <= 1e90 or abs(v) > 1e90:
            continue
        unit, incomplete = unit_after(after)
        warnings = []
        if (m["pct"] and unit != "%") or incomplete:
            warnings.append("单位复合或百分比写法不完整")
        if re.match(r"^\s*[\])）]*\s*(?:±|[×·]\s*10|(?:\+\s*/\s*-))", after) or re.search(r"±\s*$", before):
            warnings.append("多项误差或共享倍率")
        if CONFIDENCE.search(before + after):
            warnings.append("原文含区间或标准差说明")
        if passage["kind"] == "ocr":
            warnings.append("扫描段落需核对原图")
        raw = m[0].strip()
        token = "|".join([passage["sha256"], str(passage["ordinal"]), str(m.start()), text])
        yield {
            "key": hashlib.sha256(token.encode("utf8")).hexdigest(),
            "chunk": passage["id"],
            "doc_id": passage["doc_id"],
            "sha256": passage["sha256"],
            "title": passage["title"],
            "page": passage["page"],
            "ordinal": passage["ordinal"],
            "arxiv_id": passage["arxiv_id"],
            "value": v,
            "uncertainty": u,
            "unit": unit,
            "symbol": symbol,
            "offset": m.start(),
            "before": left[-145:],
            "match": raw,
            "after": right[:155],
            "warnings": warnings,
        }


def ranked(rows, query, limit=15):
    words = Counter(tag(t) for t in WORD.findall(query))
    results = []
    for row in rows:
        for item in measurements(row):
            prefix = set(tag(t) for t in WORD.findall(item["before"][-68:]))
            focus = tag(item["symbol"])
            score = 15 * bool(focus and focus in words) + 2 * sum(1 for w in words if w in prefix)
            score += int(bool(item["unit"])) + 2 * int(item["page"] == 1) - 3 * len(item["warnings"])
            results.append((score, item))
    results.sort(key=lambda r: (-r[0], r[1]["ordinal"], r[1]["offset"]))
    return [i for _, i in results[:limit]], len(results)


def find_candidates(doc_ids, query):
    result = []
    with connect() as db:
        for doc_id in doc_ids:
            doc = db.execute(
                "select title,arxiv_id from documents where id=? and status in ('ready','indexing')",
                (doc_id,),
            ).fetchone()
            if not doc:
                continue
            rows = db.execute(
                FIELDS + " where c.doc_id=? and c.kind not in ('reference','heading') "
                "and (instr(c.text,'±') or instr(c.text,'/')) order by c.ordinal limit 5000",
                (doc_id,),
            )
            allowed = in_abstract(doc_id) if ABSTRACT_ONLY.search(query) else None
            chosen, count = ranked(
                (source(row) for row in rows if allowed is None or row["id"] in allowed), query
            )
            result.append(
                {
                    "doc_id": doc_id,
                    "title": doc["title"],
                    "arxiv_id": doc["arxiv_id"],
                    "items": chosen,
                    "total": count,
                }
            )
    return result


def evidence(doc_ids, query):
    """Same read-only tool for agent tasks and the comparison panel."""
    groups = find_candidates(doc_ids, query)
    selected = [group["items"][0]["chunk"] for group in groups if group["items"]]
    rows = []
    with connect() as db:
        for k in selected:
            r = db.execute(FIELDS + " where c.id=?", (k,)).fetchone()
            if r:
                rows.append(source(r))
    return rows


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_ids: list[str] = Field(min_length=1, max_length=4)
    query: str = Field(default="", max_length=180)

    @field_validator("doc_ids")
    @classmethod
    def validate_ids(cls, value):
        if len(set(value)) != len(value) or any(not re.fullmatch("[a-zA-Z0-9_-]{1,80}", s) for s in value):
            raise ValueError("请选择不同的文献")
        return value


class Anchor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chunk: int = Field(gt=0, lt=2**63, strict=True)
    key: str = Field(pattern="^[0-9a-f]{64}$")


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first: Anchor
    second: Anchor
    quantity: str = Field(min_length=1, max_length=80)
    unit: str = Field(min_length=1, max_length=35)
    comparable: StrictBool
    standard_uncertainty: StrictBool
    rho: float = Field(ge=-1, le=1, allow_inf_nan=False, strict=True)


def resolve(anchor):
    with connect() as db:
        row = db.execute(
            FIELDS + " WHERE c.id=? and d.status in ('ready','indexing') "
            "and c.kind not in ('reference','heading')",
            (anchor.chunk,),
        ).fetchone()
        if row:
            for item in measurements(source(row)):
                if item["key"] == anchor.key:
                    return item
    raise HTTPException(409, "原文或索引已变化，请重新查找测量值")


def difference(x, y, u, v, rho):
    # A numerically stable form of u² + v² - 2ρuv for positive u,v.
    combined = math.hypot(u - v, math.sqrt(2 * (1 - rho) * u * v))
    if not combined:
        raise ValueError("合成不确定度为零，无法计算标准化差值")
    return {"delta": y - x, "combined": combined, "ratio": abs(y - x) / combined}


@router.post("/api/measurements")
def find(request: Selection):
    return {"papers": find_candidates(request.doc_ids, request.query)}


@router.post("/api/measurements/compare")
def compare(request: Comparison):
    a, b = resolve(request.first), resolve(request.second)
    if a["sha256"] == b["sha256"] or (
        a["arxiv_id"]
        and b["arxiv_id"]
        and re.sub(r"v\d+$", "", a["arxiv_id"]) == re.sub(r"v\d+$", "", b["arxiv_id"])
    ):
        raise HTTPException(422, "同一文献或其不同版本不作为两项独立来源")
    if not request.comparable or not request.standard_uncertainty:
        raise HTTPException(422, "请先确认比较对象、测量条件、单位和不确定度的含义")
    if a["warnings"] or b["warnings"]:
        raise HTTPException(422, "有歧义的段落只展示原值，不能直接合并误差")
    unit = request.unit.strip()
    if not unit or not request.quantity.strip() or any(row["unit"] and row["unit"] != unit for row in (a, b)):
        raise HTTPException(422, "两篇原文须使用相同单位，系统不做猜测或自动换算")
    values = a["value"], b["value"], a["uncertainty"], b["uncertainty"]
    try:
        result = difference(*values, request.rho)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return dict(
        result,
        quantity=request.quantity.strip(),
        unit=unit,
        rho=request.rho,
        inputs=[a, b],
        assumptions={
            "comparable": True,
            "symmetric_standard_uncertainties": True,
            "unit_source": "from_both_passages" if a["unit"] and b["unit"] else "user_confirmed",
        },
        sensitivity=[dict(rho=r, **difference(*values, r)) for r in [-0.5, 0, 0.5]],
        formula="Δ = B − A, u(Δ) = √(uA² + uB² − 2ρuA uB), R = |Δ| / u(Δ)",
        reference="https://www.nist.gov/pml/nist-technical-note-1297/nist-tn-1297-appendix-law-propagation-uncertainty",
        caveat="仅在所选量、单位和相关性假设下成立。标准化差值不直接给出显著性、因果结论或哪篇论文正确。",
    )
