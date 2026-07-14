import os
from pathlib import Path

import pytest


# Tests must never inherit a paid provider from the developer's local .env.
RUNTIME_DIR = Path(__file__).resolve().parents[2] / ".pytest-runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
os.environ["OPENAI_API_KEY"] = ""
os.environ["AUTH_MODE"] = "bearer"
os.environ["ALLOW_FAKE_LLM"] = "true"
os.environ["EMBEDDING_BACKEND"] = "hash_ngram"
os.environ["BOOK_ANALYSIS_AI_FINAL_REPORT"] = "true"
os.environ["WRITER_AI_QUALITY_CHECK"] = "true"
os.environ["DATA_DIR"] = str(RUNTIME_DIR)
os.environ["DATABASE_URL"] = f"sqlite:///{(RUNTIME_DIR / 'booker.sqlite3').as_posix()}"


@pytest.fixture(autouse=True)
def block_external_llm(monkeypatch):
    """Keep tests offline even when a developer has a paid key in .env."""
    from backend.app.llm import LLMClient

    monkeypatch.setattr(LLMClient, "available", property(lambda _self: False))
