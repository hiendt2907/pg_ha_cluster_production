-- Loyalty Multi-Merchant Database Schema
-- Optimized for high-throughput point transactions
-- PostgreSQL 17+

-- =====================================================
-- 1. CREATE SCHEMAS
-- =====================================================
CREATE SCHEMA IF NOT EXISTS merchant;
CREATE SCHEMA IF NOT EXISTS customer;
CREATE SCHEMA IF NOT EXISTS point;
CREATE SCHEMA IF NOT EXISTS voucher;
CREATE SCHEMA IF NOT EXISTS accounting;
CREATE SCHEMA IF NOT EXISTS audit;

-- =====================================================
-- 2. ENUMS
-- =====================================================
CREATE TYPE point.transaction_type AS ENUM ('earn', 'burn', 'refund', 'expire', 'adjust');
CREATE TYPE voucher.voucher_type AS ENUM ('discount_percent', 'discount_fixed', 'free_shipping', 'gift');
CREATE TYPE merchant.status_type AS ENUM ('active', 'suspended', 'pending');

-- =====================================================
-- 3. MERCHANTS
-- =====================================================
CREATE TABLE merchant.merchants (
    merchant_id SERIAL PRIMARY KEY,
    merchant_code VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    phone VARCHAR(20),
    api_key_hash VARCHAR(255) NOT NULL, -- bcrypt hashed JWT secret
    status merchant.status_type DEFAULT 'active',
    config JSONB DEFAULT '{}', -- rate_limit, point_expiry_days, etc
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_merchants_code ON merchant.merchants(merchant_code);
CREATE INDEX idx_merchants_status ON merchant.merchants(status);

-- =====================================================
-- 4. CUSTOMERS
-- =====================================================
CREATE TABLE customer.customers (
    customer_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    external_customer_id VARCHAR(255) NOT NULL, -- merchant's customer ID
    email VARCHAR(255),
    phone VARCHAR(20),
    full_name VARCHAR(255),
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(merchant_id, external_customer_id)
);

CREATE INDEX idx_customers_merchant ON customer.customers(merchant_id);
CREATE INDEX idx_customers_merchant_external ON customer.customers(merchant_id, external_customer_id);
CREATE INDEX idx_customers_email ON customer.customers(email) WHERE email IS NOT NULL;

-- =====================================================
-- 5. POINT LEDGER (PARTITIONED)
-- =====================================================
CREATE TABLE point.ledger (
    ledger_id BIGSERIAL,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    transaction_type point.transaction_type NOT NULL,
    points BIGINT NOT NULL, -- can be negative for burn/expire
    idempotency_key VARCHAR(255), -- unique per transaction to prevent duplicates
    reference_id VARCHAR(255), -- order_id, voucher_id, etc
    description TEXT,
    expired_at TIMESTAMP, -- for earned points, when they expire
    created_at TIMESTAMP DEFAULT NOW() NOT NULL,
    metadata JSONB DEFAULT '{}',
    PRIMARY KEY (ledger_id, created_at)
) PARTITION BY RANGE (created_at);

-- Create initial partitions (example: 2025)
CREATE TABLE point.ledger_2025_01 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-01-01') TO ('2025-02-01');
CREATE TABLE point.ledger_2025_02 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-02-01') TO ('2025-03-01');
CREATE TABLE point.ledger_2025_03 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-03-01') TO ('2025-04-01');
CREATE TABLE point.ledger_2025_04 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-04-01') TO ('2025-05-01');
CREATE TABLE point.ledger_2025_05 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-05-01') TO ('2025-06-01');
CREATE TABLE point.ledger_2025_06 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-06-01') TO ('2025-07-01');
CREATE TABLE point.ledger_2025_07 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-07-01') TO ('2025-08-01');
CREATE TABLE point.ledger_2025_08 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-08-01') TO ('2025-09-01');
CREATE TABLE point.ledger_2025_09 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-09-01') TO ('2025-10-01');
CREATE TABLE point.ledger_2025_10 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-10-01') TO ('2025-11-01');
CREATE TABLE point.ledger_2025_11 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-11-01') TO ('2025-12-01');
CREATE TABLE point.ledger_2025_12 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-12-01') TO ('2026-01-01');

-- Indexes on partitioned table
CREATE INDEX idx_ledger_customer_created ON point.ledger(customer_id, created_at DESC);
CREATE INDEX idx_ledger_merchant_created ON point.ledger(merchant_id, created_at DESC);
CREATE UNIQUE INDEX idx_ledger_idempotency ON point.ledger(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX idx_ledger_reference ON point.ledger(reference_id) WHERE reference_id IS NOT NULL;

-- =====================================================
-- 6. POINT BALANCES (Materialized)
-- =====================================================
CREATE TABLE point.balances (
    customer_id INT PRIMARY KEY REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    total_points BIGINT DEFAULT 0 NOT NULL,
    lifetime_earned BIGINT DEFAULT 0 NOT NULL,
    lifetime_burned BIGINT DEFAULT 0 NOT NULL,
    last_updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_balances_merchant ON point.balances(merchant_id);

-- =====================================================
-- 7. VOUCHERS
-- =====================================================
CREATE TABLE voucher.vouchers (
    voucher_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    code VARCHAR(50) UNIQUE NOT NULL,
    type voucher.voucher_type NOT NULL,
    value DECIMAL(10,2) NOT NULL, -- percentage or fixed amount
    min_purchase_amount DECIMAL(10,2) DEFAULT 0,
    max_discount_amount DECIMAL(10,2),
    usage_limit INT, -- NULL = unlimited
    usage_count INT DEFAULT 0,
    valid_from TIMESTAMP NOT NULL,
    valid_until TIMESTAMP NOT NULL,
    status VARCHAR(20) DEFAULT 'active', -- active, expired, disabled
    created_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_vouchers_merchant ON voucher.vouchers(merchant_id);
CREATE INDEX idx_vouchers_code_active ON voucher.vouchers(code) WHERE status = 'active';
CREATE INDEX idx_vouchers_merchant_status ON voucher.vouchers(merchant_id, status);

-- =====================================================
-- 8. VOUCHER REDEMPTIONS
-- =====================================================
CREATE TABLE voucher.redemptions (
    redemption_id SERIAL PRIMARY KEY,
    voucher_id INT NOT NULL REFERENCES voucher.vouchers(voucher_id) ON DELETE CASCADE,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    order_reference VARCHAR(255),
    discount_amount DECIMAL(10,2) NOT NULL,
    redeemed_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_redemptions_voucher ON voucher.redemptions(voucher_id);
CREATE INDEX idx_redemptions_customer ON voucher.redemptions(customer_id);
CREATE INDEX idx_redemptions_order ON voucher.redemptions(order_reference) WHERE order_reference IS NOT NULL;

-- =====================================================
-- 9. DAILY ACCOUNTING
-- =====================================================
CREATE TABLE accounting.daily_summary (
    summary_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    business_date DATE NOT NULL,
    total_earned_points BIGINT DEFAULT 0,
    total_burned_points BIGINT DEFAULT 0,
    total_refunded_points BIGINT DEFAULT 0,
    total_expired_points BIGINT DEFAULT 0,
    net_change BIGINT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(merchant_id, business_date)
);

CREATE INDEX idx_daily_summary_merchant_date ON accounting.daily_summary(merchant_id, business_date DESC);

-- =====================================================
-- 10. AUDIT LOGS
-- =====================================================
CREATE TABLE audit.logs (
    log_id BIGSERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id) ON DELETE SET NULL,
    actor VARCHAR(255), -- API key ID or admin user
    action VARCHAR(100) NOT NULL,
    resource_type VARCHAR(50),
    resource_id VARCHAR(255),
    details JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_audit_merchant_created ON audit.logs(merchant_id, created_at DESC);
CREATE INDEX idx_audit_action ON audit.logs(action);

-- =====================================================
-- 11. FUNCTIONS & TRIGGERS
-- =====================================================

-- Function to update point balance (called after INSERT into ledger)
CREATE OR REPLACE FUNCTION point.update_balance_trigger()
RETURNS TRIGGER AS $$
BEGIN
    -- Upsert balance
    INSERT INTO point.balances (customer_id, merchant_id, total_points, lifetime_earned, lifetime_burned, last_updated_at)
    VALUES (
        NEW.customer_id,
        NEW.merchant_id,
        NEW.points,
        CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END,
        CASE WHEN NEW.points < 0 THEN ABS(NEW.points) ELSE 0 END,
        NOW()
    )
    ON CONFLICT (customer_id) DO UPDATE SET
        total_points = point.balances.total_points + NEW.points,
        lifetime_earned = point.balances.lifetime_earned + CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END,
        lifetime_burned = point.balances.lifetime_burned + CASE WHEN NEW.points < 0 THEN ABS(NEW.points) ELSE 0 END,
        last_updated_at = NOW();
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Trigger on ledger insert to update balance
CREATE TRIGGER trigger_update_balance
AFTER INSERT ON point.ledger
FOR EACH ROW
EXECUTE FUNCTION point.update_balance_trigger();

-- Function to check and expire points (called by daily job)
CREATE OR REPLACE FUNCTION point.expire_points()
RETURNS TABLE(expired_count BIGINT) AS $$
DECLARE
    v_expired_count BIGINT := 0;
BEGIN
    -- Insert expire transactions for points past expired_at
    WITH expired AS (
        INSERT INTO point.ledger (merchant_id, customer_id, transaction_type, points, description, created_at)
        SELECT 
            merchant_id,
            customer_id,
            'expire'::point.transaction_type,
            -points, -- negative to deduct
            'Auto-expired on ' || NOW()::DATE,
            NOW()
        FROM point.ledger
        WHERE transaction_type = 'earn'
          AND expired_at IS NOT NULL
          AND expired_at < NOW()
          AND ledger_id NOT IN (
              -- Avoid double-expiring
              SELECT CAST(metadata->>'original_ledger_id' AS BIGINT)
              FROM point.ledger
              WHERE transaction_type = 'expire'
                AND metadata->>'original_ledger_id' IS NOT NULL
          )
        RETURNING ledger_id
    )
    SELECT COUNT(*) INTO v_expired_count FROM expired;
    
    RETURN QUERY SELECT v_expired_count;
END;
$$ LANGUAGE plpgsql;

-- =====================================================
-- 12. SEED DATA (Optional - for testing)
-- =====================================================

-- Insert test merchant
INSERT INTO merchant.merchants (merchant_code, name, email, api_key_hash, config)
VALUES (
    'MERCHANT001',
    'Test Merchant',
    'merchant001@example.com',
    '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LeXJUqJlLmNz.xvYy', -- hashed 'secret123'
    '{"point_expiry_days": 365, "daily_rate_limit": 10000}'::JSONB
);

-- Insert test customer
INSERT INTO customer.customers (merchant_id, external_customer_id, email, full_name)
VALUES (
    1,
    'CUST001',
    'customer001@example.com',
    'Test Customer'
);

-- Insert test points
INSERT INTO point.ledger (merchant_id, customer_id, transaction_type, points, description, expired_at)
VALUES (
    1,
    1,
    'earn',
    1000,
    'Welcome bonus',
    NOW() + INTERVAL '1 year'
);

COMMIT;
