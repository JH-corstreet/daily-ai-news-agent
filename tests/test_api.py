from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Repository
from app.main import create_app
from tests.fakes import BriefingModel


def test_api_subscription_run_and_history(settings: Settings):
    repository = Repository(settings.database_path)
    app = create_app(
        settings=settings,
        repository=repository,
        model_factory=BriefingModel,
        scheduler_enabled=False,
    )

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["model_configured"] is True

        created = client.post(
            "/api/subscriptions",
            json={
                "name": "Ada",
                "email": None,
                "topics": ["agents"],
                "keywords": ["OpenAI"],
                "daily_time": "08:00",
                "timezone": "Asia/Shanghai",
                "delivery_channel": "none",
                "webhook_url": None,
                "active": True,
            },
        )
        assert created.status_code == 201, created.text
        subscription_id = created.json()["id"]

        started = client.post(f"/api/subscriptions/{subscription_id}/run")
        assert started.status_code == 202, started.text
        briefing_id = started.json()["briefing_id"]

        detail = client.get(f"/api/briefings/{briefing_id}")
        assert detail.status_code == 200
        assert detail.json()["status"] == "completed"

        history = client.get(f"/api/subscriptions/{subscription_id}/briefings")
        assert history.status_code == 200
        assert history.json()[0]["title"] == "AI briefing"

        deleted = client.delete(f"/api/subscriptions/{subscription_id}")
        assert deleted.status_code == 204
