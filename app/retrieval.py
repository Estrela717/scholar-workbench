"""Bounded hybrid retrieval: FTS5/BM25, batch cosine search and rank fusion."""

from __future__ import annotations

import heapq
import json
import re
from collections import defaultdict
from functools import lru_cache

import httpx
import numpy as np

from . import llm, rerank
from .config import EMBED_MODEL
from .db import connect, index_terms

# Search hints are vocabulary only. They never carry the target fact or an answer.
EXPANSIONS = (
    (
        r"显卡|硬件|gpu|训练多久|训练时间|训练时长",
        "gpu gpus hardware training trained seconds hours days machine",
    ),
    (r"参数量|参数规模|多少参数", "parameters parameter million billion model size"),
    (r"上下文|窗口|序列长度", "context window length tokens sequence"),
    (r"学习率|优化器|β|beta|adam", "learning rate optimizer adam warmup β1 β2 beta"),
    (
        r"层归一化|层规范化|\bln\b|layer\s*norm",
        "layer normalization preactivation residual sublayer pre-normalization",
    ),
    (r"注意力", "attention self attention"),
    (r"编码器|解码器|双向", "encoder decoder bidirectional architecture transformer"),
    (r"作者|机构|单位|署名", "university research institute affiliation"),
    (r"蓝分|bleu|英德|英法", "bleu results translation english german french"),
    (r"未来|局限|改进方向", "limitations future work investigate further"),
    (r"损失函数|交叉熵", "loss function cross entropy"),
    (r"梯度下降", "gradient descent"),
    (r"训练目标|预训练", "pretraining training objective"),
    (r"双向|掩码|遮蔽|上下文学习", "masked language modeling MLM left right context"),
    (r"粒度|边际化|选择文档", "latent document marginalize probability different generation"),
)
STOP = frozenset(
    "the and with on for or in is a an of to it by be from we what does how did which are do was were this than please compare 的 是 了 吗 了 的是 多少 什么 哪些 如何 分别 哪个 文献 论文 这些 当中 使用 给出 请问 进行 对比 介绍".split()
)


def search_terms(query):
    expanded = " ".join(words for regex, words in EXPANSIONS if re.search(regex, query, re.I))
    terms = (
        word
        for word in index_terms(expanded + " " + query)
        if word not in STOP and (len(word) > 1 or word.isdigit())
    )
    return list(dict.fromkeys(terms))[:64]


def scope_filter(ids):
    if not ids:
        return "", []
    return " AND c.doc_id IN (" + ",".join("?" for _ in ids) + ")", list(ids)


def sparse(db, terms, doc_ids, k):
    if not terms:
        return []
    clause, params = scope_filter(doc_ids)
    query = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
    rows = db.execute(
        "SELECT c.id,rank FROM passage_index JOIN chunks c ON c.id=passage_index.rowid "
        "JOIN documents d ON c.doc_id=d.id WHERE passage_index MATCH ? AND d.status IN ('ready','indexing')"
        + clause
        + " ORDER BY rank,c.id LIMIT ?",
        [query, *params, k],
    )
    return [(r["id"], -r["rank"]) for r in rows]


@lru_cache(maxsize=48)
def query_embedding(model, query):
    values = llm.embeddings([query])
    return values[0]


def dense(db, vector, doc_ids, k):
    clause, params = scope_filter(doc_ids)
    rows = db.execute(
        "SELECT c.id,c.embedding FROM chunks c JOIN documents d ON d.id=c.doc_id "
        "WHERE c.embedding_model=? AND length(c.embedding)=? AND d.status IN ('ready','indexing')" + clause,
        [EMBED_MODEL, vector.nbytes, *params],
    )
    best = []
    while batch := rows.fetchmany(256):
        matrix = np.frombuffer(b"".join(r["embedding"] for r in batch), dtype=np.float32).reshape(
            len(batch), -1
        )
        scores = np.einsum("ij,j->i", matrix, vector)
        for row, score in zip(batch, scores):
            if score < 0.29 or not np.isfinite(score):
                continue
            if len(best) < k:
                heapq.heappush(best, (float(score), row["id"]))
            elif score > best[0][0]:
                heapq.heapreplace(best, (float(score), row["id"]))
    return [(i, s) for s, i in sorted(best, reverse=True)]


FIELDS = (
    "SELECT c.id,c.doc_id,c.page,c.ordinal,c.text,c.bbox,c.kind,c.heading,d.title,d.year,"
    "d.arxiv_id,d.sha256,d.filename FROM chunks c JOIN documents d ON d.id=c.doc_id "
)


def source(row):
    item = dict(row)
    item["bbox"] = json.loads(item["bbox"])
    return item


def representative(db, doc_ids, limit):
    clause, params = scope_filter(doc_ids)
    entries = db.execute(
        FIELDS + "WHERE d.status IN ('ready','indexing') AND c.page<=3 "
        "AND c.kind IN ('paragraph','ocr') AND length(c.text)>100"
        + clause
        + " ORDER BY c.page,c.ordinal,d.id LIMIT ?",
        [*params, limit * 10],
    )
    candidates = defaultdict(list)
    for row in entries:
        candidates[row["doc_id"]].append(source(row))
    return [items[n] for n in range(limit) for items in candidates.values() if len(items) > n][:limit]


def weight(item, query):
    """Penalize references unless the user actually asks for bibliography information."""
    text = item["text"].lower()
    score = 1.0
    if item["kind"] == "reference" and not re.search(r"参考文献|条目|reference|引用信息", query, re.I):
        score *= 0.23
    if item["kind"] == "heading" or len(text) < 28:
        score *= 0.62
    if re.search(r"GPU|硬件|训练时长", query, re.I) and re.search(r"\bgpus?\b", text):
        score *= 1.6
        if re.search(r"hardware|training time|computational cost|设备|硬件", item.get("heading", ""), re.I):
            score *= 2.8
        if re.search(r"\b(?:hours?|seconds?|days?|minutes?)\b", text) and re.search(
            r"\b(?:trained|training|machine)\b", text
        ):
            score *= 1.5
        if (
            re.search(r"\bbase\b", query, re.I)
            and re.search(r"\bbig\b", query, re.I)
            and "base" in text
            and "big" in text
        ):
            score *= 1.5
    if re.search(r"\bBLEU\b|超参数|得分|β|beta|学习率|训练时间|多少|参数量", query, re.I):
        score *= 1.15 if re.search(r"\d", text) else 0.75
    if re.search(r"机构|作者|署名", query) and item["page"] == 1:
        score *= 2.1
    if re.search(r"表格|table|图表|figure", query, re.I) and item["kind"] == "caption":
        score *= 1.5
    if (
        len(re.findall(r"\d+(?:\.\d+)?", text)) >= 10
        and len(re.findall(r"\b[a-z]{3,}\b", text)) < 12
        and not re.search(r"分数|得分|数值|性能|表格|指标|参数|table|scores?", query, re.I)
    ):
        score *= 0.25
    if re.search(r"双向|遮蔽|掩码|masked", query, re.I) and re.search(r"\bMLM\b|masked language", text, re.I):
        score *= 1.85
    if re.search(r"编码器|encoder", query, re.I):
        if re.search(
            r"(?:^|\n)(?:model architecture\s*|the )?encoder[:： ]|(?:multi.layer|bidirectional) transformer encoder",
            text,
        ):
            score *= 4
        if (
            re.search(r"encoder|model architecture", item.get("heading", ""), re.I)
            and "encoder" in text
            and "attention" in text
        ):
            score *= 2
    if re.search(r"层归一化|层规范化|layer\s*norm|\bln\b", query, re.I) and re.search(
        r"(?:layer\s*|pre-?|post-?)normali", text
    ):
        score *= 3.4 if item["kind"] != "reference" else 0.35
    if re.search(r"窗口|上下文长度|序列长度|context (?:size|window|length)", query, re.I):
        if re.search(
            r"(?:context (?:window|size|length)|nctx|sequence[s]? of).{0,55}\d{2,}|\d{3,} tokens", text, re.S
        ):
            score *= 5
    if re.search(r"参数量|参数规模|参数个数|parameters?", query, re.I) and re.search(
        r"(?:\d+\s*(?:million|billion|[mbtk]\b).{0,26}parameter|parameters.{0,40}\d+\s*[mb]\b)", text, re.S
    ):
        score *= 4
    if (
        re.search(r"参数量|参数规模|参数个数|parameters?", query, re.I)
        and len(re.findall(r"\b\d+(?:\.\d+)?[mbt]\b", text)) >= 2
    ):
        score *= 4
    if re.search(r"粒度|边际化|选择文档", query) and re.search(
        r"latent doc|marginali[sz]|single document|different document", text
    ):
        score *= 2
    return score


def targeted(db, group, query):
    """Recover concise table rows and explicit field definitions that have low whole-query BM25."""
    signals = []

    def focus(pattern, expr):
        if re.search(pattern, query, re.I):
            signals.append(expr)

    focus(
        r"参数量|参数规模|参数个数|parameters?",
        "(terms:parameters OR terms:parameter) AND (terms:billion OR terms:million)",
    )
    focus(
        r"窗口|上下文长度|序列长度|context (?:size|window|length)",
        "(terms:context AND (terms:window OR terms:size OR terms:length)) OR (terms:sequences AND terms:tokens) OR terms:nctx",
    )
    focus(r"编码器|encoder", "terms:encoder AND terms:layers AND terms:attention")
    focus(
        r"解码器|decoder|承袭|抛弃|沿用|继承",
        "(terms:decoder AND terms:encoder) OR (terms:original AND terms:implementation AND terms:encoder)",
    )
    focus(
        r"层归一化|层规范化|layer\s*norm|\bln\b",
        "(terms:layer OR terms:pre OR terms:post) AND terms:normalization",
    )
    if not signals:
        return []
    clause, params = scope_filter(group)
    out = {}
    for expr in signals:
        for row in db.execute(
            "SELECT c.id FROM passage_index JOIN chunks c ON c.id=passage_index.rowid "
            "JOIN documents d ON d.id=c.doc_id WHERE passage_index MATCH ? AND d.status IN ('ready','indexing')"
            + clause
            + " ORDER BY rank LIMIT 24",
            [expr, *params],
        ):
            out[row["id"]] = 1.0
    if re.search(r"参数量|参数规模|参数个数|parameters?", query, re.I):
        for row in db.execute(
            "SELECT c.id,c.text,r.text AS head FROM chunks c JOIN chunks r ON r.doc_id=c.doc_id "
            "AND r.page=c.page AND r.ordinal=c.ordinal-1 JOIN documents d ON d.id=c.doc_id "
            "WHERE d.status IN ('ready','indexing') AND length(r.text)<140 AND lower(r.text) LIKE '%param%'"
            + clause
            + " LIMIT 48",
            params,
        ):
            if (
                re.search(r"\d+(?:\.\d+)?\s*[MBTK]\b", row["text"])
                and len(re.findall(r"\d+", row["text"])) > 2
            ):
                out[row["id"]] = 2.0
    return [(i, v) for i, v in out.items()]


def diversify(items, query):
    """Preserve one high-ranking hit per requested facet, even if another dominates every query."""
    if not items:
        return []
    probes = [
        (
            r"窗口|上下文长度|序列长度|context (?:size|window|length)",
            r"(?:(?:context (?:window|size|length)|sequences? of)[^.!?]{0,52}\d{2,}\s*tokens|nctx\s*=\s*\d{2,})",
        ),
        (
            r"参数量|参数规模|参数个数|parameters?",
            r"(?:\d+(?:\.\d+)?\s*(?:million|billion|[mbtk]\b).{0,26}parameters?|parameters.{0,40}\d+\s*[mb]\b)",
        ),
        (r"层归一化|层规范化|layer\s*norm|\bln\b", r"(?:layer\s*|pre-?|post-?)normalization"),
        (
            r"编码器|encoder",
            r"(?:the encoder is composed|transformer encoder|encoder[:：]\s+|stacked self.attention)",
        ),
        (r"双向|掩码|遮蔽|上下文学习", r"\bmlm\b|masked language model"),
        (
            r"解码器|decoder|承袭|抛弃|沿用|继承",
            r"both the encoder and decoder|based on the original implementation|use.{0,36}encoder.decoder structure",
        ),
    ]
    chosen = []
    for name, pattern in probes:
        if not re.search(name, query, re.I):
            continue
        candidates = [
            p for p in items if p["kind"] != "reference" and re.search(pattern, p["text"], re.I | re.S)
        ]
        p = max(
            candidates,
            key=lambda p: (
                "窗口" in name and "tokens" in p["text"] and "context" in p["text"],
                bool(re.search(r"architectur|model|setup|train|param", p.get("heading", ""), re.I)),
            ),
            default=None,
        )
        if p and p not in chosen:
            chosen.append(p)
    return chosen + [p for p in items if p not in chosen]


def retrieve(query, doc_ids=None, limit=8, semantic=True, *, rank_policy="auto"):
    """Search in the selected library only. For multiple papers rank independently before weaving."""
    doc_ids = list(dict.fromkeys(doc_ids or []))
    if rank_policy not in ("legacy", "weighted", "auto", "required"):
        raise ValueError("Invalid retrieval policy")
    groups = [[x] for x in doc_ids] if len(doc_ids) > 1 else [doc_ids]
    terms = search_terms(query)
    vec = None
    mode = "keyword"
    with connect() as db:
        clause, params = scope_filter(doc_ids)
        indexed = db.execute(
            "SELECT 1 FROM chunks c JOIN documents d ON d.id=c.doc_id "
            "WHERE d.status IN ('ready','indexing') AND c.embedding_model=? "
            "AND c.embedding IS NOT NULL" + clause + " LIMIT 1",
            [EMBED_MODEL, *params],
        ).fetchone()
    if indexed and semantic:
        try:
            vec = query_embedding(EMBED_MODEL, query[:1500])
            mode = "hybrid"
        except (httpx.HTTPError, KeyError, ValueError, IndexError, llm.ModelUnavailable):
            mode = "keyword_fallback"
    ranked = []
    with connect() as db:
        for group in groups:
            k = min(120, max(40, limit * 6))
            scores = defaultdict(float)
            signals = defaultdict(dict)
            hits = {"bm25": sparse(db, terms, group, k)}
            hits["field"] = targeted(db, group, query)
            if vec is not None:
                hits["cosine"] = dense(db, vec, group, k)
            use_weighted = bool(hits.get("cosine")) and rank_policy != "legacy" and rerank.eligible(query)
            if use_weighted:
                scores.update(rerank.combine(hits["cosine"], hits["bm25"]))
            for name, pairs in hits.items():
                for rank, (key, value) in enumerate(pairs, 1):
                    if not use_weighted or name == "field":
                        scores[key] += (value if name == "field" else 1) / (32 + rank)
                    signals[key][name] = round(float(value), 5)
            if not scores:
                continue
            entries = db.execute(
                FIELDS + " WHERE c.id IN (" + ",".join("?" for _ in scores) + ")", list(scores)
            )
            papers = []
            for row in entries:
                item = source(row)
                if signals[item["id"]].get("field") == 2:
                    head = db.execute(
                        "SELECT text,id FROM chunks WHERE doc_id=? AND ordinal=?",
                        (item["doc_id"], item["ordinal"] - 1),
                    ).fetchone()
                    if head:
                        item["table_header"] = head["text"]
                        item["header_id"] = head["id"]
                        item["text"] = head["text"] + "\n" + item["text"]
                # Keep field and layout priors on structured inputs. In English
                # prose, let the ranker compare complete question-passage pairs.
                ordinary = item["kind"] == "paragraph" and not signals[row["id"]].get("field")
                factor = 1 if use_weighted and ordinary else weight(item, query)
                item["score"] = round(factor * scores[row["id"]], 9 if use_weighted else 6)
                item["signals"] = signals[row["id"]]
                if use_weighted:
                    item["signals"]["weighted"] = True
                papers.append(item)
            papers.sort(key=lambda p: (-p["score"], p["id"]))
            if use_weighted and len(groups) == 1:
                papers = rerank.refine(query, papers, rank_policy)
            ranked.append(papers if use_weighted else diversify(papers, query))
        chosen = []
        seen = set()
        for n in range(max(map(len, ranked), default=0)):
            for group in ranked:
                if n >= len(group):
                    continue
                p = group[n]
                text = " ".join(p["text"].split()).lower()
                key = (p["doc_id"] if doc_ids else "", text)
                if key not in seen:
                    chosen.append(p)
                    seen.add(key)
                if len(chosen) == limit:
                    return chosen, mode
        if not chosen and re.search(r"总结|概述|综述|summary|overview|主要内容", query, re.I):
            return representative(db, doc_ids, limit), "representative"
        return chosen, mode
