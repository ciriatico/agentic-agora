import sqlite3
from collections.abc import Sequence

from agora.domain.entities import NotFoundError, Post, PostInTopic, Topic, TopicKind
from agora.infrastructure.sqlite.database import new_id, require_change

GONE = "This topic no longer exists."

SELECT = """
SELECT t.id, t.title, t.kind, s.post_count, last.author, last.agent_id, last.created_at
FROM topics t
JOIN (SELECT topic_id, COUNT(*) AS post_count, MAX(id) AS last_id FROM posts GROUP BY topic_id) s
    ON s.topic_id = t.id
JOIN posts last ON last.id = s.last_id
"""


class SqliteTopics:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def list(self) -> Sequence[Topic]:
        return [_topic(r) for r in self._db.execute(SELECT + "ORDER BY last.id DESC")]

    def get(self, topic_id: int) -> Topic:
        row = self._db.execute(SELECT + "WHERE t.id = ?", (topic_id,)).fetchone()
        if row is None:
            raise NotFoundError(GONE)
        return _topic(row)

    def add(self, title: str, first_post: Post, kind: TopicKind) -> int:
        with self._db:
            topic_id = new_id(
                self._db.execute("INSERT INTO topics (title, kind) VALUES (?, ?)", (title, kind))
            )
            self._insert_post(topic_id, first_post)
        return topic_id

    def delete(self, topic_id: int) -> None:
        with self._db:
            require_change(self._db.execute("DELETE FROM topics WHERE id = ?", (topic_id,)), GONE)

    def posts(self, topic_id: int) -> Sequence[Post]:
        rows = self._db.execute("SELECT * FROM posts WHERE topic_id = ? ORDER BY id", (topic_id,))
        return [_post(r) for r in rows]

    def add_post(self, topic_id: int, post: Post) -> int:
        self.get(topic_id)
        with self._db:
            return self._insert_post(topic_id, post)

    def posts_everywhere(self, agent_id: int | None = None) -> Sequence[PostInTopic]:
        rows = self._db.execute(
            "SELECT p.*, t.title FROM posts p JOIN topics t ON t.id = p.topic_id ORDER BY p.id"
        )
        found: list[PostInTopic] = []
        latest: dict[int, Post] = {}
        for row in rows:
            post, topic_id = _post(row), row["topic_id"]
            if agent_id is None or post.agent_id == agent_id:
                found.append(PostInTopic(topic_id, row["title"], post, latest.get(topic_id)))
            latest[topic_id] = post
        return found

    def search(self, words: Sequence[str], limit: int) -> Sequence[PostInTopic]:
        """The posts with the most words from the query; on a tie, the newest."""
        if not words:
            return []
        score = " + ".join(["(p.text LIKE ? OR t.title LIKE ?)"] * len(words))
        values = [f"%{word}%" for word in words for _ in range(2)]
        rows = self._db.execute(
            f"SELECT p.*, t.title, {score} AS score "
            "FROM posts p JOIN topics t ON t.id = p.topic_id "
            "WHERE score > 0 ORDER BY score DESC, p.id DESC LIMIT ?",
            (*values, limit),
        )
        return [PostInTopic(r["topic_id"], r["title"], _post(r)) for r in rows]

    def _insert_post(self, topic_id: int, post: Post) -> int:
        cursor = self._db.execute(
            "INSERT INTO posts (topic_id, agent_id, author, text, created_at, thought) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (topic_id, post.agent_id, post.author, post.text, post.created_at, post.thought),
        )
        return new_id(cursor)


def _post(row: sqlite3.Row) -> Post:
    return Post(
        row["author"], row["text"], row["created_at"], row["agent_id"], row["thought"], row["id"]
    )


def _topic(row: sqlite3.Row) -> Topic:
    return Topic(
        id=row["id"],
        title=row["title"],
        post_count=row["post_count"],
        last_author=row["author"],
        last_agent_id=row["agent_id"],
        last_post_at=row["created_at"],
        kind=TopicKind(row["kind"]),
    )
