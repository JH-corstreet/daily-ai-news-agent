from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT, Settings
from app.db import Repository


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    data_dir = workspace / "data"
    data_dir.mkdir()
    shutil.copyfile(PROJECT_ROOT / "data" / "news_sources.json", data_dir / "news_sources.json")
    return Settings(
        workspace_root=workspace,
        database_path=data_dir / "app.db",
        scheduler_enabled=False,
        openai_api_key=None,
        bash_enabled=True,
    )


@pytest.fixture()
def repository(settings: Settings) -> Repository:
    return Repository(settings.database_path)


@pytest.fixture()
def subscription(repository: Repository):
    return repository.create_subscription(
        {
            "name": "Ada",
            "email": "ada@example.com",
            "topics": ["AI agents"],
            "keywords": ["OpenAI"],
            "daily_time": "08:00",
            "timezone": "Asia/Shanghai",
            "delivery_channel": "none",
            "webhook_url": None,
            "active": True,
        }
    )
