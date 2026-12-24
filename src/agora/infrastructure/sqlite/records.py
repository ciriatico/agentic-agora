"""Reports, tool usage and preferences."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, replace

from agora.application.ports import Preferences
from agora.domain.communities import CommunityRules, Frequency
from agora.domain.energy import Mode
from agora.domain.entities import Language, NotFoundError, Report, Verbosity
from agora.domain.languages import Pace
from agora.domain.tools import Destination, ToolResult, ToolUse, UsedIn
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
        return [replace(_use(r), used_in=self._used_in(r["id"])) for r in rows]

    def _used_in(self, use_id: int) -> tuple[UsedIn, ...]:
        rows = self._db.execute(
            "SELECT 'topic' AS kind, t.id, t.title, p.id AS item_id FROM tool_use_links l "
            "JOIN posts p ON p.id = l.post_id JOIN topics t ON t.id = p.topic_id "
            "WHERE l.use_id = $use UNION ALL "
            "SELECT 'community', c.id, c.name, m.id FROM tool_use_links l "
            "JOIN messages m ON m.id = l.message_id JOIN communities c ON c.id = m.community_id "
            "WHERE l.use_id = $use UNION ALL "
            "SELECT 'project', p.id, p.text, NULL FROM tool_use_links l "
            "JOIN projects p ON p.id = l.project_id WHERE l.use_id = $use",
            {"use": use_id},
        )
        return tuple(
            UsedIn(Destination(r["kind"]), r["id"], r["title"], r["item_id"]) for r in rows
        )

    def link(
        self,
        use_id: int,
        *,
        post_id: int | None = None,
        message_id: int | None = None,
        project_id: int | None = None,
    ) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO tool_use_links (use_id, post_id, message_id, project_id) "
                "VALUES (?, ?, ?, ?)",
                (use_id, post_id, message_id, project_id),
            )

    def of_project(self, project_id: int) -> Sequence[int]:
        rows = self._db.execute(
            "SELECT DISTINCT use_id FROM tool_use_links WHERE project_id = ?", (project_id,)
        )
        return [r["use_id"] for r in rows]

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
            row["model"],
            Mode(row["mode"]),
            Pace(row["language_pace"]),
        )

    def save(self, preferences: Preferences) -> None:
        p = preferences
        with self._db:
            self._db.execute(
                "UPDATE settings SET verbosity = ?, pause_seconds = ?, user_name = ?, "
                "language = ?, disabled_tools = ?, founding = ?, acts_before_founding = ?, "
                "max_communities = ?, communities_per_agent = ?, max_members = ?, "
                "parts_per_work = ?, model = ?, mode = ?, language_pace = ?",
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
                    p.model,
                    p.mode,
                    p.language_pace,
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
