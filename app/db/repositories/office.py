import logging
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.db.supabase_client import get_supabase_client
from app.db.db_logger import log_db_operation

logger = logging.getLogger("smart_manager.repo.office")

_LOCAL_DB_PATH = Path(__file__).resolve().parent.parent / "farm_office_local.db"


def _is_valid_uuid(val: Optional[str]) -> bool:
    if not val:
        return False
    try:
        uuid.UUID(str(val))
        return True
    except ValueError:
        return False


@contextmanager
def _sqlite_conn(row_factory: bool = False):
    conn = sqlite3.connect(str(_LOCAL_DB_PATH), timeout=5.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        if row_factory:
            conn.row_factory = sqlite3.Row
        yield conn
    finally:
        conn.close()


def _init_local_db():
    try:
        with _sqlite_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS office (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT,
                    report_date TEXT NOT NULL,
                    hour_slot TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'tong_ket',
                    code TEXT NOT NULL DEFAULT '',
                    item TEXT NOT NULL,
                    quantity_or_amount REAL DEFAULT 0,
                    unit TEXT DEFAULT '',
                    status TEXT DEFAULT 'Đã tổng hợp',
                    note TEXT DEFAULT '',
                    source_table TEXT DEFAULT '',
                    timestampt TEXT NOT NULL
                );
                """
            )
            conn.commit()
    except Exception as e:
        logger.error(f"Error initializing local office SQLite: {e}")


_init_local_db()


class OfficeRepository:
    """
    Repository quản lý bảng `office` (V-Argon Office - Tổng hợp cuối ngày).
    Ưu tiên Supabase `public.office`, tự động fallback sang SQLite cục bộ nếu bảng chưa tạo.
    """

    def __init__(self):
        self._table = "office"
        self._supabase_available = True

    @property
    def client(self):
        return get_supabase_client()

    @property
    def storage_mode(self) -> str:
        return "supabase" if self._supabase_available else "local_sqlite"

    def _normalize_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        ts = str(payload.get("timestampt") or now_iso)
        report_date = str(payload.get("report_date") or ts[:10])
        hour_slot = str(payload.get("hour_slot") or "")
        if not hour_slot and len(ts) >= 16 and "T" in ts:
            hour_slot = ts[11:16]

        row: dict[str, Any] = {
            "report_date": report_date,
            "hour_slot": hour_slot,
            "category": str(payload.get("category") or "tong_ket"),
            "code": str(payload.get("code") or ""),
            "item": str(payload.get("item") or "").strip(),
            "quantity_or_amount": float(payload.get("quantity_or_amount") or 0),
            "unit": str(payload.get("unit") or ""),
            "status": str(payload.get("status") or "Đã tổng hợp"),
            "note": str(payload.get("note") or ""),
            "source_table": str(payload.get("source_table") or ""),
            "timestampt": ts,
        }
        uid = payload.get("user_id")
        if _is_valid_uuid(uid):
            row["user_id"] = str(uid)
        return row

    def list_records(
        self,
        report_date: Optional[str] = None,
        category: Optional[str] = None,
        user_id: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Lấy danh sách bản ghi từ bảng `office`, sắp xếp theo cột `timestampt` giảm dần."""
        clean_uid = str(user_id).strip() if user_id and str(user_id).strip() else None
        if self._supabase_available and (not clean_uid or _is_valid_uuid(clean_uid)):
            try:
                query = (
                    self.client.table(self._table)
                    .select("*")
                    .order("timestampt", desc=True)
                    .limit(limit)
                )
                if report_date:
                    query = query.eq("report_date", report_date)
                if category and category != "all":
                    query = query.eq("category", category)
                if _is_valid_uuid(clean_uid):
                    query = query.eq("user_id", clean_uid)
                else:
                    query = query.is_("user_id", "null")
                res = query.execute()
                if res.data:
                    return res.data
                # Fall through to local SQLite if Supabase returned `[]` (e.g. RLS split-brain fallback)
            except Exception as e:
                logger.warning(f"Supabase office list_records fallback to SQLite: {e}")

        try:
            with _sqlite_conn(row_factory=True) as conn:
                cursor = conn.cursor()
                sql = "SELECT * FROM office WHERE 1=1"
                params: list[Any] = []
                if report_date:
                    sql += " AND report_date = ?"
                    params.append(report_date)
                if category and category != "all":
                    sql += " AND category = ?"
                    params.append(category)
                if clean_uid:
                    sql += " AND user_id = ?"
                    params.append(clean_uid)
                else:
                    sql += " AND user_id IS NULL"
                sql += " ORDER BY timestampt DESC, id DESC LIMIT ?"
                params.append(limit)
                cursor.execute(sql, tuple(params))
                return [dict(r) for r in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Local SQLite office list_records error: {e}")
            return []

    def create_record(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Thêm mới 1 bản ghi vào bảng `office`."""
        row = self._normalize_payload(payload)
        raw_uid = payload.get("user_id")
        if self._supabase_available and (not raw_uid or _is_valid_uuid(raw_uid)):
            try:
                res = self.client.table(self._table).insert(row).execute()
                if res.data and len(res.data) > 0:
                    created = res.data[0]
                    log_db_operation("office", "CREATE_RECORD", user_id=raw_uid, record_id=created.get("id"), category=row["category"], item=row["item"], quantity_or_amount=row["quantity_or_amount"])
                    return created
            except Exception as e:
                logger.warning(f"Supabase office create_record fallback to SQLite: {e}")

        local_uid = str(raw_uid).strip() if raw_uid and str(raw_uid).strip() else row.get("user_id")
        with _sqlite_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO office (
                    user_id, report_date, hour_slot, category, code, item,
                    quantity_or_amount, unit, status, note, source_table, timestampt
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    local_uid,
                    row["report_date"],
                    row["hour_slot"],
                    row["category"],
                    row["code"],
                    row["item"],
                    row["quantity_or_amount"],
                    row["unit"],
                    row["status"],
                    row["note"],
                    row["source_table"],
                    row["timestampt"],
                ),
            )
            new_id = cursor.lastrowid
            conn.commit()
            log_db_operation("office", "CREATE_RECORD", user_id=local_uid, record_id=new_id, category=row["category"], item=row["item"], quantity_or_amount=row["quantity_or_amount"])
            return {"id": new_id, **row, "user_id": local_uid}

    def replace_agent_records_for_date(
        self,
        report_date: str,
        records: list[dict[str, Any]],
        user_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """
        Xóa các bản ghi tổng hợp tự động (source_table != 'manual') của ngày `report_date`
        thuộc ĐÚNG `user_id` (không bao giờ xóa lan sang người dùng khác) rồi ghi mới.
        """
        clean_uid = str(user_id).strip() if user_id and str(user_id).strip() else None
        normalized = [self._normalize_payload({**r, "report_date": report_date}) for r in records]

        if self._supabase_available and (not clean_uid or _is_valid_uuid(clean_uid)):
            try:
                del_query = (
                    self.client.table(self._table)
                    .delete()
                    .eq("report_date", report_date)
                    .neq("source_table", "manual")
                )
                if _is_valid_uuid(clean_uid):
                    del_query = del_query.eq("user_id", clean_uid)
                else:
                    del_query = del_query.is_("user_id", "null")
                del_query.execute()

                if normalized:
                    res = self.client.table(self._table).insert(normalized).execute()
                    if res.data is not None:
                        return res.data
                return []
            except Exception as e:
                logger.warning(f"Supabase office replace_agent_records_for_date fallback to SQLite: {e}")

        with _sqlite_conn() as conn:
            cursor = conn.cursor()
            if clean_uid:
                cursor.execute(
                    "DELETE FROM office WHERE report_date = ? AND source_table != 'manual' AND user_id = ?",
                    (report_date, clean_uid),
                )
            else:
                cursor.execute(
                    "DELETE FROM office WHERE report_date = ? AND source_table != 'manual' AND user_id IS NULL",
                    (report_date,),
                )

            inserted: list[dict[str, Any]] = []
            for row in normalized:
                row_uid = clean_uid or row.get("user_id")
                cursor.execute(
                    """
                    INSERT INTO office (
                        user_id, report_date, hour_slot, category, code, item,
                        quantity_or_amount, unit, status, note, source_table, timestampt
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row_uid,
                        row["report_date"],
                        row["hour_slot"],
                        row["category"],
                        row["code"],
                        row["item"],
                        row["quantity_or_amount"],
                        row["unit"],
                        row["status"],
                        row["note"],
                        row["source_table"],
                        row["timestampt"],
                    ),
                )
                inserted.append({"id": cursor.lastrowid, **row, "user_id": row_uid})
            conn.commit()
            return inserted

    def update_record(self, record_id: int | str, payload: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Cập nhật bản ghi trong bảng `office`."""
        allowed_fields = {
            "code",
            "item",
            "category",
            "quantity_or_amount",
            "unit",
            "status",
            "note",
            "hour_slot",
            "timestampt",
        }
        updates = {k: v for k, v in payload.items() if k in allowed_fields and v is not None}
        if not updates:
            return None

        if self._supabase_available:
            try:
                res = (
                    self.client.table(self._table)
                    .update(updates)
                    .eq("id", record_id)
                    .execute()
                )
                if res.data and len(res.data) > 0:
                    log_db_operation("office", "UPDATE_RECORD", record_id=record_id, updates=updates)
                    return res.data[0]
            except Exception as e:
                logger.warning(f"Supabase office update_record fallback to SQLite: {e}")

        with _sqlite_conn(row_factory=True) as conn:
            cursor = conn.cursor()
            set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
            values = list(updates.values()) + [record_id]
            cursor.execute(f"UPDATE office SET {set_clause} WHERE id = ?", tuple(values))
            conn.commit()
            cursor.execute("SELECT * FROM office WHERE id = ?", (record_id,))
            row = cursor.fetchone()
            if row:
                log_db_operation("office", "UPDATE_RECORD", record_id=record_id, updates=updates)
                return dict(row)
            return None

    def delete_record(self, record_id: int | str) -> bool:
        """Xóa bản ghi trong bảng `office`."""
        if self._supabase_available:
            try:
                self.client.table(self._table).delete().eq("id", record_id).execute()
                log_db_operation("office", "DELETE_RECORD", record_id=record_id)
                return True
            except Exception as e:
                logger.warning(f"Supabase office delete_record fallback to SQLite: {e}")

        with _sqlite_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM office WHERE id = ?", (record_id,))
            conn.commit()
            deleted = cursor.rowcount > 0
            if deleted:
                log_db_operation("office", "DELETE_RECORD", record_id=record_id)
            return deleted
