from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    chat_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    max_parallel_jobs: int = 2
    book_analysis_mode: str = "auto"
    book_analysis_depth: str = "standard"
    book_analysis_long_context_chars: int = 45000
    book_analysis_chunk_chars: int = 3200
    book_analysis_arc_chapters: int = 12
    book_analysis_parallel_chunks: int = 2
    data_dir: Path = Path("./data")
    database_url: str = "sqlite:///./data/booker.sqlite3"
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
    "chat_model": "CHAT_MODEL",
    "embedding_model": "EMBEDDING_MODEL",
    "allow_fake_llm": "ALLOW_FAKE_LLM",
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
        "chat_model": settings.chat_model,
        "embedding_model": settings.embedding_model,
        "allow_fake_llm": settings.allow_fake_llm,
        "has_api_key": bool(settings.openai_api_key),
        "api_key_preview": mask_secret(settings.openai_api_key),
    }


def update_llm_settings(
    openai_base_url: Optional[str] = None,
    openai_api_key: Optional[str] = None,
    chat_model: Optional[str] = None,
    embedding_model: Optional[str] = None,
    allow_fake_llm: Optional[bool] = None,
    clear_api_key: bool = False,
    env_path: Path = Path(".env"),
) -> Dict[str, object]:
    values = _read_env_values(env_path)
    if openai_base_url is not None:
        values[LLM_ENV_KEYS["openai_base_url"]] = openai_base_url.strip()
    if chat_model is not None:
        values[LLM_ENV_KEYS["chat_model"]] = chat_model.strip()
    if embedding_model is not None:
        values[LLM_ENV_KEYS["embedding_model"]] = embedding_model.strip()
    if allow_fake_llm is not None:
        values[LLM_ENV_KEYS["allow_fake_llm"]] = "true" if allow_fake_llm else "false"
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
            "configured": bool(settings.openai_api_key),
            "mode": "api" if settings.openai_api_key else ("demo" if settings.allow_fake_llm else "disabled"),
            "base_url": settings.openai_base_url,
            "chat_model": settings.chat_model,
            "embedding_model": settings.embedding_model,
            "allow_fake_llm": settings.allow_fake_llm,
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
        "CHAT_MODEL",
        "EMBEDDING_MODEL",
        "ALLOW_FAKE_LLM",
    ]:
        if key in values and key not in handled:
            output.append(f"{key}={values[key]}")
    path.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
