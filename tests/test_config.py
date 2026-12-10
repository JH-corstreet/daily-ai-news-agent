from __future__ import annotations

from app.config import Settings
from app.db import Repository
from app.service import AgentService


def test_deepseek_provider_does_not_require_openai_key(settings: Settings, repository: Repository):
    settings.llm_provider = "deepseek"
    settings.deepseek_api_key = "test-deepseek-key"
    settings.deepseek_base_url = "https://api.deepseek.com"
    settings.deepseek_model = "deepseek-chat"
    settings.openai_api_key = None

    service = AgentService(settings, repository)
    model = service._build_model()

    assert service.model_available is True
    assert model.model_name == "deepseek-chat"
    assert str(model.client.base_url).rstrip("/") == "https://api.deepseek.com"
