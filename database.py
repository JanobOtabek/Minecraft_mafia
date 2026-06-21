import sqlite3
import json
from typing import Optional

DB_PATH = "mafia.db"

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS games (
            chat_id      INTEGER PRIMARY KEY,
            status       TEXT DEFAULT 'waiting',
            host_id      INTEGER,
            started_at   TEXT,
            phase        TEXT DEFAULT 'day',
            day_number   INTEGER DEFAULT 1,
            players_json TEXT DEFAULT '[]',
            join_msg_id  INTEGER DEFAULT NULL
        );

        CREATE TABLE IF NOT EXISTS players (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id     INTEGER,
            user_id     INTEGER,
            username    TEXT,
            first_name  TEXT,
            role        TEXT,
            is_alive    INTEGER DEFAULT 1,
            last_words  TEXT,
            UNIQUE(chat_id, user_id)
        );
    """)
    conn.commit()
    conn.close()

# ─── GAME ────────────────────────────────────────────────────────────────────

def create_game(chat_id: int, host_id: int):
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO games (chat_id, host_id, status, started_at, phase, day_number) "
        "VALUES (?, ?, 'waiting', datetime('now'), 'day', 1)",
        (chat_id, host_id)
    )
    conn.commit()
    conn.close()

def get_game(chat_id: int) -> Optional[dict]:
    conn = get_conn()
    row = conn.execute("SELECT * FROM games WHERE chat_id=?", (chat_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def update_game(chat_id: int, **kwargs):
    if not kwargs:
        return
    sets = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [chat_id]
    conn = get_conn()
    conn.execute(f"UPDATE games SET {sets} WHERE chat_id=?", vals)
    conn.commit()
    conn.close()

def delete_game(chat_id: int):
    conn = get_conn()
    conn.execute("DELETE FROM games WHERE chat_id=?", (chat_id,))
    conn.execute("DELETE FROM players WHERE chat_id=?", (chat_id,))
    conn.commit()
    conn.close()

# ─── PLAYERS ─────────────────────────────────────────────────────────────────

def add_player(chat_id: int, user_id: int, username: str, first_name: str) -> bool:
    """Returns True if newly added, False if already exists."""
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO players (chat_id, user_id, username, first_name) VALUES (?,?,?,?)",
            (chat_id, user_id, username or str(user_id), first_name)
        )
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        conn.close()
        return False

def get_players(chat_id: int, alive_only: bool = False) -> list[dict]:
    conn = get_conn()
    q = "SELECT * FROM players WHERE chat_id=?"
    if alive_only:
        q += " AND is_alive=1"
    rows = conn.execute(q, (chat_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_player(chat_id: int, user_id: int) -> Optional[dict]:
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM players WHERE chat_id=? AND user_id=?", (chat_id, user_id)
    ).fetchone()
    conn.close()
    return dict(row) if row else None

def get_player_by_role(chat_id: int, role: str) -> Optional[dict]:
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM players WHERE chat_id=? AND role=? AND is_alive=1", (chat_id, role)
    ).fetchone()
    conn.close()
    return dict(row) if row else None

def update_player(chat_id: int, user_id: int, **kwargs):
    if not kwargs:
        return
    sets = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [chat_id, user_id]
    conn = get_conn()
    conn.execute(
        f"UPDATE players SET {sets} WHERE chat_id=? AND user_id=?", vals
    )
    conn.commit()
    conn.close()

def remove_player(chat_id: int, user_id: int):
    conn = get_conn()
    conn.execute("DELETE FROM players WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    conn.commit()
    conn.close()

def kill_player(chat_id: int, user_id: int):
    update_player(chat_id, user_id, is_alive=0)

def count_alive(chat_id: int) -> int:
    conn = get_conn()
    n = conn.execute(
        "SELECT COUNT(*) FROM players WHERE chat_id=? AND is_alive=1", (chat_id,)
    ).fetchone()[0]
    conn.close()
    return n
