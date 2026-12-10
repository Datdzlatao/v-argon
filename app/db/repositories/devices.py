import logging
from typing import Any, Optional
from datetime import datetime, timezone
from app.db.supabase_client import get_supabase_client
from app.db.db_logger import log_db_operation

logger = logging.getLogger("smart_manager.repo.devices")

_DEVICES_FALLBACK = [
    {"id": "DEV_FAN_01", "pen_id": "123", "name": "Quạt Thông Gió Hút Mùi", "is_active": False, "pin_number": 1},
    {"id": "DEV_MIST_01", "pen_id": "123", "name": "Hệ Thống Phun Sương Làm Mát", "is_active": False, "pin_number": 2},
    {"id": "DEV_LAMP_01", "pen_id": "123", "name": "Đèn Sưởi Hồng Ngoại", "is_active": False, "pin_number": 3},
    {"id": "DEV_FAN_02", "pen_id": "PEN-A02", "name": "Quạt Hút Gió Chuồng A2", "is_active": False, "pin_number": 1},
    {"id": "DEV_UV_01", "pen_id": "PEN-ISO-01", "name": "Đèn Khử Trùng UV Y Tế", "is_active": False, "pin_number": 1},
    {"id": "DEV_MIST_ISO", "pen_id": "PEN-ISO-01", "name": "Máy Phun Thuốc Sát Trùng", "is_active": False, "pin_number": 2},
    {"id": "DEV_VALVE_01", "pen_id": "PEN-B01", "name": "Hệ Thống Tưới Nhỏ Giọt Dưa", "is_active": False, "pin_number": 1},
]


class DevicesRepository:
    """Repository handling database operations for the `devices` table."""

    def __init__(self):
        self._table = "devices"

    @property
    def client(self):
        return get_supabase_client()

    def list_all(self) -> list[dict[str, Any]]:
        """List all devices."""
        try:
            response = self.client.table(self._table).select("*").execute()
            if response.data and len(response.data) > 0:
                existing_ids = {str(d.get("id")).strip().lower() for d in response.data}
                combined = list(response.data)
                for fb in _DEVICES_FALLBACK:
                    if fb["id"].lower() not in existing_ids:
                        combined.append(fb)
                return combined
        except Exception as e:
            logger.warning(f"Error fetching devices from Supabase: {e}")
        return _DEVICES_FALLBACK

    def list_by_pen(self, pen_id: str) -> list[dict[str, Any]]:
        """List devices in a specific pen."""
        clean_pen = pen_id.strip().lower()
        all_devs = self.list_all()
        return [d for d in all_devs if str(d.get("pen_id", "")).strip().lower() == clean_pen]

    def set_device_state(
        self,
        device_id: Optional[str] = None,
        pen_id: Optional[str] = None,
        device_name: Optional[str] = None,
        is_active: bool = True,
        toggle: bool = False,
    ) -> dict[str, Any]:
        """
        Turn a device ON (True), OFF (False), or toggle its current state.
        Matches by device_id, or strictly by pen_id + device_name when pen_id is provided
        (never hijacking devices belonging to a different pen).
        """
        target = None
        all_devs = self.list_all()
        clean_pen = str(pen_id).strip().lower() if pen_id and str(pen_id).strip() else None
        clean_name = device_name.lower().strip() if device_name and device_name.strip() else None

        # 1. Match by device_id (verifying pen_id if also supplied)
        if device_id:
            clean_dev_id = str(device_id).strip().lower()
            for d in all_devs:
                if str(d.get("id")).strip().lower() == clean_dev_id:
                    if clean_pen and str(d.get("pen_id", "")).strip().lower() != clean_pen:
                        raise ValueError(
                            f"Thiết bị '{device_id}' không thuộc khu vực '{pen_id}'."
                        )
                    target = d
                    break

        # 2. Match by pen_id + device_name (strictly within the specified pen)
        if not target and clean_pen and clean_name:
            for d in all_devs:
                if str(d.get("pen_id", "")).strip().lower() == clean_pen:
                    dev_title = str(d.get("name", "")).lower().strip()
                    if clean_name in dev_title or dev_title in clean_name:
                        target = d
                        break

        # 3. Match by device_name alone ONLY when pen_id was NOT specified
        if not target and not clean_pen and clean_name:
            for d in all_devs:
                dev_title = str(d.get("name", "")).lower().strip()
                if clean_name in dev_title or dev_title in clean_name:
                    target = d
                    break

        if not target:
            scope_msg = f" tại khu vực '{pen_id}'" if pen_id else ""
            label = device_name or device_id or "thiết bị yêu cầu"
            raise ValueError(f"Không tìm thấy thiết bị '{label}'{scope_msg}.")

        prev_state = bool(target.get("is_active", False))
        final_state = (not prev_state) if toggle else bool(is_active)
        target["is_active"] = final_state
        target["updated_at"] = datetime.now(timezone.utc).isoformat()

        try:
            target_id = target.get("id")
            self.client.table(self._table).update({"is_active": final_state}).eq("id", target_id).execute()
        except Exception as e:
            logger.warning(f"Could not update device on Supabase: {e}. Updated in local state.")

        log_db_operation(
            "devices",
            "SET_STATE",
            device_id=target.get("id"),
            device_name=target.get("name"),
            pen_id=target.get("pen_id"),
            before_active=prev_state,
            after_active=final_state,
            toggle=toggle,
        )
        return target
