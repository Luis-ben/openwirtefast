from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    wire_api: str = "auto"
    auth_mode: str = "bearer"
    chat_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    max_parallel_jobs: int = 2
    book_analysis_mode: str = "auto"
    book_analysis_depth: str = "standard"
    book_analysis_long_context_chars: int = 45000
    book_analysis_long_context_max_chapters: int = 6
    book_analysis_ai_final_report: bool = True
    book_analysis_chunk_chars: int = 3200
    book_analysis_arc_chapters: int = 12
    book_analysis_parallel_chunks: int = 2
    book_analysis_max_attempts: int = 10000
    embedding_backend: str = "auto"
    embedding_model_path: str = "BAAI/bge-m3"
    trend_dynamic_enabled: bool = False
    trend_request_timeout_seconds: int = 30
    trend_archive_raw: bool = False
    trend_poll_interval_minutes: int = 360
    trend_poll_sources: str = "qidian_newsign,qidian_yuepiao,fanqie,zongheng,jinjiang,qimao"
    trend_freshness_minutes: int = 300
    backup_on_startup: bool = True
    backup_interval_hours: int = 6
    backup_retention_count: int = 16
    job_poll_interval_seconds: float = 1.5
    job_stale_after_minutes: int = 15
    writer_context_token_budget: int = 18000
    writer_ai_quality_check: bool = True
    llm_request_timeout_seconds: int = 240
    llm_max_output_tokens: int = 4096
    llm_max_concurrency: int = 1
    llm_reasoning_effort: str = ""
    llm_json_mode: str = "auto"
    data_dir: Path = Path("./data")
    database_url: str = "sqlite:///./data/writefast.sqlite3"
    allow_fake_llm: bool = True
    max_upload_mb: int = 50
    qidian_newsign_url: str = "https://www.qidian.com/rank/newsign/"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def drafts_dir(self) -> Path:
        return self.data_dir / "drafts"

    @property
    def trends_dir(self) -> Path:
        return self.data_dir / "trends"

    def ensure_dirs(self) -> None:
        for path in [
            self.data_dir,
            self.uploads_dir,
            self.chroma_dir,
            self.drafts_dir,
            self.trends_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)


LLM_ENV_KEYS = {
    "openai_base_url": "OPENAI_BASE_URL",
    "openai_api_key": "OPENAI_API_KEY",
    "wire_api": "WIRE_API",
    "auth_mode": "AUTH_MODE",
    "chat_model": "CHAT_MODEL",
    "llm_request_timeout_seconds": "LLM_REQUEST_TIMEOUT_SECONDS",
    "llm_max_output_tokens": "LLM_MAX_OUTPUT_TOKENS",
    "llm_max_concurrency": "LLM_MAX_CONCURRENCY",
    "llm_reasoning_effort": "LLM_REASONING_EFFORT",
    "llm_json_mode": "LLM_JSON_MODE",
    "embedding_model": "EMBEDDING_MODEL",
    "embedding_backend": "EMBEDDING_BACKEND",
    "embedding_model_path": "EMBEDDING_MODEL_PATH",
    "allow_fake_llm": "ALLOW_FAKE_LLM",
    "book_analysis_ai_final_report": "BOOK_ANALYSIS_AI_FINAL_REPORT",
    "writer_ai_quality_check": "WRITER_AI_QUALITY_CHECK",
}


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def llm_settings_payload() -> Dict[str, object]:
    settings = get_settings()
    return {
        "openai_base_url": settings.openai_base_url,
        "wire_api": settings.wire_api,
        "auth_mode": settings.auth_mode,
        "chat_model": settings.chat_model,
        "llm_request_timeout_seconds": settings.llm_request_timeout_seconds,
        "llm_max_output_tokens": settings.llm_max_output_tokens,
        "llm_max_concurrency": settings.llm_max_concurrency,
        "llm_reasoning_effort": settings.llm_reasoning_effort,
        "llm_json_mode": settings.llm_json_mode,
        "embedding_model": settings.embedding_model,
        "embedding_backend": settings.embedding_backend,
        "embedding_model_path": settings.embedding_model_path,
        "allow_fake_llm": settings.allow_fake_llm,
        "book_analysis_ai_final_report": settings.book_analysis_ai_final_report,
        "writer_ai_quality_check": settings.writer_ai_quality_check,
        "has_api_key": bool(settings.openai_api_key),
        "api_key_preview": mask_secret(settings.openai_api_key),
    }


def update_llm_settings(
    openai_base_url: Optional[str] = None,
    openai_api_key: Optional[str] = None,
    wire_api: Optional[str] = None,
    auth_mode: Optional[str] = None,
    chat_model: Optional[str] = None,
    llm_request_timeout_seconds: Optional[int] = None,
    llm_max_output_tokens: Optional[int] = None,
    llm_max_concurrency: Optional[int] = None,
    llm_reasoning_effort: Optional[str] = None,
    llm_json_mode: Optional[str] = None,
    embedding_model: Optional[str] = None,
    embedding_backend: Optional[str] = None,
    embedding_model_path: Optional[str] = None,
    allow_fake_llm: Optional[bool] = None,
    book_analysis_ai_final_report: Optional[bool] = None,
    writer_ai_quality_check: Optional[bool] = None,
    clear_api_key: bool = False,
    env_path: Path = Path(".env"),
) -> Dict[str, object]:
    values = _read_env_values(env_path)
    if openai_base_url is not None:
        values[LLM_ENV_KEYS["openai_base_url"]] = openai_base_url.strip()
    if wire_api is not None:
        normalized_wire_api = wire_api.strip().lower().replace("-", "_")
        values[LLM_ENV_KEYS["wire_api"]] = normalized_wire_api if normalized_wire_api in {"auto", "chat_completions", "responses"} else "auto"
    if auth_mode is not None:
        normalized_auth_mode = auth_mode.strip().lower().replace("-", "_")
        values[LLM_ENV_KEYS["auth_mode"]] = normalized_auth_mode if normalized_auth_mode in {"bearer", "api_key", "x_api_key", "both", "none"} else "bearer"
    if chat_model is not None:
        values[LLM_ENV_KEYS["chat_model"]] = chat_model.strip()
    if llm_request_timeout_seconds is not None:
        values[LLM_ENV_KEYS["llm_request_timeout_seconds"]] = str(max(30, min(1800, int(llm_request_timeout_seconds))))
    if llm_max_output_tokens is not None:
        values[LLM_ENV_KEYS["llm_max_output_tokens"]] = str(max(256, min(32768, int(llm_max_output_tokens))))
    if llm_max_concurrency is not None:
        values[LLM_ENV_KEYS["llm_max_concurrency"]] = str(max(1, min(16, int(llm_max_concurrency))))
    if llm_reasoning_effort is not None:
        normalized_effort = llm_reasoning_effort.strip().lower()
        values[LLM_ENV_KEYS["llm_reasoning_effort"]] = normalized_effort if normalized_effort in {"", "minimal", "low", "medium", "high"} else ""
    if llm_json_mode is not None:
        normalized_json_mode = llm_json_mode.strip().lower()
        values[LLM_ENV_KEYS["llm_json_mode"]] = normalized_json_mode if normalized_json_mode in {"auto", "native", "prompt"} else "auto"
    if embedding_model is not None:
        values[LLM_ENV_KEYS["embedding_model"]] = embedding_model.strip()
    if embedding_backend is not None:
        values[LLM_ENV_KEYS["embedding_backend"]] = embedding_backend.strip()
    if embedding_model_path is not None:
        values[LLM_ENV_KEYS["embedding_model_path"]] = embedding_model_path.strip()
    if allow_fake_llm is not None:
        values[LLM_ENV_KEYS["allow_fake_llm"]] = "true" if allow_fake_llm else "false"
    if book_analysis_ai_final_report is not None:
        values[LLM_ENV_KEYS["book_analysis_ai_final_report"]] = "true" if book_analysis_ai_final_report else "false"
    if writer_ai_quality_check is not None:
        values[LLM_ENV_KEYS["writer_ai_quality_check"]] = "true" if writer_ai_quality_check else "false"
    if clear_api_key:
        values[LLM_ENV_KEYS["openai_api_key"]] = ""
    elif openai_api_key is not None and openai_api_key.strip():
        values[LLM_ENV_KEYS["openai_api_key"]] = openai_api_key.strip()

    _write_env_values(env_path, values)
    get_settings.cache_clear()
    settings = get_settings()
    return {
        "saved": True,
        "settings": llm_settings_payload(),
        "status": {
            "configured": bool(settings.openai_api_key) or settings.auth_mode == "none",
            "mode": "api" if (settings.openai_api_key or settings.auth_mode == "none") else ("demo" if settings.allow_fake_llm else "disabled"),
            "base_url": settings.openai_base_url,
            "wire_api": settings.wire_api,
            "auth_mode": settings.auth_mode,
            "chat_model": settings.chat_model,
            "llm_request_timeout_seconds": settings.llm_request_timeout_seconds,
            "llm_max_output_tokens": settings.llm_max_output_tokens,
            "llm_max_concurrency": settings.llm_max_concurrency,
            "llm_reasoning_effort": settings.llm_reasoning_effort,
            "llm_json_mode": settings.llm_json_mode,
            "embedding_model": settings.embedding_model,
            "embedding_backend": settings.embedding_backend,
            "embedding_model_path": settings.embedding_model_path,
            "semantic_embeddings": settings.embedding_backend != "hash_ngram",
            "allow_fake_llm": settings.allow_fake_llm,
            "book_analysis_ai_final_report": settings.book_analysis_ai_final_report,
            "writer_ai_quality_check": settings.writer_ai_quality_check,
        },
    }


def _read_env_values(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _write_env_values(path: Path, values: Dict[str, str]) -> None:
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    handled = set()
    output = []
    for line in existing_lines:
        if "=" not in line or line.strip().startswith("#"):
            output.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in values:
            output.append(f"{key}={values[key]}")
            handled.add(key)
        else:
            output.append(line)
    for key in [
        "OPENAI_BASE_URL",
        "OPENAI_API_KEY",
        "WIRE_API",
        "AUTH_MODE",
        "CHAT_MODEL",
        "LLM_REQUEST_TIMEOUT_SECONDS",
        "LLM_MAX_OUTPUT_TOKENS",
        "LLM_MAX_CONCURRENCY",
        "LLM_REASONING_EFFORT",
        "LLM_JSON_MODE",
        "EMBEDDING_MODEL",
        "EMBEDDING_BACKEND",
        "EMBEDDING_MODEL_PATH",
        "ALLOW_FAKE_LLM",
        "BOOK_ANALYSIS_AI_FINAL_REPORT",
        "WRITER_AI_QUALITY_CHECK",
    ]:
        if key in values and key not in handled:
            output.append(f"{key}={values[key]}")
    path.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
