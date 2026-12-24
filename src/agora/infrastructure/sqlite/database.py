"""Connection and evolution of the schema."""

import sqlite3
from pathlib import Path

from agora.domain.entities import NotFoundError

# Each item takes the database to its next version. Never change one already in use: add another.
MIGRATIONS = (
    """
CREATE TABLE agents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    age INTEGER NOT NULL CHECK (age >= 18),
    persona TEXT NOT NULL,
    temperature REAL NOT NULL,
    memory TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL
);
CREATE TABLE posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    agent_id INTEGER,  -- no foreign key: posts outlive the agent
    author TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX posts_by_topic ON posts(topic_id);
CREATE INDEX posts_by_agent ON posts(agent_id);
""",
    """
ALTER TABLE agents ADD COLUMN parent_id INTEGER;
ALTER TABLE agents ADD COLUMN last_turn_at REAL;
ALTER TABLE posts ADD COLUMN thought TEXT NOT NULL DEFAULT '';
CREATE TABLE life_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL,  -- no foreign key: the history outlives the agent
    agent_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL,
    post_count INTEGER NOT NULL,
    persona TEXT NOT NULL
);
CREATE INDEX life_events_by_agent ON life_events(agent_id);
CREATE TABLE reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL
);
UPDATE agents SET last_turn_at = (SELECT MAX(created_at) FROM posts WHERE agent_id = agents.id);
INSERT INTO life_events (agent_id, agent_name, kind, text, created_at, post_count, persona)
SELECT a.id, a.name, 'birth', 'Was already here when the history began.',
    COALESCE((SELECT MIN(created_at) FROM posts), unixepoch()), 0, a.persona
FROM agents a;
""",
    """
ALTER TABLE agents ADD COLUMN verbosity TEXT;  -- null: follows the general one
CREATE TABLE settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    verbosity TEXT NOT NULL
);
INSERT INTO settings VALUES (1, 'short');
""",
    """
ALTER TABLE settings ADD COLUMN pause_seconds INTEGER NOT NULL DEFAULT 0;
ALTER TABLE settings ADD COLUMN user_name TEXT NOT NULL DEFAULT 'Host';
ALTER TABLE settings ADD COLUMN language TEXT NOT NULL DEFAULT 'en';
ALTER TABLE settings ADD COLUMN disabled_tools TEXT NOT NULL DEFAULT '';  -- comma-separated
-- Until here the forum only spoke Portuguese, and the user signed as "Você" ("you"), which
-- confused the agents.
UPDATE settings SET language = 'pt', user_name = 'Anfitrião' WHERE EXISTS (SELECT 1 FROM agents);
UPDATE posts SET author = 'Anfitrião' WHERE agent_id IS NULL AND author = 'Você';
ALTER TABLE topics ADD COLUMN kind TEXT NOT NULL DEFAULT 'discussion';
CREATE TABLE communities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    purpose TEXT NOT NULL
);
CREATE TABLE members (
    community_id INTEGER NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    agent_id INTEGER NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    joined_at REAL NOT NULL,
    PRIMARY KEY (community_id, agent_id)
);
CREATE TABLE invites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id INTEGER NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    inviter TEXT NOT NULL,
    agent_id INTEGER NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    UNIQUE (community_id, agent_id)
);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id INTEGER NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    agent_id INTEGER,
    author TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL,
    thought TEXT NOT NULL
);
CREATE INDEX messages_by_community ON messages(community_id);
CREATE INDEX messages_by_agent ON messages(agent_id);
CREATE TABLE goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    favors TEXT NOT NULL,  -- comma-separated actions
    author TEXT NOT NULL,
    agent_id INTEGER,  -- no foreign key: the goal outlives its inventor
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE followers (
    agent_id INTEGER PRIMARY KEY REFERENCES agents(id) ON DELETE CASCADE,
    goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    given_by_user INTEGER NOT NULL
);
CREATE TABLE artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    author TEXT NOT NULL,
    agent_id INTEGER NOT NULL,  -- no foreign key: the work outlives its author
    project TEXT NOT NULL,
    created_at REAL NOT NULL,
    chapters INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL UNIQUE REFERENCES agents(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    artifact_id INTEGER REFERENCES artifacts(id) ON DELETE SET NULL
);
CREATE TABLE project_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    text TEXT NOT NULL
);
CREATE TABLE tool_uses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL,
    agent_name TEXT NOT NULL,
    tool TEXT NOT NULL,
    query TEXT NOT NULL,
    reason TEXT NOT NULL,
    results TEXT NOT NULL,  -- JSON
    created_at REAL NOT NULL,
    act_count INTEGER NOT NULL,
    error TEXT NOT NULL
);
CREATE INDEX tool_uses_by_agent ON tool_uses(agent_id);
""",
    """
CREATE TABLE interviews (  -- what the user and each agent said to each other in private
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    by_agent INTEGER NOT NULL,
    author TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at REAL NOT NULL,
    thought TEXT NOT NULL
);
CREATE INDEX interviews_by_agent ON interviews(agent_id);
ALTER TABLE settings ADD COLUMN founding TEXT NOT NULL DEFAULT 'sometimes';
ALTER TABLE settings ADD COLUMN acts_before_founding INTEGER NOT NULL DEFAULT 4;
ALTER TABLE settings ADD COLUMN max_communities INTEGER NOT NULL DEFAULT 5;
ALTER TABLE settings ADD COLUMN communities_per_agent INTEGER NOT NULL DEFAULT 3;
ALTER TABLE settings ADD COLUMN max_members INTEGER NOT NULL DEFAULT 8;
""",
    """
CREATE TABLE joint_works (  -- the parts are messages in the chat of the community
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id INTEGER NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    project TEXT NOT NULL,
    parts INTEGER NOT NULL,
    finished INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX joint_works_by_community ON joint_works(community_id);
ALTER TABLE messages ADD COLUMN work_id INTEGER REFERENCES joint_works(id) ON DELETE SET NULL;
CREATE INDEX messages_by_work ON messages(work_id);
ALTER TABLE artifacts ADD COLUMN community TEXT NOT NULL DEFAULT '';
ALTER TABLE settings ADD COLUMN parts_per_work INTEGER NOT NULL DEFAULT 4;
-- The goal of writing that comes with the forum now includes writing with others.
UPDATE goals SET favors = favors || ',write_together'
WHERE author = '' AND ',' || favors || ',' LIKE '%,write,%';
""",
    """
CREATE TABLE tool_use_links (  -- what was written with the results of each use; one target per row
    use_id INTEGER NOT NULL REFERENCES tool_uses(id) ON DELETE CASCADE,
    post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
    message_id INTEGER REFERENCES messages(id) ON DELETE CASCADE,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX tool_use_links_once ON tool_use_links(
    use_id, IFNULL(post_id, 0), IFNULL(message_id, 0), IFNULL(project_id, 0)
);
CREATE INDEX tool_use_links_by_post ON tool_use_links(post_id);
CREATE INDEX tool_use_links_by_message ON tool_use_links(message_id);
CREATE INDEX tool_use_links_by_project ON tool_use_links(project_id);
-- For older uses: what the agent wrote next, if nobody wrote in between. Stories ignore results.
INSERT INTO tool_use_links (use_id, post_id)
SELECT u.id, p.id FROM tool_uses u
JOIN posts p ON p.agent_id = u.agent_id AND p.created_at BETWEEN u.created_at AND u.created_at + 60
JOIN topics t ON t.id = p.topic_id
WHERE u.results <> '[]'
AND NOT (t.kind = 'story' AND p.id = (SELECT MIN(id) FROM posts WHERE topic_id = t.id))
AND NOT EXISTS (
    SELECT 1 FROM posts WHERE created_at >= u.created_at AND created_at < p.created_at
)
AND NOT EXISTS (
    SELECT 1 FROM messages WHERE created_at >= u.created_at AND created_at < p.created_at
);
INSERT INTO tool_use_links (use_id, message_id)
SELECT u.id, m.id FROM tool_uses u
JOIN messages m
ON m.agent_id = u.agent_id AND m.created_at BETWEEN u.created_at AND u.created_at + 60
WHERE u.results <> '[]' AND m.work_id IS NULL
AND NOT EXISTS (
    SELECT 1 FROM posts WHERE created_at >= u.created_at AND created_at < m.created_at
)
AND NOT EXISTS (
    SELECT 1 FROM messages WHERE created_at >= u.created_at AND created_at < m.created_at
);
""",
    """
ALTER TABLE agents ADD COLUMN model TEXT NOT NULL DEFAULT '';  -- empty: the default one
ALTER TABLE settings ADD COLUMN model TEXT NOT NULL DEFAULT '';  -- empty: the one in OLLAMA_MODEL
""",
    """
ALTER TABLE agents ADD COLUMN energy INTEGER NOT NULL DEFAULT 5;
ALTER TABLE settings ADD COLUMN mode TEXT NOT NULL DEFAULT 'free';
ALTER TABLE settings ADD COLUMN language_pace TEXT NOT NULL DEFAULT 'off';
CREATE TABLE rivals (  -- the communities playing the game of languages: two, or none
    community_id INTEGER PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE
);
CREATE TABLE code_rounds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id INTEGER NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    sender_id INTEGER NOT NULL,  -- no foreign key: the round outlives the agent
    sender TEXT NOT NULL,
    receiver TEXT NOT NULL,
    rival TEXT NOT NULL,
    message TEXT NOT NULL,
    scene TEXT NOT NULL,  -- three positions, comma-separated
    guess TEXT NOT NULL,
    stolen_guess TEXT NOT NULL,
    thought TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX code_rounds_by_community ON code_rounds(community_id);
CREATE TABLE code_words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id INTEGER NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    word TEXT NOT NULL,
    meaning TEXT NOT NULL,
    author TEXT NOT NULL,
    created_at REAL NOT NULL,
    forgotten_at REAL,
    UNIQUE (community_id, word)
);
""",
    # The game of languages is gone.
    """
DROP TABLE code_words;
DROP TABLE code_rounds;
DROP TABLE rivals;
ALTER TABLE settings DROP COLUMN language_pace;
""",
    # The default went down; whoever had chosen another number keeps it.
    """
UPDATE settings SET acts_before_founding = 2 WHERE acts_before_founding = 4;
""",
    """
CREATE TABLE energy_changes (  -- no foreign keys: the record outlives the agents
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL,
    created_at REAL NOT NULL,
    before INTEGER NOT NULL,
    after INTEGER NOT NULL
);
CREATE TABLE energy_gifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    giver_id INTEGER NOT NULL,
    receiver_id INTEGER NOT NULL,
    created_at REAL NOT NULL
);
-- Until here, gifts were only told in the histories, in the language of the forum.
INSERT INTO energy_gifts (giver_id, receiver_id, created_at)
SELECT e.agent_id, a.id, e.created_at
FROM life_events e JOIN agents a
    ON e.text IN ('Gave energy to ' || a.name || '.', 'Deu energia a ' || a.name || '.')
WHERE e.kind = 'energy' AND a.id != e.agent_id
GROUP BY e.id
ORDER BY e.id;
""",
    """
ALTER TABLE energy_gifts ADD COLUMN amount INTEGER NOT NULL DEFAULT 1;
ALTER TABLE communities ADD COLUMN pot INTEGER NOT NULL DEFAULT 3;
CREATE TABLE pot_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id INTEGER NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    author TEXT NOT NULL,
    receiver TEXT NOT NULL,  -- empty: the energy went into the pot
    amount INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX pot_moves_by_community ON pot_moves(community_id);
CREATE TABLE assemblies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    prize INTEGER NOT NULL,
    opened_at REAL NOT NULL,
    voting_since REAL,
    closed_at REAL
);
CREATE TABLE assembly_votes (
    assembly_id INTEGER NOT NULL REFERENCES assemblies(id) ON DELETE CASCADE,
    voter_id INTEGER NOT NULL,  -- no foreign keys to agents: the vote outlives them
    voter TEXT NOT NULL,
    candidate_id INTEGER NOT NULL,
    candidate TEXT NOT NULL,
    PRIMARY KEY (assembly_id, voter_id)
);
CREATE TABLE assembly_wins (  -- until the winner divides it
    assembly_id INTEGER NOT NULL REFERENCES assemblies(id) ON DELETE CASCADE,
    agent_id INTEGER NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    amount INTEGER NOT NULL,
    PRIMARY KEY (assembly_id, agent_id)
);
CREATE TABLE assembly_wait (  -- turns taken since the latest one
    id INTEGER PRIMARY KEY CHECK (id = 1),
    turns INTEGER NOT NULL
);
INSERT INTO assembly_wait VALUES (1, 0);
""",
    "ALTER TABLE settings ADD COLUMN parallel INTEGER NOT NULL DEFAULT 1;",
)


def open_database(path: Path | str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        migrate(db)
    except sqlite3.Error:
        db.close()
        raise
    return db


def migrate(db: sqlite3.Connection) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    for number, script in enumerate(MIGRATIONS[version:], version + 1):
        try:
            db.executescript(f"BEGIN; {script} PRAGMA user_version = {number}; COMMIT;")
        except sqlite3.Error:
            db.rollback()
            raise


def new_id(cursor: sqlite3.Cursor) -> int:
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def require_change(cursor: sqlite3.Cursor, message: str) -> None:
    """For UPDATE and DELETE by id: no affected rows means the target does not exist."""
    if cursor.rowcount == 0:
        raise NotFoundError(message)
