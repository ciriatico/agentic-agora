"""Save points: each one is a complete SQLite file, next to the database."""

import re
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

from agora.application.ports import SavePoint
from agora.domain.entities import NotFoundError
from agora.infrastructure.sqlite.database import migrate

LABEL = "CREATE TABLE save_point (name TEXT NOT NULL, created_at REAL NOT NULL)"


class SqliteSavePoints:
    def __init__(self, db: sqlite3.Connection, folder: Path) -> None:
        self._db = db
        self._folder = folder

    def list(self) -> Sequence[SavePoint]:
        points = [self._describe(path) for path in self._folder.glob("*.db")]
        return sorted(points, key=lambda p: p.created_at, reverse=True)

    def save(self, name: str, at: float) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"{int(at * 1000)}.db"
        partial = path.with_suffix(".partial")  # only becomes a save point once complete
        partial.unlink(missing_ok=True)
        with closing(sqlite3.connect(partial)) as copy:
            self._db.backup(copy)
            with copy:
                copy.execute(LABEL)
                copy.execute("INSERT INTO save_point VALUES (?, ?)", (name, at))
        partial.rename(path)

    def restore(self, save_id: str) -> None:
        with closing(sqlite3.connect(self._path(save_id))) as copy:
            copy.backup(self._db)
        with self._db:
            self._db.execute("DROP TABLE save_point")
        migrate(self._db)  # the save point may come from an older version

    def delete(self, save_id: str) -> None:
        self._path(save_id).unlink()

    def _path(self, save_id: str) -> Path:
        path = self._folder / f"{save_id}.db"
        if not re.fullmatch(r"\d+", save_id) or not path.exists():
            raise NotFoundError("This save point no longer exists.")
        return path

    @staticmethod
    def _describe(path: Path) -> SavePoint:
        with closing(sqlite3.connect(path)) as copy:
            name, at = copy.execute("SELECT name, created_at FROM save_point").fetchone()
            posts = copy.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
            agents = copy.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
        return SavePoint(path.stem, name, at, posts, agents)
