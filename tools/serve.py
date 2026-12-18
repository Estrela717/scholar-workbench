"""Launch exactly one private or isolated review instance on loopback.

The CLI never binds the web application or model to a public interface.
For an existing TLS reverse proxy pass --review --review-host example.org.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOOPBACK = "127.0.0.1"


def check_model(url):
    try:
        r = httpx.get(url + "/api/tags", timeout=2, trust_env=False)
        r.raise_for_status()
        return [m["name"] for m in r.json()["models"]]
    except (ValueError, KeyError, TypeError, httpx.HTTPError):
        return None


def start_model(url):
    models = check_model(url)
    executable = shutil.which("ollama")
    if models is not None or not executable or url != "http://127.0.0.1:11434":
        return models
    # No inherited credentials or public binding. A user-managed instance always takes precedence.
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "HOME",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "TEMP",
            "TMP",
            "WINDIR",
            "CUDA_VISIBLE_DEVICES",
            "OLLAMA_MODELS",
            "LD_LIBRARY_PATH",
            "HOMEDRIVE",
            "HOMEPATH",
            "COMSPEC",
        }
    }
    env.update(OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="2")
    proc = subprocess.Popen(
        [executable, "serve"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=HIDDEN,
    )
    for _ in range(40):
        time.sleep(0.4)
        models = check_model(url)
        if models is not None or proc.poll() is not None:
            return models
    return None


def configure(review, host):
    # Prevent a stray environment value from switching a local startup to public mode.
    os.environ["PUBLIC_REVIEW_TOKEN"] = ""
    os.environ["SCHOLAR_REVIEW_HOST"] = ""
    if review:
        file = ROOT / "runtime" / "national-review.json"
        if not file.is_file():
            raise SystemExit("Run python tools/prepare_review.py first.")
        data = json.loads(file.read_text(encoding="utf8"))
        password = data["password"]
        if data.get("account") != "reviewer" or not isinstance(password, str) or len(password) < 24:
            raise SystemExit("Invalid review configuration. Run tools/prepare_review.py --rotate.")
        if host and not re.fullmatch(r"(?=.{4,253}$)(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host):
            raise SystemExit("Pass a plain DNS hostname without a scheme, port or path")
        os.environ.update(
            PUBLIC_REVIEW_TOKEN=password,
            SCHOLAR_DATA_DIR=str(ROOT / "data-review"),
            SCHOLAR_REVIEW_HOST=host,
            LLM_BASE_URL="",
            LLM_API_KEY="",
            OLLAMA_URL="http://127.0.0.1:11434",
        )
    elif host:
        raise SystemExit("Only the protected reviewer service accepts a public host")
    from app import config

    os.environ.setdefault("SCHOLAR_AUTO_INDEX", "1")
    if not review and config.DATA.resolve() == (ROOT / "data-review").resolve():
        raise SystemExit("Do not use the isolated sample directory as a private workspace.")
    return config


def open_when_ready(base, review):
    import webbrowser

    url = base + ("/review" if review else "/api/health")
    for _ in range(90):
        try:
            if httpx.get(url, trust_env=False, timeout=1).status_code == 200:
                webbrowser.open(base + ("/review" if review else "/"))
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--review-host", default="")
    parser.add_argument("--port", type=int)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--no-model-start", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    if not (ROOT / "dist" / "index.html").is_file():
        raise SystemExit("Missing UI. Run setup.ps1 or npm ci && npm run build.")
    port = args.port or (8776 if args.review else 8775)
    if not 1 <= port <= 65535:
        raise SystemExit("Invalid port")
    base = f"http://{LOOPBACK}:{port}"
    url = base + ("/review" if args.review else "/")
    with socket.socket() as check:
        try:
            check.bind((LOOPBACK, port))
        except OSError as exc:
            try:
                if args.review:
                    online = "知研" in httpx.get(url, timeout=4, trust_env=False).text
                else:
                    info = httpx.get(base + "/api/health", timeout=4, trust_env=False).json()
                    online = info.get("local_only") and info.get("version", "").startswith("2.")
                if online:
                    print("工作台已在运行", url)
                    if args.open:
                        open_when_ready(base, args.review)
                    return
            except (ValueError, httpx.HTTPError):
                pass
            raise SystemExit(f"Port {port} busy. Choose a different --port.") from exc
    config = configure(args.review, args.review_host)
    if args.no_model_start:
        models = check_model(config.OLLAMA)
    else:
        models = start_model(config.OLLAMA)
    if models is None:
        print("没有检测到 Ollama。可阅读、绘图和关键词检索。深度问答与向量索引需要模型服务。", flush=True)
    else:
        needed = {config.MODEL, config.EMBED_MODEL, os.getenv("VISION_MODEL", config.MODEL)}
        for model in sorted(needed - set(models)):
            print("未找到本地模型，可按需运行 ollama pull", model)
    print("知研 · " + ("独立评审库" if args.review else "个人文献库"), url, flush=True)
    if args.open:
        threading.Thread(target=open_when_ready, args=(base, args.review), daemon=True).start()
    uvicorn.run(
        "app.main:app",
        host=LOOPBACK,
        port=port,
        access_log=False,
        proxy_headers=bool(args.review_host),
        forwarded_allow_ips=LOOPBACK,
        workers=1,
        limit_concurrency=72,
        timeout_keep_alive=8,
    )


if __name__ == "__main__":
    run()
