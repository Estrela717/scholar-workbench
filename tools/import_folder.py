"""Import a PDF directory in a known order from the original files without modifying them.
This entry point never imports, exports or assumes organizer answers.
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from fastapi import BackgroundTasks, HTTPException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def sort_key(path):
    # Newer versions first within each family. Do not rely on this order for detection.
    m = re.fullmatch(r"(.+?)v(\d+)", path.stem, flags=re.I)
    return ((m[1] if m else path.stem).casefold(), -int(m[2]) if m else 0, path.name.casefold())


def import_folder(folder, embed):
    from app import llm, parser
    from app.config import DATA, FILES
    from app.db import connect, document, now
    from app.main import save_pdf_stream

    folder = Path(folder).resolve(strict=True)
    if not folder.is_dir() or DATA.resolve().name == "data-review" or os.getenv("PUBLIC_REVIEW_TOKEN"):
        raise SystemExit("Use a directory of PDFs and a private library.")
    if folder == FILES.resolve() or folder.is_relative_to(FILES.resolve()):
        raise SystemExit("Choose the original input directory. Do not re-import the storage directory.")
    files = sorted(
        (
            p
            for p in folder.rglob("*")
            if p.suffix.lower() == ".pdf"
            and p.is_file()
            and not p.is_symlink()
            and p.resolve().is_relative_to(folder)
            and not p.resolve().is_relative_to(FILES.resolve())
        ),
        key=sort_key,
    )
    if not files:
        raise SystemExit("No PDF files found in the chosen folder.")
    with_vectors = embed and llm.status()["embedding_available"]
    if embed and not with_vectors:
        print("向量模型未连接。将完成文本检索索引，启动模型后可重跑本命令补齐向量。", flush=True)
    report = []
    for i, p in enumerate(files, 1):
        stamp = time.monotonic()
        row = {"filename": p.name}
        print(f"{i}/{len(files)}", p.name, flush=True)
        try:
            with p.open("rb") as f:
                result = save_pdf_stream(f, p.name, BackgroundTasks())
            key = result["document"]["id"]
            row["duplicate"] = result["duplicate"]
            state = document(key)["status"]
            if not result["duplicate"] or state in ("interrupted", "error"):
                parser.parse_document(key)
            doc = document(key)
            if doc["status"] != "ready":
                raise ValueError(doc["error"] or "文献正在另一个进程中处理")
            if with_vectors:
                parser.index_document(key)
            matches = parser.duplicates(key)
            with connect() as conn:
                indexed = conn.execute(
                    "SELECT COUNT(*) FROM chunks WHERE doc_id=? AND embedding IS NOT NULL AND embedding_model=?",
                    (key, llm.EMBED_MODEL),
                ).fetchone()[0]
            row.update(
                sha256=doc["sha256"],
                title=doc["title"],
                version=doc["arxiv_id"],
                pages=doc["page_count"],
                chunks=doc["chunk_count"],
                embeddings=indexed,
                warnings=doc["warnings"],
                recommendations=[m["recommendation"] for m in matches],
            )
            if with_vectors and indexed != doc["chunk_count"]:
                row["index_incomplete"] = True
            print(f"  {doc['page_count']} 页 · {doc['chunk_count']} 个内容块 · {indexed} 个向量", flush=True)
        except (HTTPException, OSError, ValueError, RuntimeError) as error:
            row["error"] = str(getattr(error, "detail", error))[:240]
            print("  无法导入", row["error"], flush=True)
        row["seconds"] = round(time.monotonic() - stamp, 2)
        report.append(row)
        (DATA / "folder-import.json").write_text(
            json.dumps({"updated": now(), "files": report}, ensure_ascii=False, indent=2), encoding="utf8"
        )
    parser.link_references()
    print("本机导入记录", DATA / "folder-import.json")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT / "pdf")
    parser.add_argument("--text-only", action="store_true")
    parser.add_argument("--library", type=Path, help="Separate local data directory, e.g. data-evaluation")
    args = parser.parse_args()
    if args.library:
        os.environ["SCHOLAR_DATA_DIR"] = str(args.library.resolve())
    rows = import_folder(args.folder, not args.text_only)
    if any(row.get("error") or row.get("index_incomplete") for row in rows):
        raise SystemExit(1)
