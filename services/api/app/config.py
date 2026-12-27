from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_API_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _API_DIR.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), str(_API_DIR / ".env")),
        extra="ignore",
    )
    jwt_secret: str  # required: the app refuses to start without it
    database_url: str = "postgresql+psycopg://justicelens:justicelens@localhost:5432/justicelens"
    jwt_expire_minutes: int = 720
    storage_dir: str = "./storage"
    max_upload_mb: int = 10
    ocr_max_pages: int = 30
    ocr_lang: str = "eng"
    tesseract_cmd: str | None = None
    embedding_dim: int = 768
    embedding_provider: str = "local"
    local_embedding_model: str = "BAAI/bge-base-en-v1.5"
    huggingface_cache_dir: str = "D:\\justicelens\\.cache\\huggingface"
    rate_limit_per_minute: int = 60
    auth_rate_limit_per_minute: int = 10
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://192.168.1.7:3000"
    groq_api_key: str | None = None
    groq_model: str | None = None
    gemini_api_key: str | None = None
    tavily_api_key: str | None = None
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_model: str = "gemini-3.8-flash"
    official_source_hosts: str = "pakistancode.gov.pk,drs.molaw.gov.pk,scp.gov.pk,punjablaws.gov.pk,punjablaws.punjab.gov.pk"
    max_analysis_chars: int = 120000


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
