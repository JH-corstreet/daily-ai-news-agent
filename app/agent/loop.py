from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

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


class AgentState(TypedDict, total=False):
    messages: list[dict[str, Any]]
    step: int
    trace: list[dict[str, Any]]
    saved_ids: list[int]
    successful_tools: set[str]
    nudges: int
    final_answer: str
    route: str


class AgentRunner:
    """LLM-directed tool loop built as a LangGraph state machine.

    Nodes:
    - ``model``: asks the model for the next move. The model decides whether to call
      one tool, several tools, or stop. Nothing in this graph fixes the order.
    - ``tools``: executes exactly the tool calls the model asked for and feeds the
      results back as ``role=tool`` messages.
    - the conditional edge only decides *where to go next* (more tools, another model
      turn, or end), never *which tool* to run.
    """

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
        self.graph = self._build_graph()

    # ------------------------------------------------------------------ graph
    def _build_graph(self):
        graph = StateGraph(AgentState)
        graph.add_node("model", self._model_node)
        graph.add_node("tools", self._tools_node)
        graph.add_edge(START, "model")
        graph.add_conditional_edges(
            "model",
            self._route,
            {"tools": "tools", "model": "model", "end": END},
        )
        graph.add_edge("tools", "model")
        return graph.compile()

    @staticmethod
    def _route(state: AgentState) -> str:
        return state.get("route", "end")

    async def _model_node(self, state: AgentState) -> AgentState:
        step = int(state.get("step", 0)) + 1
        trace = list(state.get("trace", []))
        if step > self.max_steps:
            raise AgentLoopError(
                f"Agent reached the {self.max_steps}-turn limit without finishing.",
                trace=trace,
            )

        messages = list(state.get("messages", []))
        successful = set(state.get("successful_tools", set()))
        missing = self.required_tools - successful

        response = await self.model.complete(
            messages,
            self.tools.schemas(),
            force_tool=bool(missing),
        )
        raw = dict(response.raw_message or {})
        raw.setdefault("role", "assistant")
        raw.setdefault("content", response.content or "")
        if response.tool_calls:
            raw["tool_calls"] = response.tool_calls
        messages.append(raw)

        if response.tool_calls:
            return {"messages": messages, "step": step, "trace": trace, "route": "tools"}

        nudges = int(state.get("nudges", 0))
        if missing and nudges < 2 and step < self.max_steps:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "The task is not complete. These required tools have not been "
                        f"successfully called yet: {', '.join(sorted(missing))}. Continue using the "
                        "available tools. Do not return a written briefing without saving it."
                    ),
                }
            )
            return {
                "messages": messages,
                "step": step,
                "trace": trace,
                "nudges": nudges + 1,
                "route": "model",
            }

        return {
            "messages": messages,
            "step": step,
            "trace": trace,
            "final_answer": response.content,
            "route": "end",
        }

    async def _tools_node(self, state: AgentState) -> AgentState:
        messages = list(state.get("messages", []))
        trace = list(state.get("trace", []))
        saved_ids = list(state.get("saved_ids", []))
        successful = set(state.get("successful_tools", set()))
        step = int(state.get("step", 0))
        raw = messages[-1]
        calls = raw.get("tool_calls") or []

        for call in calls:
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
                successful.add(name)
            if name == "save_briefing" and result.get("ok") and result.get("briefing_id"):
                try:
                    saved_ids.append(int(result["briefing_id"]))
                except (TypeError, ValueError):
                    pass

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": json.dumps(result, ensure_ascii=True, default=str),
                }
            )

        return {
            "messages": messages,
            "trace": trace,
            "saved_ids": saved_ids,
            "successful_tools": successful,
            "route": "model",
        }

    # ------------------------------------------------------------------- entry
    async def run(self, messages: list[dict[str, Any]]) -> AgentRunResult:
        initial: AgentState = {
            "messages": list(messages),
            "step": 0,
            "trace": [],
            "saved_ids": [],
            "successful_tools": set(),
            "nudges": 0,
            "route": "model",
        }
        final = await self.graph.ainvoke(
            initial,
            {"recursion_limit": self.max_steps * 4 + 20},
        )
        final_answer = final.get("final_answer")
        trace = list(final.get("trace", []))
        if final_answer is None:
            raise AgentLoopError(
                f"Agent reached the {self.max_steps}-turn limit without finishing.",
                trace=trace,
            )
        return AgentRunResult(
            final_answer=final_answer,
            saved_briefing_ids=list(final.get("saved_ids", [])),
            trace=trace,
            messages=list(final.get("messages", [])),
        )
