import logging
import re
from typing import Any, Optional
from datetime import datetime, timezone
from app.db.supabase_client import get_supabase_client
from app.db.db_logger import log_db_operation

logger = logging.getLogger("smart_manager.repo.pens")
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _is_valid_uuid(val: Optional[str]) -> bool:
    return bool(val and _UUID_RE.match(str(val).strip()))

# Danh sách đa dạng các chuồng trại / khu vực nuôi trồng
_PENS_FALLBACK = [
    {"id": "123", "name": "Chuồng Heo Thịt Khu A1", "type": "livestock", "camera_url": "http://10.17.220.234:8080/video", "webcam_url": "0", "created_at": "2026-08-01T00:00:00Z"},
    {"id": "PEN-A02", "name": "Chuồng Heo Thịt Khu A2", "type": "livestock", "camera_url": None, "webcam_url": "0", "created_at": "2026-08-15T00:00:00Z"},
    {"id": "PEN-ISO-01", "name": "Khu Cách Ly Y Tế / Heo Bệnh", "type": "livestock", "camera_url": None, "webcam_url": "0", "created_at": "2026-09-01T00:00:00Z"},
    {"id": "PEN-B01", "name": "Khu Nhà Màng Dưa Lưới B1", "type": "crops", "camera_url": "http://10.17.220.234:8080/video", "webcam_url": "0", "created_at": "2026-09-10T00:00:00Z"},
    {"id": "PEN-B02", "name": "Khu Nhà Màng Cà Chua Cherry B2", "type": "crops", "camera_url": None, "webcam_url": "0", "created_at": "2026-10-01T00:00:00Z"},
]

# Bộ nhớ tạm lưu camera_url và webcam_url nếu schema Supabase chưa kịp chạy lệnh ALTER TABLE
_PEN_CAMERAS: dict[str, str] = {
    "123": "http://10.17.220.234:8080/video",
    "PEN-B01": "http://10.17.220.234:8080/video"
}
_PEN_WEBCAMS: dict[str, str] = {
    "123": "0",
    "PEN-A02": "0",
    "PEN-ISO-01": "0",
    "PEN-B01": "0",
    "PEN-B02": "0"
}
_PEN_SCALES: dict[str, str] = {}
_PENS_HAS_SCALE_COLUMN: Optional[bool] = None



class PensRepository:
    """Repository handling database operations for the `pens` table."""

    def __init__(self):
        self._table = "pens"

    @property
    def client(self):
        return get_supabase_client()

    def list_all(self, user_id: Optional[str] = None) -> list[dict[str, Any]]:
        """List all pens, strictly isolated by user_id when provided."""
        clean_uid = str(user_id).strip() if user_id else None
        pens: list[dict[str, Any]] = []
        if clean_uid:
            if _is_valid_uuid(clean_uid):
                try:
                    response = self.client.table(self._table).select("*").eq("user_id", clean_uid).order("id").execute()
                    if response.data is not None:
                        pens = response.data
                except Exception as e:
                    logger.warning(f"Error fetching user pens from Supabase: {e}")
                    pens = [fb for fb in _PENS_FALLBACK if fb.get("user_id") == clean_uid]
            else:
                pens = [fb for fb in _PENS_FALLBACK if fb.get("user_id") == clean_uid]
        else:
            try:
                response = self.client.table(self._table).select("*").order("id").execute()
                if response.data is not None:
                    existing_ids = {str(p.get("id")).strip() for p in response.data}
                    combined = list(response.data)
                    for fb in _PENS_FALLBACK:
                        if fb["id"] not in existing_ids:
                            combined.append(fb)
                    pens = combined
            except Exception as e:
                logger.warning(f"Error fetching pens from Supabase: {e}. Using fallback.")
                pens = list(_PENS_FALLBACK)

        # Gắn kèm camera_url và webcam_url từ bộ nhớ cache nếu cột trong Supabase chưa sẵn sàng
        for p in pens:
            pid = str(p.get("id")).strip()
            if not p.get("camera_url") and pid in _PEN_CAMERAS:
                p["camera_url"] = _PEN_CAMERAS[pid]
            if not p.get("webcam_url") and pid in _PEN_WEBCAMS:
                p["webcam_url"] = _PEN_WEBCAMS[pid]
            elif not p.get("webcam_url"):
                p["webcam_url"] = "0"
            if not p.get("scale") and pid in _PEN_SCALES:
                p["scale"] = _PEN_SCALES[pid]
        return pens

    def get_by_id(self, pen_id: str, user_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        """Get pen by ID, optionally verifying ownership by user_id."""
        clean_id = pen_id.strip()
        clean_uid = str(user_id).strip() if user_id else None
        pen = None
        try:
            query = self.client.table(self._table).select("*").eq("id", clean_id)
            if clean_uid and _is_valid_uuid(clean_uid):
                query = query.eq("user_id", clean_uid)
            response = query.limit(1).execute()
            if response.data and len(response.data) > 0:
                pen = response.data[0]
        except Exception as e:
            logger.warning(f"Error getting pen {clean_id}: {e}")

        if not pen:
            for p in self.list_all(user_id=clean_uid):
                if str(p.get("id")).strip().lower() == clean_id.lower():
                    pen = p
                    break

        if pen and clean_uid and str(pen.get("user_id") or "").strip() != clean_uid:
            return None

        if pen:
            if not pen.get("camera_url") and clean_id in _PEN_CAMERAS:
                pen["camera_url"] = _PEN_CAMERAS[clean_id]
            if not pen.get("webcam_url") and clean_id in _PEN_WEBCAMS:
                pen["webcam_url"] = _PEN_WEBCAMS[clean_id]
            elif not pen.get("webcam_url"):
                pen["webcam_url"] = "0"
            if not pen.get("scale") and clean_id in _PEN_SCALES:
                pen["scale"] = _PEN_SCALES[clean_id]
        return pen

    def create_pen(
        self,
        pen_id: str,
        name: str,
        pen_type: str = "livestock",
        user_id: Optional[str] = None,
        camera_url: Optional[str] = None,
        webcam_url: Optional[str] = "0",
        scale: Optional[str] = "large",
    ) -> dict[str, Any]:
        """Create a new pen assigned to a specific user_id."""
        global _PENS_HAS_SCALE_COLUMN
        clean_id = pen_id.strip()
        clean_scale = (scale or "large").strip()
        _PEN_SCALES[clean_id] = clean_scale
        if camera_url:
            _PEN_CAMERAS[clean_id] = camera_url.strip()
        if webcam_url:
            _PEN_WEBCAMS[clean_id] = webcam_url.strip()

        existing = self.get_by_id(clean_id)
        if existing:
            existing["scale"] = clean_scale
            if camera_url:
                existing["camera_url"] = camera_url.strip()
            if webcam_url:
                existing["webcam_url"] = webcam_url.strip()
            return existing

        item = {
            "id": clean_id,
            "name": name.strip(),
            "type": pen_type.strip(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if _PENS_HAS_SCALE_COLUMN is not False:
            item["scale"] = clean_scale
        if camera_url:
            item["camera_url"] = camera_url.strip()
        if webcam_url:
            item["webcam_url"] = webcam_url.strip()
        if user_id and _is_valid_uuid(user_id):
            item["user_id"] = str(user_id).strip()

        # Thử chèn bản ghi kèm camera_url, webcam_url, scale vào Supabase
        try:
            response = self.client.table(self._table).insert(item).execute()
            if response.data:
                if "scale" in item:
                    _PENS_HAS_SCALE_COLUMN = True
                ret = response.data[0]
                if not ret.get("scale"):
                    ret["scale"] = clean_scale
                if camera_url and not ret.get("camera_url"):
                    ret["camera_url"] = camera_url.strip()
                if webcam_url and not ret.get("webcam_url"):
                    ret["webcam_url"] = webcam_url.strip()
                log_db_operation("pens", "CREATE_PEN", pen_id=clean_id, name=name.strip(), pen_type=pen_type.strip(), user_id=user_id, scale=clean_scale)
                return ret
        except Exception as e:
            err_msg = str(e)
            if "scale" in err_msg and "PGRST204" in err_msg:
                _PENS_HAS_SCALE_COLUMN = False
            logger.warning(f"Error creating pen in Supabase: {err_msg}. Retrying without optional columns if missing.")
            try:
                fallback_item = {k: v for k, v in item.items() if k not in ("camera_url", "webcam_url", "scale")}
                res_retry = self.client.table(self._table).insert(fallback_item).execute()
                if res_retry.data:
                    ret = res_retry.data[0]
                    ret["scale"] = clean_scale
                    if camera_url:
                        ret["camera_url"] = camera_url.strip()
                    if webcam_url:
                        ret["webcam_url"] = webcam_url.strip()
                    log_db_operation("pens", "CREATE_PEN", pen_id=clean_id, name=name.strip(), pen_type=pen_type.strip(), user_id=user_id, scale=clean_scale)
                    return ret
            except Exception as e2:
                logger.error(f"Retry insert pen failed: {e2}")
                raise RuntimeError(f"Không thể lưu chuồng '{clean_id}' vào Supabase: {e2}") from e2
            raise RuntimeError(f"Không thể lưu chuồng '{clean_id}' vào Supabase: {err_msg}") from e

        _PENS_FALLBACK.append(item)
        log_db_operation("pens", "CREATE_PEN", pen_id=clean_id, name=name.strip(), pen_type=pen_type.strip(), user_id=user_id, scale=clean_scale)
        return item

    def update_pen(self, pen_id: str, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Update pen attributes (such as camera_url, webcam_url, scale, name, type)."""
        clean_id = pen_id.strip()
        scale = updates.get("scale")
        if scale is not None:
            _PEN_SCALES[clean_id] = str(scale).strip()
        camera_url = updates.get("camera_url")
        if camera_url is not None:
            _PEN_CAMERAS[clean_id] = str(camera_url).strip()
        webcam_url = updates.get("webcam_url")
        if webcam_url is not None:
            _PEN_WEBCAMS[clean_id] = str(webcam_url).strip()

        pen = self.get_by_id(clean_id)
        if not pen:
            return None

        # Cập nhật trong bộ nhớ
        for k, v in updates.items():
            pen[k] = v

        # Cập nhật Supabase
        try:
            res = self.client.table(self._table).update(updates).eq("id", clean_id).execute()
            if res.data and len(res.data) > 0:
                ret = res.data[0]
                if scale and not ret.get("scale"):
                    ret["scale"] = scale
                if camera_url and not ret.get("camera_url"):
                    ret["camera_url"] = camera_url
                if webcam_url and not ret.get("webcam_url"):
                    ret["webcam_url"] = webcam_url
                log_db_operation("pens", "UPDATE_PEN", pen_id=clean_id, updates=updates)
                return ret
        except Exception as e:
            err_msg = str(e)
            logger.warning(f"Error updating pen in Supabase: {err_msg}. Stripping missing optional columns.")
            try:
                safe_updates = {k: v for k, v in updates.items() if k not in ("camera_url", "webcam_url", "scale")}
                if safe_updates:
                    self.client.table(self._table).update(safe_updates).eq("id", clean_id).execute()
            except Exception as e2:
                logger.warning(f"Safe update failed: {e2}")

        log_db_operation("pens", "UPDATE_PEN", pen_id=clean_id, updates=updates)
        return pen

    def delete_pen(self, pen_id: str, user_id: Optional[str] = None) -> bool:
        """Delete a pen/zone from Supabase and fallback caches."""
        clean_id = pen_id.strip()
        existing = self.get_by_id(clean_id, user_id=user_id)
        if not existing:
            return False

        try:
            query = self.client.table(self._table).delete().eq("id", clean_id)
            if user_id and _is_valid_uuid(user_id):
                query = query.eq("user_id", str(user_id).strip())
            query.execute()
        except Exception as e:
            logger.warning(f"Error deleting pen in Supabase: {e}")

        _PENS_FALLBACK[:] = [p for p in _PENS_FALLBACK if str(p.get("id", "")).strip() != clean_id]
        _PEN_SCALES.pop(clean_id, None)
        _PEN_CAMERAS.pop(clean_id, None)
        _PEN_WEBCAMS.pop(clean_id, None)
        log_db_operation("pens", "DELETE_PEN", pen_id=clean_id, user_id=user_id)
        return True
