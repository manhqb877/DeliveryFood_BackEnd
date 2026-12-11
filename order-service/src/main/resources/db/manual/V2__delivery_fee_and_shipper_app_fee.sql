-- Order-service tắt Flyway (ddl-auto: validate) → chạy tay script này 1 lần trên DB (idempotent).
-- Biểu phí giao hàng theo km + phí dùng app của Shipper.

CREATE TABLE IF NOT EXISTS orders.delivery_fee_config (
    id                    BIGINT PRIMARY KEY,
    base_fee              NUMERIC(12,2) NOT NULL DEFAULT 16000,  -- phí mở cửa cho base_km đầu
    base_km               NUMERIC(6,2)  NOT NULL DEFAULT 3,
    per_km_tier1          NUMERIC(12,2) NOT NULL DEFAULT 5000,   -- mỗi km từ base_km → tier1_max_km
    tier1_max_km          NUMERIC(6,2)  NOT NULL DEFAULT 10,
    per_km_tier2          NUMERIC(12,2) NOT NULL DEFAULT 6000,   -- mỗi km từ tier1_max_km → max_distance_km
    max_distance_km       NUMERIC(6,2)  NOT NULL DEFAULT 15,     -- vượt quá → không nhận đơn
    multi_shop_surcharge  NUMERIC(12,2) NOT NULL DEFAULT 5000,   -- phụ phí điểm lấy thứ 2 (đơn ghép quán)
    peak_surcharge        NUMERIC(12,2) NOT NULL DEFAULT 3000,
    peak_enabled          BOOLEAN       NOT NULL DEFAULT TRUE,
    peak_hours            VARCHAR(100)  NOT NULL DEFAULT '11-13,17-20',
    road_factor           NUMERIC(4,2)  NOT NULL DEFAULT 1.3,    -- hệ số đường đi khi không gọi được Vietmap
    shipper_app_fee_rate  NUMERIC(5,2)  NOT NULL DEFAULT 10,     -- % phí dùng app trên phí ship (mặc định)
    updated_at            TIMESTAMPTZ   NOT NULL DEFAULT now()
);
INSERT INTO orders.delivery_fee_config (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS orders.shipper_fee_overrides (
    shipper_id    BIGINT PRIMARY KEY,
    shipper_name  VARCHAR(255),
    rate          NUMERIC(5,2) NOT NULL,                         -- % phí dùng app riêng cho shipper này
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

ALTER TABLE orders.orders ADD COLUMN IF NOT EXISTS distance_km NUMERIC(6,2);
