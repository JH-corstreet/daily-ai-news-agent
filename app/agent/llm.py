from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import AsyncOpenAI

from app.config import Settings


class LLMConfigurationError(RuntimeError):
    pass


@dataclass(slots=True)
class ChatResponse:
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw_message: dict[str, Any] = field(default_factory=dict)


class ChatModel(Protocol):
    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatResponse: ...


class OpenAIChatModel:
    def __init__(self, settings: Settings):
        if not settings.openai_api_key:
            raise LLMConfigurationError("OPENAI_API_KEY is not configured. Add it to .env before running the agent.")
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
        )

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatResponse:
        response = await self.client.chat.completions.create(
            model=self.settings.openai_model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            temperature=0.2,
        )
        message = response.choices[0].message
        raw = message.model_dump(exclude_none=True)
        return ChatResponse(
            content=raw.get("content") or "",
            tool_calls=raw.get("tool_calls") or [],
            raw_message=raw,
        )
