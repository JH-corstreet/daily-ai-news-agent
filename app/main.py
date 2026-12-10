from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, get_settings
from app.db import Repository
from app.scheduler import BriefingScheduler
from app.schemas import (
    BriefingRead,
    HealthResponse,
    RunStartResponse,
    SubscriptionCreate,
    SubscriptionRead,
    SubscriptionUpdate,
)
from app.service import AgentService

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"


def subscription_payload(subscription: Any) -> dict[str, Any]:
    return asdict(subscription)


def briefing_payload(briefing: Any) -> dict[str, Any]:
    return asdict(briefing)


def create_app(
    settings: Settings | None = None,
    repository: Repository | None = None,
    model_factory: Any = None,
    scheduler_enabled: bool | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    if scheduler_enabled is not None:
        settings.scheduler_enabled = scheduler_enabled
    settings.ensure_runtime_dirs()
    repo = repository or Repository(settings.database_path)
    service = AgentService(settings, repo, model_factory=model_factory)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scheduler: BriefingScheduler | None = None
        if settings.scheduler_enabled:
            scheduler = BriefingScheduler(settings, repo, service)
            scheduler.start()
        app.state.scheduler = scheduler
        app.state.repository = repo
        app.state.service = service
        app.state.settings = settings
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.repository = repo
    app.state.service = service
    app.state.settings = settings
    app.state.scheduler = None

    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            app=settings.app_name,
            model_configured=service.model_available,
            email_configured=settings.email_configured,
            server_time=datetime.now(UTC),
        )

    @app.get("/api/subscriptions", response_model=list[SubscriptionRead])
    def list_subscriptions() -> list[dict[str, Any]]:
        return [subscription_payload(item) for item in repo.list_subscriptions()]

    @app.post("/api/subscriptions", response_model=SubscriptionRead, status_code=201)
    def create_subscription(payload: SubscriptionCreate) -> dict[str, Any]:
        subscription = repo.create_subscription(payload.model_dump())
        scheduler: BriefingScheduler | None = app.state.scheduler
        if scheduler is not None:
            scheduler.sync(subscription)
        return subscription_payload(subscription)

    @app.put("/api/subscriptions/{subscription_id}", response_model=SubscriptionRead)
    def update_subscription(subscription_id: int, payload: SubscriptionUpdate) -> dict[str, Any]:
        subscription = repo.update_subscription(subscription_id, payload.model_dump())
        if subscription is None:
            raise HTTPException(status_code=404, detail="Subscription not found")
        scheduler: BriefingScheduler | None = app.state.scheduler
        if scheduler is not None:
            scheduler.sync(subscription)
        return subscription_payload(subscription)

    @app.delete("/api/subscriptions/{subscription_id}", status_code=204)
    def delete_subscription(subscription_id: int) -> None:
        if not repo.delete_subscription(subscription_id):
            raise HTTPException(status_code=404, detail="Subscription not found")
        scheduler: BriefingScheduler | None = app.state.scheduler
        if scheduler is not None:
            scheduler.remove(subscription_id)

    @app.post(
        "/api/subscriptions/{subscription_id}/run",
        response_model=RunStartResponse,
        status_code=202,
    )
    def start_run(
        subscription_id: int,
        background_tasks: BackgroundTasks,
    ) -> RunStartResponse:
        if not service.model_available:
            raise HTTPException(
                status_code=503,
                detail="Configure OPENAI_API_KEY in .env before running the agent.",
            )
        briefing = service.create_run(subscription_id)
        if briefing is None:
            raise HTTPException(status_code=404, detail="Subscription not found")
        background_tasks.add_task(service.run_briefing, briefing.id)
        return RunStartResponse(briefing_id=briefing.id, status=briefing.status)

    @app.get(
        "/api/subscriptions/{subscription_id}/briefings",
        response_model=list[BriefingRead],
    )
    def list_briefings(
        subscription_id: int,
        limit: int = Query(default=30, ge=1, le=100),
    ) -> list[dict[str, Any]]:
        if repo.get_subscription(subscription_id) is None:
            raise HTTPException(status_code=404, detail="Subscription not found")
        return [briefing_payload(item) for item in repo.list_briefings(subscription_id, limit)]

    @app.get("/api/briefings/{briefing_id}", response_model=BriefingRead)
    def get_briefing(briefing_id: int) -> dict[str, Any]:
        briefing = repo.get_briefing(briefing_id)
        if briefing is None:
            raise HTTPException(status_code=404, detail="Briefing not found")
        return briefing_payload(briefing)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()


if __name__ == "__main__":
    runtime = get_settings()
    uvicorn.run("app.main:app", host=runtime.app_host, port=runtime.app_port, reload=False)
