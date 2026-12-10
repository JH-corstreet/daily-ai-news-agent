from __future__ import annotations

import pytest

from app.agent.llm import ModelConnectionError
from app.config import Settings
from app.db import Repository
from app.service import AgentService
from tests.fakes import BriefingModel


class ConnectionFailingModel:
    async def complete(self, messages, tools, *, force_tool=False):
        del messages, tools, force_tool
        raise ModelConnectionError("MODEL_CONNECTION_FAILED: Could not connect")


@pytest.mark.asyncio
async def test_service_completes_a_model_driven_run(settings: Settings, repository: Repository, subscription):
    service = AgentService(settings, repository, model_factory=BriefingModel)

    briefing = await service.run_new(subscription.id)

    assert briefing is not None
    assert briefing.status == "completed"
    assert briefing.title == "AI briefing"
    assert [item["name"] for item in briefing.trace] == ["save_briefing", "send_notification"]
    assert (settings.workspace_root / "data" / "output").is_dir()


@pytest.mark.asyncio
async def test_service_records_model_connection_failure(settings: Settings, repository: Repository, subscription):
    service = AgentService(settings, repository, model_factory=ConnectionFailingModel)

    briefing = await service.run_new(subscription.id)

    assert briefing is not None
    assert briefing.status == "failed"
    assert "MODEL_CONNECTION_FAILED" in (briefing.error or "")
