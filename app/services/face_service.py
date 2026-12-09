import json
import logging
import os
import threading
import urllib.request
import urllib.error
from typing import Optional, Dict, Any
import httpx
from app.config import get_settings

logger = logging.getLogger("smart_manager.face_service")

_FALLBACK_LOCK = threading.Lock()
_FALLBACK_FACE_ENGINE = None
_FALLBACK_ANTI_SPOOF = None
_FALLBACK_UNIFORM_CHECKER = None


def _get_embedded_models():
    """Lazy-load and cache local fallback vision models instead of reloading ONNX weights per request."""
    global _FALLBACK_FACE_ENGINE, _FALLBACK_ANTI_SPOOF, _FALLBACK_UNIFORM_CHECKER
    with _FALLBACK_LOCK:
        if _FALLBACK_FACE_ENGINE is None:
            import sys
            engine_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                "standalone_ai_engine",
            )
            if engine_dir not in sys.path:
                sys.path.insert(0, engine_dir)
            from standalone_ai_engine.face_engine import FaceEngine
            from standalone_ai_engine.anti_spoofing import AntiSpoofingDetector
            from standalone_ai_engine.uniform_checker import UniformChecker

            _FALLBACK_FACE_ENGINE = FaceEngine()
            _FALLBACK_ANTI_SPOOF = AntiSpoofingDetector()
            _FALLBACK_UNIFORM_CHECKER = UniformChecker()
        return _FALLBACK_FACE_ENGINE, _FALLBACK_ANTI_SPOOF, _FALLBACK_UNIFORM_CHECKER


class FaceVisionService:
    """
    Client service interfacing with Standalone AI Vision Engine (api_server.py).
    Handles face recognition, anti-spoofing liveness verification, and face enrollment.
    """

    def __init__(self):
        self.settings = get_settings()

    @property
    def base_url(self) -> str:
        return self.settings.VISION_ENGINE_URL.rstrip("/")

    def _candidate_urls(self) -> list[str]:
        urls = [self.base_url]
        if "127.0.0.1:8001" not in self.base_url and "localhost:8001" not in self.base_url:
            urls.append("http://127.0.0.1:8001")
        return urls

    def _post_enroll_httpx(self, data: Dict[str, str], files: Dict[str, Any], timeout: float = 30.0) -> Optional[dict]:
        """Safely encode multipart form-data with httpx against configured VISION_ENGINE_URL and local 127.0.0.1:8001."""
        with httpx.Client(timeout=timeout) as client:
            for base in self._candidate_urls():
                url = f"{base}/api/v1/faces/enroll"
                try:
                    resp = client.post(url, data=data, files=files)
                    if resp.status_code == 200:
                        return resp.json()
                    try:
                        err_json = resp.json()
                        detail = err_json.get("detail") or err_json.get("message") or resp.text
                    except Exception:
                        detail = resp.text
                    logger.warning(f"AI Vision enroll HTTP {resp.status_code} at {url}: {detail}")
                    return {"status": "error", "code": resp.status_code, "message": detail}
                except Exception as e:
                    logger.warning(f"Error enrolling face at {url}: {e}")
        return None

    def check_health(self) -> dict:
        """Check if standalone AI engine is online."""
        url = f"{self.base_url}/api/v1/health"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=3) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return {"online": True, **data}
        except Exception as e:
            logger.debug(f"Standalone AI engine offline at {url}: {e}")
        return {"online": False, "status": "offline", "engine_url": self.base_url}

    def analyze_face_base64(self, image_base64: str) -> dict:
        """
        Send base64 image to standalone AI engine for face recognition & anti-spoofing check.
        Returns normalized dictionary with detected faces and liveness status.
        """
        url = f"{self.base_url}/api/v1/analyze"
        payload = json.dumps({"image_base64": image_base64}).encode("utf-8")

        try:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8")
            logger.warning(f"AI Vision API error {he.code}: {err_body}")
            return {"error": f"AI Engine HTTP {he.code}", "detail": err_body, "faces": []}
        except Exception as e:
            logger.warning(f"Could not connect to AI Vision Engine at {url}: {e}")

        # Local fallback attempt if direct import is possible
        try:
            import base64
            import cv2
            import numpy as np

            if "," in image_base64:
                image_base64 = image_base64.split(",", 1)[1]
            img_bytes = base64.b64decode(image_base64)
            arr = np.frombuffer(img_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None:
                engine, anti_spoof, _ = _get_embedded_models()
                results = engine.recognize(img)
                for fr in results:
                    loc = fr.get("location")
                    if loc:
                        fr["liveness"] = anti_spoof.check_liveness(img, loc, track_id=None)
                    else:
                        fr["liveness"] = {"is_real": False, "status": "NO_FACE_BOX", "confidence": 0.0}
                return {
                    "mode": "embedded_fallback",
                    "faces_detected": len(results),
                    "faces": results
                }
        except Exception as direct_err:
            logger.debug(f"Direct embedded engine fallback not available: {direct_err}")

        return {
            "status": "vision_engine_offline",
            "message": "AI Vision Engine đang offline. Vui lòng khởi động standalone_ai_engine/api_server.py trên cổng 8001.",
            "faces_detected": 0,
            "faces": []
        }

    def inspect_uniform_base64(self, image_base64: str, weekday: int = -1, return_annotated: bool = True) -> dict:
        """
        Send base64 image to standalone AI engine for full-body person detection & uniform inspection.
        """
        url = f"{self.base_url}/api/v1/uniform/inspect"
        payload = json.dumps({
            "image_base64": image_base64,
            "weekday": weekday,
            "return_annotated": return_annotated
        }).encode("utf-8")

        try:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            logger.warning(f"Could not connect to AI Uniform Engine at {url}: {e}")

        # Local fallback if standalone server is offline
        try:
            import base64
            import cv2
            import numpy as np

            raw_b64 = image_base64
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            img_bytes = base64.b64decode(raw_b64)
            arr = np.frombuffer(img_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None:
                fe, anti_spoof, checker = _get_embedded_models()
                faces = fe.recognize(img)
                for fr in faces:
                    loc = fr.get("location")
                    if loc and anti_spoof is not None:
                        fr["liveness"] = anti_spoof.check_liveness(img, loc, track_id=None)
                    else:
                        fr["liveness"] = {"is_real": False, "status": "NO_FACE_BOX", "confidence": 0.0}
                floc = faces[0]["location"] if faces else None
                res = checker.check_uniform(img, face_location=floc, weekday_override=weekday)
                annotated_b64 = None
                if return_annotated:
                    hud = checker.draw_uniform_hud(img, res)
                    _, buf = cv2.imencode(".jpg", hud, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    annotated_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("utf-8")
                return {
                    "status": "success",
                    "mode": "embedded_fallback",
                    "person_detected": res.get("person_detected", False),
                    "faces_detected": len(faces),
                    "faces": faces,
                    "uniform": res,
                    "annotated_image_base64": annotated_b64
                }
        except Exception as direct_err:
            logger.debug(f"Direct embedded uniform fallback error: {direct_err}")

        return {
            "status": "vision_engine_offline",
            "message": "AI Vision Engine đang offline. Vui lòng chạy start.sh để khởi động cổng 8001.",
            "person_detected": False,
            "uniform": None
        }

    def enroll_face(self, staff_id: str, staff_name: str, image_bytes: bytes, filename: str = "avatar.jpg") -> dict:
        """
        Enroll a new staff member face into the known faces database.
        Uses multipart form data to call /api/v1/faces/enroll.
        """
        safe_filename = os.path.basename(filename or "avatar.jpg").replace('"', "").replace("\r", "").replace("\n", "") or "avatar.jpg"
        remote_res = self._post_enroll_httpx(
            data={"student_id": str(staff_id), "student_name": str(staff_name)},
            files={"file": (safe_filename, image_bytes, "image/jpeg")},
            timeout=30.0,
        )
        if remote_res is not None:
            return remote_res

        # Local fallback enrollment directly to disk if AI Vision Engine is offline
        try:
            import os
            import re
            import cv2
            import numpy as np
            arr = np.frombuffer(image_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None:
                faces_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "standalone_ai_engine", "known_faces")
                os.makedirs(faces_dir, exist_ok=True)
                clean_id = re.sub(r"[^a-zA-Z0-9_-]", "", staff_id.strip()) or "0"
                clean_name = re.sub(r"[^a-zA-Z0-9_-]", "", staff_name.strip().replace(" ", "_"))
                out_fn = f"{clean_id}_{clean_name}_thang.jpg" if clean_name else f"{clean_id}_thang.jpg"
                out_path = os.path.join(faces_dir, out_fn)
                cv2.imwrite(out_path, img)
                return {"status": "success", "message": f"Đã lưu ảnh nhân sự {staff_name} vào {out_path}", "local_fallback": True}
        except Exception as fe:
            logger.debug(f"Direct local enrollment error: {fe}")

        return {"status": "error", "message": "Không thể kết nối tới AI Vision Engine để đăng ký khuôn mặt."}

    def enroll_face_3_angles(
        self,
        staff_id: str,
        staff_name: str,
        thang_bytes: bytes,
        trai_bytes: bytes,
        phai_bytes: bytes
    ) -> dict:
        """
        Đăng ký FaceID 3 góc eKYC (Thẳng, Nghiêng Trái, Nghiêng Phải) gửi sang AI Vision Engine.
        """
        clean_sid = str(staff_id).replace('"', "").replace("\r", "").replace("\n", "")
        remote_res = self._post_enroll_httpx(
            data={"student_id": str(staff_id), "student_name": str(staff_name)},
            files={
                "file_thang": (f"{clean_sid}_thang.jpg", thang_bytes, "image/jpeg"),
                "file_nghieng_trai": (f"{clean_sid}_nghieng_trai.jpg", trai_bytes, "image/jpeg"),
                "file_nghieng_phai": (f"{clean_sid}_nghieng_phai.jpg", phai_bytes, "image/jpeg"),
            },
            timeout=30.0,
        )
        if remote_res is not None:
            return remote_res

        # Local fallback enrollment directly to disk if AI Vision Engine is offline
        try:
            import os, re, cv2, numpy as np
            faces_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "standalone_ai_engine", "known_faces")
            os.makedirs(faces_dir, exist_ok=True)
            clean_id = re.sub(r"[^a-zA-Z0-9_-]", "", staff_id.strip()) or "0"
            clean_name = re.sub(r"[^a-zA-Z0-9_-]", "", staff_name.strip().replace(" ", "_"))

            for ang, b in [("thang", thang_bytes), ("nghieng_trai", trai_bytes), ("nghieng_phai", phai_bytes)]:
                arr = np.frombuffer(b, dtype=np.uint8)
                img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if img is not None:
                    out_fn = f"{clean_id}_{clean_name}_{ang}.jpg" if clean_name else f"{clean_id}_{ang}.jpg"
                    out_path = os.path.join(faces_dir, out_fn)
                    cv2.imwrite(out_path, img)

            return {
                "status": "success",
                "message": f"Đã lưu ảnh 3 góc nhân sự {staff_name} vào {faces_dir}",
                "local_fallback": True
            }
        except Exception as fe:
            logger.debug(f"Direct local enrollment error: {fe}")

        return {"status": "error", "message": "Không thể kết nối tới AI Vision Engine để đăng ký 3 góc khuôn mặt."}


face_service = FaceVisionService()
