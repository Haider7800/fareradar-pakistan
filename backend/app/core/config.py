import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data"


def _default_database_url() -> str:
    # Vercel functions have a read-only filesystem except /tmp.
    if os.environ.get("VERCEL"):
        return "sqlite:////tmp/fareradar.db"
    return f"sqlite:///{DATA_DIR / 'fareradar.db'}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")

    serpapi_api_key: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    llm_enabled: bool = False
    llm_model: str = "gemini-2.5-flash"
    openai_model: str = "gpt-4o-mini"
    monthly_search_budget: int = 10
    reserved_search_credits: int = 0
    hourly_search_limit: int = 10
    database_url: str = _default_database_url()
    default_currency: str = "PKR"
    allowed_origins: str = "https://fareradar-pakistan.vercel.app,http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000"
    serpapi_timeout_seconds: float = 30.0

    @property
    def live_fares_enabled(self) -> bool:
        return bool(self.serpapi_api_key.strip())

    @property
    def llm_ready(self) -> bool:
        if not self.llm_enabled:
            return False
        return bool(self.gemini_api_key.strip() or self.openai_api_key.strip())

    @property
    def cors_origins(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
