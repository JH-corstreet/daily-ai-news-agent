from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

DeliveryChannel = Literal["none", "email", "webhook", "both"]


class SubscriptionBase(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str | None = Field(default=None, max_length=254)
    topics: list[str] = Field(default_factory=list, max_length=20)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    daily_time: str = "08:00"
    timezone: str = "Asia/Shanghai"
    delivery_channel: DeliveryChannel = "none"
    webhook_url: str | None = Field(default=None, max_length=2048)
    active: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Invalid email address")
        return value

    @field_validator("topics", "keywords")
    @classmethod
    def clean_tags(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in values:
            value = raw.strip()
            key = value.casefold()
            if value and key not in seen:
                cleaned.append(value)
                seen.add(key)
        return cleaned

    @field_validator("daily_time")
    @classmethod
    def validate_daily_time(cls, value: str) -> str:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("daily_time must use HH:MM (24-hour) format")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown IANA timezone") from exc
        return value

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if not value.startswith(("https://", "http://")):
            raise ValueError("webhook_url must start with http:// or https://")
        return value


class SubscriptionCreate(SubscriptionBase):
    pass


class SubscriptionUpdate(SubscriptionBase):
    pass


class SubscriptionRead(SubscriptionBase):
    id: int
    created_at: str
    updated_at: str


class BriefingRead(BaseModel):
    id: int
    subscription_id: int
    title: str
    summary: str
    content: str
    sources: list[dict[str, Any]]
    status: str
    trace: list[dict[str, Any]]
    error: str | None
    created_at: str
    updated_at: str


class RunStartResponse(BaseModel):
    briefing_id: int
    status: str


class HealthResponse(BaseModel):
    status: str
    app: str
    model_configured: bool
    email_configured: bool
    server_time: datetime


class ErrorResponse(BaseModel):
    detail: str
