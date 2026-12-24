import sqlite3
from collections.abc import Sequence

from agora.domain.entities import NotFoundError
from agora.domain.workshop import Artifact, Project
from agora.infrastructure.sqlite.database import new_id, require_change

GONE = "This work no longer exists."


class SqliteWorkshop:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def project(self, agent_id: int) -> Project | None:
        row = self._db.execute("SELECT * FROM projects WHERE agent_id = ?", (agent_id,)).fetchone()
        if row is None:
            return None
        notes = self._db.execute(
            "SELECT text FROM project_notes WHERE project_id = ? ORDER BY id", (row["id"],)
        )
        return Project(
            row["id"], agent_id, row["text"], row["artifact_id"], tuple(n["text"] for n in notes)
        )

    def start(self, agent_id: int, text: str, artifact_id: int | None) -> None:
        with self._db:
            self._end_project(agent_id)
            self._db.execute(
                "INSERT INTO projects (agent_id, text, artifact_id) VALUES (?, ?, ?)",
                (agent_id, text, artifact_id),
            )

    def add_note(self, project_id: int, note: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO project_notes (project_id, text) VALUES (?, ?)", (project_id, note)
            )

    def artifacts(self) -> Sequence[Artifact]:
        return [_artifact(r) for r in self._db.execute("SELECT * FROM artifacts ORDER BY id DESC")]

    def artifact(self, artifact_id: int) -> Artifact:
        row = self._db.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        if row is None:
            raise NotFoundError(GONE)
        return _artifact(row)

    def publish(self, artifact: Artifact) -> int:
        a = artifact
        with self._db:
            artifact_id = new_id(
                self._db.execute(
                    "INSERT INTO artifacts "
                    "(title, kind, text, author, agent_id, project, created_at, community) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        a.title,
                        a.kind,
                        a.text,
                        a.author,
                        a.agent_id,
                        a.project,
                        a.created_at,
                        a.community,
                    ),
                )
            )
            if not a.community:
                self._end_project(a.agent_id)
        return artifact_id

    def add_chapter(self, artifact_id: int, chapter: str) -> None:
        author_id = self.artifact(artifact_id).agent_id
        with self._db:
            self._db.execute(
                "UPDATE artifacts SET text = text || char(10, 10) || ?, chapters = chapters + 1 "
                "WHERE id = ?",
                (chapter, artifact_id),
            )
            self._end_project(author_id)

    def delete_artifact(self, artifact_id: int) -> None:
        with self._db:
            require_change(
                self._db.execute("DELETE FROM artifacts WHERE id = ?", (artifact_id,)), GONE
            )

    def _end_project(self, agent_id: int) -> None:
        self._db.execute("DELETE FROM projects WHERE agent_id = ?", (agent_id,))


def _artifact(row: sqlite3.Row) -> Artifact:
    return Artifact(
        row["title"],
        row["kind"],
        row["text"],
        row["author"],
        row["agent_id"],
        row["project"],
        row["created_at"],
        row["id"],
        row["chapters"],
        row["community"],
    )
