-- ============================================================================
-- LOYALTY SYSTEM DATABASE SCHEMA
-- Optimized for high-throughput transaction processing
-- PostgreSQL 17+ with PgPool load balancing
-- ============================================================================

-- ============================================================================
-- PARTITIONING STRATEGY
-- ============================================================================
-- 1. Hot data (current month): Fast access, frequent updates
-- 2. Warm data (last 6 months): Archive, read-only for reporting
-- 3. Cold data (>6 months): Compressed, historical analysis

-- ============================================================================
-- CORE TABLES
-- ============================================================================

-- Customers (relatively static, heavily read)
CREATE TABLE customers (
    customer_id BIGSERIAL PRIMARY KEY,
    external_id VARCHAR(100) UNIQUE NOT NULL, -- From external system
    phone_number VARCHAR(20) UNIQUE,
    email VARCHAR(255) UNIQUE,
    full_name VARCHAR(255) NOT NULL,
    tier_id INT REFERENCES loyalty_tiers(tier_id),
    
    -- Cached balances for quick lookup (denormalized)
    current_points BIGINT DEFAULT 0 CHECK (current_points >= 0),
    lifetime_points BIGINT DEFAULT 0,
    points_to_expire_30d BIGINT DEFAULT 0, -- Alerting
    
    -- Metadata
    status VARCHAR(20) DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SUSPENDED', 'CLOSED')),
    registered_at TIMESTAMPTZ DEFAULT NOW(),
    last_activity_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    -- Indexing
    CONSTRAINT customers_phone_email_check CHECK (phone_number IS NOT NULL OR email IS NOT NULL)
);

-- Indexes for customers
CREATE INDEX idx_customers_tier ON customers(tier_id) WHERE status = 'ACTIVE';
CREATE INDEX idx_customers_status ON customers(status);
CREATE INDEX idx_customers_last_activity ON customers(last_activity_at) WHERE status = 'ACTIVE';
CREATE INDEX idx_customers_external_id ON customers(external_id);

-- Loyalty tiers
CREATE TABLE loyalty_tiers (
    tier_id SERIAL PRIMARY KEY,
    tier_code VARCHAR(20) UNIQUE NOT NULL, -- SILVER, GOLD, PLATINUM
    tier_name VARCHAR(100) NOT NULL,
    min_lifetime_points BIGINT NOT NULL,
    earn_rate DECIMAL(5,2) DEFAULT 1.00, -- Multiplier (1.0x, 1.5x, 2.0x)
    benefits JSONB, -- Flexible benefits config
    priority_order INT NOT NULL,
    is_active BOOLEAN DEFAULT TRUE
);

-- ============================================================================
-- TRANSACTION TABLES (HOT DATA - PARTITIONED)
-- ============================================================================

-- Point transactions (PARTITIONED by month for performance)
CREATE TABLE point_transactions (
    transaction_id BIGSERIAL,
    customer_id BIGINT NOT NULL,
    transaction_type VARCHAR(20) NOT NULL CHECK (transaction_type IN ('EARN', 'BURN', 'REFUND', 'EXPIRE', 'ADJUST')),
    
    -- Points
    points BIGINT NOT NULL,
    balance_after BIGINT NOT NULL, -- Snapshot for auditing
    
    -- Reference
    order_id VARCHAR(100), -- External order reference
    reference_id VARCHAR(100), -- Transaction reference
    source_system VARCHAR(50) DEFAULT 'POS', -- POS, ECOMMERCE, APP, ADMIN
    
    -- Expiry tracking
    expires_at TIMESTAMPTZ, -- For EARN transactions
    expired_from_transaction_id BIGINT, -- For EXPIRE type, reference to original EARN
    
    -- Metadata
    description TEXT,
    metadata JSONB, -- Flexible data (campaign_id, store_id, etc)
    processed_by VARCHAR(100), -- User/system who processed
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    -- Constraints
    PRIMARY KEY (transaction_id, created_at),
    CONSTRAINT fk_customer FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
) PARTITION BY RANGE (created_at);

-- Create monthly partitions (example for 2025)
CREATE TABLE point_transactions_2025_01 PARTITION OF point_transactions
    FOR VALUES FROM ('2025-01-01') TO ('2025-02-01');

CREATE TABLE point_transactions_2025_02 PARTITION OF point_transactions
    FOR VALUES FROM ('2025-02-01') TO ('2025-03-01');

CREATE TABLE point_transactions_2025_03 PARTITION OF point_transactions
    FOR VALUES FROM ('2025-03-01') TO ('2025-04-01');

-- Indexes on partitioned table
CREATE INDEX idx_pt_customer_created ON point_transactions(customer_id, created_at DESC);
CREATE INDEX idx_pt_type_created ON point_transactions(transaction_type, created_at);
CREATE INDEX idx_pt_expires_at ON point_transactions(expires_at) WHERE expires_at IS NOT NULL AND transaction_type = 'EARN';
CREATE INDEX idx_pt_order_id ON point_transactions(order_id) WHERE order_id IS NOT NULL;
CREATE INDEX idx_pt_reference_id ON point_transactions(reference_id) WHERE reference_id IS NOT NULL;

-- ============================================================================
-- VOUCHER SYSTEM
-- ============================================================================

-- Voucher templates (campaign configuration)
CREATE TABLE voucher_templates (
    template_id SERIAL PRIMARY KEY,
    template_code VARCHAR(50) UNIQUE NOT NULL,
    template_name VARCHAR(255) NOT NULL,
    
    -- Value
    voucher_type VARCHAR(20) CHECK (voucher_type IN ('DISCOUNT_PERCENT', 'DISCOUNT_AMOUNT', 'FREE_ITEM', 'CASHBACK')),
    discount_value DECIMAL(10,2), -- 10% or 100000 VND
    max_discount_amount DECIMAL(10,2), -- Cap for percentage discounts
    
    -- Validity
    valid_from TIMESTAMPTZ NOT NULL,
    valid_until TIMESTAMPTZ NOT NULL,
    
    -- Usage rules
    min_order_amount DECIMAL(10,2) DEFAULT 0,
    max_usage_per_customer INT DEFAULT 1,
    total_quantity INT, -- Total vouchers to issue
    issued_count INT DEFAULT 0,
    
    -- Targeting
    applicable_tiers INT[], -- Which tiers can use
    applicable_categories JSONB, -- Product categories
    
    -- Metadata
    terms_and_conditions TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Customer vouchers (issued to customers)
CREATE TABLE customer_vouchers (
    voucher_id BIGSERIAL PRIMARY KEY,
    template_id INT NOT NULL REFERENCES voucher_templates(template_id),
    customer_id BIGINT NOT NULL REFERENCES customers(customer_id),
    
    voucher_code VARCHAR(50) UNIQUE NOT NULL, -- Unique code per voucher
    
    -- Status tracking
    status VARCHAR(20) DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'USED', 'EXPIRED', 'CANCELLED')),
    
    -- Validity (can override template)
    valid_from TIMESTAMPTZ NOT NULL,
    valid_until TIMESTAMPTZ NOT NULL,
    
    -- Usage tracking
    used_at TIMESTAMPTZ,
    used_in_order_id VARCHAR(100),
    
    -- Metadata
    issued_at TIMESTAMPTZ DEFAULT NOW(),
    issued_by VARCHAR(100), -- System/admin who issued
    cancellation_reason TEXT
);

-- Indexes for vouchers
CREATE INDEX idx_cv_customer_status ON customer_vouchers(customer_id, status) WHERE status = 'ACTIVE';
CREATE INDEX idx_cv_code ON customer_vouchers(voucher_code);
CREATE INDEX idx_cv_valid_until ON customer_vouchers(valid_until) WHERE status = 'ACTIVE';
CREATE INDEX idx_cv_template ON customer_vouchers(template_id);

-- ============================================================================
-- EXPIRY TRACKING TABLE (OPTIMIZED FOR DAILY BATCH)
-- ============================================================================

-- Materialized view for points expiring soon
CREATE MATERIALIZED VIEW mv_points_expiring_soon AS
SELECT 
    customer_id,
    expires_at::DATE as expiry_date,
    SUM(points) as points_to_expire,
    COUNT(*) as transaction_count
FROM point_transactions
WHERE transaction_type = 'EARN'
    AND expires_at IS NOT NULL
    AND expires_at BETWEEN NOW() AND NOW() + INTERVAL '30 days'
    AND transaction_id NOT IN (
        SELECT expired_from_transaction_id 
        FROM point_transactions 
        WHERE transaction_type = 'EXPIRE' 
        AND expired_from_transaction_id IS NOT NULL
    )
GROUP BY customer_id, expires_at::DATE
ORDER BY expiry_date ASC;

CREATE UNIQUE INDEX idx_mv_points_expiring ON mv_points_expiring_soon(customer_id, expiry_date);
CREATE INDEX idx_mv_expiry_date ON mv_points_expiring_soon(expiry_date);

-- Refresh daily
-- REFRESH MATERIALIZED VIEW CONCURRENTLY mv_points_expiring_soon;

-- ============================================================================
-- DAILY ACCOUNTING TABLE (SUMMARY)
-- ============================================================================

-- Daily summaries for fast reporting
CREATE TABLE daily_accounting (
    accounting_id BIGSERIAL PRIMARY KEY,
    accounting_date DATE NOT NULL,
    
    -- Totals
    total_customers_active BIGINT,
    total_points_earned BIGINT,
    total_points_burned BIGINT,
    total_points_refunded BIGINT,
    total_points_expired BIGINT,
    total_points_outstanding BIGINT, -- Sum of all current_points
    
    -- Vouchers
    total_vouchers_issued INT,
    total_vouchers_used INT,
    total_vouchers_expired INT,
    
    -- Performance metrics
    avg_points_per_transaction DECIMAL(10,2),
    top_spending_customers JSONB, -- Top 10 customers
    
    -- Processing
    processed_at TIMESTAMPTZ DEFAULT NOW(),
    processing_duration_ms BIGINT,
    
    UNIQUE(accounting_date)
);

CREATE INDEX idx_daily_accounting_date ON daily_accounting(accounting_date DESC);

-- ============================================================================
-- AUDIT LOGS (COMPLIANCE)
-- ============================================================================

CREATE TABLE audit_logs (
    log_id BIGSERIAL PRIMARY KEY,
    entity_type VARCHAR(50) NOT NULL, -- customer, transaction, voucher
    entity_id BIGINT NOT NULL,
    action VARCHAR(50) NOT NULL, -- CREATE, UPDATE, DELETE
    old_values JSONB,
    new_values JSONB,
    changed_by VARCHAR(100) NOT NULL,
    changed_at TIMESTAMPTZ DEFAULT NOW(),
    ip_address INET,
    user_agent TEXT
) PARTITION BY RANGE (changed_at);

-- Create monthly partitions
CREATE TABLE audit_logs_2025_01 PARTITION OF audit_logs
    FOR VALUES FROM ('2025-01-01') TO ('2025-02-01');

CREATE INDEX idx_audit_entity ON audit_logs(entity_type, entity_id, changed_at DESC);

-- ============================================================================
-- PERFORMANCE OPTIMIZATION FUNCTIONS
-- ============================================================================

-- Function to update customer balance (WITH LOCK to prevent race conditions)
CREATE OR REPLACE FUNCTION update_customer_balance(
    p_customer_id BIGINT,
    p_points_delta BIGINT,
    p_transaction_type VARCHAR(20)
) RETURNS BIGINT AS $$
DECLARE
    v_new_balance BIGINT;
BEGIN
    UPDATE customers
    SET 
        current_points = current_points + p_points_delta,
        lifetime_points = CASE 
            WHEN p_transaction_type = 'EARN' THEN lifetime_points + p_points_delta
            ELSE lifetime_points
        END,
        last_activity_at = NOW(),
        updated_at = NOW()
    WHERE customer_id = p_customer_id
    RETURNING current_points INTO v_new_balance;
    
    RETURN v_new_balance;
END;
$$ LANGUAGE plpgsql;

-- Function to process point transaction (ATOMIC)
CREATE OR REPLACE FUNCTION process_point_transaction(
    p_customer_id BIGINT,
    p_transaction_type VARCHAR(20),
    p_points BIGINT,
    p_order_id VARCHAR(100) DEFAULT NULL,
    p_reference_id VARCHAR(100) DEFAULT NULL,
    p_expires_at TIMESTAMPTZ DEFAULT NULL,
    p_description TEXT DEFAULT NULL,
    p_metadata JSONB DEFAULT NULL,
    p_processed_by VARCHAR(100) DEFAULT 'SYSTEM'
) RETURNS BIGINT AS $$
DECLARE
    v_transaction_id BIGINT;
    v_balance_after BIGINT;
BEGIN
    -- Lock customer row
    PERFORM 1 FROM customers WHERE customer_id = p_customer_id FOR UPDATE;
    
    -- Update balance
    v_balance_after := update_customer_balance(p_customer_id, p_points, p_transaction_type);
    
    -- Insert transaction
    INSERT INTO point_transactions (
        customer_id, transaction_type, points, balance_after,
        order_id, reference_id, expires_at, description,
        metadata, processed_by, created_at
    ) VALUES (
        p_customer_id, p_transaction_type, p_points, v_balance_after,
        p_order_id, p_reference_id, p_expires_at, p_description,
        p_metadata, p_processed_by, NOW()
    ) RETURNING transaction_id INTO v_transaction_id;
    
    RETURN v_transaction_id;
END;
$$ LANGUAGE plpgsql;

-- Function to expire points (daily batch job)
CREATE OR REPLACE FUNCTION expire_points_batch(p_batch_date DATE DEFAULT CURRENT_DATE)
RETURNS TABLE(
    customer_id BIGINT,
    expired_points BIGINT,
    transaction_count INT
) AS $$
BEGIN
    RETURN QUERY
    WITH expiring_transactions AS (
        SELECT 
            pt.customer_id,
            pt.transaction_id,
            pt.points
        FROM point_transactions pt
        WHERE pt.transaction_type = 'EARN'
            AND pt.expires_at::DATE = p_batch_date
            AND NOT EXISTS (
                SELECT 1 FROM point_transactions exp
                WHERE exp.transaction_type = 'EXPIRE'
                AND exp.expired_from_transaction_id = pt.transaction_id
            )
        FOR UPDATE SKIP LOCKED -- Prevent blocking
    ),
    expired_inserts AS (
        INSERT INTO point_transactions (
            customer_id, transaction_type, points, balance_after,
            expired_from_transaction_id, description, created_at
        )
        SELECT 
            et.customer_id,
            'EXPIRE',
            -et.points,
            update_customer_balance(et.customer_id, -et.points, 'EXPIRE'),
            et.transaction_id,
            'Auto-expired on ' || p_batch_date,
            NOW()
        FROM expiring_transactions et
        RETURNING customer_id, -points as expired_points
    )
    SELECT 
        ei.customer_id,
        SUM(ei.expired_points) as expired_points,
        COUNT(*)::INT as transaction_count
    FROM expired_inserts ei
    GROUP BY ei.customer_id;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- TRIGGERS FOR AUDIT LOGGING
-- ============================================================================

CREATE OR REPLACE FUNCTION audit_customer_changes()
RETURNS TRIGGER AS $$
BEGIN
    IF (TG_OP = 'UPDATE') THEN
        INSERT INTO audit_logs (entity_type, entity_id, action, old_values, new_values, changed_by)
        VALUES (
            'customer',
            NEW.customer_id,
            'UPDATE',
            row_to_json(OLD),
            row_to_json(NEW),
            current_user
        );
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_customers
    AFTER UPDATE ON customers
    FOR EACH ROW
    WHEN (OLD.* IS DISTINCT FROM NEW.*)
    EXECUTE FUNCTION audit_customer_changes();

-- ============================================================================
-- SCHEDULED JOBS (pg_cron or external scheduler)
-- ============================================================================

-- Daily jobs to run:
-- 1. Expire points: SELECT * FROM expire_points_batch(CURRENT_DATE);
-- 2. Expire vouchers: UPDATE customer_vouchers SET status = 'EXPIRED' WHERE status = 'ACTIVE' AND valid_until < NOW();
-- 3. Refresh materialized view: REFRESH MATERIALIZED VIEW CONCURRENTLY mv_points_expiring_soon;
-- 4. Generate daily accounting: INSERT INTO daily_accounting (accounting_date, ...) SELECT ...
-- 5. Archive old partitions: Compress/move partitions older than 6 months

-- ============================================================================
-- PERFORMANCE TIPS
-- ============================================================================

-- 1. Use pgpool load balancing:
--    - WRITE (earn/burn/refund) → PRIMARY
--    - READ (balance check, history) → STANDBYS
--
-- 2. Partition strategy:
--    - Monthly partitions for transactions (easy to archive)
--    - Automatic partition creation via pg_partman
--
-- 3. Indexing:
--    - BRIN indexes on partitioned tables (created_at)
--    - Partial indexes for active records only
--
-- 4. Caching:
--    - Cache customer balances in Redis (TTL 5 minutes)
--    - Invalidate on transaction insert
--
-- 5. Batch processing:
--    - Expire points in batches (1000 customers per batch)
--    - Use SKIP LOCKED to avoid contention
--
-- 6. Connection pooling:
--    - PgPool with 32 max connections per backend
--    - Transaction mode for better throughput

-- ============================================================================
-- SAMPLE QUERIES
-- ============================================================================

-- Earn points
/*
SELECT process_point_transaction(
    p_customer_id := 12345,
    p_transaction_type := 'EARN',
    p_points := 1000,
    p_order_id := 'ORDER-2025-001',
    p_expires_at := NOW() + INTERVAL '12 months',
    p_description := 'Purchase at Store ABC'
);
*/

-- Burn points
/*
SELECT process_point_transaction(
    p_customer_id := 12345,
    p_transaction_type := 'BURN',
    p_points := -500,
    p_order_id := 'ORDER-2025-002',
    p_description := 'Redeemed for gift card'
);
*/

-- Check balance (READ from STANDBY)
/*
SELECT 
    customer_id,
    full_name,
    current_points,
    points_to_expire_30d
FROM customers
WHERE customer_id = 12345;
*/

-- Get transaction history (READ from STANDBY)
/*
SELECT 
    transaction_id,
    transaction_type,
    points,
    balance_after,
    created_at
FROM point_transactions
WHERE customer_id = 12345
ORDER BY created_at DESC
LIMIT 50;
*/
