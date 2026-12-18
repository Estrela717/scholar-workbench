"""Public research helpers for the app and local evaluation tools."""

import csv
import io
import math
import re
import unicodedata

from .catalog import arxiv_search
from .network import build as graph
from .retrieval import retrieve
from .writing import compose

__all__ = ["arxiv_search", "graph", "retrieve", "compose", "parse_csv"]


def parse_csv(raw):
    if len(raw) > 2_000_000:
        raise ValueError("CSV 大小限制为 2MB")
    try:
        text = raw.decode("utf-8-sig")
        encoding = "UTF-8"
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
        encoding = "GB18030"
    if "\x00" in text:
        raise ValueError("发现空字节，请上传 UTF-8 或 GB18030 文本 CSV")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",\t;")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    records = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        headers = [unicodedata.normalize("NFKC", value).strip() for value in next(records, [])]
        if len(headers) < 2:
            raise ValueError("CSV 至少需要两列，首行须为列名")
        if len(headers) > 40 or len(set(headers)) != len(headers):
            raise ValueError("列名不能重复，最多支持 40 列")
        if any(not k or len(k) > 100 or re.search(r"[\x00-\x1f]", k) for k in headers):
            raise ValueError("每列均需有不超过 100 个字符的单行列名")
        rows = []
        for fields in records:
            if not fields or not any(s.strip() for s in fields):
                continue
            if len(rows) >= 2000:
                raise ValueError("当前绘图支持最多 2000 行，请先筛选数据")
            if len(fields) != len(headers):
                raise ValueError(f"第 {records.line_num} 行列数与表头不符")
            if any(len(s) > 6000 for s in fields):
                raise ValueError(f"第 {records.line_num} 行包含过长单元格")
            rows.append({k: v.strip() for k, v in zip(headers, fields)})
    except csv.Error as exc:
        raise ValueError(f"第 {records.line_num} 行 CSV 格式异常") from exc
    if not rows:
        raise ValueError("CSV 没有数据行")
    numeric = []
    rejected = {}
    percentages = []
    for key in headers:
        values = [r[key] for r in rows]
        is_percent = all(v.endswith(("%", "％")) for v in values)
        numbers = [v[:-1].strip() if is_percent else v for v in values]
        try:
            errors = [
                n + 2
                for n, v in enumerate(numbers)
                if not re.fullmatch(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", v)
                or not math.isfinite(float(v))
                or abs(float(v)) > 1e100
            ]
        except (OverflowError, ValueError):
            errors = [2]
        if not errors:
            numeric.append(key)
            if is_percent:
                percentages.append(key)
                for r, value in zip(rows, numbers):
                    r[key] = value
        else:
            rejected[key] = {"invalid_count": len(errors), "first_rows": errors[:3]}
    return {
        "columns": headers,
        "numeric": numeric,
        "rows": rows,
        "count": len(rows),
        "percentages": percentages,
        "non_numeric": rejected,
        "encoding": encoding,
        "delimiter": delimiter,
    }
