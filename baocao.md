# BÁO CÁO TỔNG HỢP THUẬT TOÁN & CÔNG NGHỆ TOÀN DỰ ÁN

Báo cáo này tổng hợp chi tiết toàn bộ thuật toán, mô hình AI/ML, ngưỡng xử lý, thư viện và cơ chế vận hành đang được sử dụng trong từng phân hệ của dự án (kiểm tra trực tiếp từ mã nguồn).

---

## 1. Kiến trúc tổng thể các phân hệ

| Phân hệ | Thư mục / Thành phần | Công nghệ lõi | Vai trò |
| :--- | :--- | :--- | :--- |
| **Backend & AI Orchestrator** | `app/` | FastAPI, Google GenAI SDK, FastMCP, APScheduler, Supabase | API trung tâm (port `8443`), AI Agent, MCP, Watcher, Newsfeed, Office Agent |
| **Face & Uniform Vision Engine** | `standalone_ai_engine/` | OpenCV DNN (YuNet, SFace, MiniFASNetV2), HOG+SVM, HSV | Nhận diện khuôn mặt, chống giả mạo, kiểm tra bảo hộ (port `8001`) |
| **Action Vision Engine** | `action_vision_api/` | MediaPipe PoseLandmarker, FSM, Gemini VLM | Giám sát hành vi chăm sóc/cho ăn/tưới cây qua camera (port `8002`) |
| **Disease Diagnosis RAG** | `disease_diagnosis_rag/` | LangChain, Gemini Embedding 2, Pinecone, Gemini Flash | Chẩn đoán sâu bệnh đa phương thức ảnh + văn bản (port `8000`) |
| **Web Dashboard** | `frontend/` | Next.js 14, React 18, Tailwind, Three.js, Chart.js, jsQR | Giao diện quản trị chính & bảng tin realtime |
| **PWA iOS** | `pwa-ios/` | Next.js 14, Tailwind, SVG Chart, jsQR, Service Worker | Giao diện tối ưu cho thiết bị di động iOS (port `3001`) |
| **Android Native App** | `android/` | Kotlin, Jetpack Compose, CameraX, ZXing, OkHttp, Retrofit | Ứng dụng di động Android bản địa |
| **Database & Auth** | `schema.sql` (Supabase) | PostgreSQL, Supabase Auth, RLS, Realtime, RPC | Lưu trữ 27 bảng, xác thực & cô lập dữ liệu đa người dùng |

---

## 2. Phân hệ Computer Vision — Chấm công & Bảo hộ (`standalone_ai_engine/`)

### 2.1. Phát hiện khuôn mặt (Face Detection)
- **Thuật toán / Mô hình:** **YuNet** (`assets/models/face_detection_yunet_2023mar.onnx`), chạy trên CPU thông qua `cv2.FaceDetectorYN.create` (`standalone_ai_engine/face_engine.py`, lớp `FaceEngine`).
- **Tham số chính:**
  - `input_size` tự động cập nhật theo kích thước khung hình `(w, h)`.
  - `score_threshold = 0.65`, `nms_threshold = 0.30`, `top_k = 5000`, `min_face_size = 18` px.
  - Đầu ra: Bounding box và 5 điểm mốc khuôn mặt (`face[4:14]`: 2 mắt, mũi, 2 khóe miệng).

### 2.2. Trích xuất đặc trưng & Nhận diện khuôn mặt (Face Recognition)
- **Thuật toán / Mô hình:** **SFace** (`assets/models/face_recognition_sface_2021dec.onnx`), chạy qua `cv2.FaceRecognizerSF.create` (`FaceEngine`).
- **Quy trình:**
  1. Căn chỉnh khuôn mặt (`alignCrop`) dựa trên 5 landmarks từ YuNet.
  2. Trích xuất vector đặc trưng **128 chiều (128-D)** và chuẩn hóa **L2** (`norm > 1e-6`).
  3. Đăng ký 3 góc eKYC (`thang`, `nghieng_trai`, `nghieng_phai`), ảnh đầu vào được thu nhỏ tối đa `max_dim = 1280` px (`cv2.INTER_AREA`).
  4. **So khớp & Bộ nhớ đệm:** Lưu toàn bộ vector vào `assets/embeddings_cache.npz`. Khi nhận diện, tính **Cosine Similarity** bằng tích vô hướng ma trận NumPy (`np.dot(embeddings_matrix, probe)` — brute-force chính xác, không dùng FAISS/InsightFace).
- **Ngưỡng quyết định (`recognize`):**
  - `cosine_threshold = 0.42`, `margin_threshold = 0.08`.
  - Chấp nhận danh tính (`status = "ok"`) khi: `top1_sim >= 0.42` **VÀ** (`top1_sim >= max(0.54, cosine_threshold + 0.12)` **HOẶC** chỉ có 1 danh tính **HOẶC** khoảng cách với người đứng thứ 2 `top1_sim - top2_sim >= 0.08`).

### 2.3. Chống giả mạo khuôn mặt (Face Anti-Spoofing / Liveness)
- **Mô hình chính:** **MiniFASNetV2** (`assets/models/2.7_80x80_MiniFASNetV2.onnx`) chạy qua `cv2.dnn.readNetFromONNX` (`standalone_ai_engine/anti_spoofing.py`, lớp `AntiSpoofingDetector`).
  - Cắt vùng mặt mở rộng theo tỷ lệ `scale = 2.7`, resize về `80x80`, chuẩn hóa blob và tính **Softmax** trên 3 lớp `[p_paper, p_real, p_screen]`.
  - Hợp lệ (`is_real = True`) khi `p_real >= 0.60`; ngược lại phân loại `SCREEN` hoặc `PAPER`.
- **Thuật toán Heuristic dự phòng (`_infer_heuristic`):** Kích hoạt khi ONNX lỗi/không tải được:
  - Độ nét: Phương sai **Laplacian** (`cv2.Laplacian(gray, cv2.CV_64F).var() < 28.0`) → nghi ngờ `PAPER`.
  - Tần số không gian: Trung bình phổ biên độ log **2D FFT** (`hf_mean < 4.0`) → nghi ngờ `PAPER`.
  - Chói màn hình & màu da: Tỷ lệ pixel sáng chói HSV (`V >= 250`, `glare_ratio > 0.15`) hoặc tỷ lệ da YCrCb (`Cr ∈ [133, 173]`, `Cb ∈ [77, 127]`, `skin_ratio < 0.10`) → nghi ngờ `SCREEN`.
- **Làm mượt theo thời gian (`check_liveness`):** Dùng hàng đợi trượt `deque(maxlen=16)` theo `track_id`. Khi đủ `>= 8` khung hình, nếu tỷ lệ phiếu giả mạo `spoof_count / len(hist) >= 0.75` thì kết luận giả mạo.

### 2.4. Phát hiện người & Kiểm tra bảo hộ (Person, Uniform & Mask)
- **Phát hiện người (`standalone_ai_engine/person_detector.py`, `PersonDetector`):**
  - **HOG + Linear SVM** (`cv2.HOGDescriptor` + `cv2.HOGDescriptor_getDefaultPeopleDetector()`), `DETECT_SCALE = 0.65`, `winStride = (8, 8)`, `scale = 1.06`, `hitThreshold = 0.1`, kết hợp **Fast Non-Maximum Suppression** (`non_max_suppression_fast`, `NMS_OVERLAP_THRESH = 0.60`).
  - Lọc tỷ lệ cơ thể (`bh >= bw * 1.1`, `bh >= 60` px) và kiểm tra toàn thân (`is_full_body = bh >= bw * 1.35`).
  - **2 tầng Fallback:** (1) Ước lượng khung thân từ kích thước mặt (`bw = fw * 2.8`, `bh_expected = fh * 6.5`); (2) Vùng trung tâm khung hình (`0.15w, 0.05h, 0.70w, 0.90h`).
- **Phân tích màu đồng phục (`uniform_color_analyzer.py` & `uniform_checker.py`):**
  - Làm mờ Gaussian `(5, 5)` và chuyển sang không gian màu **HSV** trên vùng áo (`12%–50%` chiều cao thân) và quần (`52%–90%`).
  - Ngưỡng màu: Áo trắng (`S <= 70, V >= 145`, `>= 42%`), Áo xanh (`H ∈ [85, 138], S >= 40, V >= 35`, `>= 38%`), Quần tối màu (`V <= 115`, `>= 40%`).
- **Phát hiện khẩu trang (`UniformChecker.detect_mask`):**
  - Cắt nửa dưới khuôn mặt (`0.42*h → h`), phân tích tỷ lệ HSV của màu da, xanh y tế (`H ∈ [75, 135]`, `>= 25%`), trắng (`S <= 35, V >= 145`, `>= 32%` và da `< 35%`), đen (`V <= 55`, `>= 30%` và da `< 25%`), hoặc che kín mặt (da `< 20%`).
  - Quy tắc chuẩn nông trại (`weekday in (-1, 10)`): bắt buộc đủ toàn thân + đeo khẩu trang + áo xanh/trắng + quần tối màu.
  - Hỗ trợ tùy chọn mô hình TFLite (`uniform_model_v2.tflite`, input `224x224`, ngưỡng `>= 0.55`) cho chế độ đồng phục thứ Hai (`weekday == 0`).

---

## 3. Phân hệ Action Vision — Giám sát hành vi (`action_vision_api/`)

- **Ước lượng tư thế (`vision_tracker.py`):**
  - **Chính:** `mediapipe.tasks.python.vision.PoseLandmarker` dùng mô hình `pose_landmarker_lite.task` (~5.78 MB, float16), `min_pose_detection_confidence = 0.5`, `min_tracking_confidence = 0.5`.
  - **Dự phòng:** `mp.solutions.pose.Pose` (`model_complexity = 1`).
  - Resize khung hình về `max_width = 640`, trích xuất 13 khớp chính (mũi, vai, khuỷu tay, cổ tay, hông, gối, cổ chân).
- **Máy trạng thái hữu hạn & Hình học tư thế (`VisionFSMTracker`, `calculate_angle_3points`):**
  - 5 trạng thái: `IDLE` → `SUSPENDED` → `RESUMED` → `TRIGGERED` → `COOLDOWN`.
  - **Chống che khuất (Occlusion):** Nếu độ tin cậy khớp hông `hip_vis < 0.4` → `SUSPENDED`; chỉ chuyển `RESUMED` khi `hip_vis > 0.7` và `wrist_vis > 0.7`.
  - **Hình học cúi & thao tác tay:**
    - Góc thân `torso_angle` (tích vô hướng 3 điểm Vai–Hông–Gối) `< 120.0°` hoặc độ hạ đầu `head_drop < 0.15`.
    - Tầm với cổ tay `wrist_reach > 0.25`.
  - **Golden Trigger & Debounce:** Chỉ kích hoạt **1 lần mỗi phiên người xuất hiện** (`has_sent_in_session`), reset khi vắng người quá `1.0s`, thời gian chờ `cooldown_sec = 15.0s` (trên tracker) và `cooldown_seconds = 7200s` (trên API backend cho nguồn `AUTO`).
- **Xác thực ngữ cảnh bằng Cloud VLM (`analyze_action_with_gemini`):**
  - Chạy bất đồng bộ ở background thread, gửi khung hình sang **Gemini** (`GEMINI_MODEL`, mặc định `gemini-3.5-flash-lite`) ép kiểu JSON để phân loại hành động thành `WATERING`, `FERTILIZING`, `FEEDING`, hoặc `UNKNOWN` kèm lý do tiếng Việt, rồi ghi vào bảng `action_logs`.

---

## 4. Phân hệ Chẩn đoán Bệnh & RAG (`disease_diagnosis_rag/` & `app/services/rag_service.py`)

- **Vector Embedding:** `CustomGeminiEmbeddings` sử dụng `google.generativeai.embed_content` với mô hình **`models/gemini-embedding-2`**, số chiều **`1024`** (`task_type="retrieval_document"` khi nạp và `"retrieval_query"` khi truy vấn). Dự phòng trả về vector `0` nếu thiếu cấu hình.
- **Vector Store:** **Pinecone** (`langchain_pinecone.PineconeVectorStore`, index `smart-farm-knowledge-base`), truy vấn tương đồng top-`k = 3` (`similarity_search(query, k=3)`).
- **Agentic Multimodal RAG:**
  - Trong `disease_diagnosis_rag/`: dùng **LangChain** (`create_agent` + `ChatGoogleGenerativeAI`, model `gemini-3-flash-preview`, `temperature = 0.2`) kết hợp tool `retrieve_context` và `JsonOutputParser`.
  - Trong `app/services/rag_service.py` (`FarmRAGService`): dùng `google-genai` (`gemini-2.0-flash`, `response_mime_type = "application/json"`) nhận đồng thời ảnh + câu hỏi + ngữ cảnh truy xuất từ Pinecone.
- **Fallback Knowledge Base nội bộ (`BUILTIN_KNOWLEDGE_DOCS`):**
  - Chứa 7 phác đồ chuẩn (Tai xanh PRRS, Dịch tả heo châu Phi ASF, Tiêu chảy cấp PED, Lở mồm long móng FMD, Đạo ôn lúa, Sương mai cà chua/khoai tây, Rầy nâu).
  - **Thuật toán chấm điểm từ khóa có trọng số:** `+7` nếu khớp tên bệnh, `+5` cho mỗi từ khóa khớp trong `keywords[]`, `+3` nếu khớp loài, `+1` cho mỗi từ dài `> 3` ký tự khớp nội dung; sắp xếp giảm dần theo điểm.

---

## 5. Phân hệ AI Agent, MCP & Tự động hóa Backend (`app/`)

### 5.1. AI Agent & Giao thức MCP
- **LLM chính:** `gemini-2.0-flash` (`google-genai` SDK, `temperature = 0.2`), tích hợp Automatic Function Calling với **22 MCP Tools** và **9 MCP Resources** xây dựng trên `FastMCP` (`SmartManagerMCP` trong `app/mcp/mcp_server.py`).
- **Quản lý ngữ cảnh & Cache:**
  - Prompt hệ thống (`get_system_prompt_with_mcp_context`) nhúng 7 MCP resources theo đúng `user_id`, whitelist `pen_id`, 6 tin nhắn lịch sử gần nhất (`history[-6:]`) và quy tắc chống Prompt Injection (coi nội dung web search là dữ liệu không tin cậy).
  - Cache ngữ cảnh trong bộ nhớ (`_mcp_ctx_cache`) với **TTL = 30 giây**, khóa theo `user_id::pen_id` để tránh rò rỉ chéo giữa các user.
- **Rule Engine dự phòng (`_fallback_intent_engine` trong `app/services/agent_service.py`):**
  - Bộ định tuyến **16 nhánh `if/elif` bằng từ khóa + Regex** tiếng Việt khi Gemini không khả dụng (chuyển chuồng, bật/tắt thiết bị IoT, ghi nhật ký cho ăn, kiểm tra chuồng, cập nhật bệnh vật nuôi, nhập/xuất kho, trồng/chăm sóc cây, thêm vật nuôi hàng loạt, chấm công, tìm kiếm web/giá).

### 5.2. Tìm kiếm Web & Phân tích giá (`app/services/google_search_service.py`)
- **Tìm kiếm chính:** **Tavily Search** (`TavilyClient.search`, `search_depth="basic"`, `timeout=15s`).
- **Dự phòng:** Gemini **Google Search Grounding** (`types.Tool(google_search=types.GoogleSearch())`, `temperature=0.1`).
- **Trích xuất giá (`_extract_vnd_prices`):** Regex bắt các định dạng tiền tệ Việt Nam (`đ`, `vnđ`, `vnd`, `đồng`, `ngàn`, `nghìn`, `k`, `triệu`), tính thống kê `min`, `max`, `avg` nếu không phân tích được bằng Gemini.

### 5.3. Tự động hóa nền & Lập lịch
- **Env Watcher Loop (`app/background/watcher.py`, chu kỳ 15 giây):**
  - Chống trùng lặp log theo từng chuồng (`_last_processed_log_by_pen`).
  - Ngưỡng cảnh báo & tự động điều khiển thiết bị:
    - Biến động đột ngột: `DELTA_TEMP_THRESHOLD = 3.0°C`, `DELTA_HUM_THRESHOLD = 15.0%`.
    - Vượt ngưỡng: `MAX_TEMPERATURE = 35.0°C` hoặc `MAX_SMELL_LEVEL = 10.0` → bật `quạt`; `MIN_TEMPERATURE = 15.0°C` → bật `đèn sưởi`; `MIN_HUMIDITY = 40.0%` → bật `phun sương`.
  - **Quét chủ động (Proactive Sweep):** Chạy mỗi 8 chu kỳ (~120s), kiểm tra tồn kho thấp (`LOW_STOCK`), vật nuôi bệnh (`HEALTH_ALERT`), cây sắp thu hoạch trong 3 ngày (`HARVEST_READY`), đồng bộ bảng tin và đẩy WebSocket.
- **APScheduler (`app/background/scheduler.py`):**
  - `07:00` hàng ngày: `run_morning_briefing` (tổng hợp lịch trình, tồn kho, sức khỏe, thu hoạch trong 7 ngày, điểm danh nhân sự → sinh bản tin Gemini).
  - `21:00` hàng ngày: `run_end_of_day_office_summary` (`app/background/office_agent.py`).
- **Office Agent (`app/background/office_agent.py`):**
  - Tổng hợp 9 nguồn dữ liệu theo múi giờ `UTC+7`, thay thế idempotent các bản ghi tự động trong ngày.
  - **Máy trạng thái tính công nhân sự:** Nhóm `staff_attendance` theo `staff_id`; có `check_out` → `"Đủ công • Đã cộng tiền"` (cộng `daily_wage`, mặc định `300,000đ`), chưa `check_out` → `"Đang trong ca"` (`0đ`).
- **Xếp hạng Newsfeed (`app/background/newsfeed_service.py`):**
  - Gộp cảnh báo, tồn kho, vật nuôi bệnh, thu hoạch (trong 5 ngày), lịch trình hôm nay; kiểm tra trạng thái thiết bị để gắn nút hành động nhanh (`quick_api`) và sắp xếp theo độ ưu tiên `critical (0) > warning (1) > info (2)`.
- **Live Camera Auto-Checkin (`app/main.py`):** Yêu cầu `confidence >= 0.55`, `liveness.is_real == True`, xác minh quyền sở hữu `staff` theo `user_id` và áp dụng **cooldown 12 giây** mỗi nhân viên.

---

## 6. Phân hệ Frontend Web, PWA iOS & Android

| Tính năng | Web Frontend (`frontend/`) | PWA iOS (`pwa-ios/`) | Android Native (`android/`) |
| :--- | :--- | :--- | :--- |
| **Đồ họa / Biểu đồ** | **Three.js** WebGL (650 cây `InstancedMesh` + vertex shader gió, camera 3 chặng theo cuộn), **Chart.js** | **SVG Path** tự vẽ (`IosEnvChart`, 16 điểm gần nhất) | **Jetpack Compose `Canvas`** (`LiveTrendCanvas`) |
| **Quét & Tạo QR** | **jsQR** + `getUserMedia` / tạo QR qua `api.qrserver.com` | **jsQR** + `getUserMedia` / tạo QR qua `api.qrserver.com` | **CameraX** (`ImageAnalysis` YUV) + **ZXing** (`MultiFormatReader` & `QRCodeWriter`) |
| **Stream Video** | WebSocket `blob` → `createImageBitmap` → `<canvas>` (1-slot drop frame + `'ack'`) | WebSocket `blob` → `createImageBitmap` → `<canvas>` (1-slot drop frame + `'ack'`) | OkHttp WebSocket → `Channel.CONFLATED` → `BitmapFactory` tái sử dụng `inBitmap` (`RGB_565`) + `'ack'` |
| **Realtime & Polling** | WebSocket `/ws` + **Supabase Realtime** (`postgres_changes`) + SSE `/api/chat/stream` + Poll (`2s` DB, `10s` feed, `700ms` action, `180ms` face) | WebSocket `/ws` + SSE `/api/chat/stream` + Poll (`10s` feed, `900ms` action, `700ms` face) | OkHttp WebSocket (`20s` ping) + Retrofit `@Streaming` SSE + Poll (`3s/6s/15s` DB, `1.5s` action, `200ms` face) |
| **Chấm công 2 bước** | **FSM 3 trạng thái** (`step1_face` → `step2_uniform` → `completed`), Web Audio chime (`587→880Hz`), **2-hit debounce** đồng phục, đếm ngược `6s` | Chấm công thủ công + đăng ký FaceID 3 góc | Chấm công thủ công + đăng ký FaceID 3 góc (nén JPEG `inSampleSize` lũy thừa 2, max `1280px`, 88%) |
| **Tính lương & Xuất file** | Tính lương theo ngày công (`localStorage`), xuất `.xls` HTML-table có **chống Formula Injection** (`=`, `+`, `-`, `@`) | Xuất `.csv` (UTF-8 BOM) & `.xls` | Tính lương (`SharedPreferences`), xuất `.csv` (UTF-8 BOM) qua **Android SAF** |
| **Gộp log thao tác** | Gộp & khử trùng lặp `inventory_logs` + `localStorage` (`operation-logs.ts`) | Đọc trực tiếp từ API/Supabase | Đọc trực tiếp từ API/Supabase |

---

## 7. Cơ sở dữ liệu, Bảo mật & Cô lập đa người dùng (`schema.sql`, `app/db/`)

### 7.1. Cơ sở dữ liệu & Cơ chế Fallback 3 tầng
- **Cơ sở dữ liệu chính:** PostgreSQL trên Supabase gồm **27 bảng**, sequence `staff_id_seq` và hàm RPC `get_max_staff_numeric_id()`.
- **Tạo mã tự động:**
  - Nhân sự (`StaffRepository`): RPC `get_max_staff_numeric_id` → fallback truy vấn 1 dòng mới nhất → quét `_STAFF_FALLBACK` → tăng `+1`.
  - Vật nuôi (`AnimalsRepository.add_animals_batch`): tự sinh mã theo tiền tố loài (`BO-`, `GA-`, `DE-`, `VIT-`, `CUU-`, `HEO-`).
  - Kho (`InventoryRepository.adjust_quantity`): chặn xuất âm kho (`new_qty < 0` báo lỗi), tự tạo mặt hàng nếu nhập mới.
- **Fallback khi mất kết nối Supabase hoặc `user_id` không phải UUID:**
  - **SQLite cục bộ:** `chat_history_local.db` (`ChatHistoryRepository`), `farm_newsfeed_local.db` (`NewsfeedRepository`), `farm_office_local.db` (`OfficeRepository`).
  - **In-memory lists:** Cho các repository còn lại (`_PENS_FALLBACK`, `_STAFF_FALLBACK`, `_INVENTORY_FALLBACK`, v.v.).

### 7.2. Bảo mật & Cô lập dữ liệu (Multi-Tenant Isolation)
- **PostgreSQL RLS (`schema.sql`):**
  - **Cô lập nghiêm ngặt (`user_id = auth.uid()`):** `staff`, `staff_attendance`, `farm_hr_leaves`, `farm_hr_quotas`.
  - **Cô lập theo user + dữ liệu mẫu legacy (`user_id IS NULL OR user_id = auth.uid()`):** `pens`, `inventory`, `inventory_logs`, `usage_logs`, `chat_messages`, `farm_finances`, `farm_office_records`, `office`, `farm_automation_rules`, `farm_video_qrs`.
  - **Các bảng theo chuồng (`env_logs`, `devices`, `animals`, `crops`, ...):** Chính sách mở ở tầng DB, được cô lập gián tiếp qua danh sách `pen_id` thuộc sở hữu của user.
- **Backend Security (`app/main.py`, `app/mcp/mcp_server.py`):**
  - Middleware kiểm tra `API_AUTH_TOKEN` bằng so sánh hằng thời gian `hmac.compare_digest` (khi bật token) và gắn các Security Headers (`X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`).
  - Giới hạn kích thước: ảnh upload `<= 10 MB` (`MAX_UPLOAD_MB`), khung hình WebSocket `<= 64 KB`.
  - Cô lập MCP bằng `ContextVar` (`_ACTIVE_USER_ID`), kiểm tra quyền truy cập chuồng (`_check_pen_access`) và vật nuôi (`_is_animal_in_user_scope`) trước mọi thao tác.
  - Kiểm tra định dạng UUID (`_is_valid_uuid`) và chặn ghi đè `staff_id` của user khác (`_staff_id_owned_by_other`).
