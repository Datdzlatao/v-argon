# Báo cáo lỗi dự án Smart Farm (cập nhật 2026-12-09)

Quy ước: ✅ đã sửa và biên dịch/import được · ⏳ chưa sửa · 🚫 cố ý không đụng (`pwa-ios/` giữ nguyên theo yêu cầu).
Chưa có test tự động, nên "đã sửa" nghĩa là đã sửa mã và `compileall` + `import app.main` qua, chưa chạy thử trên dữ liệu thật.

## A. Lỗi logic nghiệp vụ

| # | Lỗi | Vị trí | Trạng thái |
|---|-----|--------|-----------|
| 1 | Chấm công vẫn ghi "present" khi AI báo ảnh giả (giấy/màn hình); cho chấm công không cần ảnh; tạo nhân sự "ma" | `app/main.py` `/api/staff/checkin` | ✅ |
| 2 | Đọc sai khóa `student_name` (engine trả `name`) | `app/main.py` | ✅ |
| 3 | `/api/staff/live-scan` ghi/broadcast trong lúc cooldown (sai thụt lề) | `app/main.py` | ✅ |
| 4 | `/api/staff/enroll` tạo nhân sự trước khi kiểm ảnh → để lại bản ghi mồ côi | `app/main.py`, `staff.py` (`delete_staff`) | ✅ |
| 5 | Múi giờ `+23:59` làm Postgres lỗi; "hôm nay" tính theo giờ máy chủ | `app/db/repositories/staff.py` | ✅ (dùng +07:00) |
| 6 | Lịch sử chat lấy 10 tin **cũ nhất**; ghi SQLite nhưng đọc Supabase trả `[]` (split-brain) | `chat_history.py` | ✅ |
| 7 | Staff/chấm công: cùng kiểu split-brain | `staff.py` | ✅ (gộp fallback khi Supabase rỗng) |
| 8 | Embedding lỗi trả vector 0 → làm hỏng Pinecone, chặn fallback KB nội bộ | `app/services/embeddings.py` | ✅ (raise, chuyển `google-genai`) |
| 9 | `toggle` luôn BẬT (API) hoặc luôn TẮT (MCP); bật nhầm thiết bị của chuồng khác | `devices.py`, `main.py`, `mcp_server.py` | ✅ |
| 10 | Nút xử lý nhanh bản tin gửi sai payload → HTTP 422 | `newsfeed_service.py` | ✅ |
| 11 | PWA gọi `/api/devices/control` với `{device_type,state}` và `/api/briefing/daily` | `schemas.py`, `main.py` | ✅ backend nhận cả hai kiểu, `pwa-ios` không sửa |
| 12 | Watcher báo trùng sau mỗi lần restart; tin nhắn dự phòng luôn nói "bật quạt"; không xóa key khi đã nhập kho | `watcher.py` | ✅ |
| 13 | Cron 21:00 (`user_id=None`) xóa báo cáo của mọi tài khoản; tổng hợp lẫn dữ liệu chéo user | `office.py`, `office_agent.py` | ✅ |
| 14 | Kho: cập nhật tồn kho không khóa (race), `location` bị bỏ | `inventory.py` | ✅ (khóa trong tiến trình; chưa atomic ở DB) |
| 15 | Anti-spoof: fail-open khi crop lỗi, vote 75% ngược, history dùng chung `"UNKNOWN"` | `anti_spoofing.py`, `standalone_runner.py` | ✅ |
| 16 | Engine AI không có lock (YuNet/SFace/MiniFASNet/TFLite) và nạp lại khuôn mặt tại chỗ | `face_engine.py`, `anti_spoofing.py`, `uniform_checker.py` | ✅ |
| 17 | Hàm `async` gọi thẳng hàm chặn (urllib, OpenCV, Gemini) | `main.py`, `api_server.py`, `face_service.py`, `agent_service.py`, `scheduler.py`, `office_agent.py` | ✅ một phần: còn Supabase/SQLite đồng bộ trong repository, `chat_stream`, `rag_service` |
| 18 | Multipart tự ghép, boundary cố định | `face_service.py` | ✅ (dùng `httpx`) |
| 19 | Giới hạn kích thước upload thiếu ở 6 endpoint | `main.py`, `api_server.py` | ✅ |
| 20 | MediaPipe `pose_detector` dùng chung nhiều luồng camera | `action_vision_api/vision_tracker.py` | ⏳ |
| 21 | Model Gemini mặc định `gemini-3.5-flash-lite` không có (log import vẫn in tên này) | `vision_tracker.py:36`, `.env` | ✅ (đổi mặc định sang `gemini-2.5-flash`; `.env` nếu đặt `GEMINI_MODEL` vẫn ghi đè) |
| 22 | `wrist_reach = abs(...)` → giơ tay lên cũng kích hoạt | `vision_tracker.py:615` | ✅ |
| 23 | Phiên camera không đóng khi client WS ngắt; `stop()` không join thread | `action_vision_api/main.py` | ✅ một phần: `stop()` đã join luồng, giới hạn cache placeholder, khóa `get_status`. Chưa tự đóng camera khi client ngắt (cần quyết định: tắt sẽ dừng luôn nhận diện hành vi tự động) |
| 24 | ESP32: sai cổng 8000, cảm biến lỗi (-1) vẫn báo SUCCESS, `note` chưa khởi tạo | `esp32_validation.ino` | ✅ (chưa nạp thử lên ESP32) |
| 25 | `schedules.py` `.ilike('%tên%')` cập nhật hàng loạt mọi lịch | `schedules.py:133` | ✅ |
| 26 | `ValueError` nghiệp vụ trả HTTP 500 kèm `str(e)` | `app/main.py` | ✅ 10 endpoint ghi dữ liệu trả 400 kèm thông báo (chưa phân biệt 404/409) |
| 27 | `inventory.name` UNIQUE toàn cục, bảng `'field'` không tồn tại trong RLS loop | `schema.sql` | ✅ `UNIQUE(user_id,name)` + index riêng cho dữ liệu mẫu; bỏ bảng `field`. Cần chạy lại `schema.sql` trên Supabase |
| 28 | `MCP_PORT=8001` trùng cổng Face AI | `app/config.py` | ✅ mặc định 8003; `.env` dòng 30 vẫn đặt 8001, bạn cần tự đổi |
| 29 | Android: lịch sử điểm danh/nhật ký kho không lọc `user_id`; ghi `quantity` thay vì `amount`; polling không dừng khi logout; leak CameraX | `android/...` | ✅ lọc `user_id` (điểm danh, nhật ký kho, Extended), ghi `amount`+`user_id`, polling/WS chỉ chạy khi đăng nhập và dừng khi đăng xuất, sửa leak CameraX, WS không tạo socket trùng + backoff, bỏ trust-all TLS, tắt log body ở bản release (chờ xác nhận build) |
| 30 | Web: cảnh báo cảm biến/điểm danh của user khác; polling 2 giây; `sw.js` lỗi offline | `frontend/...` | ✅ chặn cảnh báo/điểm danh của user khác, polling 2s→15s và dừng khi tab ẩn, `sw.js` luôn trả Response, chặn endpoint quick-action ngoài `/api/`, WS backoff, lọc crops theo khu vực của user |

## B. Lỗi bảo mật / vận hành (chưa sửa, cần quyết định của bạn)

1. Không có xác thực trên cổng 8000/8001/8002 nhưng `start.sh` đưa ra Internet qua Tailscale Funnel.
2. Backend dùng khóa Supabase `publishable` nên RLS chặn INSERT (gốc của split-brain). Cần `SUPABASE_SERVICE_ROLE_KEY`, việc này đòi hỏi bạn tạo khóa.
3. `camera_url`/`source` chưa chặn SSRF và mở webcam máy chủ (`source=0`).
4. Git đang theo dõi: `android/app/build/`, APK, `*.db`, `embeddings_cache.npz`, `frontend/.env.production`. `.gitignore` lại chặn `start.sh`, `build_apk.sh`.
5. Android tắt kiểm tra TLS và log toàn bộ body.
6. Không có `requirements.txt` gốc, không có `.env.example`; `npm run lint` chưa cấu hình ESLint nên bị treo hỏi.

## C. Lưu ý khi chạy thử
- Khi import `app.main`, file tracked `app/db/farm_office_local.db` bị sửa. Nên đưa `*.db` vào `.gitignore`.
- Chưa có test để chứng minh các sửa ở mục A hoạt động end-to-end. Cần chạy `scripts/verify_*.py` (đang hỏng do lệch schema, xem mục 29-30 của phase tiếp theo).
