"""Give the whole suite one isolated database before any app module is imported."""

import os
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1] / ".cache" / "tests"
root.mkdir(parents=True, exist_ok=True)
os.environ["SCHOLAR_DATA_DIR"] = tempfile.mkdtemp(prefix="scholar-test-", dir=root)
os.environ.pop("PUBLIC_REVIEW_TOKEN", None)
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["OLLAMA_URL"] = "http://127.0.0.1:1"
