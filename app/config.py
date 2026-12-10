from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    return int(value)


def _resolve_path(value: str, root: Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    return path.resolve()


@dataclass(slots=True)
class Settings:
    app_name: str = "Daily AI News Agent"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    project_root: Path = PROJECT_ROOT
    workspace_root: Path = PROJECT_ROOT
    database_path: Path = PROJECT_ROOT / "data" / "app.db"
    scheduler_enabled: bool = True
    llm_provider: str = "deepseek"
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4.1-mini"
    agent_max_steps: int = 14
    tavily_api_key: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True
    default_webhook_url: str | None = None
    bash_enabled: bool = True
    bash_timeout_seconds: int = 20

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Settings:
        if env_file is not False:
            load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)

        root = _resolve_path(os.getenv("WORKSPACE_ROOT", str(PROJECT_ROOT)), PROJECT_ROOT)
        db_path = _resolve_path(os.getenv("DATABASE_PATH", "data/app.db"), root)

        return cls(
            app_name=os.getenv("APP_NAME", "Daily AI News Agent"),
            app_host=os.getenv("APP_HOST", "0.0.0.0"),
            app_port=_as_int(os.getenv("APP_PORT"), 8000),
            project_root=PROJECT_ROOT,
            workspace_root=root,
            database_path=db_path,
            scheduler_enabled=_as_bool(os.getenv("SCHEDULER_ENABLED"), True),
            llm_provider=os.getenv("LLM_PROVIDER", "deepseek").strip().lower(),
            deepseek_api_key=os.getenv("DEEPSEEK_API_KEY") or None,
            deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            openai_api_key=os.getenv("OPENAI_API_KEY") or None,
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            agent_max_steps=_as_int(os.getenv("AGENT_MAX_STEPS"), 14),
            tavily_api_key=os.getenv("TAVILY_API_KEY") or None,
            smtp_host=os.getenv("SMTP_HOST") or None,
            smtp_port=_as_int(os.getenv("SMTP_PORT"), 587),
            smtp_username=os.getenv("SMTP_USERNAME") or None,
            smtp_password=os.getenv("SMTP_PASSWORD") or None,
            smtp_from=os.getenv("SMTP_FROM") or None,
            smtp_use_tls=_as_bool(os.getenv("SMTP_USE_TLS"), True),
            default_webhook_url=os.getenv("DEFAULT_WEBHOOK_URL") or None,
            bash_enabled=_as_bool(os.getenv("BASH_ENABLED"), True),
            bash_timeout_seconds=_as_int(os.getenv("BASH_TIMEOUT_SECONDS"), 20),
        )

    def ensure_runtime_dirs(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        (self.workspace_root / "data" / "output").mkdir(parents=True, exist_ok=True)

    @property
    def model_configured(self) -> bool:
        if self.llm_provider == "deepseek":
            return bool(self.deepseek_api_key)
        return bool(self.openai_api_key)

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings.from_env()
    settings.ensure_runtime_dirs()
    return settings
