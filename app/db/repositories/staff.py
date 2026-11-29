import logging
from typing import Any, Optional
from datetime import datetime, timezone, date
from app.db.supabase_client import get_supabase_client

logger = logging.getLogger("smart_manager.repo.staff")

# Initial staff fallback list
_STAFF_FALLBACK = [
    {
        "id": "NV01",
        "name": "Nguyễn Văn An",
        "role": "Quản lý trang trại",
        "pen_id": "123",
        "phone": "0901234567",
        "avatar_url": None,
        "daily_wage": 400000,
        "created_at": "2026-08-01T08:00:00Z",
    },
    {
        "id": "NV02",
        "name": "Trần Thị Bình",
        "role": "Bác sĩ thú y",
        "pen_id": "PEN-ISO-01",
        "phone": "0912345678",
        "avatar_url": None,
        "daily_wage": 350000,
        "created_at": "2026-08-05T08:00:00Z",
    },
    {
        "id": "NV03",
        "name": "Lê Hoàng Long",
        "role": "Kỹ thuật viên IoT",
        "pen_id": "PEN-A02",
        "phone": "0923456789",
        "avatar_url": None,
        "daily_wage": 300000,
        "created_at": "2026-08-10T08:00:00Z",
    },
    {
        "id": "NV04",
        "name": "Phạm Văn Cường",
        "role": "Kỹ sư nông học",
        "pen_id": "PEN-B01",
        "phone": "0934567890",
        "avatar_url": None,
        "daily_wage": 300000,
        "created_at": "2026-08-15T08:00:00Z",
    },
]

# In-memory attendance logs fallback
_ATTENDANCE_FALLBACK = [
    {
        "id": 1,
        "staff_id": "NV01",
        "staff_name": "Nguyễn Văn An",
        "pen_id": "123",
        "status": "present",
        "check_type": "check_in",
        "confidence": 0.96,
        "is_real": True,
        "note": "Chấm công ca trực qua Face AI",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
]


class StaffRepository:
    """Repository handling database operations for `staff` and `staff_attendance` tables."""

    def __init__(self):
        self._staff_table = "staff"
        self._attendance_table = "staff_attendance"

    @property
    def client(self):
        return get_supabase_client()

    def list_all(self, pen_id: Optional[str] = None) -> list[dict[str, Any]]:
        """List all staff, optionally filtered by pen_id."""
        try:
            query = self.client.table(self._staff_table).select("*")
            if pen_id:
                query = query.eq("pen_id", str(pen_id).strip())
            response = query.order("id").execute()
            if response.data:
                fallback_wages = {s["id"]: s.get("daily_wage", 300000) for s in _STAFF_FALLBACK}
                for row in response.data:
                    if "daily_wage" not in row or row["daily_wage"] is None:
                        row["daily_wage"] = fallback_wages.get(row.get("id"), 300000)
                return response.data
        except Exception as e:
            logger.warning(f"Error fetching staff from Supabase: {e}. Using fallback.")

        if pen_id:
            return [s for s in _STAFF_FALLBACK if s.get("pen_id") == pen_id]
        return list(_STAFF_FALLBACK)

    def get_by_id(self, staff_id: str) -> Optional[dict[str, Any]]:
        """Get staff member by staff_id."""
        clean_id = staff_id.strip()
        try:
            response = self.client.table(self._staff_table).select("*").eq("id", clean_id).execute()
            if response.data:
                return response.data[0]
        except Exception as e:
            logger.warning(f"Error getting staff {clean_id}: {e}")

        def _norm(i: str) -> str:
            return i.upper().replace("NV0", "NV").strip()

        for s in _STAFF_FALLBACK:
            if s.get("id") == clean_id or _norm(s.get("id", "")) == _norm(clean_id):
                return s
        return None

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
    ) -> dict[str, Any]:
        """Register a new staff member. Auto-generates numeric ID if staff_id is empty."""
        clean_id = (staff_id or "").strip()
        if not clean_id or not clean_id.isdigit():
            clean_id = self.get_next_staff_id()
        data = {
            "id": clean_id,
            "name": name.strip(),
            "role": role.strip(),
            "pen_id": pen_id.strip() if pen_id else "123",
            "phone": phone,
            "avatar_url": avatar_url,
            "daily_wage": int(daily_wage),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        try:
            response = self.client.table(self._staff_table).upsert(data).execute()
            if response.data:
                return response.data[0]
        except Exception as e:
            logger.warning(f"Error creating staff in Supabase: {e}. Storing in fallback.")

        # Update fallback
        for idx, s in enumerate(_STAFF_FALLBACK):
            if s["id"] == clean_id:
                _STAFF_FALLBACK[idx] = data
                return data
        _STAFF_FALLBACK.append(data)
        return data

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
    ) -> dict[str, Any]:
        """Record attendance check-in/check-out for a staff member at any time 24/7."""
        clean_id = staff_id.strip()
        record = {
            "staff_id": clean_id,
            "staff_name": staff_name.strip(),
            "pen_id": pen_id.strip() if pen_id else "123",
            "status": status,
            "check_type": check_type,
            "confidence": float(confidence),
            "is_real": bool(is_real),
            "note": note,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        # 1. Đảm bảo nhân sự đã có trong bảng staff trước để tránh lỗi Foreign Key Constraint
        try:
            self.client.table(self._staff_table).upsert({
                "id": clean_id,
                "name": staff_name.strip(),
                "role": "Kỹ thuật viên",
                "pen_id": pen_id.strip() if pen_id else "123",
            }, on_conflict="id").execute()
        except Exception as upsert_err:
            logger.warning(f"Could not upsert staff {clean_id} into Supabase before attendance: {upsert_err}")

        # 2. Ghi bản ghi vào bảng staff_attendance
        try:
            response = self.client.table(self._attendance_table).insert(record).execute()
            if response.data and len(response.data) > 0:
                logger.info(f"✅ Supabase staff_attendance logged successfully: {record['staff_id']} ({record['staff_name']})")
                return response.data[0]
        except Exception as e:
            logger.warning(f"Error logging attendance in Supabase (with pen_id {pen_id}): {e}. Retrying with pen_id=None...")
            try:
                record_fallback = dict(record)
                record_fallback["pen_id"] = None
                res_fallback = self.client.table(self._attendance_table).insert(record_fallback).execute()
                if res_fallback.data and len(res_fallback.data) > 0:
                    logger.info(f"✅ Supabase staff_attendance logged (fallback pen_id=None): {record['staff_id']}")
                    return res_fallback.data[0]
            except Exception as e2:
                logger.error(f"❌ Failed to insert staff_attendance to Supabase: {e2}")

        record["id"] = len(_ATTENDANCE_FALLBACK) + 1
        _ATTENDANCE_FALLBACK.insert(0, record)
        return record

    def get_today_attendance(self, pen_id: Optional[str] = None) -> list[dict[str, Any]]:
        """Get all attendance logs recorded today."""
        today_date = date.today().isoformat()
        try:
            query = self.client.table(self._attendance_table).select("*").gte("created_at", f"{today_date}T00:00:00")
            if pen_id:
                query = query.eq("pen_id", str(pen_id).strip())
            response = query.order("created_at", desc=True).execute()
            if response.data is not None:
                return response.data
        except Exception as e:
            logger.warning(f"Error fetching today's attendance: {e}")

        today_logs = []
        for log in _ATTENDANCE_FALLBACK:
            log_time = str(log.get("created_at", ""))
            if log_time.startswith(today_date):
                if not pen_id or log.get("pen_id") == pen_id:
                    today_logs.append(log)
        return today_logs

    def get_attendance_history(self, staff_id: Optional[str] = None, limit: int = 20) -> list[dict[str, Any]]:
        """Retrieve recent attendance history."""
        try:
            query = self.client.table(self._attendance_table).select("*")
            if staff_id:
                query = query.eq("staff_id", staff_id.strip())
            response = query.order("created_at", desc=True).limit(limit).execute()
            if response.data:
                return response.data
        except Exception as e:
            logger.warning(f"Error fetching attendance history: {e}")

        history = [l for l in _ATTENDANCE_FALLBACK if not staff_id or l.get("staff_id") == staff_id]
        return history[:limit]

    def get_attendance_by_date(self, target_date: str, pen_id: Optional[str] = None) -> list[dict[str, Any]]:
        """Get all attendance logs for a specific YYYY-MM-DD date."""
        try:
            query = (
                self.client.table(self._attendance_table)
                .select("*")
                .gte("created_at", f"{target_date}T00:00:00")
                .lte("created_at", f"{target_date}T23:59:59+23:59")
            )
            if pen_id:
                query = query.eq("pen_id", str(pen_id).strip())
            response = query.order("created_at", desc=False).execute()
            if response.data is not None:
                return response.data
        except Exception as e:
            logger.warning(f"Error fetching attendance for {target_date}: {e}")

        logs = []
        for log in _ATTENDANCE_FALLBACK:
            if str(log.get("created_at", "")).startswith(target_date):
                if not pen_id or log.get("pen_id") == pen_id:
                    logs.append(log)
        return logs

    def update_staff_wage(self, staff_id: str, daily_wage: float) -> Optional[dict[str, Any]]:
        """Update `daily_wage` for a staff member in `staff` table."""
        clean_id = staff_id.strip()
        wage_int = max(0, int(daily_wage))
        found = False
        for s in _STAFF_FALLBACK:
            if s.get("id") == clean_id:
                s["daily_wage"] = wage_int
                found = True
        if not found:
            _STAFF_FALLBACK.append({"id": clean_id, "daily_wage": wage_int})
        try:
            res = (
                self.client.table(self._staff_table)
                .update({"daily_wage": wage_int})
                .eq("id", clean_id)
                .execute()
            )
            if res.data and len(res.data) > 0:
                return res.data[0]
        except Exception as e:
            logger.warning(f"Could not update daily_wage in Supabase for {clean_id}: {e}")
        staff_obj = self.get_by_id(clean_id)
        if staff_obj is not None:
            staff_obj["daily_wage"] = wage_int
        return staff_obj
