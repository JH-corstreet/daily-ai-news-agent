from __future__ import annotations

from pathlib import Path

import pytest

from app.agent.tools import ToolRegistry
from app.config import Settings


@pytest.mark.asyncio
async def test_file_search_and_shell_tools(settings: Settings):
    (settings.workspace_root / "notes").mkdir()
    (settings.workspace_root / "notes" / "one.txt").write_text("agent news\nsecond line", encoding="utf-8")
    registry = ToolRegistry(settings)

    listing = await registry.execute("list_dir", {"path": "notes"})
    assert listing["ok"] is True
    assert listing["items"][0]["name"] == "one.txt"

    read = await registry.execute("read_file", {"path": "notes/one.txt"})
    assert "agent news" in read["content"]

    search = await registry.execute("search_content", {"keyword": "NEWS", "dir": "notes"})
    assert search["ok"] is True
    assert search["matches"][0]["line"] == 1

    write = await registry.execute("write_file", {"path": "notes/two.txt", "content": "written"})
    assert write["ok"] is True
    assert (settings.workspace_root / "notes" / "two.txt").read_text(encoding="utf-8") == "written"

    shell = await registry.execute("bash", {"command": "echo hello"})
    assert shell["ok"] is True
    assert "hello" in shell["stdout"]


@pytest.mark.asyncio
async def test_tools_reject_path_escape_and_secrets(settings: Settings):
    (settings.workspace_root / ".env").write_text("SECRET=value", encoding="utf-8")
    registry = ToolRegistry(settings)

    escape = await registry.execute("read_file", {"path": "../outside.txt"})
    secret = await registry.execute("read_file", {"path": ".env"})
    shell_secret = await registry.execute("bash", {"command": "type .env"})

    assert escape["ok"] is False
    assert secret["ok"] is False
    assert shell_secret["ok"] is False


def test_workspace_files_are_inside_fixture(settings: Settings):
    assert Path(settings.workspace_root).is_dir()
