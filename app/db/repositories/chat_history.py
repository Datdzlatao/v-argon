import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.db.supabase_client import get_supabase_client

logger = logging.getLogger("smart_manager.repo.chat_history")

# Local SQLite fallback file
_LOCAL_DB_PATH = Path(__file__).resolve().parent.parent / "chat_history_local.db"


def _init_local_db():
    try:
        conn = sqlite3.connect(str(_LOCAL_DB_PATH))
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                pen_id TEXT,
                sender TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_calls TEXT DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"Error initializing local chat SQLite: {e}")


_init_local_db()


class ChatHistoryRepository:
    """
    Repository for managing chat history.
    Prioritizes Supabase `chat_messages` table.
    Falls back gracefully to local SQLite if table is not yet migrated in Supabase.
    """

    def __init__(self):
        self._table = "chat_messages"
        self._supabase_available = True

    @property
    def client(self):
        return get_supabase_client()

    def save_message(
        self,
        user_id: str,
        sender: str,
        content: str,
        pen_id: Optional[str] = None,
        tool_calls: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Save a chat message."""
        now_str = datetime.now(timezone.utc).isoformat()
        clean_user = str(user_id).strip() or "guest"
        item = {
            "user_id": clean_user,
            "pen_id": str(pen_id).strip() if pen_id else None,
            "sender": sender.strip(),
            "content": content.strip(),
            "tool_calls": tool_calls or [],
            "created_at": now_str,
        }

        is_uuid_user = False
        try:
            uuid.UUID(clean_user)
            is_uuid_user = True
        except ValueError:
            is_uuid_user = False

        if self._supabase_available and is_uuid_user:
            try:
                res = self.client.table(self._table).insert(item).execute()
                if res.data and len(res.data) > 0:
                    return res.data[0]
            except Exception as e:
                logger.warning(f"Supabase chat insert error: {e}. Saving to local SQLite.")

        # Fallback to local SQLite
        conn = None
        try:
            conn = sqlite3.connect(str(_LOCAL_DB_PATH), timeout=5.0)
            cursor = conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute(
                """
                INSERT INTO chat_messages (user_id, pen_id, sender, content, tool_calls, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    item["user_id"],
                    item["pen_id"],
                    item["sender"],
                    item["content"],
                    json.dumps(item["tool_calls"]),
                    item["created_at"],
                ),
            )
            item["id"] = cursor.lastrowid
            conn.commit()
            return item
        except Exception as e:
            logger.error(f"Local SQLite insert error: {e}")
            item["id"] = int(datetime.now().timestamp() * 1000)
            return item
        finally:
            if conn is not None:
                conn.close()

    def get_history(
        self,
        user_id: str,
        pen_id: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Retrieve recent chat history for a user, optionally filtered by pen_id."""
        clean_user = str(user_id).strip() or "guest"
        clean_pen = str(pen_id).strip() if pen_id else None

        is_uuid_user = False
        try:
            uuid.UUID(clean_user)
            is_uuid_user = True
        except ValueError:
            is_uuid_user = False

        if self._supabase_available and is_uuid_user:
            try:
                query = (
                    self.client.table(self._table)
                    .select("*")
                    .eq("user_id", clean_user)
                )
                if clean_pen:
                    query = query.eq("pen_id", clean_pen)

                # Fetch the MOST RECENT `limit` messages (`desc=True`) and reverse into chronological order
                res = query.order("created_at", desc=True).limit(limit).execute()
                if res.data:
                    return list(reversed(res.data))
                # If res.data is empty `[]`, fall through to local SQLite in case RLS redirected writes to SQLite
            except Exception as e:
                logger.warning(f"Supabase chat query error: {e}. Querying local SQLite.")

        # Local SQLite fallback (also rescues split-brain writes when Supabase RLS returned `[]`)
        conn = None
        try:
            conn = sqlite3.connect(str(_LOCAL_DB_PATH), timeout=5.0)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if clean_pen:
                cursor.execute(
                    """
                    SELECT * FROM chat_messages
                    WHERE user_id = ? AND pen_id = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (clean_user, clean_pen, limit),
                )
            else:
                cursor.execute(
                    """
                    SELECT * FROM chat_messages
                    WHERE user_id = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (clean_user, limit),
                )
            rows = list(reversed(cursor.fetchall()))
            results = []
            for r in rows:
                item = dict(r)
                if isinstance(item.get("tool_calls"), str):
                    try:
                        item["tool_calls"] = json.loads(item["tool_calls"])
                    except Exception:
                        item["tool_calls"] = []
                results.append(item)
            return results
        except Exception as e:
            logger.error(f"Local SQLite query error: {e}")
            return []
        finally:
            if conn is not None:
                conn.close()
