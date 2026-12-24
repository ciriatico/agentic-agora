import sqlite3
from collections.abc import Sequence

from agora.domain.communities import Community, Invite, JointWork, Member, Message, PotMove, Role
from agora.domain.energy import MOST_POT, START_POT
from agora.domain.entities import NotFoundError
from agora.infrastructure.sqlite.database import new_id, require_change

GONE = "This community no longer exists."
NOT_MEMBER = "This agent is not part of the community."


class SqliteCommunities:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def list(self) -> Sequence[Community]:
        rows = self._db.execute("SELECT * FROM communities ORDER BY id")
        return [self._community(r) for r in rows]

    def get(self, community_id: int) -> Community:
        row = self._db.execute("SELECT * FROM communities WHERE id = ?", (community_id,)).fetchone()
        if row is None:
            raise NotFoundError(GONE)
        return self._community(row)

    def add(self, name: str, purpose: str, members: Sequence[tuple[int, Role]], at: float) -> int:
        with self._db:
            community_id = new_id(
                self._db.execute(
                    "INSERT INTO communities (name, purpose, pot) VALUES (?, ?, ?)",
                    (name, purpose, START_POT),
                )
            )
            for agent_id, role in members:
                self._insert_member(community_id, agent_id, role, at)
        return community_id

    def delete(self, community_id: int) -> None:
        self._change("DELETE FROM communities WHERE id = ?", (community_id,), GONE)

    def add_member(self, community_id: int, agent_id: int, at: float) -> None:
        with self._db:
            self._insert_member(community_id, agent_id, Role.MEMBER, at)

    def set_role(self, community_id: int, agent_id: int, role: Role) -> None:
        self._change(
            "UPDATE members SET role = ? WHERE community_id = ? AND agent_id = ?",
            (role, community_id, agent_id),
            NOT_MEMBER,
        )

    def remove_member(self, community_id: int, agent_id: int) -> None:
        self._change(
            "DELETE FROM members WHERE community_id = ? AND agent_id = ?",
            (community_id, agent_id),
            NOT_MEMBER,
        )

    def messages(self, community_id: int) -> Sequence[Message]:
        rows = self._db.execute(
            "SELECT m.*, w.title AS work_title, CASE WHEN w.id IS NULL THEN 0 ELSE "
            "ROW_NUMBER() OVER (PARTITION BY m.work_id ORDER BY m.id) END AS work_part "
            "FROM messages m LEFT JOIN joint_works w ON w.id = m.work_id "
            "WHERE m.community_id = ? ORDER BY m.id",
            (community_id,),
        )
        return [
            Message(
                r["author"],
                r["text"],
                r["created_at"],
                r["agent_id"],
                r["thought"],
                r["id"],
                r["work_id"],
                r["work_title"] or "",
                r["work_part"],
            )
            for r in rows
        ]

    def add_message(self, community_id: int, message: Message) -> int:
        self.get(community_id)
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO messages "
                "(community_id, agent_id, author, text, created_at, thought, work_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    community_id,
                    message.agent_id,
                    message.author,
                    message.text,
                    message.created_at,
                    message.thought,
                    message.work_id,
                ),
            )
        return new_id(cursor)

    def start_work(self, community_id: int, title: str, kind: str, project: str, parts: int) -> int:
        with self._db:
            return new_id(
                self._db.execute(
                    "INSERT INTO joint_works (community_id, title, kind, project, parts) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (community_id, title, kind, project, parts),
                )
            )

    def finish_work(self, work_id: int) -> None:
        with self._db:
            self._db.execute("UPDATE joint_works SET finished = 1 WHERE id = ?", (work_id,))

    def change_pot(self, community_id: int, amount: int) -> None:
        self._change(
            "UPDATE communities SET pot = MAX(0, MIN(?, pot + ?)) WHERE id = ?",
            (MOST_POT, amount, community_id),
            GONE,
        )

    def reset_pots(self) -> None:
        with self._db:
            self._db.execute("UPDATE communities SET pot = ?", (START_POT,))
            self._db.execute("DELETE FROM pot_moves")

    def add_pot_move(self, community_id: int, move: PotMove) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO pot_moves (community_id, author, receiver, amount, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (community_id, move.author, move.receiver, move.amount, move.at),
            )

    def pot_moves(self, community_id: int) -> Sequence[PotMove]:
        rows = self._db.execute(
            "SELECT * FROM pot_moves WHERE community_id = ? ORDER BY id", (community_id,)
        )
        return [PotMove(r["author"], r["amount"], r["created_at"], r["receiver"]) for r in rows]

    def _work(self, community_id: int) -> JointWork | None:
        row = self._db.execute(
            "SELECT w.*, (SELECT COUNT(*) FROM messages WHERE work_id = w.id) AS written, "
            "(SELECT agent_id FROM messages WHERE work_id = w.id ORDER BY id DESC LIMIT 1) "
            "AS last_agent_id FROM joint_works w WHERE community_id = ? AND NOT finished "
            "ORDER BY id DESC LIMIT 1",
            (community_id,),
        ).fetchone()
        return row and JointWork(
            row["id"],
            row["title"],
            row["kind"],
            row["project"],
            row["parts"],
            row["written"],
            row["last_agent_id"],
        )

    def invites(self) -> Sequence[Invite]:
        rows = self._db.execute("SELECT * FROM invites ORDER BY id")
        return [
            Invite(r["id"], r["community_id"], r["inviter"], r["agent_id"], r["text"]) for r in rows
        ]

    def add_invite(self, community_id: int, inviter: str, agent_id: int, text: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO invites (community_id, inviter, agent_id, text) VALUES (?, ?, ?, ?)",
                (community_id, inviter, agent_id, text),
            )

    def delete_invite(self, invite_id: int) -> None:
        self._change(
            "DELETE FROM invites WHERE id = ?", (invite_id,), "This invitation no longer exists."
        )

    def _change(self, sql: str, values: tuple[object, ...], gone: str) -> None:
        with self._db:
            require_change(self._db.execute(sql, values), gone)

    def _insert_member(self, community_id: int, agent_id: int, role: Role, at: float) -> None:
        self._db.execute(
            "INSERT INTO members (community_id, agent_id, role, joined_at) VALUES (?, ?, ?, ?)",
            (community_id, agent_id, role, at),
        )

    def _community(self, row: sqlite3.Row) -> Community:
        members = self._db.execute(
            "SELECT m.*, a.name FROM members m JOIN agents a ON a.id = m.agent_id "
            "WHERE m.community_id = ? ORDER BY m.joined_at, m.rowid",
            (row["id"],),
        )
        # System notices do not count as anybody speaking.
        spoken = self._db.execute(
            "SELECT COUNT(*) AS n, (SELECT agent_id FROM messages WHERE community_id = $id "
            "AND agent_id IS NOT NULL ORDER BY id DESC LIMIT 1) AS last_agent_id "
            "FROM messages WHERE community_id = $id",
            {"id": row["id"]},
        ).fetchone()
        return Community(
            id=row["id"],
            name=row["name"],
            purpose=row["purpose"],
            members=tuple(
                Member(m["agent_id"], m["name"], Role(m["role"]), m["joined_at"]) for m in members
            ),
            message_count=spoken["n"],
            last_agent_id=spoken["last_agent_id"],
            work=self._work(row["id"]),
            pot=row["pot"],
        )
