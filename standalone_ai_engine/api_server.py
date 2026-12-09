# -*- coding: utf-8 -*-
"""
STANDALONE AI REST API MICROSERVICE
api_server.py

Dịch vụ REST API độc lập cho phép tích hợp AI Nhận diện khuôn mặt
và Trang phục vào bất kỳ hệ thống nào (Node.js, C#, PHP, Java, Python...).

Khởi chạy:
  uvicorn api_server:app --host 0.0.0.0 --port 8001
"""
import os
import time
import asyncio
import base64
import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Union

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB limit for image uploads/base64

try:
    from standalone_runner import StandaloneVisionPipeline
    from camera_service import CameraStreamService
    from web_viewer import VIEWER_HTML
except ImportError:
    from standalone_ai_engine.standalone_runner import StandaloneVisionPipeline
    from standalone_ai_engine.camera_service import CameraStreamService
    from standalone_ai_engine.web_viewer import VIEWER_HTML

app = FastAPI(
    title="Standalone AI Vision API",
    version="1.0.0",
    description="Microservice Nhận diện Khuôn mặt, Chống Giả mạo & Kiểm tra Trang phục"
)

_raw_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000,http://127.0.0.1:3001,https://dat-latitude-5590-2.tail2bda46.ts.net,https://dat-latitude-5590-2.tail2bda46.ts.net:8443"
)
_cors_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1|.*\.ts\.net|.*\.vercel\.app)(:\d+)?",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

pipeline = StandaloneVisionPipeline()
camera_service = CameraStreamService(pipeline)


@app.on_event("shutdown")
def shutdown_event():
    """Giải phóng camera khi tắt server."""
    camera_service.stop()


class UniformInspectRequest(BaseModel):
    image_base64: str
    weekday: Optional[int] = -1
    return_annotated: Optional[bool] = True


class Base64AnalyzeRequest(BaseModel):
    image_base64: str
    weekday_override: Optional[int] = None


class CameraStartRequest(BaseModel):
    source: Union[int, str] = 0
    weekday_override: Optional[int] = None


# ═══════════════════════════════════════════════════════════════════════════════
# 1. GIAO DIỆN WEB VIEWER & CAMERA STREAMING ONLINE (API SOI CAM)
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
@app.get("/viewer", response_class=HTMLResponse)
async def get_viewer_page():
    """Giao diện Web xem trực tiếp luồng camera và thông số nhận diện AI."""
    return HTMLResponse(content=VIEWER_HTML, status_code=200)


@app.websocket("/ws/video_feed")
@app.websocket("/api/v1/camera/ws")
async def websocket_camera_feed(websocket: WebSocket, overlay: bool = True):
    """
    WebSocket Video Streaming cho Face & Uniform Engine:
    - Loại bỏ Buffer Bloat qua Reverse Proxy.
    - Truyền trực tiếp frame nhị phân với độ trễ thấp (Zero-Lag).
    """
    await websocket.accept()
    if not camera_service.is_running:
        camera_service.start(source=0)

    max_in_flight = 2
    credits = max_in_flight
    ack_event = asyncio.Event()
    ack_event.set()
    client_uses_ack = False

    async def recv_loop():
        nonlocal client_uses_ack, credits
        try:
            while True:
                msg = await websocket.receive_text()
                if msg in ("ack", "next"):
                    client_uses_ack = True
                    credits = min(max_in_flight, credits + 1)
                    ack_event.set()
        except Exception:
            pass

    recv_task = asyncio.create_task(recv_loop())
    last_sent_jpeg = None

    try:
        while not recv_task.done():
            if client_uses_ack and credits <= 0:
                ack_event.clear()
                try:
                    await asyncio.wait_for(ack_event.wait(), timeout=0.5)
                except asyncio.TimeoutError:
                    credits = 1

            jpeg = camera_service.latest_jpeg if overlay else camera_service.latest_raw_jpeg
            if jpeg and jpeg is not last_sent_jpeg:
                if client_uses_ack:
                    credits = max(0, credits - 1)
                await websocket.send_bytes(jpeg)
                last_sent_jpeg = jpeg
                if not client_uses_ack:
                    await asyncio.sleep(0.033)
            else:
                await asyncio.sleep(0.005)
    except (WebSocketDisconnect, ConnectionResetError):
        pass
    except Exception as e:
        print(f"⚠️ [WS FACE CAM ERROR]: {e}")
    finally:
        if not recv_task.done():
            recv_task.cancel()


@app.get("/api/v1/camera/status")
async def get_camera_status():
    """Lấy trạng thái hoạt động của camera và chỉ số FPS."""
    return camera_service.get_status()


@app.get("/api/v1/camera/latest")
async def get_camera_latest_telemetry():
    """Lấy kết quả nhận diện khuôn mặt, chống gian lận và đồng phục mới nhất."""
    return camera_service.get_latest_result()


@app.get("/api/v1/camera/snapshot")
async def get_camera_snapshot(overlay: bool = Query(True, description="Kèm khung vẽ AI")):
    """Chụp 1 khung hình tĩnh chất lượng cao từ camera."""
    if not camera_service.is_running:
        camera_service.start(source=0)

    jpeg_bytes = camera_service.get_snapshot(overlay=overlay)
    if jpeg_bytes is None:
        raise HTTPException(503, "Camera đang khởi tạo hoặc chưa có dữ liệu hình ảnh.")

    return Response(content=jpeg_bytes, media_type="image/jpeg")


@app.post("/api/v1/camera/start")
async def start_camera_stream(req: CameraStartRequest):
    """Khởi động luồng camera với nguồn chỉ định (Webcam 0, 1 hoặc link RTSP)."""
    try:
        ok = camera_service.start(source=req.source, weekday_override=req.weekday_override)
    except ValueError as ve:
        raise HTTPException(400, str(ve))
    if not ok:
        raise HTTPException(400, f"Không thể mở nguồn camera: {camera_service.error_message}")

    return {
        "status": "success",
        "message": f"Đã kết nối nguồn camera: {req.source}",
        "source": req.source,
        "weekday_override": req.weekday_override
    }


@app.post("/api/v1/camera/stop")
async def stop_camera_stream():
    """Dừng luồng camera và giải phóng thiết bị phần cứng."""
    camera_service.stop()
    return {
        "status": "success",
        "message": "Đã dừng và giải phóng luồng camera thành công."
    }


def decode_image_base64(b64_str: str) -> np.ndarray:
    if "," in b64_str:
        b64_str = b64_str.split(",", 1)[1]
    if len(b64_str) > int(MAX_IMAGE_BYTES * 1.4):
        raise HTTPException(413, "Kích thước ảnh vượt quá giới hạn 10MB.")
    try:
        img_bytes = base64.b64decode(b64_str)
    except Exception:
        raise HTTPException(400, "Dữ liệu Base64 không hợp lệ.")
    if len(img_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Kích thước ảnh vượt quá giới hạn 10MB.")
    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Không thể giải mã dữ liệu ảnh Base64.")
    return img


@app.get("/api/v1/health")
async def health_check():
    return {
        "status": "online",
        "registered_faces": len(pipeline.face_engine.known_ids),
        "anti_spoof_mode": pipeline.anti_spoof.backend_mode if pipeline.anti_spoof else "DISABLED"
    }


@app.get("/api/v1/faces")
async def list_faces():
    return {
        "total": len(pipeline.face_engine.known_ids),
        "students": [
            {"id": sid, "name": name}
            for sid, name in zip(pipeline.face_engine.known_ids, pipeline.face_engine.known_names)
        ]
    }


@app.post("/api/v1/analyze")
async def analyze_image_base64(req: Base64AnalyzeRequest):
    """Phân tích toàn diện: Nhận diện khuôn mặt + Chống giả mạo + Đồng phục qua Base64."""
    img = decode_image_base64(req.image_base64)
    res = await asyncio.to_thread(
        pipeline.process_frame,
        img,
        weekday_override=req.weekday_override,
        use_temporal_tracking=False,
    )
    return res


@app.post("/api/v1/analyze-upload")
async def analyze_image_file(
    file: UploadFile = File(...),
    weekday_override: Optional[int] = Form(None)
):
    """Phân tích toàn diện qua tải file ảnh trực tiếp (multipart/form-data)."""
    contents = await file.read(MAX_IMAGE_BYTES + 1)
    if len(contents) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Tệp ảnh vượt quá giới hạn dung lượng cho phép.")
    arr = np.frombuffer(contents, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Tệp tải lên không phải ảnh hợp lệ.")
    res = await asyncio.to_thread(
        pipeline.process_frame,
        img,
        weekday_override=weekday_override,
        use_temporal_tracking=False,
    )
    return res


@app.post("/api/v1/faces/reload")
async def reload_faces():
    """Tải lại toàn bộ khuôn mặt trong thư mục và làm mới bộ nhớ cache."""
    pipeline.face_engine.load_known_faces(force_reload=True)
    return {
        "status": "success",
        "message": f"Đã làm mới {len(pipeline.face_engine.known_ids)} khuôn mặt từ thư mục.",
        "total_faces": len(pipeline.face_engine.known_ids)
    }


@app.post("/api/v1/faces/enroll")
async def enroll_face(
    student_id: str = Form(...),
    student_name: str = Form(...),
    suffix: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    file_thang: Optional[UploadFile] = File(None),
    file_nghieng_trai: Optional[UploadFile] = File(None),
    file_nghieng_phai: Optional[UploadFile] = File(None)
):
    """
    Đăng ký khuôn mặt mới vào hệ sinh thái.
    Hỗ trợ 2 chế độ:
    1. Chuẩn eKYC 3 góc (file_thang, file_nghieng_trai, file_nghieng_phai) -> lưu tương ứng hậu tố _thang, _nghieng_trai, _nghieng_phai
    2. Chế độ đơn ảnh (file kèm suffix tuỳ chọn)
    """
    sid = student_id.strip()
    sname = student_name.strip()

    # 1. Chế độ eKYC 3 góc (Thẳng, Nghiêng Trái, Nghiêng Phải)
    if file_thang and file_nghieng_trai and file_nghieng_phai:
        c_thang = await file_thang.read()
        c_trai = await file_nghieng_trai.read()
        c_phai = await file_nghieng_phai.read()

        img_thang = cv2.imdecode(np.frombuffer(c_thang, dtype=np.uint8), cv2.IMREAD_COLOR)
        img_trai = cv2.imdecode(np.frombuffer(c_trai, dtype=np.uint8), cv2.IMREAD_COLOR)
        img_phai = cv2.imdecode(np.frombuffer(c_phai, dtype=np.uint8), cv2.IMREAD_COLOR)

        if img_thang is None or img_trai is None or img_phai is None:
            raise HTTPException(400, "Một trong các tệp ảnh 3 góc không hợp lệ.")

        res = pipeline.face_engine.register_faces_3_angles(
            student_id=sid,
            student_name=sname,
            img_thang=img_thang,
            img_nghieng_trai=img_trai,
            img_nghieng_phai=img_phai,
            save_disk=True
        )

        if not res.get("success"):
            raise HTTPException(422, res.get("error", "Lỗi nhận diện khuôn mặt khi đăng ký 3 góc."))

        return {
            "status": "success",
            "mode": "3_angles_ekyc",
            "message": res["message"],
            "total_faces": res["total_faces"]
        }

    # 2. Chế độ đơn ảnh
    target_file = file or file_thang
    if target_file is None:
        raise HTTPException(400, "Vui lòng cung cấp ảnh khuôn mặt (đơn lẻ hoặc 3 góc eKYC).")

    contents = await target_file.read()
    arr = np.frombuffer(contents, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Tệp ảnh không hợp lệ.")

    ok = pipeline.face_engine.register_face(sid, sname, img, save_disk=True, suffix=suffix or "thang")
    if not ok:
        raise HTTPException(422, "Không tìm thấy khuôn mặt rõ nét trong ảnh cung cấp.")

    return {
        "status": "success",
        "mode": "single_angle",
        "message": f"Đã đăng ký thành công FaceID cho {sname} ({sid})",
        "total_faces": len(pipeline.face_engine.known_ids)
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 4. DEDICATED FULL-BODY & UNIFORM INSPECTION API (MODULE PHÂN BIỆT ĐỒNG PHỤC)
# ═══════════════════════════════════════════════════════════════════════════════

@app.post("/api/v1/uniform/inspect", tags=["Full-Body Uniform Inspection"])
async def inspect_uniform_base64(req: UniformInspectRequest):
    """
    API Riêng: Quét toàn bộ người & phân tích trang phục đồng phục chi tiết qua Base64.
    - Phát hiện vóc dáng người toàn diện (HOG Person Detector + Face estimation)
    - Phân tích màu sắc áo và quần trong không gian màu HSV
    - Đánh giá đúng/sai đồng phục theo quy định
    - Trả về kết quả và ảnh đã vẽ khung (annotated HUD)
    """
    t0 = time.time()
    img = decode_image_base64(req.image_base64)

    def _run_inspect():
        # 1. Phát hiện khuôn mặt + kiểm tra chống giả mạo (liveness) cho từng khuôn mặt
        faces = pipeline.face_engine.recognize(img)
        for f in faces:
            loc = f.get("location")
            if pipeline.anti_spoof is not None and loc is not None:
                f["liveness"] = pipeline.anti_spoof.check_liveness(img, loc, track_id=None)
            else:
                f["liveness"] = {"is_real": True, "status": "SKIPPED", "confidence": 1.0}
        first_loc = faces[0]["location"] if faces else None

        # 2. Quét toàn thân và kiểm tra đồng phục
        uniform_res = pipeline.uniform_checker.check_uniform(
            img,
            face_location=first_loc,
            weekday_override=req.weekday
        )

        annotated_b64 = None
        if req.return_annotated:
            annotated_img = pipeline.uniform_checker.draw_uniform_hud(img, uniform_res)
            for f in faces:
                top, right, bottom, left = f["location"]
                is_real_face = f.get("liveness", {}).get("is_real", True)
                box_color = (255, 255, 0) if is_real_face else (0, 0, 255)
                label = f.get("name", "Face") if is_real_face else f"SPOOF ({f.get('liveness', {}).get('status', 'FAKE')})"
                cv2.rectangle(annotated_img, (left, top), (right, bottom), box_color, 2)
                cv2.putText(annotated_img, label, (left, max(15, top - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, box_color, 1, cv2.LINE_AA)
            _, buf = cv2.imencode(".jpg", annotated_img, [cv2.IMWRITE_JPEG_QUALITY, 85])
            annotated_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("utf-8")
        return faces, uniform_res, annotated_b64

    faces, uniform_res, annotated_b64 = await asyncio.to_thread(_run_inspect)
    dt = round((time.time() - t0) * 1000, 1)

    return {
        "status": "success",
        "process_time_ms": dt,
        "person_detected": uniform_res.get("person_detected", False),
        "faces_detected": len(faces),
        "faces": faces,
        "uniform": uniform_res,
        "annotated_image_base64": annotated_b64
    }


@app.post("/api/v1/uniform/inspect-upload", tags=["Full-Body Uniform Inspection"])
async def inspect_uniform_upload(
    file: UploadFile = File(...),
    weekday: Optional[int] = Form(-1),
    return_annotated: bool = Form(True)
):
    """
    API Riêng: Quét toàn bộ người & kiểm tra đồng phục bằng file ảnh tải lên.
    """
    contents = await file.read(MAX_IMAGE_BYTES + 1)
    if len(contents) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Tệp ảnh vượt quá giới hạn dung lượng cho phép.")
    arr = np.frombuffer(contents, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Tệp tải lên không phải ảnh hợp lệ.")

    t0 = time.time()

    def _run_upload_inspect():
        faces = pipeline.face_engine.recognize(img)
        for f in faces:
            loc = f.get("location")
            if pipeline.anti_spoof is not None and loc is not None:
                f["liveness"] = pipeline.anti_spoof.check_liveness(img, loc, track_id=None)
            else:
                f["liveness"] = {"is_real": True, "status": "SKIPPED", "confidence": 1.0}
        first_loc = faces[0]["location"] if faces else None
        uniform_res = pipeline.uniform_checker.check_uniform(
            img,
            face_location=first_loc,
            weekday_override=weekday
        )
        return faces, uniform_res

    faces, uniform_res = await asyncio.to_thread(_run_upload_inspect)

    annotated_b64 = None
    if return_annotated:
        annotated_img = pipeline.uniform_checker.draw_uniform_hud(img, uniform_res)
        for f in faces:
            top, right, bottom, left = f["location"]
            cv2.rectangle(annotated_img, (left, top), (right, bottom), (255, 255, 0), 2)
            cv2.putText(annotated_img, f"{f.get('name', 'Face')}", (left, max(15, top - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 0), 1, cv2.LINE_AA)
        _, buf = cv2.imencode(".jpg", annotated_img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        annotated_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("utf-8")

    dt = round((time.time() - t0) * 1000, 1)

    return {
        "status": "success",
        "process_time_ms": dt,
        "person_detected": uniform_res.get("person_detected", False),
        "faces_detected": len(faces),
        "faces": faces,
        "uniform": uniform_res,
        "annotated_image_base64": annotated_b64
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
