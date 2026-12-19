"""Local, single-user SQLite storage for approved memories and text history."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

DB_PATH = Path(__file__).resolve().parent / "data" / "saarthi.sqlite3"
MAX_MEMORIES_PER_USER = 200
MAX_CONVERSATIONS_PER_USER = 1000
MAX_MESSAGES_PER_CONVERSATION = 500


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def _database():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize():
    with _database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS preferences (
          user_id TEXT PRIMARY KEY, memory_enabled INTEGER NOT NULL DEFAULT 0,
          memory_consent INTEGER NOT NULL DEFAULT 0, proactive_enabled INTEGER NOT NULL DEFAULT 1,
          history_enabled INTEGER NOT NULL DEFAULT 0,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memories (
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL, category TEXT NOT NULL,
          content TEXT NOT NULL, importance INTEGER NOT NULL DEFAULT 3,
          source TEXT NOT NULL DEFAULT 'user', approved INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          UNIQUE(user_id, category, content)
        );
        CREATE INDEX IF NOT EXISTS memories_user_idx ON memories(user_id, updated_at DESC);
        CREATE TABLE IF NOT EXISTS conversations (
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL, title TEXT NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS conversations_user_idx ON conversations(user_id, updated_at DESC);
        CREATE TABLE IF NOT EXISTS messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL,
          role TEXT NOT NULL CHECK(role IN ('user','assistant')), content TEXT NOT NULL,
          created_at TEXT NOT NULL,
          FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS messages_conversation_idx ON messages(conversation_id, id);
        """)
        columns = {row[1] for row in db.execute("PRAGMA table_info(preferences)")}
        if "history_enabled" not in columns:
            db.execute("ALTER TABLE preferences ADD COLUMN history_enabled INTEGER NOT NULL DEFAULT 0")


def preferences(user_id):
    with _database() as db:
        row = db.execute("SELECT * FROM preferences WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            db.execute("INSERT INTO preferences(user_id,updated_at) VALUES(?,?)", (user_id, _now()))
            row = db.execute("SELECT * FROM preferences WHERE user_id=?", (user_id,)).fetchone()
        return dict(row)


def set_preferences(user_id, *, memory_enabled=None, memory_consent=None, proactive_enabled=None, history_enabled=None):
    current = preferences(user_id)
    values = {
        "memory_enabled": int(current["memory_enabled"] if memory_enabled is None else memory_enabled),
        "memory_consent": int(current["memory_consent"] if memory_consent is None else memory_consent),
        "proactive_enabled": int(current["proactive_enabled"] if proactive_enabled is None else proactive_enabled),
        "history_enabled": int(current["history_enabled"] if history_enabled is None else history_enabled),
    }
    if not values["memory_enabled"]:
        values["memory_enabled"] = 0
    with _database() as db:
        db.execute("UPDATE preferences SET memory_enabled=?,memory_consent=?,proactive_enabled=?,history_enabled=?,updated_at=? WHERE user_id=?",
                   (values["memory_enabled"], values["memory_consent"], values["proactive_enabled"], values["history_enabled"], _now(), user_id))
    return preferences(user_id)


def list_memories(user_id):
    with _database() as db:
        rows = db.execute("SELECT * FROM memories WHERE user_id=? ORDER BY importance DESC,updated_at DESC LIMIT 200", (user_id,)).fetchall()
        return [dict(row) for row in rows]


def add_memory(user_id, category, content, importance=3):
    now, memory_id = _now(), str(uuid4())
    with _database() as db:
        db.execute("""INSERT INTO memories(id,user_id,category,content,importance,source,approved,created_at,updated_at)
          VALUES(?,?,?,?,?,'user',1,?,?) ON CONFLICT(user_id,category,content)
          DO UPDATE SET importance=excluded.importance,updated_at=excluded.updated_at""",
          (memory_id, user_id, category, content, importance, now, now))
        row = db.execute("SELECT * FROM memories WHERE user_id=? AND category=? AND content=?", (user_id, category, content)).fetchone()
        db.execute("DELETE FROM memories WHERE user_id=? AND id NOT IN (SELECT id FROM memories WHERE user_id=? ORDER BY importance DESC,updated_at DESC LIMIT ?)",
                   (user_id, user_id, MAX_MEMORIES_PER_USER))
        return dict(row)


def update_memory(user_id, memory_id, category, content, importance):
    with _database() as db:
        result = db.execute("UPDATE memories SET category=?,content=?,importance=?,updated_at=? WHERE user_id=? AND id=?",
                            (category, content, importance, _now(), user_id, memory_id))
        return result.rowcount


def delete_memory(user_id, memory_id=None):
    with _database() as db:
        if memory_id:
            return db.execute("DELETE FROM memories WHERE user_id=? AND id=?", (user_id, memory_id)).rowcount
        return db.execute("DELETE FROM memories WHERE user_id=?", (user_id,)).rowcount


def relevant_memories(user_id, limit=12):
    pref = preferences(user_id)
    if not pref["memory_enabled"] or not pref["memory_consent"]:
        return []
    with _database() as db:
        rows = db.execute("SELECT category,content FROM memories WHERE user_id=? AND approved=1 ORDER BY importance DESC,updated_at DESC LIMIT ?",
                          (user_id, min(max(int(limit), 1), 20))).fetchall()
        return [dict(row) for row in rows]


def recent_conversation_context(user_id, limit=6):
    """Return opted-in text from the latest nonempty conversation, in order."""
    if not preferences(user_id)["history_enabled"]:
        return []
    with _database() as db:
        rows = db.execute("""SELECT m.role,m.content FROM messages m
          JOIN conversations c ON c.id=m.conversation_id
          WHERE c.user_id=? AND c.id=(
            SELECT c2.id FROM conversations c2 JOIN messages m2 ON m2.conversation_id=c2.id
            WHERE c2.user_id=? ORDER BY c2.updated_at DESC,c2.rowid DESC LIMIT 1)
          ORDER BY m.id DESC LIMIT ?""", (user_id, user_id, min(max(int(limit), 1), 12))).fetchall()
        return [dict(row) for row in reversed(rows)]


def create_conversation(user_id, title="New conversation"):
    now, conv_id = _now(), str(uuid4())
    with _database() as db:
        db.execute("INSERT INTO conversations(id,user_id,title,created_at,updated_at) VALUES(?,?,?,?,?)", (conv_id, user_id, title, now, now))
        db.execute("DELETE FROM conversations WHERE user_id=? AND id NOT IN (SELECT id FROM conversations WHERE user_id=? ORDER BY updated_at DESC LIMIT ?)",
                   (user_id, user_id, MAX_CONVERSATIONS_PER_USER))
    return {"id": conv_id, "title": title, "created_at": now, "updated_at": now}


def list_conversations(user_id):
    with _database() as db:
        return [dict(row) for row in db.execute("SELECT c.*, (SELECT count(*) FROM messages m WHERE m.conversation_id=c.id) AS message_count FROM conversations c WHERE user_id=? ORDER BY updated_at DESC LIMIT 100", (user_id,)).fetchall()]


def get_conversation(user_id, conv_id):
    with _database() as db:
        row = db.execute("SELECT * FROM conversations WHERE user_id=? AND id=?", (user_id, conv_id)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["messages"] = [dict(item) for item in db.execute("SELECT role,content,created_at FROM messages WHERE conversation_id=? ORDER BY id", (conv_id,)).fetchall()]
        return result


def save_message(user_id, conv_id, role, content):
    text = content.strip()[:12000]
    if not text:
        return
    with _database() as db:
        pref = db.execute("SELECT history_enabled FROM preferences WHERE user_id=?", (user_id,)).fetchone()
        if not pref or not pref["history_enabled"]:
            return
        exists = db.execute("SELECT title FROM conversations WHERE user_id=? AND id=?", (user_id, conv_id)).fetchone()
        if not exists:
            return
        db.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,?,?,?)", (conv_id, role, text, _now()))
        db.execute("DELETE FROM messages WHERE conversation_id=? AND id NOT IN (SELECT id FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?)",
                   (conv_id, conv_id, MAX_MESSAGES_PER_CONVERSATION))
        title = exists["title"]
        if title == "New conversation" and role == "user":
            title = text[:64]
        db.execute("UPDATE conversations SET title=?,updated_at=? WHERE id=?", (title, _now(), conv_id))


def rename_conversation(user_id, conv_id, title):
    with _database() as db:
        return db.execute("UPDATE conversations SET title=?,updated_at=? WHERE user_id=? AND id=?", (title, _now(), user_id, conv_id)).rowcount


def delete_conversation(user_id, conv_id):
    with _database() as db:
        return db.execute("DELETE FROM conversations WHERE user_id=? AND id=?", (user_id, conv_id)).rowcount
