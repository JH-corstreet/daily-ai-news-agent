from __future__ import annotations

import json
from typing import Any

from app.agent.llm import ChatResponse


def tool_call(call_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


class ScriptedChatModel:
    def __init__(self, responses: list[ChatResponse]):
        self.responses = responses
        self.calls = 0
        self.seen_tools: list[list[dict[str, Any]]] = []
        self.seen_force_tools: list[bool] = []
        self.seen_messages: list[list[dict[str, Any]]] = []

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        force_tool: bool = False,
    ) -> ChatResponse:
        self.seen_force_tools.append(force_tool)
        self.seen_messages.append(list(messages))
        self.seen_tools.append(tools)
        response = self.responses[self.calls]
        self.calls += 1
        return response


class BriefingModel:
    """A deterministic function-calling model that reacts to the saved briefing ID."""

    def __init__(self):
        self.calls = 0

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        force_tool: bool = False,
    ) -> ChatResponse:
        del tools, force_tool
        self.calls += 1
        if self.calls == 1:
            return ChatResponse(
                content="",
                tool_calls=[
                    tool_call(
                        "save-1",
                        "save_briefing",
                        {
                            "title": "AI briefing",
                            "summary": "A concise test briefing.",
                            "markdown": "# AI briefing\n\nA test story.",
                            "sources": [
                                {
                                    "title": "Example source",
                                    "url": "https://example.com/story",
                                    "source": "Example",
                                }
                            ],
                        },
                    )
                ],
            )
        if self.calls == 2:
            briefing_id = None
            for message in reversed(messages):
                if message.get("role") != "tool":
                    continue
                try:
                    payload = json.loads(message.get("content", "{}"))
                except json.JSONDecodeError:
                    continue
                if payload.get("briefing_id"):
                    briefing_id = payload["briefing_id"]
                    break
            assert briefing_id is not None
            return ChatResponse(
                content="",
                tool_calls=[
                    tool_call(
                        "notify-1",
                        "send_notification",
                        {
                            "briefing_id": briefing_id,
                            "subject": "AI briefing",
                            "body_html": "<h1>AI briefing</h1>",
                        },
                    )
                ],
            )
        return ChatResponse(
            content="Briefing saved and delivery checked.",
            raw_message={"role": "assistant", "content": "Briefing saved and delivery checked."},
        )
