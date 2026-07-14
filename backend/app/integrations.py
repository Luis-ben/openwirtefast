import importlib.util
import sqlite3
from typing import Any, Dict, List

from .config import get_settings
from .llm import LLMClient


def integration_status() -> Dict[str, Any]:
    llm = LLMClient()
    rows: List[Dict[str, Any]] = [
        {
            "id": "flagembedding",
            "name": "BGE-M3 / FlagEmbedding",
            "available": _available("FlagEmbedding"),
            "active": llm.embedding_backend == "bge_m3",
            "role": "中文语义向量",
            "url": "https://github.com/FlagOpen/FlagEmbedding",
        },
        {
            "id": "crawl4ai",
            "name": "Crawl4AI",
            "available": _available("crawl4ai"),
            "active": _available("crawl4ai") and get_settings().trend_dynamic_enabled,
            "role": "动态榜单页面抓取",
            "url": "https://github.com/unclecode/crawl4ai",
        },
        {
            "id": "chromadb",
            "name": "ChromaDB",
            "available": _available("chromadb"),
            "active": _available("chromadb"),
            "role": "向量索引",
            "url": "https://github.com/chroma-core/chroma",
        },
        {
            "id": "sqlite_fts5",
            "name": "SQLite FTS5 / BM25",
            "available": _fts5_available(),
            "active": _fts5_available(),
            "role": "中文 n-gram 关键词检索",
            "url": "https://www.sqlite.org/fts5.html",
        },
        {
            "id": "durable_workflow",
            "name": "SQLite Durable Workflow",
            "available": True,
            "active": True,
            "role": "受 LangGraph 启发的任务状态与检查点",
            "url": "https://github.com/langchain-ai/langgraph",
        },
        {
            "id": "langgraph_optional",
            "name": "LangGraph adapter",
            "available": _available("langgraph"),
            "active": False,
            "role": "可选图式编排迁移层",
            "url": "https://github.com/langchain-ai/langgraph",
        },
    ]
    return {
        "embedding_backend": llm.embedding_backend,
        "integrations": rows,
        "note": "外部组件均通过适配器隔离；部署前仍需按实际版本复核许可证。",
    }


def _available(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _fts5_available() -> bool:
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("CREATE VIRTUAL TABLE probe USING fts5(content)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        connection.close()
