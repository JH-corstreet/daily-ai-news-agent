from __future__ import annotations

import json

import pytest

from app.agent.llm import ChatResponse
from app.agent.loop import AgentLoopError, AgentRunner
from app.agent.tools import ToolRegistry
from app.config import Settings
from tests.fakes import ScriptedChatModel, tool_call


@pytest.mark.asyncio
async def test_agent_loop_executes_model_selected_tools_then_stops(settings: Settings):
    model = ScriptedChatModel(
        [
            ChatResponse(
                content="",
                tool_calls=[
                    tool_call(
                        "call-1",
                        "write_file",
                        {"path": "agent/result.txt", "content": "created by a tool call"},
                    )
                ],
            ),
            ChatResponse(
                content="",
                tool_calls=[tool_call("call-2", "list_dir", {"path": "agent"})],
            ),
            ChatResponse(
                content="Done",
                raw_message={"role": "assistant", "content": "Done"},
            ),
        ]
    )
    runner = AgentRunner(model, ToolRegistry(settings), max_steps=4)

    result = await runner.run([{"role": "user", "content": "complete the task"}])

    assert result.final_answer == "Done"
    assert [item["name"] for item in result.trace] == ["write_file", "list_dir"]
    assert (settings.workspace_root / "agent" / "result.txt").read_text(encoding="utf-8") == ("created by a tool call")
    second_call_messages = model.seen_messages[1]
    assert second_call_messages[-1]["role"] == "tool"
    assert json.loads(second_call_messages[-1]["content"])["ok"] is True


@pytest.mark.asyncio
async def test_agent_loop_enforces_step_limit(settings: Settings):
    model = ScriptedChatModel([ChatResponse(content="", tool_calls=[tool_call("loop", "list_dir", {"path": "."})])])
    runner = AgentRunner(model, ToolRegistry(settings), max_steps=1)

    with pytest.raises(AgentLoopError):
        await runner.run([{"role": "user", "content": "loop"}])


@pytest.mark.asyncio
async def test_agent_loop_nudges_premature_stop_until_required_tool_succeeds(settings: Settings):
    model = ScriptedChatModel(
        [
            ChatResponse(content="Premature final answer"),
            ChatResponse(
                content="",
                tool_calls=[
                    tool_call(
                        "required-write",
                        "write_file",
                        {"path": "agent/required.txt", "content": "saved"},
                    )
                ],
            ),
            ChatResponse(content="Done", raw_message={"role": "assistant", "content": "Done"}),
        ]
    )
    runner = AgentRunner(model, ToolRegistry(settings), max_steps=4, required_tools={"write_file"})

    result = await runner.run([{"role": "user", "content": "complete the task"}])

    assert result.final_answer == "Done"
    assert model.calls == 3
    assert model.seen_force_tools == [True, True, False]
    assert result.trace[0]["name"] == "write_file"
    assert (settings.workspace_root / "agent" / "required.txt").read_text(encoding="utf-8") == "saved"
