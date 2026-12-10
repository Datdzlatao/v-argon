import logging
import re
from typing import Any, Optional
from datetime import datetime, timezone, date, timedelta
from app.db.supabase_client import get_supabase_client
from app.db.db_logger import log_db_operation

logger = logging.getLogger("smart_manager.repo.staff")
VN_TZ = timezone(timedelta(hours=7))
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _is_valid_uuid(val: Optional[str]) -> bool:
    return bool(val and _UUID_RE.match(str(val).strip()))


def _clean_user_id(user_id: Optional[str]) -> Optional[str]:
    if not user_id:
        return None
    s = str(user_id).strip()
    return s if s else None


# In-memory fallback stores (strictly scoped by user_id; never leaked across users)
_STAFF_FALLBACK: list[dict[str, Any]] = []
_ATTENDANCE_FALLBACK: list[dict[str, Any]] = []


class StaffRepository:
    """Repository handling database operations for `staff` and `staff_attendance` tables."""

    def __init__(self):
        self._staff_table = "staff"
        self._attendance_table = "staff_attendance"

    @property
    def client(self):
        return get_supabase_client()

    def list_all(self, pen_id: Optional[str] = None, user_id: Optional[str] = None) -> list[dict[str, Any]]:
        """List staff strictly isolated by user_id, optionally filtered by pen_id."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            return []

        clean_pen = str(pen_id).strip() if pen_id else None
        fallback_rows = [
            s for s in _STAFF_FALLBACK
            if s.get("user_id") == clean_uid and (not clean_pen or s.get("pen_id") == clean_pen)
        ]
        if _is_valid_uuid(clean_uid):
            try:
                query = self.client.table(self._staff_table).select("*").eq("user_id", clean_uid)
                if clean_pen:
                    query = query.eq("pen_id", clean_pen)
                response = query.order("id").execute()
                if response.data is not None:
                    seen_ids = set()
                    merged: list[dict[str, Any]] = []
                    for row in response.data:
                        if "daily_wage" not in row or row["daily_wage"] is None:
                            row["daily_wage"] = 300000
                        seen_ids.add(str(row.get("id")))
                        merged.append(row)
                    for fb in fallback_rows:
                        if str(fb.get("id")) not in seen_ids:
                            merged.append(fb)
                    return merged
            except Exception as e:
                logger.warning(f"Error fetching staff from Supabase: {e}. Using user-scoped fallback.")

        return fallback_rows

    def get_by_id(self, staff_id: str, user_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Get staff member by staff_id, strictly scoped to user_id."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            return None

        clean_id = staff_id.strip()
        if _is_valid_uuid(clean_uid):
            try:
                response = (
                    self.client.table(self._staff_table)
                    .select("*")
                    .eq("id", clean_id)
                    .eq("user_id", clean_uid)
                    .limit(1)
                    .execute()
                )
                if response.data:
                    return response.data[0]
            except Exception as e:
                logger.warning(f"Error getting staff {clean_id}: {e}")

        def _norm(i: str) -> str:
            return i.upper().replace("NV0", "NV").strip()

        for s in _STAFF_FALLBACK:
            if s.get("user_id") != clean_uid:
                continue
            if s.get("id") == clean_id or _norm(s.get("id", "")) == _norm(clean_id):
                return s
        return None

    def _staff_id_owned_by_other(self, staff_id: str, clean_uid: str) -> bool:
        """Check whether a staff_id already exists in Supabase under a different user_id."""
        try:
            res = (
                self.client.table(self._staff_table)
                .select("id,user_id")
                .eq("id", staff_id)
                .limit(1)
                .execute()
            )
            if res.data:
                owner = res.data[0].get("user_id")
                return owner is not None and str(owner).strip() != clean_uid
        except Exception:
            pass
        return False

    def get_max_numeric_id(self) -> int:
        """Query ONLY the maximum numeric staff ID from database without reading the whole table."""
        # 1. Preferred: Postgres RPC returning scalar MAX(id::BIGINT)
        try:
            rpc_res = self.client.rpc("get_max_staff_numeric_id").execute()
            if rpc_res.data is not None:
                return int(rpc_res.data)
        except Exception as e:
            logger.debug(f"RPC get_max_staff_numeric_id unavailable, trying 1-row query: {e}")

        # 2. Lightweight fallback: read ONLY 1 latest row's `id` column (never full table)
        try:
            res = (
                self.client.table(self._staff_table)
                .select("id")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            if res.data:
                raw = str(res.data[0].get("id") or "").strip()
                if raw.isdigit():
                    return int(raw)
        except Exception as e:
            logger.warning(f"Error querying latest staff id: {e}")

        # 3. In-memory fallback
        max_num = 0
        for row in _STAFF_FALLBACK:
            raw = str(row.get("id") or "").strip()
            if raw.isdigit():
                max_num = max(max_num, int(raw))
        return max_num

    def get_next_staff_id(self) -> str:
        """Compute next auto-incrementing numeric-only staff ID as string ('1', '2', ...)."""
        return str(self.get_max_numeric_id() + 1)

    def create_staff(
        self,
        staff_id: Optional[str] = None,
        name: str = "",
        role: str = "Kỹ thuật viên",
        pen_id: str = "123",
        phone: Optional[str] = None,
        avatar_url: Optional[str] = None,
        daily_wage: float = 300000,
        user_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Register a new staff member scoped to user_id. Auto-generates numeric ID if empty or colliding."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            raise ValueError("user_id is required to create staff")

        clean_id = (staff_id or "").strip()
        if not clean_id or not clean_id.isdigit() or self._staff_id_owned_by_other(clean_id, clean_uid):
            clean_id = self.get_next_staff_id()

        data: dict[str, Any] = {
            "id": clean_id,
            "name": name.strip(),
            "role": role.strip(),
            "pen_id": pen_id.strip() if pen_id else "123",
            "phone": phone,
            "avatar_url": avatar_url,
            "daily_wage": int(daily_wage),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "user_id": clean_uid,
        }

        if _is_valid_uuid(clean_uid):
            try:
                response = self.client.table(self._staff_table).upsert(data).execute()
                if response.data:
                    log_db_operation("staff", "CREATE_STAFF", user_id=clean_uid, staff_id=clean_id, name=data["name"], role=data["role"], pen_id=data["pen_id"])
                    return response.data[0]
            except Exception as e:
                logger.warning(f"Error creating staff in Supabase: {e}. Storing in user-scoped fallback.")

        # Update user-scoped fallback
        for idx, s in enumerate(_STAFF_FALLBACK):
            if s.get("id") == clean_id and s.get("user_id") == clean_uid:
                _STAFF_FALLBACK[idx] = data
                log_db_operation("staff", "CREATE_STAFF", user_id=clean_uid, staff_id=clean_id, name=data["name"], role=data["role"], pen_id=data["pen_id"])
                return data
        _STAFF_FALLBACK.append(data)
        log_db_operation("staff", "CREATE_STAFF", user_id=clean_uid, staff_id=clean_id, name=data["name"], role=data["role"], pen_id=data["pen_id"])
        return data

    def delete_staff(self, staff_id: str, user_id: Optional[str] = None) -> bool:
        """Delete a staff record scoped to user_id (used for rollback when FaceID enrollment fails)."""
        clean_uid = _clean_user_id(user_id)
        clean_id = (staff_id or "").strip()
        if not clean_uid or not clean_id:
            return False
        if _is_valid_uuid(clean_uid):
            try:
                self.client.table(self._staff_table).delete().eq("id", clean_id).eq("user_id", clean_uid).execute()
            except Exception as e:
                logger.warning(f"Could not rollback staff {clean_id} from Supabase: {e}")
        global _STAFF_FALLBACK
        before = len(_STAFF_FALLBACK)
        _STAFF_FALLBACK = [
            s for s in _STAFF_FALLBACK
            if not (s.get("id") == clean_id and s.get("user_id") == clean_uid)
        ]
        deleted = len(_STAFF_FALLBACK) < before or _is_valid_uuid(clean_uid)
        if deleted:
            log_db_operation("staff", "DELETE_STAFF", user_id=clean_uid, staff_id=clean_id)
        return deleted

    def log_attendance(
        self,
        staff_id: str,
        staff_name: str,
        pen_id: Optional[str] = "123",
        status: str = "present",
        check_type: str = "check_in",
        confidence: float = 1.0,
        is_real: bool = True,
        note: str = "",
        user_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Record attendance check-in/check-out for a staff member, scoped to user_id."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            raise ValueError("user_id is required to log attendance")

        clean_id = staff_id.strip()
        record: dict[str, Any] = {
            "staff_id": clean_id,
            "staff_name": staff_name.strip(),
            "pen_id": pen_id.strip() if pen_id else "123",
            "status": status,
            "check_type": check_type,
            "confidence": float(confidence),
            "is_real": bool(is_real),
            "note": note,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "user_id": clean_uid,
        }

        if _is_valid_uuid(clean_uid):
            # 1. Đảm bảo nhân sự đã có trong bảng staff thuộc đúng user_id (không ghi đè nhân sự của user khác)
            if not self._staff_id_owned_by_other(clean_id, clean_uid):
                try:
                    self.client.table(self._staff_table).upsert({
                        "id": clean_id,
                        "name": staff_name.strip(),
                        "role": "Kỹ thuật viên",
                        "pen_id": pen_id.strip() if pen_id else "123",
                        "user_id": clean_uid,
                    }, on_conflict="id").execute()
                except Exception as upsert_err:
                    logger.warning(f"Could not upsert staff {clean_id} into Supabase before attendance: {upsert_err}")

            # 2. Ghi bản ghi vào bảng staff_attendance
            try:
                response = self.client.table(self._attendance_table).insert(record).execute()
                if response.data and len(response.data) > 0:
                    logger.info(f"✅ Supabase staff_attendance logged successfully: {record['staff_id']} ({record['staff_name']})")
                    log_db_operation("staff", "LOG_ATTENDANCE", user_id=clean_uid, staff_id=clean_id, staff_name=staff_name.strip(), pen_id=record["pen_id"], check_type=check_type, status=status)
                    return response.data[0]
            except Exception as e:
                logger.warning(f"Error logging attendance in Supabase (with pen_id {pen_id}): {e}. Retrying with pen_id=None...")
                try:
                    record_fallback = dict(record)
                    record_fallback["pen_id"] = None
                    res_fallback = self.client.table(self._attendance_table).insert(record_fallback).execute()
                    if res_fallback.data and len(res_fallback.data) > 0:
                        logger.info(f"✅ Supabase staff_attendance logged (fallback pen_id=None): {record['staff_id']}")
                        log_db_operation("staff", "LOG_ATTENDANCE", user_id=clean_uid, staff_id=clean_id, staff_name=staff_name.strip(), pen_id=None, check_type=check_type, status=status)
                        return res_fallback.data[0]
                except Exception as e2:
                    logger.error(f"❌ Failed to insert staff_attendance to Supabase: {e2}")

        record["id"] = len(_ATTENDANCE_FALLBACK) + 1
        _ATTENDANCE_FALLBACK.insert(0, record)
        log_db_operation("staff", "LOG_ATTENDANCE", user_id=clean_uid, staff_id=clean_id, staff_name=staff_name.strip(), pen_id=record["pen_id"], check_type=check_type, status=status)
        return record

    def get_today_attendance(
        self,
        pen_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Get all attendance logs recorded today, strictly scoped to user_id."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            return []

        today_date = datetime.now(VN_TZ).date().isoformat()
        start_bound = f"{today_date}T00:00:00+07:00"
        end_bound = f"{today_date}T23:59:59.999999+07:00"
        clean_pen = str(pen_id).strip() if pen_id else None

        fallback_today = []
        for log in _ATTENDANCE_FALLBACK:
            if log.get("user_id") != clean_uid:
                continue
            raw_ts = str(log.get("created_at", ""))
            log_vn_date = raw_ts[:10]
            try:
                log_vn_date = datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).astimezone(VN_TZ).date().isoformat()
            except Exception:
                pass
            if log_vn_date == today_date and (not clean_pen or log.get("pen_id") == clean_pen):
                fallback_today.append(log)

        if _is_valid_uuid(clean_uid):
            try:
                query = (
                    self.client.table(self._attendance_table)
                    .select("*")
                    .eq("user_id", clean_uid)
                    .gte("created_at", start_bound)
                    .lte("created_at", end_bound)
                )
                if clean_pen:
                    query = query.eq("pen_id", clean_pen)
                response = query.order("created_at", desc=True).execute()
                if response.data is not None:
                    return response.data if response.data else fallback_today
            except Exception as e:
                logger.warning(f"Error fetching today's attendance: {e}")

        return fallback_today

    def get_attendance_history(
        self,
        staff_id: Optional[str] = None,
        limit: int = 20,
        user_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Retrieve recent attendance history, strictly scoped to user_id."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            return []

        clean_staff = staff_id.strip() if staff_id else None
        fallback_history = [
            l for l in _ATTENDANCE_FALLBACK
            if l.get("user_id") == clean_uid and (not clean_staff or l.get("staff_id") == clean_staff)
        ][:limit]
        if _is_valid_uuid(clean_uid):
            try:
                query = self.client.table(self._attendance_table).select("*").eq("user_id", clean_uid)
                if clean_staff:
                    query = query.eq("staff_id", clean_staff)
                response = query.order("created_at", desc=True).limit(limit).execute()
                if response.data is not None:
                    return response.data if response.data else fallback_history
            except Exception as e:
                logger.warning(f"Error fetching attendance history: {e}")

        return fallback_history

    def get_attendance_by_date(
        self,
        target_date: str,
        pen_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Get all attendance logs for a specific YYYY-MM-DD date (Vietnam UTC+7), strictly scoped to user_id."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            return []

        clean_pen = str(pen_id).strip() if pen_id else None
        start_bound = f"{target_date}T00:00:00+07:00"
        end_bound = f"{target_date}T23:59:59.999999+07:00"

        fallback_logs = []
        for log in _ATTENDANCE_FALLBACK:
            if log.get("user_id") != clean_uid:
                continue
            raw_ts = str(log.get("created_at", ""))
            log_vn_date = raw_ts[:10]
            try:
                log_vn_date = datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).astimezone(VN_TZ).date().isoformat()
            except Exception:
                pass
            if log_vn_date == target_date and (not clean_pen or log.get("pen_id") == clean_pen):
                fallback_logs.append(log)

        if _is_valid_uuid(clean_uid):
            try:
                query = (
                    self.client.table(self._attendance_table)
                    .select("*")
                    .eq("user_id", clean_uid)
                    .gte("created_at", start_bound)
                    .lte("created_at", end_bound)
                )
                if clean_pen:
                    query = query.eq("pen_id", clean_pen)
                response = query.order("created_at", desc=False).execute()
                if response.data is not None:
                    return response.data if response.data else fallback_logs
            except Exception as e:
                logger.warning(f"Error fetching attendance for {target_date}: {e}")

        return fallback_logs

    def update_staff_wage(
        self,
        staff_id: str,
        daily_wage: float,
        user_id: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Update `daily_wage` for a staff member in `staff` table, strictly scoped to user_id."""
        clean_uid = _clean_user_id(user_id)
        if not clean_uid:
            return None

        clean_id = staff_id.strip()
        wage_int = max(0, int(daily_wage))
        for s in _STAFF_FALLBACK:
            if s.get("id") == clean_id and s.get("user_id") == clean_uid:
                s["daily_wage"] = wage_int

        if _is_valid_uuid(clean_uid):
            try:
                res = (
                    self.client.table(self._staff_table)
                    .update({"daily_wage": wage_int})
                    .eq("id", clean_id)
                    .eq("user_id", clean_uid)
                    .execute()
                )
                if res.data and len(res.data) > 0:
                    return res.data[0]
            except Exception as e:
                logger.warning(f"Could not update daily_wage in Supabase for {clean_id}: {e}")

        staff_obj = self.get_by_id(clean_id, user_id=clean_uid)
        if staff_obj is not None:
            staff_obj["daily_wage"] = wage_int
        return staff_obj
