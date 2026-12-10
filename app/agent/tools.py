from __future__ import annotations

import asyncio
import inspect
import os
import re
import smtplib
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.agent.news import NewsCollector, NewsError
from app.config import Settings
from app.db import Repository
from app.models import Subscription

ToolHandler = Callable[[dict[str, Any]], Any | Awaitable[Any]]

_SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}
_BLOCKED_COMMAND = re.compile(
    r"(?i)(?:\.env(?:\.|\b)|\.git(?:[\\/]|\b)|(?:^|[;&|]\s*)rm\s+-rf|"
    r"format\s+[a-z]:|shutdown\b|reboot\b)|(?:^|[\\/])\.env(?:\.|$)|(?:^|[\\/])\.git(?:[\\/]|$)"
)


class ToolError(RuntimeError):
    pass


@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler


def _object_schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


class ToolRegistry:
    def __init__(
        self,
        settings: Settings,
        repository: Repository | None = None,
        subscription: Subscription | None = None,
        briefing_id: int | None = None,
    ):
        self.settings = settings
        self.repository = repository
        self.subscription = subscription
        self.briefing_id = briefing_id
        self.root = settings.workspace_root.resolve()
        self.news = NewsCollector(settings)
        self._tools: dict[str, ToolSpec] = {}
        self._register_all()

    def _register(
        self,
        name: str,
        description: str,
        properties: dict[str, Any],
        required: list[str],
        handler: ToolHandler,
    ) -> None:
        self._tools[name] = ToolSpec(
            name=name,
            description=description,
            parameters=_object_schema(properties, required),
            handler=handler,
        )

    def _register_all(self) -> None:
        self._register(
            "list_dir",
            "List files and directories under a path inside the project workspace.",
            {"path": {"type": "string", "description": "Relative directory path. Use . for root."}},
            ["path"],
            self._list_dir,
        )
        self._register(
            "read_file",
            "Read a UTF-8 text file from the workspace. Secrets and private agent files are blocked.",
            {"path": {"type": "string", "description": "Relative file path."}},
            ["path"],
            self._read_file,
        )
        self._register(
            "search_content",
            "Search UTF-8 files under a workspace directory for a case-insensitive keyword.",
            {
                "keyword": {"type": "string", "description": "Text to find."},
                "dir": {"type": "string", "description": "Relative directory to search."},
            },
            ["keyword", "dir"],
            self._search_content,
        )
        self._register(
            "write_file",
            "Write UTF-8 text to a file inside the workspace, creating parent directories.",
            {
                "path": {"type": "string", "description": "Relative file path."},
                "content": {"type": "string", "description": "Complete text content."},
            },
            ["path", "content"],
            self._write_file,
        )
        self._register(
            "bash",
            "Run a time-limited shell command inside the workspace. Use only when file tools are insufficient.",
            {"command": {"type": "string", "description": "Shell command to execute."}},
            ["command"],
            self._bash,
        )
        self._register(
            "list_news_sources",
            "Return the configured RSS source catalog with names, URLs, and categories.",
            {},
            [],
            self._list_news_sources,
        )
        self._register(
            "fetch_rss",
            "Fetch and normalize up to 30 entries from an HTTP(S) RSS or Atom feed.",
            {
                "feed_url": {"type": "string", "description": "Public RSS/Atom URL."},
                "max_items": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 30,
                    "description": "Maximum entries to return.",
                },
            },
            ["feed_url"],
            self._fetch_rss,
        )
        self._register(
            "search_news",
            "Search recent news by query. Uses Tavily when configured, otherwise Google News RSS.",
            {
                "query": {"type": "string", "description": "Specific news search query."},
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "description": "Maximum results.",
                },
            },
            ["query"],
            self._search_news,
        )
        self._register(
            "save_briefing",
            "Save the final briefing for the current subscription and return its briefing_id.",
            {
                "title": {"type": "string", "description": "Briefing title."},
                "summary": {
                    "type": "string",
                    "description": "Two or three sentence plain-text executive summary.",
                },
                "markdown": {"type": "string", "description": "Complete briefing in Markdown."},
                "sources": {
                    "type": "array",
                    "description": "All source objects used in the briefing.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "url": {"type": "string"},
                            "source": {"type": "string"},
                            "published": {"type": "string"},
                        },
                        "required": ["title", "url"],
                        "additionalProperties": False,
                    },
                },
            },
            ["title", "summary", "markdown", "sources"],
            self._save_briefing,
        )
        self._register(
            "send_notification",
            "Push a saved briefing using this subscription's configured email and/or webhook channel.",
            {
                "briefing_id": {"type": "integer", "description": "ID returned by save_briefing."},
                "subject": {"type": "string", "description": "Delivery subject line."},
                "body_html": {
                    "type": "string",
                    "description": "Self-contained HTML version of the briefing.",
                },
            },
            ["briefing_id", "subject", "body_html"],
            self._send_notification,
        )

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in self._tools.values()
        ]

    async def execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        try:
            value = spec.handler(arguments)
            if inspect.isawaitable(value):
                value = await value
            if not isinstance(value, dict):
                return {"ok": False, "error": f"Tool {name} returned an invalid response"}
            return value
        except (ToolError, NewsError, httpx.HTTPError, OSError, ValueError) as exc:
            return {"ok": False, "error": str(exc), "tool": name}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "tool": name}

    def _resolve(self, raw_path: str) -> Path:
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = self.root / candidate
        candidate = candidate.resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ToolError("Path escapes the workspace")
        parts = candidate.relative_to(self.root).parts
        if ".git" in parts:
            raise ToolError("Access to .git is blocked")
        if any(part == ".env" or part.startswith(".env.") for part in parts):
            raise ToolError("Access to environment files is blocked")
        if candidate == self.settings.database_path.resolve():
            raise ToolError("Access to the application database is blocked")
        return candidate

    def _relative(self, path: Path) -> str:
        return "." if path == self.root else path.relative_to(self.root).as_posix()

    def _list_dir(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve(str(arguments["path"]))
        if not path.is_dir():
            raise ToolError(f"Not a directory: {self._relative(path)}")
        items: list[dict[str, Any]] = []
        for child in sorted(path.iterdir(), key=lambda item: (item.is_file(), item.name.lower())):
            if child.name in _SKIP_DIRS or child.name.startswith(".env"):
                continue
            if child.resolve() == self.settings.database_path.resolve():
                continue
            items.append(
                {
                    "name": child.name,
                    "path": self._relative(child),
                    "type": "directory" if child.is_dir() else "file",
                    "size": child.stat().st_size if child.is_file() else None,
                }
            )
        return {"ok": True, "path": self._relative(path), "items": items[:200]}

    def _read_file(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve(str(arguments["path"]))
        if not path.is_file():
            raise ToolError(f"Not a file: {self._relative(path)}")
        if path.stat().st_size > 200_000:
            raise ToolError("File exceeds the 200 KB read limit")
        data = path.read_bytes()
        if b"\x00" in data[:4096]:
            raise ToolError("Binary files cannot be read")
        return {
            "ok": True,
            "path": self._relative(path),
            "content": data.decode("utf-8", errors="replace"),
        }

    def _search_content(self, arguments: dict[str, Any]) -> dict[str, Any]:
        keyword = str(arguments["keyword"]).strip()
        if not keyword:
            raise ToolError("keyword cannot be blank")
        start = self._resolve(str(arguments["dir"]))
        if not start.is_dir():
            raise ToolError(f"Not a directory: {self._relative(start)}")
        needle = keyword.casefold()
        matches: list[dict[str, Any]] = []
        for path in start.rglob("*"):
            if len(matches) >= 100:
                break
            if not path.is_file():
                continue
            relative_parts = path.relative_to(self.root).parts
            if any(part in _SKIP_DIRS for part in relative_parts):
                continue
            try:
                path = self._resolve(str(path))
            except ToolError:
                continue
            if path.stat().st_size > 500_000:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                if needle in line.casefold():
                    matches.append(
                        {
                            "path": self._relative(path),
                            "line": line_number,
                            "text": line.strip()[:300],
                        }
                    )
                    if len(matches) >= 100:
                        break
        return {"ok": True, "keyword": keyword, "matches": matches, "truncated": len(matches) >= 100}

    def _write_file(self, arguments: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve(str(arguments["path"]))
        content = str(arguments["content"])
        if len(content.encode("utf-8")) > 500_000:
            raise ToolError("Content exceeds the 500 KB write limit")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return {"ok": True, "path": self._relative(path), "bytes": len(content.encode("utf-8"))}

    async def _bash(self, arguments: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.bash_enabled:
            raise ToolError("The bash tool is disabled by configuration")
        command = str(arguments["command"]).strip()
        if not command:
            raise ToolError("command cannot be blank")
        if len(command) > 2000:
            raise ToolError("command exceeds 2000 characters")
        if _BLOCKED_COMMAND.search(command):
            raise ToolError("Command is blocked by the local safety policy")
        env = {
            key: value
            for key, value in os.environ.items()
            if not re.search(r"(?:API_KEY|TOKEN|SECRET|PASSWORD)", key, re.IGNORECASE)
        }
        result = await asyncio.to_thread(
            subprocess.run,
            command,
            shell=True,
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.settings.bash_timeout_seconds,
            env=env,
        )
        response = {
            "ok": result.returncode == 0,
            "command": command,
            "exit_code": result.returncode,
            "stdout": result.stdout[-12_000:],
            "stderr": result.stderr[-12_000:],
        }
        if result.returncode != 0:
            response["error"] = f"Command exited with status {result.returncode}"
        return response

    def _list_news_sources(self, arguments: dict[str, Any]) -> dict[str, Any]:
        del arguments
        return {"ok": True, "sources": self.news.list_sources()}

    async def _fetch_rss(self, arguments: dict[str, Any]) -> dict[str, Any]:
        items = await self.news.fetch_rss(str(arguments["feed_url"]), int(arguments.get("max_items", 12)))
        return {"ok": True, "items": items, "count": len(items)}

    async def _search_news(self, arguments: dict[str, Any]) -> dict[str, Any]:
        items = await self.news.search_news(str(arguments["query"]), int(arguments.get("max_results", 10)))
        return {"ok": True, "items": items, "count": len(items)}

    def _save_briefing(self, arguments: dict[str, Any]) -> dict[str, Any]:
        self._require_briefing_context()
        assert self.repository is not None
        assert self.subscription is not None
        assert self.briefing_id is not None

        title = str(arguments["title"]).strip()[:200]
        summary = str(arguments["summary"]).strip()[:1200]
        markdown = str(arguments["markdown"]).strip()
        sources = arguments.get("sources", [])
        if not title or not markdown:
            raise ToolError("title and markdown are required")
        if not isinstance(sources, list):
            raise ToolError("sources must be a list")
        normalized_sources: list[dict[str, Any]] = []
        for source in sources[:30]:
            if not isinstance(source, dict):
                continue
            url = str(source.get("url", "")).strip()
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"}:
                continue
            normalized_sources.append(
                {
                    "title": str(source.get("title", ""))[:240],
                    "url": url[:2048],
                    "source": str(source.get("source", ""))[:160],
                    "published": str(source.get("published", ""))[:80],
                }
            )

        briefing = self.repository.save_briefing_content(
            self.briefing_id,
            title,
            summary,
            markdown,
            normalized_sources,
        )
        if briefing is None:
            raise ToolError("Briefing record does not exist")

        output_dir = self.root / "data" / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"subscription-{self.subscription.id}-briefing-{briefing.id}.md"
        output_path.write_text(markdown, encoding="utf-8")
        return {
            "ok": True,
            "briefing_id": briefing.id,
            "saved_path": output_path.relative_to(self.root).as_posix(),
            "source_count": len(normalized_sources),
        }

    async def _send_notification(self, arguments: dict[str, Any]) -> dict[str, Any]:
        self._require_briefing_context()
        assert self.repository is not None
        assert self.subscription is not None
        assert self.briefing_id is not None
        requested_id = int(arguments["briefing_id"])
        if requested_id != self.briefing_id:
            raise ToolError("briefing_id does not match the current run")

        briefing = self.repository.get_briefing(requested_id)
        if briefing is None or briefing.subscription_id != self.subscription.id:
            raise ToolError("Briefing does not belong to this subscription")
        if briefing.status not in {"saved", "completed"}:
            raise ToolError("Save the briefing before attempting delivery")

        subject = str(arguments["subject"]).strip()[:200] or briefing.title
        body_html = str(arguments["body_html"])[:300_000]
        channel = self.subscription.delivery_channel
        delivered: list[str] = []
        skipped: list[str] = []
        errors: list[str] = []

        if channel in {"email", "both"}:
            if not self.subscription.email:
                skipped.append("email: no recipient address")
            elif not self.settings.email_configured:
                errors.append("email: SMTP is not configured")
            else:
                try:
                    await asyncio.to_thread(
                        self._send_email_sync,
                        self.subscription.email,
                        subject,
                        body_html,
                    )
                    delivered.append("email")
                except Exception as exc:
                    errors.append(f"email: {exc}")

        if channel in {"webhook", "both"}:
            webhook_url = self.subscription.webhook_url or self.settings.default_webhook_url
            if not webhook_url:
                skipped.append("webhook: no URL configured")
            else:
                try:
                    await self._post_webhook(webhook_url, briefing.id, subject, body_html)
                    delivered.append("webhook")
                except Exception as exc:
                    errors.append(f"webhook: {exc}")

        if channel == "none":
            skipped.append("delivery channel is none")
        ok = bool(delivered) or (not errors and bool(skipped))
        result: dict[str, Any] = {
            "ok": ok,
            "briefing_id": briefing.id,
            "channel": channel,
            "delivered": delivered,
            "skipped": skipped,
            "errors": errors,
        }
        if not ok:
            result["error"] = "; ".join(errors) or "Delivery failed"
        return result

    def _send_email_sync(self, recipient: str, subject: str, body_html: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.smtp_from or ""
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content("This briefing is best viewed as HTML.")
        message.add_alternative(body_html, subtype="html")
        with smtplib.SMTP(self.settings.smtp_host or "", self.settings.smtp_port, timeout=25) as smtp:
            smtp.ehlo()
            if self.settings.smtp_use_tls:
                smtp.starttls()
                smtp.ehlo()
            if self.settings.smtp_username:
                smtp.login(self.settings.smtp_username, self.settings.smtp_password or "")
            smtp.send_message(message)

    async def _post_webhook(self, url: str, briefing_id: int, subject: str, body_html: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ToolError("Webhook URL must use HTTP(S)")
        payload = {
            "event": "daily_ai_news_briefing",
            "briefing_id": briefing_id,
            "subscription_id": self.subscription.id if self.subscription else None,
            "subject": subject,
            "html": body_html,
        }
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0)) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()

    def _require_briefing_context(self) -> None:
        if self.repository is None or self.subscription is None or self.briefing_id is None:
            raise ToolError("This tool requires an active subscription briefing context")
