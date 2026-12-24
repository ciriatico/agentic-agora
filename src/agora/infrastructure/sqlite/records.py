"""Reports, tool usage and preferences."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict

from agora.application.ports import Preferences
from agora.domain.communities import CommunityRules, Frequency
from agora.domain.entities import Language, NotFoundError, Report, Verbosity
from agora.domain.tools import ToolResult, ToolUse
from agora.infrastructure.sqlite.database import new_id, require_change

GONE = "This report no longer exists."
USES_SHOWN = 100


class SqliteReports:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def list(self) -> Sequence[Report]:
        return [_report(r) for r in self._db.execute("SELECT * FROM reports ORDER BY id DESC")]

    def get(self, report_id: int) -> Report:
        row = self._db.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if row is None:
            raise NotFoundError(GONE)
        return _report(row)

    def add(self, report: Report) -> int:
        with self._db:
            return new_id(
                self._db.execute(
                    "INSERT INTO reports (title, text, created_at) VALUES (?, ?, ?)",
                    (report.title, report.text, report.created_at),
                )
            )

    def delete(self, report_id: int) -> None:
        with self._db:
            require_change(self._db.execute("DELETE FROM reports WHERE id = ?", (report_id,)), GONE)


class SqliteToolLog:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def list(self, tool: str) -> Sequence[ToolUse]:
        rows = self._db.execute(
            "SELECT * FROM tool_uses WHERE tool = ? ORDER BY id DESC LIMIT ?", (tool, USES_SHOWN)
        )
        return [_use(r) for r in rows]

    def last(self, agent_id: int) -> ToolUse | None:
        row = self._db.execute(
            "SELECT * FROM tool_uses WHERE agent_id = ? ORDER BY id DESC LIMIT 1", (agent_id,)
        ).fetchone()
        return _use(row) if row else None

    def add(self, use: ToolUse) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO tool_uses (agent_id, agent_name, tool, query, reason, results, "
                "created_at, act_count, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    use.agent_id,
                    use.agent_name,
                    use.tool,
                    use.query,
                    use.reason,
                    json.dumps([asdict(r) for r in use.results], ensure_ascii=False),
                    use.created_at,
                    use.act_count,
                    use.error,
                ),
            )

    def counts(self) -> dict[str, int]:
        rows = self._db.execute("SELECT tool, COUNT(*) AS n FROM tool_uses GROUP BY tool")
        return {r["tool"]: r["n"] for r in rows}


class SqlitePreferences:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def get(self) -> Preferences:
        row = self._db.execute("SELECT * FROM settings").fetchone()
        return Preferences(
            Verbosity(row["verbosity"]),
            row["pause_seconds"],
            row["user_name"],
            Language(row["language"]),
            frozenset(filter(None, row["disabled_tools"].split(","))),
            CommunityRules(
                Frequency(row["founding"]),
                row["acts_before_founding"],
                row["max_communities"],
                row["communities_per_agent"],
                row["max_members"],
                row["parts_per_work"],
            ),
        )

    def save(self, preferences: Preferences) -> None:
        p = preferences
        with self._db:
            self._db.execute(
                "UPDATE settings SET verbosity = ?, pause_seconds = ?, user_name = ?, "
                "language = ?, disabled_tools = ?, founding = ?, acts_before_founding = ?, "
                "max_communities = ?, communities_per_agent = ?, max_members = ?, "
                "parts_per_work = ?",
                (
                    p.verbosity,
                    p.pause_seconds,
                    p.user_name,
                    p.language,
                    ",".join(sorted(p.disabled_tools)),
                    p.communities.founding,
                    p.communities.acts_before_founding,
                    p.communities.max_communities,
                    p.communities.communities_per_agent,
                    p.communities.max_members,
                    p.communities.parts_per_work,
                ),
            )


def _report(row: sqlite3.Row) -> Report:
    return Report(row["title"], row["text"], row["created_at"], row["id"])


def _use(row: sqlite3.Row) -> ToolUse:
    return ToolUse(
        row["agent_id"],
        row["agent_name"],
        row["tool"],
        row["query"],
        row["reason"],
        tuple(ToolResult(**r) for r in json.loads(row["results"])),
        row["created_at"],
        row["act_count"],
        row["error"],
        row["id"],
    )
