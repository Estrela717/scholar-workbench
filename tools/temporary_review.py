"""Explicit, temporary public preview of only the verified sample workspace.

For a stable service use serve.py --review --review-host with a fixed HTTPS proxy.
This command never tunnels the personal workspace or any existing port.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import socket
import subprocess
import threading
import time

import uvicorn
from serve import HIDDEN, LOOPBACK, ROOT, configure, start_model


def tunnel_hostname(log):
    match = re.search(r"https://([a-z0-9-]{1,63}\.trycloudflare\.com)(?:$|[\s/])", log)
    return match[1] if match else ""


def run():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--publish-temporarily", required=True, action="store_true")
    cli.parse_args()
    config = configure(True, "")
    from app.review_access import verify_library

    verify_library()
    if not (ROOT / "dist/index.html").is_file():
        raise SystemExit("Build the web interface first")
    if not {config.MODEL, config.EMBED_MODEL} <= set(start_model(config.OLLAMA) or []):
        raise SystemExit("Run the two local models before sharing the demonstration")
    binary = shutil.which("cloudflared")
    if not binary and (ROOT / ".cache/cloudflared.exe").is_file():
        binary = str(ROOT / ".cache/cloudflared.exe")
    if not binary:
        raise SystemExit("Install cloudflared first")
    log_path = ROOT / "runtime" / "national-tunnel.log"
    state = ROOT / "runtime" / "temporary-review.json"
    # Keep ownership of the same socket from the very first bind. On teardown,
    # stop the tunnel before another process can reuse a port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock, log_path.open("wb") as log:
        sock.bind((LOOPBACK, 0))
        original = f"http://{LOOPBACK}:{sock.getsockname()[1]}"
        proc = subprocess.Popen(
            [binary, "tunnel", "--url", original, "--protocol", "http2", "--no-autoupdate"],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=HIDDEN,
        )
        try:
            for _ in range(200):
                host = tunnel_hostname(log_path.read_text(encoding="utf8", errors="replace"))
                if host or proc.poll() is not None:
                    break
                time.sleep(0.5)
            if not host:
                raise RuntimeError("No temporary hostname was returned. Check runtime/national-tunnel.log.")
            configure(True, host)
            url = "https://" + host + "/review"
            cfg = uvicorn.Config(
                "app.main:app",
                host=LOOPBACK,
                port=sock.getsockname()[1],
                access_log=False,
                proxy_headers=True,
                forwarded_allow_ips=LOOPBACK,
                workers=1,
                limit_concurrency=64,
            )
            server = uvicorn.Server(cfg)

            def watch():
                proc.wait()
                server.should_exit = True

            threading.Thread(target=watch, daemon=True).start()
            state.write_text(json.dumps({"review": url, "ephemeral": True, "pid": proc.pid}), encoding="utf8")
            print("临时评审网址", url, "\n请验证外网登录。关闭本窗口将停止服务，重启会换地址。", flush=True)
            server.run(sockets=[sock.dup()])
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=8)
            state.write_text(json.dumps({"stopped": True}), encoding="utf8")


if __name__ == "__main__":
    run()
