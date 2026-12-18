"""Exercise real figure localization, OCR and vision on locally downloaded papers."""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("SCHOLAR_DATA_DIR", str(ROOT / "data-national"))
sys.path.insert(0, str(ROOT))


def main():
    from app import render, visual
    from app.db import connect, now

    if "--trace" in sys.argv:
        sys.argv.remove("--trace")
        parse = visual.parse

        def traced(report, ocr):
            print(str(report)[:500], [t for t, _ in ocr][:14], flush=True)
            return parse(report, ocr)

        visual.parse = traced
    targets = {
        "layers": ("gpt-1.pdf", "请结合结构图说明 LN 的位置。"),
        "transformer": ("1706.03762v1.pdf", "图 1 中编码器和解码器使用了哪些注意力子层？"),
        "attention": ("1706.03762v1.pdf", "图 2 的左半部分，自下而上有哪些计算步骤？"),
        "gan": ("UnderstandingDeepLearning_02_09_26_C.pdf", "图 15.7 的曲线呈现了什么趋势？"),
        "translation": ("1706.03762v1.pdf", "表 2 里各模型比较了哪些语言对？"),
    }
    out = ROOT / "artifacts/national/visual"
    out.mkdir(exist_ok=True, parents=True)
    try:
        for name in sys.argv[1:] or targets:
            filename, q = targets[name]
            with connect() as db:
                key = db.execute("SELECT id FROM documents WHERE filename=?", (filename,)).fetchone()[0]
            start = perf_counter()
            info = visual.inspect(q, [key], [], lambda *v: print(*v, flush=True))
            assert info is not None
            image = visual.png(info["caption"])[2]
            if "observation" not in info:
                try:
                    visual.analyze(image, visual.locate(q, [key], [])[1])
                except Exception as exc:
                    print(type(exc).__name__, str(exc)[:350], flush=True)
            data = {
                "tested_at": now(),
                "name": name,
                "seconds": round(perf_counter() - start, 2),
                "result": info,
            }
            (out / (name + ".png")).write_bytes(image)
            (out / (name + ".json")).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
            )
            print(
                name,
                len(image),
                info.get("geometry"),
                info.get("matched"),
                info.get("observation"),
                flush=True,
            )
    finally:
        render.shutdown()


if __name__ == "__main__":
    main()
