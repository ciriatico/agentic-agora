import sqlite3
from collections.abc import Sequence

from agora.domain.communities import Message


class SqliteInterviews:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def counts(self) -> dict[int, int]:
        rows = self._db.execute("SELECT agent_id, COUNT(*) FROM interviews GROUP BY agent_id")
        return {agent_id: count for agent_id, count in rows}

    def messages(self, agent_id: int) -> Sequence[Message]:
        rows = self._db.execute(
            "SELECT * FROM interviews WHERE agent_id = ? ORDER BY id", (agent_id,)
        )
        return [
            Message(
                r["author"],
                r["text"],
                r["created_at"],
                agent_id if r["by_agent"] else None,
                r["thought"],
                r["id"],
            )
            for r in rows
        ]

    def add(self, agent_id: int, message: Message) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO interviews (agent_id, by_agent, author, text, created_at, thought) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    agent_id,
                    message.agent_id is not None,
                    message.author,
                    message.text,
                    message.created_at,
                    message.thought,
                ),
            )

    def clear(self, agent_id: int) -> None:
        with self._db:
            self._db.execute("DELETE FROM interviews WHERE agent_id = ?", (agent_id,))
