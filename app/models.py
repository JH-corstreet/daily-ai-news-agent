from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Subscription:
    id: int
    name: str
    email: str | None
    topics: list[str]
    keywords: list[str]
    daily_time: str
    timezone: str
    delivery_channel: str
    webhook_url: str | None
    active: bool
    created_at: str
    updated_at: str


@dataclass(slots=True)
class Briefing:
    id: int
    subscription_id: int
    title: str
    summary: str
    content: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    status: str = "running"
    trace: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(slots=True)
class BriefingDraft:
    title: str = ""
    summary: str = ""
    content: str = ""
    sources: list[dict[str, Any]] = field(default_factory=list)
    status: str = "running"
    trace: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
