"""Optionally install the two standard models into a local Ollama only."""

import json
import time

import httpx
from serve import start_model

BASE = "http://127.0.0.1:11434"


def pull():
    current = start_model(BASE)
    if current is None:
        raise RuntimeError("Install Ollama and start its local service first.")
    for model in ("bge-m3:latest", "qwen3-vl:4b-instruct"):
        if model in current:
            print("Ready", model)
            continue
        last = 0
        print("Loading", model, flush=True)
        with httpx.stream(
            "POST", BASE + "/api/pull", json={"model": model, "stream": True}, timeout=600, trust_env=False
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                row = json.loads(line)
                if row.get("error"):
                    raise RuntimeError(row["error"])
                if time.monotonic() - last > 10 or row.get("status") == "success":
                    print(row.get("status", ""), row.get("completed", ""), row.get("total", ""), flush=True)
                    last = time.monotonic()
        if model not in (start_model(BASE) or []):
            raise RuntimeError("Model unavailable: " + model)


if __name__ == "__main__":
    pull()
