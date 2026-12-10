from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

from app.agent.llm import ChatModel
from app.agent.tools import ToolRegistry


class AgentLoopError(RuntimeError):
    def __init__(self, message: str, trace: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.trace = trace or []


@dataclass(slots=True)
class ToolCallTrace:
    step: int
    call_id: str
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]


@dataclass(slots=True)
class AgentRunResult:
    final_answer: str
    saved_briefing_ids: list[int] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)


class AgentRunner:
    def __init__(
        self,
        model: ChatModel,
        tools: ToolRegistry,
        max_steps: int = 14,
        required_tools: set[str] | None = None,
    ):
        self.model = model
        self.tools = tools
        self.max_steps = max(1, max_steps)
        self.required_tools = set(required_tools or set())

    async def run(self, messages: list[dict[str, Any]]) -> AgentRunResult:
        working_messages = list(messages)
        trace: list[dict[str, Any]] = []
        saved_ids: list[int] = []
        successful_tools: set[str] = set()
        completion_nudges = 0

        for step in range(1, self.max_steps + 1):
            missing_before_call = self.required_tools - successful_tools
            response = await self.model.complete(
                working_messages,
                self.tools.schemas(),
                force_tool=bool(missing_before_call),
            )
            raw = dict(response.raw_message or {})
            raw.setdefault("role", "assistant")
            raw.setdefault("content", response.content or "")
            if response.tool_calls:
                raw["tool_calls"] = response.tool_calls
            working_messages.append(raw)

            if not response.tool_calls:
                missing = sorted(self.required_tools - successful_tools)
                if missing and completion_nudges < 2 and step < self.max_steps:
                    completion_nudges += 1
                    working_messages.append(
                        {
                            "role": "user",
                            "content": (
                                "The task is not complete. These required tools have not been "
                                f"successfully called yet: {', '.join(missing)}. Continue using the "
                                "available tools. Do not return a written briefing without saving it."
                            ),
                        }
                    )
                    continue
                return AgentRunResult(
                    final_answer=response.content,
                    saved_briefing_ids=saved_ids,
                    trace=trace,
                    messages=working_messages,
                )

            for call in response.tool_calls:
                call_id = str(call.get("id") or f"call_{step}_{len(trace) + 1}")
                function = call.get("function") or {}
                name = str(function.get("name") or "")
                raw_arguments = function.get("arguments") or "{}"
                try:
                    arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
                    if not isinstance(arguments, dict):
                        raise ValueError("Tool arguments must be a JSON object")
                except (json.JSONDecodeError, ValueError) as exc:
                    arguments = {}
                    result = {"ok": False, "error": f"Invalid tool arguments: {exc}"}
                else:
                    result = await self.tools.execute(name, arguments)

                record = ToolCallTrace(
                    step=step,
                    call_id=call_id,
                    name=name,
                    arguments=arguments,
                    result=result,
                )
                trace.append(asdict(record))
                if result.get("ok"):
                    successful_tools.add(name)
                if name == "save_briefing" and result.get("ok") and result.get("briefing_id"):
                    try:
                        saved_ids.append(int(result["briefing_id"]))
                    except (TypeError, ValueError):
                        pass

                working_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json.dumps(result, ensure_ascii=True, default=str),
                    }
                )

        raise AgentLoopError(
            f"Agent reached the {self.max_steps}-turn limit without finishing.",
            trace=trace,
        )
