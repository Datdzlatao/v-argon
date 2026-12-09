-- ====================================================================
-- SUPABASE POSTGRESQL MIGRATION & REPAIR SCRIPT (CHẠY TRÊN SUPABASE SQL EDITOR)
-- Sửa toàn bộ lỗi xung đột giữa database.sql cũ và hệ thống Smart Farm mới
-- Chạy script này an toàn (Idempotent - có thể chạy nhiều lần không lỗi)
-- ====================================================================

-- --------------------------------------------------------------------
-- 1. TẠO CÁC BẢNG NẾU CHƯA CÓ
-- --------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.pens (
    id TEXT NOT NULL PRIMARY KEY,
    name TEXT,
    user_id UUID DEFAULT auth.uid(),
    type TEXT DEFAULT 'livestock',
    scale TEXT DEFAULT 'large',
    camera_url TEXT,
    webcam_url TEXT DEFAULT '0',
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Hỗ trợ nâng cấp cột scale, camera_url và webcam_url nếu bảng pens đã tồn tại từ trước
ALTER TABLE IF EXISTS public.pens ADD COLUMN IF NOT EXISTS scale TEXT DEFAULT 'large';
ALTER TABLE IF EXISTS public.pens ADD COLUMN IF NOT EXISTS camera_url TEXT;
ALTER TABLE IF EXISTS public.pens ADD COLUMN IF NOT EXISTS webcam_url TEXT DEFAULT '0';

CREATE TABLE IF NOT EXISTS public.env_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    temperature DOUBLE PRECISION,
    humidity DOUBLE PRECISION,
    smell_level DOUBLE PRECISION DEFAULT 0.0,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.devices (
    id TEXT NOT NULL PRIMARY KEY,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE CASCADE,
    name TEXT,
    is_active BOOLEAN DEFAULT false,
    pin_number INTEGER,
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.animals (
    id TEXT NOT NULL PRIMARY KEY,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    species TEXT DEFAULT 'Heo',
    weight DOUBLE PRECISION DEFAULT 0.0,
    target_weight DOUBLE PRECISION DEFAULT 100.0,
    feeding_status TEXT DEFAULT 'Normal',
    status TEXT DEFAULT 'Khoe',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.health_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    animal_id TEXT REFERENCES public.animals(id) ON DELETE CASCADE,
    type TEXT DEFAULT 'Routine',
    title TEXT,
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);


CREATE TABLE IF NOT EXISTS public.weight_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    animal_id TEXT REFERENCES public.animals(id) ON DELETE CASCADE,
    weight DOUBLE PRECISION,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.feed_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    food_name TEXT,
    amount DOUBLE PRECISION,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.crops (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    quantity INTEGER DEFAULT 1,
    plant_date DATE DEFAULT CURRENT_DATE,
    harvest_date DATE,
    status TEXT DEFAULT 'Growing',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.crop_growth_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    crop_id BIGINT REFERENCES public.crops(id) ON DELETE CASCADE,
    size DOUBLE PRECISION,
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);


CREATE TABLE IF NOT EXISTS public.crop_care_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    crop_id BIGINT REFERENCES public.crops(id) ON DELETE CASCADE,
    type TEXT,
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);


CREATE TABLE IF NOT EXISTS public.inventory (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    name TEXT NOT NULL,
    category TEXT DEFAULT 'Feed',
    quantity DOUBLE PRECISION DEFAULT 0.0,
    unit TEXT DEFAULT 'kg',
    unit_price DOUBLE PRECISION DEFAULT 0.0,
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.inventory_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    item_name TEXT,
    action_type TEXT,
    amount DOUBLE PRECISION,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);


CREATE TABLE IF NOT EXISTS public.usage_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    item_name TEXT,
    amount DOUBLE PRECISION,
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);


-- Hai bảng quan trọng cho AI Agent (trước đây bị thiếu trong database.sql):
CREATE TABLE IF NOT EXISTS public.alerts (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    alert_type TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read BOOLEAN DEFAULT false,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.schedules (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    task_name TEXT NOT NULL,
    target_date DATE NOT NULL,
    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);


-- Bảng lưu lịch sử chat của từng người dùng & chuồng
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    sender TEXT NOT NULL CHECK (sender IN ('user', 'agent')),
    content TEXT NOT NULL,
    tool_calls JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Phân hệ Quản Lý Nhân Sự & Điểm Danh FaceID (Standalone AI Vision Engine)
CREATE SEQUENCE IF NOT EXISTS public.staff_id_seq START 1;

CREATE TABLE IF NOT EXISTS public.staff (
    id TEXT PRIMARY KEY DEFAULT nextval('public.staff_id_seq')::TEXT,
    user_id UUID DEFAULT auth.uid(),
    name TEXT NOT NULL,
    role TEXT DEFAULT 'Kỹ thuật viên',
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    phone TEXT,
    avatar_url TEXT,
    daily_wage BIGINT DEFAULT 300000,
    created_at TIMESTAMPTZ DEFAULT now()
);

ALTER TABLE IF EXISTS public.staff ADD COLUMN IF NOT EXISTS user_id UUID DEFAULT auth.uid();
ALTER TABLE IF EXISTS public.staff ADD COLUMN IF NOT EXISTS daily_wage BIGINT DEFAULT 300000;

CREATE OR REPLACE FUNCTION public.get_max_staff_numeric_id()
RETURNS BIGINT
LANGUAGE sql
STABLE
AS $$
    SELECT COALESCE(MAX(id::BIGINT), 0)
    FROM public.staff
    WHERE id ~ '^[0-9]+$';
$$;

CREATE TABLE IF NOT EXISTS public.staff_attendance (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    staff_id TEXT REFERENCES public.staff(id) ON DELETE CASCADE,
    staff_name TEXT NOT NULL,
    pen_id TEXT REFERENCES public.pens(id) ON DELETE SET NULL,
    status TEXT DEFAULT 'present',
    check_type TEXT DEFAULT 'check_in',
    confidence DOUBLE PRECISION DEFAULT 1.0,
    is_real BOOLEAN DEFAULT true,
    note TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

ALTER TABLE IF EXISTS public.staff_attendance ADD COLUMN IF NOT EXISTS user_id UUID DEFAULT auth.uid();

-- Phân hệ Quản Lý Chung (Thu Chi, NextFarm Office, Nhân Sự & Khoán, QR Video) theo từng tài khoản
CREATE TABLE IF NOT EXISTS public.farm_finances (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    type TEXT NOT NULL CHECK (type IN ('thu', 'chi')),
    title TEXT NOT NULL,
    amount BIGINT NOT NULL DEFAULT 0,
    debt_note TEXT DEFAULT '',
    record_date TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.farm_office_records (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    code TEXT NOT NULL,
    item TEXT NOT NULL,
    status TEXT DEFAULT 'Mới tạo',
    note TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Bảng NextFarm Office: Agent tổng hợp cuối ngày (Thu chi, Xuất nhập kho, Xuất chuồng, Thu hoạch) theo giờ trong cột timestampt
CREATE TABLE IF NOT EXISTS public.office (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    report_date DATE NOT NULL DEFAULT CURRENT_DATE,
    hour_slot TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'tong_ket',
    code TEXT NOT NULL DEFAULT '',
    item TEXT NOT NULL,
    quantity_or_amount DOUBLE PRECISION DEFAULT 0,
    unit TEXT DEFAULT '',
    status TEXT DEFAULT 'Đã tổng hợp',
    note TEXT DEFAULT '',
    source_table TEXT DEFAULT '',
    timestampt TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_office_report_date_timestampt
ON public.office (report_date DESC, timestampt DESC);

CREATE TABLE IF NOT EXISTS public.farm_automation_rules (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    name TEXT NOT NULL,
    condition TEXT NOT NULL,
    action TEXT NOT NULL,
    enabled BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.farm_hr_leaves (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    staff_name TEXT NOT NULL,
    reason TEXT NOT NULL,
    leave_date TEXT DEFAULT '',
    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.farm_hr_quotas (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    staff_name TEXT NOT NULL,
    task_title TEXT NOT NULL,
    completed_qty DOUBLE PRECISION DEFAULT 0,
    target_qty DOUBLE PRECISION DEFAULT 100,
    unit TEXT DEFAULT 'đơn vị',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.farm_video_qrs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID DEFAULT auth.uid(),
    product_name TEXT NOT NULL,
    lot_code TEXT NOT NULL,
    video_url TEXT NOT NULL,
    note TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

-- --------------------------------------------------------------------
-- 2. NÂNG CẤP VÀ SỬA CÁC CỘT BỊ THIẾU TRONG CÁC BẢNG HIỆN CÓ
-- --------------------------------------------------------------------

-- Bổ sung cột min_threshold & location cho bảng inventory nếu đã tồn tại từ trước
ALTER TABLE public.inventory ADD COLUMN IF NOT EXISTS min_threshold DOUBLE PRECISION DEFAULT 5.0;
ALTER TABLE public.inventory ADD COLUMN IF NOT EXISTS location TEXT DEFAULT 'Kho Chính';

-- Tên vật tư chỉ cần duy nhất TRONG từng tài khoản (UNIQUE(name) toàn cục khiến 2 user không thể cùng có 'Cám ...')
DO $$
BEGIN
    ALTER TABLE public.inventory DROP CONSTRAINT IF EXISTS inventory_name_key;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'inventory_user_name_key'
    ) THEN
        ALTER TABLE public.inventory ADD CONSTRAINT inventory_user_name_key UNIQUE (user_id, name);
    END IF;
EXCEPTION
    WHEN duplicate_table OR duplicate_object THEN
        NULL;
END $$;

-- Dữ liệu mẫu (user_id IS NULL): UNIQUE(user_id,name) không chặn NULL nên cần index riêng
CREATE UNIQUE INDEX IF NOT EXISTS inventory_seed_name_key ON public.inventory (name) WHERE user_id IS NULL;

-- Bổ sung cột smell_level cho bảng env_logs nếu chưa có
ALTER TABLE public.env_logs ADD COLUMN IF NOT EXISTS smell_level DOUBLE PRECISION DEFAULT 0.0;
ALTER TABLE public.env_logs ADD COLUMN IF NOT EXISTS pen_id TEXT;

-- --------------------------------------------------------------------
-- 3. MỞ RỘNG RLS POLICIES ĐỂ TRÁNH LỖI 42501 (PERMISSION DENIED)
-- --------------------------------------------------------------------

DO $$ 
DECLARE 
    tbl text;
    user_scoped_tables text[] := ARRAY[
        'pens', 'inventory', 'inventory_logs', 'usage_logs', 'chat_messages',
        'farm_finances', 'farm_office_records', 'office', 'farm_automation_rules',
        'farm_hr_leaves', 'farm_hr_quotas', 'farm_video_qrs',
        'staff', 'staff_attendance'
    ];
    strict_hr_tables text[] := ARRAY[
        'staff', 'staff_attendance', 'farm_hr_leaves', 'farm_hr_quotas'
    ];
BEGIN
    FOR tbl IN 
        SELECT tablename FROM pg_tables 
        WHERE schemaname = 'public' 
          AND tablename IN ('pens', 'env_logs', 'devices', 'animals', 'health_logs', 
                            'weight_logs', 'feed_logs', 'crops', 'crop_growth_logs', 
                            'crop_care_logs', 'inventory', 'inventory_logs', 'usage_logs', 
                            'alerts', 'schedules', 'chat_messages', 'staff', 'staff_attendance',
                            'farm_finances', 'farm_office_records', 'office', 'farm_automation_rules',
                            'farm_hr_leaves', 'farm_hr_quotas', 'farm_video_qrs')
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        EXECUTE format('DROP POLICY IF EXISTS allow_all_backend_ops ON public.%I;', tbl);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation_policy ON public.%I;', tbl);
        IF tbl = ANY(strict_hr_tables) THEN
            EXECUTE format(
                'CREATE POLICY tenant_isolation_policy ON public.%I FOR ALL USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid());',
                tbl
            );
        ELSIF tbl = ANY(user_scoped_tables) THEN
            EXECUTE format(
                'CREATE POLICY tenant_isolation_policy ON public.%I FOR ALL USING (user_id IS NULL OR user_id = auth.uid()) WITH CHECK (user_id IS NULL OR user_id = auth.uid());',
                tbl
            );
        ELSE
            EXECUTE format('CREATE POLICY allow_all_backend_ops ON public.%I FOR ALL USING (true) WITH CHECK (true);', tbl);
        END IF;
    END LOOP;
END $$;

-- --------------------------------------------------------------------
-- 4. NẠP DỮ LIỆU MẪU BAN ĐẦU THEO ĐÚNG THỨ TỰ RÀNG BUỘC KHÓA NGOẠI
-- --------------------------------------------------------------------

-- Bước 4.1: Nạp pens trước (vì các bảng khác tham chiếu pen_id)
INSERT INTO public.pens (id, name, type)
VALUES 
    ('123', 'Chuồng Nuôi Heo Thịt Khu A1', 'livestock'),
    ('PEN-A02', 'Chuồng Nuôi Heo Thịt Khu A2', 'livestock'),
    ('PEN-ISO-01', 'Khu Cách Ly Y Tế / Heo Bệnh', 'livestock'),
    ('PEN-B01', 'Khu Nhà Màng Dưa Lưới B1', 'crops')
ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name;

-- Bước 4.2: Nạp devices theo từng chuồng
INSERT INTO public.devices (id, pen_id, name, is_active, pin_number)
VALUES 
    ('DEV_FAN_01', '123', 'Quạt Thông Gió Hút Mùi', false, 1),
    ('DEV_MIST_01', '123', 'Hệ Thống Phun Sương Làm Mát', false, 2),
    ('DEV_LAMP_01', '123', 'Đèn Sưởi Hồng Ngoại', false, 3),
    ('DEV_FAN_02', 'PEN-A02', 'Quạt Hút Gió Chuồng A2', false, 1),
    ('DEV_UV_01', 'PEN-ISO-01', 'Đèn Khử Trùng UV Y Tế', false, 1),
    ('DEV_VALVE_01', 'PEN-B01', 'Hệ Thống Tưới Nhỏ Giọt Dưa', false, 1)
ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, pen_id = EXCLUDED.pen_id;

-- Bước 4.3: Nạp animals phân bố theo các chuồng
INSERT INTO public.animals (id, pen_id, species, weight, target_weight, feeding_status, status)
VALUES 
    ('HEO-101', '123', 'Heo Siêu Nạc', 65.5, 100.0, 'Normal', 'Khoe'),
    ('HEO-102', '123', 'Heo Siêu Nạc', 62.0, 100.0, 'An it', 'Sot nhe'),
    ('HEO-201', 'PEN-A02', 'Heo Siêu Nạc', 72.0, 100.0, 'Normal', 'Khoe'),
    ('HEO-ISO-01', 'PEN-ISO-01', 'Heo Lai Rừng', 48.0, 80.0, 'Normal', 'Khoe')
ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, pen_id = EXCLUDED.pen_id;

-- Bước 4.4: Nạp inventory
INSERT INTO public.inventory (name, category, quantity, unit, unit_price, min_threshold)
VALUES 
    ('Cám Con Cò Siêu Tăng Trọng', 'Feed', 85.0, 'kg', 15000.0, 20.0),
    ('Kháng Sinh Amoxicillin 50%', 'Medicine', 3.0, 'hộp', 120000.0, 5.0),
    ('Phân Bón NPK Dinh Dưỡng Dưa', 'Fertilizer', 15.0, 'kg', 25000.0, 30.0)
ON CONFLICT (name) WHERE user_id IS NULL DO UPDATE SET quantity = EXCLUDED.quantity;

-- Bước 4.5: Nạp schedules & alerts
INSERT INTO public.schedules (pen_id, task_name, target_date, status, note)
VALUES 
    ('123', 'Tiêm vắc xin phòng dịch cho lứa heo 102', CURRENT_DATE, 'pending', 'Theo dõi phản ứng sau tiêm 2h'),
    ('PEN-B01', 'Kiểm tra độ ngọt Brix trước thu hoạch', CURRENT_DATE + INTERVAL '2 days', 'pending', 'Lấy mẫu ngẫu nhiên 5 quả')
ON CONFLICT DO NOTHING;

INSERT INTO public.alerts (pen_id, alert_type, message, is_read)
VALUES 
    ('123', 'SYSTEM', 'Hệ thống Smart Farm AI Agent đã khởi động và kết nối chuồng 123.', false)
ON CONFLICT DO NOTHING;

-- Bước 4.6: Nạp dữ liệu nhân sự mẫu ban đầu
INSERT INTO public.staff (id, name, role, pen_id, phone)
VALUES 
    ('NV01', 'Nguyễn Văn An', 'Quản lý trang trại', '123', '0901234567'),
    ('NV02', 'Trần Thị Bình', 'Bác sĩ thú y', 'PEN-ISO-01', '0912345678'),
    ('NV03', 'Lê Hoàng Long', 'Kỹ thuật viên IoT', 'PEN-A02', '0923456789'),
    ('NV04', 'Phạm Văn Cường', 'Kỹ sư nông học', 'PEN-B01', '0934567890')
ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, role = EXCLUDED.role;

-- ==============================================================================
-- BƯỚC 5: BẢNG ACTION_LOGS CHO ACTION TRACKING & HYBRID AI VISION
-- ==============================================================================
CREATE TABLE IF NOT EXISTS public.action_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    action_type TEXT NOT NULL CHECK (action_type IN ('WATERING', 'FEEDING', 'FERTILIZING')),
    trigger_source TEXT NOT NULL CHECK (trigger_source IN ('AUTO', 'MANUAL', 'AI_VISION')),
    target_id TEXT NOT NULL,
    duration_sec INTEGER CHECK (duration_sec IS NULL OR duration_sec >= 0),
    status TEXT NOT NULL CHECK (status IN ('SUCCESS', 'FAILED')),
    confidence_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_action_logs_cooldown 
ON public.action_logs (target_id, action_type, status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_action_logs_created_at 
ON public.action_logs (created_at DESC);

ALTER TABLE public.action_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow select for authenticated and anon on action_logs" ON public.action_logs;
CREATE POLICY "Allow select for authenticated and anon on action_logs" 
ON public.action_logs FOR SELECT 
USING (true);

DROP POLICY IF EXISTS "Allow insert for authenticated and anon on action_logs" ON public.action_logs;
CREATE POLICY "Allow insert for authenticated and anon on action_logs" 
ON public.action_logs FOR INSERT 
WITH CHECK (true);

-- ==============================================================================
-- BƯỚC 6: BẢNG FARM_NEWSFEED_STATE ĐỒNG BỘ VĂN BẢN TÓM TẮT & NEWSFEED ĐA THIẾT BỊ
-- ==============================================================================
CREATE TABLE IF NOT EXISTS public.farm_newsfeed_state (
    id TEXT PRIMARY KEY DEFAULT 'global',
    summary_text TEXT NOT NULL DEFAULT '',
    briefing_text TEXT,
    items JSONB NOT NULL DEFAULT '[]'::jsonb,
    pending_tasks_count INTEGER NOT NULL DEFAULT 0,
    low_stock_count INTEGER NOT NULL DEFAULT 0,
    sick_animals_count INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.farm_newsfeed_state ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow select for authenticated and anon on farm_newsfeed_state" ON public.farm_newsfeed_state;
CREATE POLICY "Allow select for authenticated and anon on farm_newsfeed_state"
ON public.farm_newsfeed_state FOR SELECT
USING (true);

DROP POLICY IF EXISTS "Allow insert for authenticated and anon on farm_newsfeed_state" ON public.farm_newsfeed_state;
CREATE POLICY "Allow insert for authenticated and anon on farm_newsfeed_state"
ON public.farm_newsfeed_state FOR INSERT
WITH CHECK (true);

DROP POLICY IF EXISTS "Allow update for authenticated and anon on farm_newsfeed_state" ON public.farm_newsfeed_state;
CREATE POLICY "Allow update for authenticated and anon on farm_newsfeed_state"
ON public.farm_newsfeed_state FOR UPDATE
USING (true)
WITH CHECK (true);

INSERT INTO public.farm_newsfeed_state (id, summary_text, items)
VALUES ('global', 'Hệ thống quan sát 24/7 đã sẵn sàng đồng bộ bản tin trang trại.', '[]'::jsonb)
ON CONFLICT (id) DO NOTHING;


