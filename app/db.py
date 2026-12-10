from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.models import Briefing, Subscription

SCHEMA = """
CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT,
    topics_json TEXT NOT NULL DEFAULT '[]',
    keywords_json TEXT NOT NULL DEFAULT '[]',
    daily_time TEXT NOT NULL,
    timezone TEXT NOT NULL,
    delivery_channel TEXT NOT NULL DEFAULT 'none',
    webhook_url TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS briefings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subscription_id INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    sources_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'running',
    trace_json TEXT NOT NULL DEFAULT '[]',
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_briefings_subscription_created
ON briefings(subscription_id, created_at DESC);
"""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _loads_list(raw: str) -> list[Any]:
    try:
        value = json.loads(raw)
        return value if isinstance(value, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


class Repository:
    def __init__(self, database_path: Path | str):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(SCHEMA)

    def create_subscription(self, data: dict[str, Any]) -> Subscription:
        now = utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO subscriptions (
                    name, email, topics_json, keywords_json, daily_time, timezone,
                    delivery_channel, webhook_url, active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"],
                    data.get("email"),
                    json.dumps(data.get("topics", [])),
                    json.dumps(data.get("keywords", [])),
                    data["daily_time"],
                    data["timezone"],
                    data.get("delivery_channel", "none"),
                    data.get("webhook_url"),
                    int(bool(data.get("active", True))),
                    now,
                    now,
                ),
            )
            subscription_id = int(cursor.lastrowid)
        subscription = self.get_subscription(subscription_id)
        if subscription is None:
            raise RuntimeError("Subscription was not persisted")
        return subscription

    def update_subscription(self, subscription_id: int, data: dict[str, Any]) -> Subscription | None:
        current = self.get_subscription(subscription_id)
        if current is None:
            return None
        now = utc_now()
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE subscriptions SET
                    name = ?, email = ?, topics_json = ?, keywords_json = ?,
                    daily_time = ?, timezone = ?, delivery_channel = ?,
                    webhook_url = ?, active = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    data.get("name", current.name),
                    data.get("email", current.email),
                    json.dumps(data.get("topics", current.topics)),
                    json.dumps(data.get("keywords", current.keywords)),
                    data.get("daily_time", current.daily_time),
                    data.get("timezone", current.timezone),
                    data.get("delivery_channel", current.delivery_channel),
                    data.get("webhook_url", current.webhook_url),
                    int(bool(data.get("active", current.active))),
                    now,
                    subscription_id,
                ),
            )
        return self.get_subscription(subscription_id)

    def list_subscriptions(self, active_only: bool = False) -> list[Subscription]:
        query = "SELECT * FROM subscriptions"
        parameters: tuple[Any, ...] = ()
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY id DESC"
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._row_to_subscription(row) for row in rows]

    def get_subscription(self, subscription_id: int) -> Subscription | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
        return self._row_to_subscription(row) if row else None

    def delete_subscription(self, subscription_id: int) -> bool:
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM subscriptions WHERE id = ?", (subscription_id,))
        return cursor.rowcount > 0

    def create_briefing(
        self,
        subscription_id: int,
        title: str = "Generating briefing...",
        status: str = "running",
    ) -> Briefing:
        now = utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO briefings (subscription_id, title, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (subscription_id, title, status, now, now),
            )
            briefing_id = int(cursor.lastrowid)
        briefing = self.get_briefing(briefing_id)
        if briefing is None:
            raise RuntimeError("Briefing was not persisted")
        return briefing

    def complete_briefing(
        self,
        briefing_id: int,
        title: str,
        summary: str,
        content: str,
        sources: list[dict[str, Any]],
        trace: list[dict[str, Any]] | None = None,
    ) -> Briefing | None:
        now = utc_now()
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE briefings SET
                    title = ?, summary = ?, content = ?, sources_json = ?,
                    status = 'completed', trace_json = ?, error = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    summary,
                    content,
                    json.dumps(sources, ensure_ascii=True),
                    json.dumps(trace or [], ensure_ascii=True),
                    now,
                    briefing_id,
                ),
            )
        return self.get_briefing(briefing_id)

    def save_briefing_content(
        self,
        briefing_id: int,
        title: str,
        summary: str,
        content: str,
        sources: list[dict[str, Any]],
    ) -> Briefing | None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE briefings SET
                    title = ?, summary = ?, content = ?, sources_json = ?,
                    status = 'saved', error = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    summary,
                    content,
                    json.dumps(sources, ensure_ascii=True),
                    utc_now(),
                    briefing_id,
                ),
            )
        return self.get_briefing(briefing_id)

    def mark_completed(self, briefing_id: int, trace: list[dict[str, Any]]) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE briefings SET status = 'completed', trace_json = ?, error = NULL, updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(trace, ensure_ascii=True), utc_now(), briefing_id),
            )

    def update_briefing_trace(self, briefing_id: int, trace: list[dict[str, Any]]) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE briefings SET trace_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(trace, ensure_ascii=True), utc_now(), briefing_id),
            )

    def fail_briefing(self, briefing_id: int, error: str, trace: list[dict[str, Any]]) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE briefings SET status = 'failed', error = ?, trace_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (error[:4000], json.dumps(trace, ensure_ascii=True), utc_now(), briefing_id),
            )

    def get_briefing(self, briefing_id: int) -> Briefing | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM briefings WHERE id = ?", (briefing_id,)).fetchone()
        return self._row_to_briefing(row) if row else None

    def list_briefings(self, subscription_id: int, limit: int = 30) -> list[Briefing]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM briefings
                WHERE subscription_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (subscription_id, max(1, min(limit, 100))),
            ).fetchall()
        return [self._row_to_briefing(row) for row in rows]

    @staticmethod
    def _row_to_subscription(row: sqlite3.Row) -> Subscription:
        return Subscription(
            id=row["id"],
            name=row["name"],
            email=row["email"],
            topics=_loads_list(row["topics_json"]),
            keywords=_loads_list(row["keywords_json"]),
            daily_time=row["daily_time"],
            timezone=row["timezone"],
            delivery_channel=row["delivery_channel"],
            webhook_url=row["webhook_url"],
            active=bool(row["active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_briefing(row: sqlite3.Row) -> Briefing:
        return Briefing(
            id=row["id"],
            subscription_id=row["subscription_id"],
            title=row["title"],
            summary=row["summary"],
            content=row["content"],
            sources=_loads_list(row["sources_json"]),
            status=row["status"],
            trace=_loads_list(row["trace_json"]),
            error=row["error"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
