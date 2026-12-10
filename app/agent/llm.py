from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import APIConnectionError, AuthenticationError, OpenAI, RateLimitError

from app.config import Settings


class LLMConfigurationError(RuntimeError):
    pass


class ModelConnectionError(RuntimeError):
    pass


class ModelAuthenticationError(RuntimeError):
    pass


class ModelRateLimitError(RuntimeError):
    pass


@dataclass(slots=True)
class ChatResponse:
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw_message: dict[str, Any] = field(default_factory=dict)


class ChatModel(Protocol):
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        force_tool: bool = False,
    ) -> ChatResponse: ...


class OpenAIChatModel:
    def __init__(
        self,
        settings: Settings,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ):
        resolved_key = api_key or settings.openai_api_key
        if not resolved_key:
            raise LLMConfigurationError("The model API key is not configured. Add it to .env before running the agent.")
        self.settings = settings
        self.model_name = model or settings.openai_model
        self.client = OpenAI(
            api_key=resolved_key,
            base_url=base_url or settings.openai_base_url,
            timeout=120.0,
        )

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        force_tool: bool = False,
    ) -> ChatResponse:
        return await asyncio.to_thread(self._complete_sync, messages, tools, force_tool)

    def _complete_sync(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        force_tool: bool,
    ) -> ChatResponse:
        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                tools=tools,
                tool_choice="required" if force_tool else "auto",
                temperature=0.2,
            )
        except APIConnectionError as exc:
            raise ModelConnectionError("MODEL_CONNECTION_FAILED: Could not connect to the model endpoint.") from exc
        except AuthenticationError as exc:
            raise ModelAuthenticationError(
                "MODEL_AUTH_FAILED: The model API rejected the configured credentials."
            ) from exc
        except RateLimitError as exc:
            raise ModelRateLimitError("MODEL_RATE_LIMITED: The model API rate limit was reached.") from exc

        message = response.choices[0].message
        raw = message.model_dump(exclude_none=True)
        return ChatResponse(
            content=raw.get("content") or "",
            tool_calls=raw.get("tool_calls") or [],
            raw_message=raw,
        )
