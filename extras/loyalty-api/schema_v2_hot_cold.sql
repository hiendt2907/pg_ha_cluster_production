-- Loyalty Multi-Merchant Database Schema v2
-- Hot/Cold Table Architecture for Low-Latency + Eventual Consistency
-- PostgreSQL 17+

-- =====================================================
-- 1. CREATE SCHEMAS
-- =====================================================
CREATE SCHEMA IF NOT EXISTS merchant;      -- HOT: Merchant-facing realtime data
CREATE SCHEMA IF NOT EXISTS customer;      -- Shared: Customer master data
CREATE SCHEMA IF NOT EXISTS accounting;    -- COLD: Immutable ledger, reporting
CREATE SCHEMA IF NOT EXISTS voucher;       -- Mixed: Voucher management
CREATE SCHEMA IF NOT EXISTS audit;         -- COLD: Audit trail
CREATE SCHEMA IF NOT EXISTS reconciliation; -- Reconciliation metadata

-- =====================================================
-- 2. ENUMS
-- =====================================================
CREATE TYPE merchant.transaction_status AS ENUM ('pending', 'reconciled', 'error', 'retry');
CREATE TYPE accounting.transaction_type AS ENUM ('earn', 'burn', 'refund', 'expire', 'adjust');
CREATE TYPE voucher.voucher_type AS ENUM ('discount_percent', 'discount_fixed', 'free_shipping', 'gift');
CREATE TYPE merchant.merchant_status AS ENUM ('active', 'suspended', 'pending');

-- =====================================================
-- 3. MERCHANTS (Master Data)
-- =====================================================
CREATE TABLE merchant.merchants (
    merchant_id SERIAL PRIMARY KEY,
    merchant_code VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    phone VARCHAR(20),
    api_key_hash VARCHAR(255) NOT NULL,
    status merchant.merchant_status DEFAULT 'active',
    config JSONB DEFAULT '{}', -- {"point_expiry_days": 365, "rate_limit": 1000, "hourly_recon": true}
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_merchants_code ON merchant.merchants(merchant_code);
CREATE INDEX idx_merchants_status ON merchant.merchants(status);

-- =====================================================
-- 4. CUSTOMERS (Master Data - Shared)
-- =====================================================
CREATE TABLE customer.customers (
    customer_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    external_customer_id VARCHAR(255) NOT NULL,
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
-- 5. HOT TABLES - Merchant Realtime Operations
-- =====================================================

-- Point transactions temp (HOT - Write optimized)
CREATE TABLE merchant.point_transactions_temp (
    temp_tx_id BIGSERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    customer_id INT REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    external_customer_id VARCHAR(255) NOT NULL, -- Merchant's customer ID (before mapping)
    
    -- Transaction details
    transaction_type VARCHAR(20) NOT NULL, -- earn, burn, refund
    points BIGINT NOT NULL,
    idempotency_key VARCHAR(255),
    reference_id VARCHAR(255),
    description TEXT,
    metadata JSONB DEFAULT '{}',
    
    -- Status tracking
    status merchant.transaction_status DEFAULT 'pending',
    error_message TEXT,
    retry_count INT DEFAULT 0,
    
    -- Timestamps
    created_at TIMESTAMP DEFAULT NOW() NOT NULL,
    reconciled_at TIMESTAMP,
    
    -- Constraints
    CONSTRAINT check_points_nonzero CHECK (points != 0)
);

CREATE INDEX idx_temp_merchant_status ON merchant.point_transactions_temp(merchant_id, status);
CREATE INDEX idx_temp_created ON merchant.point_transactions_temp(created_at DESC);
CREATE UNIQUE INDEX idx_temp_idempotency ON merchant.point_transactions_temp(idempotency_key) 
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX idx_temp_customer ON merchant.point_transactions_temp(customer_id) 
    WHERE customer_id IS NOT NULL;

-- Balance cache (HOT - Read optimized)
CREATE TABLE merchant.balances_cache (
    customer_id INT PRIMARY KEY REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    external_customer_id VARCHAR(255) NOT NULL,
    
    -- Point balances
    available_points BIGINT DEFAULT 0 NOT NULL,
    pending_points BIGINT DEFAULT 0, -- Points in reconciliation
    total_earned BIGINT DEFAULT 0,
    total_burned BIGINT DEFAULT 0,
    
    -- Timestamps
    last_tx_at TIMESTAMP,
    last_sync_at TIMESTAMP,
    
    CONSTRAINT check_available_nonnegative CHECK (available_points >= 0)
);

CREATE INDEX idx_balance_merchant ON merchant.balances_cache(merchant_id);
CREATE INDEX idx_balance_external ON merchant.balances_cache(merchant_id, external_customer_id);

-- Transaction errors (HOT - Error handling)
CREATE TABLE merchant.transaction_errors (
    error_id BIGSERIAL PRIMARY KEY,
    temp_tx_id BIGINT REFERENCES merchant.point_transactions_temp(temp_tx_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    
    -- Error details
    error_type VARCHAR(50) NOT NULL, -- validation_error, balance_insufficient, system_error, duplicate
    error_message TEXT,
    error_context JSONB DEFAULT '{}',
    
    -- Retry logic
    retry_count INT DEFAULT 0,
    max_retries INT DEFAULT 3,
    next_retry_at TIMESTAMP,
    resolved_at TIMESTAMP,
    resolution_note TEXT
);

CREATE INDEX idx_error_retry ON merchant.transaction_errors(next_retry_at) 
    WHERE resolved_at IS NULL AND retry_count < max_retries;
CREATE INDEX idx_error_merchant ON merchant.transaction_errors(merchant_id, resolved_at);
CREATE INDEX idx_error_temp_tx ON merchant.transaction_errors(temp_tx_id);

-- =====================================================
-- 6. COLD TABLES - Accounting & Reporting
-- =====================================================

-- Point ledger (COLD - Immutable, Partitioned)
CREATE TABLE accounting.point_ledger (
    ledger_id BIGSERIAL,
    merchant_id INT NOT NULL,
    customer_id INT NOT NULL,
    
    -- Transaction details
    transaction_type accounting.transaction_type NOT NULL,
    points BIGINT NOT NULL,
    idempotency_key VARCHAR(255),
    reference_id VARCHAR(255),
    description TEXT,
    
    -- Source tracking
    source_temp_tx_id BIGINT, -- Link to hot table
    reconciliation_batch_id BIGINT,
    
    -- Timestamps
    transaction_time TIMESTAMP NOT NULL, -- Original transaction time
    reconciled_at TIMESTAMP DEFAULT NOW(),
    
    metadata JSONB DEFAULT '{}',
    
    PRIMARY KEY (ledger_id, transaction_time)
) PARTITION BY RANGE (transaction_time);

-- Create partitions for 2025
CREATE TABLE accounting.point_ledger_2025_10 PARTITION OF accounting.point_ledger
    FOR VALUES FROM ('2025-10-01') TO ('2025-11-01');
CREATE TABLE accounting.point_ledger_2025_11 PARTITION OF accounting.point_ledger
    FOR VALUES FROM ('2025-11-01') TO ('2025-12-01');
CREATE TABLE accounting.point_ledger_2025_12 PARTITION OF accounting.point_ledger
    FOR VALUES FROM ('2025-12-01') TO ('2026-01-01');
CREATE TABLE accounting.point_ledger_2026_01 PARTITION OF accounting.point_ledger
    FOR VALUES FROM ('2026-01-01') TO ('2026-02-01');

-- Indexes on partitioned table
CREATE INDEX idx_ledger_merchant_time ON accounting.point_ledger(merchant_id, transaction_time DESC);
CREATE INDEX idx_ledger_customer_time ON accounting.point_ledger(customer_id, transaction_time DESC);
CREATE INDEX idx_ledger_source ON accounting.point_ledger(source_temp_tx_id) WHERE source_temp_tx_id IS NOT NULL;
CREATE INDEX idx_ledger_batch ON accounting.point_ledger(reconciliation_batch_id);

-- Point balances (COLD - Reconciled accurate balance)
CREATE TABLE accounting.point_balances (
    customer_id INT PRIMARY KEY,
    merchant_id INT NOT NULL,
    
    total_points BIGINT DEFAULT 0 NOT NULL,
    lifetime_earned BIGINT DEFAULT 0 NOT NULL,
    lifetime_burned BIGINT DEFAULT 0 NOT NULL,
    
    last_reconciled_at TIMESTAMP,
    last_ledger_id BIGINT -- Last processed ledger entry
);

CREATE INDEX idx_accounting_balance_merchant ON accounting.point_balances(merchant_id);

-- Daily summary (COLD - Reporting)
CREATE TABLE accounting.daily_summary (
    summary_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL,
    business_date DATE NOT NULL,
    
    -- Transaction counts
    total_transactions INT DEFAULT 0,
    total_customers INT DEFAULT 0,
    new_customers INT DEFAULT 0,
    
    -- Point movements
    total_earned_points BIGINT DEFAULT 0,
    total_burned_points BIGINT DEFAULT 0,
    total_refunded_points BIGINT DEFAULT 0,
    total_expired_points BIGINT DEFAULT 0,
    net_change BIGINT DEFAULT 0,
    
    -- Reconciliation stats
    reconciliation_errors INT DEFAULT 0,
    pending_transactions INT DEFAULT 0,
    
    created_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(merchant_id, business_date)
);

CREATE INDEX idx_summary_merchant_date ON accounting.daily_summary(merchant_id, business_date DESC);

-- =====================================================
-- 7. RECONCILIATION TABLES
-- =====================================================

-- Reconciliation batches
CREATE TABLE reconciliation.batches (
    batch_id BIGSERIAL PRIMARY KEY,
    batch_type VARCHAR(20) NOT NULL, -- hourly, daily, manual, retry
    
    -- Time window
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL,
    
    -- Stats
    records_processed INT DEFAULT 0,
    records_success INT DEFAULT 0,
    records_error INT DEFAULT 0,
    records_skipped INT DEFAULT 0,
    
    -- Execution
    started_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP,
    duration_seconds INT,
    
    -- Metadata
    triggered_by VARCHAR(100), -- system, admin_user, cron
    notes TEXT
);

CREATE INDEX idx_batch_completed ON reconciliation.batches(completed_at DESC);
CREATE INDEX idx_batch_type_time ON reconciliation.batches(batch_type, started_at DESC);

-- =====================================================
-- 8. VOUCHERS (Mixed - Hot cache + Cold history)
-- =====================================================

CREATE TABLE voucher.vouchers (
    voucher_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    code VARCHAR(50) UNIQUE NOT NULL,
    type voucher.voucher_type NOT NULL,
    value DECIMAL(10,2) NOT NULL,
    
    -- Constraints
    min_purchase_amount DECIMAL(10,2) DEFAULT 0,
    max_discount_amount DECIMAL(10,2),
    usage_limit INT,
    usage_count INT DEFAULT 0,
    
    -- Validity
    valid_from TIMESTAMP NOT NULL,
    valid_until TIMESTAMP NOT NULL,
    status VARCHAR(20) DEFAULT 'active',
    
    created_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_vouchers_merchant ON voucher.vouchers(merchant_id);
CREATE INDEX idx_vouchers_code_active ON voucher.vouchers(code) WHERE status = 'active';
CREATE INDEX idx_vouchers_merchant_status ON voucher.vouchers(merchant_id, status);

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

-- =====================================================
-- 9. AUDIT LOGS
-- =====================================================

CREATE TABLE audit.logs (
    log_id BIGSERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id) ON DELETE SET NULL,
    
    actor VARCHAR(255),
    action VARCHAR(100) NOT NULL,
    resource_type VARCHAR(50),
    resource_id VARCHAR(255),
    
    details JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_audit_merchant_created ON audit.logs(merchant_id, created_at DESC);
CREATE INDEX idx_audit_action ON audit.logs(action);

-- =====================================================
-- 10. FUNCTIONS & PROCEDURES
-- =====================================================

-- Function: Update HOT balance cache (optimistic)
CREATE OR REPLACE FUNCTION merchant.update_balance_cache()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status = 'pending' THEN
        -- Optimistic update to cache
        INSERT INTO merchant.balances_cache (
            customer_id, 
            merchant_id, 
            external_customer_id,
            available_points,
            pending_points,
            total_earned,
            total_burned,
            last_tx_at
        )
        SELECT 
            COALESCE(NEW.customer_id, (
                SELECT customer_id FROM customer.customers 
                WHERE merchant_id = NEW.merchant_id 
                  AND external_customer_id = NEW.external_customer_id
                LIMIT 1
            )),
            NEW.merchant_id,
            NEW.external_customer_id,
            CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END,
            0,
            CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END,
            CASE WHEN NEW.points < 0 THEN ABS(NEW.points) ELSE 0 END,
            NOW()
        ON CONFLICT (customer_id) DO UPDATE SET
            available_points = merchant.balances_cache.available_points + NEW.points,
            total_earned = merchant.balances_cache.total_earned + 
                CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END,
            total_burned = merchant.balances_cache.total_burned + 
                CASE WHEN NEW.points < 0 THEN ABS(NEW.points) ELSE 0 END,
            last_tx_at = NOW();
    END IF;
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Trigger on temp transactions
CREATE TRIGGER trigger_update_balance_cache
AFTER INSERT ON merchant.point_transactions_temp
FOR EACH ROW
EXECUTE FUNCTION merchant.update_balance_cache();

-- Function: Reconcile pending transactions
CREATE OR REPLACE FUNCTION reconciliation.process_pending_transactions(
    p_batch_id BIGINT,
    p_start_time TIMESTAMP,
    p_end_time TIMESTAMP
)
RETURNS TABLE(success_count INT, error_count INT) AS $$
DECLARE
    v_success INT := 0;
    v_error INT := 0;
    v_tx RECORD;
BEGIN
    FOR v_tx IN 
        SELECT * FROM merchant.point_transactions_temp
        WHERE status = 'pending'
          AND created_at >= p_start_time
          AND created_at < p_end_time
        ORDER BY created_at
    LOOP
        BEGIN
            -- Insert into COLD ledger
            INSERT INTO accounting.point_ledger (
                merchant_id, customer_id, transaction_type, points,
                idempotency_key, reference_id, description,
                source_temp_tx_id, reconciliation_batch_id,
                transaction_time
            )
            VALUES (
                v_tx.merchant_id, v_tx.customer_id, 
                v_tx.transaction_type::accounting.transaction_type, v_tx.points,
                v_tx.idempotency_key, v_tx.reference_id, v_tx.description,
                v_tx.temp_tx_id, p_batch_id,
                v_tx.created_at
            );
            
            -- Mark as reconciled
            UPDATE merchant.point_transactions_temp
            SET status = 'reconciled', reconciled_at = NOW()
            WHERE temp_tx_id = v_tx.temp_tx_id;
            
            v_success := v_success + 1;
            
        EXCEPTION WHEN OTHERS THEN
            -- Log error
            INSERT INTO merchant.transaction_errors (
                temp_tx_id, merchant_id, error_type, error_message,
                next_retry_at
            )
            VALUES (
                v_tx.temp_tx_id, v_tx.merchant_id, 'reconciliation_error',
                SQLERRM, NOW() + INTERVAL '10 minutes'
            );
            
            UPDATE merchant.point_transactions_temp
            SET status = 'error', error_message = SQLERRM
            WHERE temp_tx_id = v_tx.temp_tx_id;
            
            v_error := v_error + 1;
        END;
    END LOOP;
    
    RETURN QUERY SELECT v_success, v_error;
END;
$$ LANGUAGE plpgsql;

-- =====================================================
-- 11. SEED DATA
-- =====================================================

INSERT INTO merchant.merchants (merchant_code, name, email, api_key_hash, config)
VALUES (
    'MERCHANT001',
    'Test Merchant',
    'merchant001@example.com',
    '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LeXJUqJlLmNz.xvYy',
    '{"point_expiry_days": 365, "hourly_recon": true, "rate_limit": 10000}'::JSONB
);

INSERT INTO customer.customers (merchant_id, external_customer_id, email, full_name)
VALUES (1, 'CUST001', 'customer001@example.com', 'Test Customer');

COMMIT;
