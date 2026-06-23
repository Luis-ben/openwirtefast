from functools import lru_cache
from pathlib import Path
from typing import Optional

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


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
