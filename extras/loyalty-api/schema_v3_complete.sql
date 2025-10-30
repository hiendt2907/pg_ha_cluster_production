-- Loyalty Multi-Merchant Database Schema V3
-- Complete schema with Mobile App support
-- Hot/Cold Architecture + Member features + Gamification
-- PostgreSQL 17+

-- =====================================================
-- PART 1: BASE SCHEMAS (from V2)
-- =====================================================
CREATE SCHEMA IF NOT EXISTS merchant;
CREATE SCHEMA IF NOT EXISTS customer;
CREATE SCHEMA IF NOT EXISTS accounting;
CREATE SCHEMA IF NOT EXISTS voucher;
CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS reconciliation;

-- NEW SCHEMAS for Mobile
CREATE SCHEMA IF NOT EXISTS reward;
CREATE SCHEMA IF NOT EXISTS membership;
CREATE SCHEMA IF NOT EXISTS referral;
CREATE SCHEMA IF NOT EXISTS notification;
CREATE SCHEMA IF NOT EXISTS gamification;
CREATE SCHEMA IF NOT EXISTS store;
CREATE SCHEMA IF NOT EXISTS content;
CREATE SCHEMA IF NOT EXISTS security;

-- =====================================================
-- PART 2: ENUMS
-- =====================================================
-- Existing enums
CREATE TYPE merchant.transaction_status AS ENUM ('pending', 'reconciled', 'error', 'retry');
CREATE TYPE accounting.transaction_type AS ENUM ('earn', 'burn', 'refund', 'expire', 'adjust');
CREATE TYPE voucher.voucher_type AS ENUM ('discount_percent', 'discount_fixed', 'free_shipping', 'gift');
CREATE TYPE merchant.merchant_status AS ENUM ('active', 'suspended', 'pending');

-- New enums for mobile
CREATE TYPE reward.redemption_status AS ENUM ('pending', 'approved', 'processing', 'shipped', 'completed', 'cancelled');
CREATE TYPE notification.message_type AS ENUM ('points_earned', 'points_expiring', 'voucher_available', 'reward_shipped', 'tier_upgraded', 'referral_success', 'system');
CREATE TYPE gamification.prize_type AS ENUM ('points', 'voucher', 'reward', 'tier_upgrade', 'nothing');

-- =====================================================
-- PART 3: CORE TABLES (Merchants & Customers)
-- =====================================================
CREATE TABLE merchant.merchants (
    merchant_id SERIAL PRIMARY KEY,
    merchant_code VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    phone VARCHAR(20),
    api_key_hash VARCHAR(255) NOT NULL,
    status merchant.merchant_status DEFAULT 'active',
    logo_url VARCHAR(500),
    config JSONB DEFAULT '{}', 
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_merchants_code ON merchant.merchants(merchant_code);
CREATE INDEX idx_merchants_status ON merchant.merchants(status);

CREATE TABLE customer.customers (
    customer_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    external_customer_id VARCHAR(255) NOT NULL,
    email VARCHAR(255),
    phone VARCHAR(20),
    full_name VARCHAR(255),
    date_of_birth DATE,
    gender VARCHAR(10),
    avatar_url VARCHAR(500),
    password_hash VARCHAR(255), -- For member login
    is_email_verified BOOLEAN DEFAULT FALSE,
    is_phone_verified BOOLEAN DEFAULT FALSE,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    last_login_at TIMESTAMP,
    UNIQUE(merchant_id, external_customer_id)
);

CREATE INDEX idx_customers_merchant ON customer.customers(merchant_id);
CREATE INDEX idx_customers_merchant_external ON customer.customers(merchant_id, external_customer_id);
CREATE INDEX idx_customers_email ON customer.customers(email) WHERE email IS NOT NULL;
CREATE INDEX idx_customers_phone ON customer.customers(phone) WHERE phone IS NOT NULL;

-- =====================================================
-- PART 4: HOT TABLES (Transaction & Cache)
-- =====================================================
CREATE TABLE merchant.point_transactions_temp (
    temp_tx_id BIGSERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    customer_id INT REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    external_customer_id VARCHAR(255) NOT NULL,
    transaction_type VARCHAR(20) NOT NULL,
    points BIGINT NOT NULL,
    idempotency_key VARCHAR(255),
    reference_id VARCHAR(255),
    description TEXT,
    metadata JSONB DEFAULT '{}',
    status merchant.transaction_status DEFAULT 'pending',
    error_message TEXT,
    retry_count INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW() NOT NULL,
    reconciled_at TIMESTAMP,
    CONSTRAINT check_points_nonzero CHECK (points != 0)
);

CREATE INDEX idx_temp_merchant_status ON merchant.point_transactions_temp(merchant_id, status);
CREATE INDEX idx_temp_created ON merchant.point_transactions_temp(created_at DESC);
CREATE UNIQUE INDEX idx_temp_idempotency ON merchant.point_transactions_temp(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX idx_temp_customer ON merchant.point_transactions_temp(customer_id) WHERE customer_id IS NOT NULL;

CREATE TABLE merchant.balances_cache (
    customer_id INT PRIMARY KEY REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    external_customer_id VARCHAR(255) NOT NULL,
    available_points BIGINT DEFAULT 0 NOT NULL,
    pending_points BIGINT DEFAULT 0,
    total_earned BIGINT DEFAULT 0,
    total_burned BIGINT DEFAULT 0,
    last_tx_at TIMESTAMP,
    last_sync_at TIMESTAMP,
    CONSTRAINT check_available_nonnegative CHECK (available_points >= 0)
);

CREATE INDEX idx_balance_merchant ON merchant.balances_cache(merchant_id);
CREATE INDEX idx_balance_external ON merchant.balances_cache(merchant_id, external_customer_id);

CREATE TABLE merchant.transaction_errors (
    error_id BIGSERIAL PRIMARY KEY,
    temp_tx_id BIGINT REFERENCES merchant.point_transactions_temp(temp_tx_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    error_type VARCHAR(50) NOT NULL,
    error_message TEXT,
    error_context JSONB DEFAULT '{}',
    retry_count INT DEFAULT 0,
    max_retries INT DEFAULT 3,
    next_retry_at TIMESTAMP,
    resolved_at TIMESTAMP,
    resolution_note TEXT
);

CREATE INDEX idx_error_retry ON merchant.transaction_errors(next_retry_at) WHERE resolved_at IS NULL AND retry_count < max_retries;
CREATE INDEX idx_error_merchant ON merchant.transaction_errors(merchant_id, resolved_at);

-- =====================================================
-- PART 5: COLD TABLES (Accounting & Ledger)
-- =====================================================
CREATE TABLE accounting.point_ledger (
    ledger_id BIGSERIAL,
    merchant_id INT NOT NULL,
    customer_id INT NOT NULL,
    transaction_type accounting.transaction_type NOT NULL,
    points BIGINT NOT NULL,
    idempotency_key VARCHAR(255),
    reference_id VARCHAR(255),
    description TEXT,
    source_temp_tx_id BIGINT,
    reconciliation_batch_id BIGINT,
    transaction_time TIMESTAMP NOT NULL,
    reconciled_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}',
    PRIMARY KEY (ledger_id, transaction_time)
) PARTITION BY RANGE (transaction_time);

-- Create partitions for 2025-2026
CREATE TABLE accounting.point_ledger_2025_10 PARTITION OF accounting.point_ledger FOR VALUES FROM ('2025-10-01') TO ('2025-11-01');
CREATE TABLE accounting.point_ledger_2025_11 PARTITION OF accounting.point_ledger FOR VALUES FROM ('2025-11-01') TO ('2025-12-01');
CREATE TABLE accounting.point_ledger_2025_12 PARTITION OF accounting.point_ledger FOR VALUES FROM ('2025-12-01') TO ('2026-01-01');
CREATE TABLE accounting.point_ledger_2026_01 PARTITION OF accounting.point_ledger FOR VALUES FROM ('2026-01-01') TO ('2026-02-01');

CREATE INDEX idx_ledger_merchant_time ON accounting.point_ledger(merchant_id, transaction_time DESC);
CREATE INDEX idx_ledger_customer_time ON accounting.point_ledger(customer_id, transaction_time DESC);
CREATE INDEX idx_ledger_source ON accounting.point_ledger(source_temp_tx_id) WHERE source_temp_tx_id IS NOT NULL;

CREATE TABLE accounting.point_balances (
    customer_id INT PRIMARY KEY,
    merchant_id INT NOT NULL,
    total_points BIGINT DEFAULT 0 NOT NULL,
    lifetime_earned BIGINT DEFAULT 0 NOT NULL,
    lifetime_burned BIGINT DEFAULT 0 NOT NULL,
    last_reconciled_at TIMESTAMP,
    last_ledger_id BIGINT
);

CREATE INDEX idx_accounting_balance_merchant ON accounting.point_balances(merchant_id);

CREATE TABLE accounting.daily_summary (
    summary_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL,
    business_date DATE NOT NULL,
    total_transactions INT DEFAULT 0,
    total_customers INT DEFAULT 0,
    new_customers INT DEFAULT 0,
    total_earned_points BIGINT DEFAULT 0,
    total_burned_points BIGINT DEFAULT 0,
    total_refunded_points BIGINT DEFAULT 0,
    total_expired_points BIGINT DEFAULT 0,
    net_change BIGINT DEFAULT 0,
    reconciliation_errors INT DEFAULT 0,
    pending_transactions INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(merchant_id, business_date)
);

CREATE INDEX idx_summary_merchant_date ON accounting.daily_summary(merchant_id, business_date DESC);

-- =====================================================
-- PART 6: RECONCILIATION
-- =====================================================
CREATE TABLE reconciliation.batches (
    batch_id BIGSERIAL PRIMARY KEY,
    batch_type VARCHAR(20) NOT NULL,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL,
    records_processed INT DEFAULT 0,
    records_success INT DEFAULT 0,
    records_error INT DEFAULT 0,
    records_skipped INT DEFAULT 0,
    started_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP,
    duration_seconds INT,
    triggered_by VARCHAR(100),
    notes TEXT
);

CREATE INDEX idx_batch_completed ON reconciliation.batches(completed_at DESC);
CREATE INDEX idx_batch_type_time ON reconciliation.batches(batch_type, started_at DESC);

-- Continue in next message due to length...

-- =====================================================
-- PART 7: VOUCHERS
-- =====================================================
CREATE TABLE voucher.vouchers (
    voucher_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    code VARCHAR(50) UNIQUE NOT NULL,
    type voucher.voucher_type NOT NULL,
    value DECIMAL(10,2) NOT NULL,
    min_purchase_amount DECIMAL(10,2) DEFAULT 0,
    max_discount_amount DECIMAL(10,2),
    usage_limit INT,
    usage_count INT DEFAULT 0,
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
-- PART 8: REWARDS CATALOG (Mobile feature)
-- =====================================================
CREATE TABLE reward.categories (
    category_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    icon_url VARCHAR(500),
    display_order INT DEFAULT 0,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_reward_cat_merchant ON reward.categories(merchant_id, display_order);

CREATE TABLE reward.items (
    reward_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    category_id INT REFERENCES reward.categories(category_id) ON DELETE SET NULL,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    image_url VARCHAR(500),
    images JSONB DEFAULT '[]', -- ["url1", "url2", ...]
    points_required INT NOT NULL,
    stock_quantity INT,
    stock_reserved INT DEFAULT 0,
    valid_from TIMESTAMP,
    valid_until TIMESTAMP,
    terms_conditions TEXT,
    is_featured BOOLEAN DEFAULT FALSE,
    is_active BOOLEAN DEFAULT TRUE,
    display_order INT DEFAULT 0,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_reward_items_merchant ON reward.items(merchant_id, is_active);
CREATE INDEX idx_reward_items_category ON reward.items(category_id, is_active);
CREATE INDEX idx_reward_items_featured ON reward.items(is_featured, is_active) WHERE is_featured = TRUE;

CREATE TABLE reward.redemptions (
    redemption_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    reward_id INT NOT NULL REFERENCES reward.items(reward_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL,
    points_spent INT NOT NULL,
    status reward.redemption_status DEFAULT 'pending',
    delivery_address JSONB,
    delivery_phone VARCHAR(20),
    tracking_code VARCHAR(100),
    notes TEXT,
    redeemed_at TIMESTAMP DEFAULT NOW(),
    approved_at TIMESTAMP,
    shipped_at TIMESTAMP,
    completed_at TIMESTAMP,
    cancelled_at TIMESTAMP,
    cancellation_reason TEXT
);

CREATE INDEX idx_reward_redemptions_customer ON reward.redemptions(customer_id, redeemed_at DESC);
CREATE INDEX idx_reward_redemptions_status ON reward.redemptions(status, redeemed_at DESC);
CREATE INDEX idx_reward_redemptions_merchant ON reward.redemptions(merchant_id, redeemed_at DESC);

-- =====================================================
-- PART 9: MEMBERSHIP TIERS (Mobile feature)
-- =====================================================
CREATE TABLE membership.tiers (
    tier_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    display_order INT DEFAULT 0,
    min_points_lifetime INT NOT NULL,
    benefits JSONB DEFAULT '{}',
    icon_url VARCHAR(500),
    color_hex VARCHAR(7),
    description TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_tiers_merchant ON membership.tiers(merchant_id, display_order);

CREATE TABLE membership.customer_tiers (
    customer_id INT PRIMARY KEY REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    current_tier_id INT REFERENCES membership.tiers(tier_id),
    next_tier_id INT REFERENCES membership.tiers(tier_id),
    points_to_next_tier INT,
    tier_achieved_at TIMESTAMP,
    tier_expires_at TIMESTAMP,
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_customer_tiers_current ON membership.customer_tiers(current_tier_id);

-- =====================================================
-- PART 10: REFERRAL PROGRAM (Mobile feature)
-- =====================================================
CREATE TABLE referral.referrals (
    referral_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    referrer_customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    referred_customer_id INT REFERENCES customer.customers(customer_id) ON DELETE SET NULL,
    referral_code VARCHAR(50) UNIQUE NOT NULL,
    status VARCHAR(20) DEFAULT 'pending',
    referrer_reward_points INT,
    referred_reward_points INT,
    created_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP,
    rewarded_at TIMESTAMP
);

CREATE INDEX idx_referrals_referrer ON referral.referrals(referrer_customer_id, created_at DESC);
CREATE INDEX idx_referrals_code ON referral.referrals(referral_code);
CREATE INDEX idx_referrals_status ON referral.referrals(status, created_at DESC);

-- =====================================================
-- PART 11: NOTIFICATIONS (Mobile feature)
-- =====================================================
CREATE TABLE notification.messages (
    message_id BIGSERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    type notification.message_type NOT NULL,
    title VARCHAR(255) NOT NULL,
    content TEXT,
    image_url VARCHAR(500),
    deep_link VARCHAR(500),
    action_data JSONB,
    is_read BOOLEAN DEFAULT FALSE,
    read_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_notifications_customer ON notification.messages(customer_id, created_at DESC);
CREATE INDEX idx_notifications_unread ON notification.messages(customer_id, is_read) WHERE is_read = FALSE;

CREATE TABLE notification.push_tokens (
    token_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    device_token VARCHAR(500) NOT NULL,
    device_type VARCHAR(20),
    device_info JSONB,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW(),
    last_used_at TIMESTAMP,
    UNIQUE(customer_id, device_token)
);

CREATE INDEX idx_push_tokens_customer ON notification.push_tokens(customer_id, is_active);
CREATE INDEX idx_push_tokens_active ON notification.push_tokens(is_active) WHERE is_active = TRUE;

-- =====================================================
-- PART 12: GAMIFICATION (Mobile feature)
-- =====================================================
CREATE TABLE gamification.lucky_draws (
    draw_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    image_url VARCHAR(500),
    entry_cost_points INT NOT NULL,
    prizes JSONB NOT NULL,
    max_draws_per_day INT,
    max_draws_per_user INT,
    valid_from TIMESTAMP NOT NULL,
    valid_until TIMESTAMP NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_lucky_draws_merchant ON gamification.lucky_draws(merchant_id, is_active);
CREATE INDEX idx_lucky_draws_active ON gamification.lucky_draws(is_active, valid_from, valid_until);

CREATE TABLE gamification.draw_history (
    history_id BIGSERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    draw_id INT NOT NULL REFERENCES gamification.lucky_draws(draw_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL,
    points_spent INT NOT NULL,
    prize_type gamification.prize_type NOT NULL,
    prize_value JSONB,
    drawn_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_draw_history_customer ON gamification.draw_history(customer_id, drawn_at DESC);
CREATE INDEX idx_draw_history_draw ON gamification.draw_history(draw_id, drawn_at DESC);

CREATE TABLE gamification.challenges (
    challenge_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    image_url VARCHAR(500),
    challenge_type VARCHAR(50) NOT NULL,
    target_value INT NOT NULL,
    reward_points INT NOT NULL,
    valid_from TIMESTAMP NOT NULL,
    valid_until TIMESTAMP NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_challenges_merchant ON gamification.challenges(merchant_id, is_active);

CREATE TABLE gamification.challenge_progress (
    progress_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    challenge_id INT NOT NULL REFERENCES gamification.challenges(challenge_id) ON DELETE CASCADE,
    current_value INT DEFAULT 0,
    is_completed BOOLEAN DEFAULT FALSE,
    is_claimed BOOLEAN DEFAULT FALSE,
    completed_at TIMESTAMP,
    claimed_at TIMESTAMP,
    UNIQUE(customer_id, challenge_id)
);

CREATE INDEX idx_challenge_progress_customer ON gamification.challenge_progress(customer_id, is_completed);

-- =====================================================
-- PART 13: STORES & CHECK-IN (Mobile feature)
-- =====================================================
CREATE TABLE store.locations (
    store_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    address TEXT,
    latitude DECIMAL(10, 8),
    longitude DECIMAL(11, 8),
    phone VARCHAR(20),
    email VARCHAR(255),
    opening_hours JSONB,
    amenities JSONB,
    images JSONB DEFAULT '[]',
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_stores_merchant ON store.locations(merchant_id, is_active);
CREATE INDEX idx_stores_location ON store.locations USING gist(ll_to_earth(latitude, longitude)) WHERE is_active = TRUE;

CREATE TABLE store.check_ins (
    check_in_id BIGSERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    store_id INT NOT NULL REFERENCES store.locations(store_id) ON DELETE CASCADE,
    merchant_id INT NOT NULL,
    points_earned INT DEFAULT 0,
    check_in_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_check_ins_customer ON store.check_ins(customer_id, check_in_at DESC);
CREATE INDEX idx_check_ins_store ON store.check_ins(store_id, check_in_at DESC);

-- =====================================================
-- PART 14: CONTENT MANAGEMENT (Mobile feature)
-- =====================================================
CREATE TABLE content.banners (
    banner_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    title VARCHAR(255),
    image_url VARCHAR(500) NOT NULL,
    mobile_image_url VARCHAR(500),
    link_url VARCHAR(500),
    link_type VARCHAR(50),
    display_order INT DEFAULT 0,
    valid_from TIMESTAMP,
    valid_until TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_banners_merchant ON content.banners(merchant_id, display_order);
CREATE INDEX idx_banners_active ON content.banners(is_active, valid_from, valid_until);

CREATE TABLE content.news_articles (
    article_id SERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    summary TEXT,
    content TEXT,
    cover_image VARCHAR(500),
    author VARCHAR(255),
    tags JSONB DEFAULT '[]',
    is_published BOOLEAN DEFAULT FALSE,
    published_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_articles_merchant ON content.news_articles(merchant_id, published_at DESC);
CREATE INDEX idx_articles_published ON content.news_articles(is_published, published_at DESC);

-- =====================================================
-- PART 15: SECURITY & PREFERENCES
-- =====================================================
CREATE TABLE security.verification_codes (
    code_id SERIAL PRIMARY KEY,
    customer_id INT REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    email VARCHAR(255),
    phone VARCHAR(20),
    code VARCHAR(6) NOT NULL,
    purpose VARCHAR(50) NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    used_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_verification_codes_customer ON security.verification_codes(customer_id, purpose);
CREATE INDEX idx_verification_codes_expires ON security.verification_codes(expires_at) WHERE used_at IS NULL;

CREATE TABLE security.refresh_tokens (
    token_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    token_hash VARCHAR(255) NOT NULL,
    device_info JSONB,
    expires_at TIMESTAMP NOT NULL,
    revoked_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_refresh_tokens_customer ON security.refresh_tokens(customer_id, revoked_at);
CREATE INDEX idx_refresh_tokens_hash ON security.refresh_tokens(token_hash) WHERE revoked_at IS NULL;

CREATE TABLE security.user_preferences (
    customer_id INT PRIMARY KEY REFERENCES customer.customers(customer_id) ON DELETE CASCADE,
    language VARCHAR(10) DEFAULT 'vi',
    currency VARCHAR(3) DEFAULT 'VND',
    notifications_enabled BOOLEAN DEFAULT TRUE,
    email_notifications BOOLEAN DEFAULT TRUE,
    sms_notifications BOOLEAN DEFAULT FALSE,
    push_notifications BOOLEAN DEFAULT TRUE,
    theme VARCHAR(20) DEFAULT 'light',
    updated_at TIMESTAMP DEFAULT NOW()
);

-- =====================================================
-- PART 16: AUDIT LOGS
-- =====================================================
CREATE TABLE audit.logs (
    log_id BIGSERIAL PRIMARY KEY,
    merchant_id INT REFERENCES merchant.merchants(merchant_id) ON DELETE SET NULL,
    customer_id INT REFERENCES customer.customers(customer_id) ON DELETE SET NULL,
    actor VARCHAR(255),
    action VARCHAR(100) NOT NULL,
    resource_type VARCHAR(50),
    resource_id VARCHAR(255),
    details JSONB,
    ip_address INET,
    user_agent TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_audit_merchant_created ON audit.logs(merchant_id, created_at DESC);
CREATE INDEX idx_audit_customer_created ON audit.logs(customer_id, created_at DESC);
CREATE INDEX idx_audit_action ON audit.logs(action, created_at DESC);

-- =====================================================
-- PART 17: TRIGGERS & FUNCTIONS
-- =====================================================

-- Trigger: Update balance cache
CREATE OR REPLACE FUNCTION merchant.update_balance_cache()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status = 'pending' THEN
        INSERT INTO merchant.balances_cache (
            customer_id, merchant_id, external_customer_id,
            available_points, pending_points, total_earned, total_burned, last_tx_at
        )
        SELECT 
            COALESCE(NEW.customer_id, (
                SELECT customer_id FROM customer.customers 
                WHERE merchant_id = NEW.merchant_id 
                  AND external_customer_id = NEW.external_customer_id
                LIMIT 1
            )),
            NEW.merchant_id, NEW.external_customer_id,
            CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END, 0,
            CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END,
            CASE WHEN NEW.points < 0 THEN ABS(NEW.points) ELSE 0 END,
            NOW()
        ON CONFLICT (customer_id) DO UPDATE SET
            available_points = merchant.balances_cache.available_points + NEW.points,
            total_earned = merchant.balances_cache.total_earned + CASE WHEN NEW.points > 0 THEN NEW.points ELSE 0 END,
            total_burned = merchant.balances_cache.total_burned + CASE WHEN NEW.points < 0 THEN ABS(NEW.points) ELSE 0 END,
            last_tx_at = NOW();
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_update_balance_cache
AFTER INSERT ON merchant.point_transactions_temp
FOR EACH ROW EXECUTE FUNCTION merchant.update_balance_cache();

-- Function: Auto-update tier
CREATE OR REPLACE FUNCTION membership.update_customer_tier()
RETURNS TRIGGER AS $$
DECLARE
    v_new_tier_id INT;
    v_next_tier_id INT;
    v_points_to_next INT;
BEGIN
    -- Get appropriate tier based on lifetime earned points
    SELECT tier_id INTO v_new_tier_id
    FROM membership.tiers
    WHERE merchant_id = (SELECT merchant_id FROM customer.customers WHERE customer_id = NEW.customer_id)
      AND min_points_lifetime <= NEW.total_earned
    ORDER BY min_points_lifetime DESC
    LIMIT 1;
    
    -- Get next tier
    SELECT tier_id, min_points_lifetime - NEW.total_earned INTO v_next_tier_id, v_points_to_next
    FROM membership.tiers
    WHERE merchant_id = (SELECT merchant_id FROM customer.customers WHERE customer_id = NEW.customer_id)
      AND min_points_lifetime > NEW.total_earned
    ORDER BY min_points_lifetime ASC
    LIMIT 1;
    
    -- Upsert customer tier
    INSERT INTO membership.customer_tiers (
        customer_id, current_tier_id, next_tier_id, points_to_next_tier, tier_achieved_at
    ) VALUES (
        NEW.customer_id, v_new_tier_id, v_next_tier_id, v_points_to_next, NOW()
    )
    ON CONFLICT (customer_id) DO UPDATE SET
        current_tier_id = v_new_tier_id,
        next_tier_id = v_next_tier_id,
        points_to_next_tier = v_points_to_next,
        tier_achieved_at = CASE 
            WHEN membership.customer_tiers.current_tier_id != v_new_tier_id THEN NOW()
            ELSE membership.customer_tiers.tier_achieved_at
        END,
        updated_at = NOW();
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_update_tier
AFTER INSERT OR UPDATE OF total_earned ON merchant.balances_cache
FOR EACH ROW EXECUTE FUNCTION membership.update_customer_tier();

-- =====================================================
-- PART 18: SEED DATA
-- =====================================================

-- Insert test merchant
INSERT INTO merchant.merchants (merchant_code, name, email, api_key_hash, logo_url, config)
VALUES (
    'MERCHANT001',
    'Demo Loyalty Store',
    'merchant001@example.com',
    '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LeXJUqJlLmNz.xvYy', -- hash of 'secret123'
    'https://example.com/logo.png',
    '{"point_expiry_days": 365, "hourly_recon": true, "rate_limit": 10000, "earn_rate": 100}'::JSONB
);

-- Insert membership tiers
INSERT INTO membership.tiers (merchant_id, name, display_order, min_points_lifetime, benefits, color_hex) VALUES
(1, 'Bronze', 1, 0, '{"point_multiplier": 1.0, "free_shipping_threshold": 500000}'::JSONB, '#CD7F32'),
(1, 'Silver', 2, 10000, '{"point_multiplier": 1.2, "free_shipping_threshold": 300000, "birthday_bonus": 500}'::JSONB, '#C0C0C0'),
(1, 'Gold', 3, 50000, '{"point_multiplier": 1.5, "free_shipping": true, "birthday_bonus": 1000}'::JSONB, '#FFD700'),
(1, 'Platinum', 4, 100000, '{"point_multiplier": 2.0, "free_shipping": true, "birthday_bonus": 2000, "priority_support": true}'::JSONB, '#E5E4E2');

-- Insert reward categories
INSERT INTO reward.categories (merchant_id, name, icon_url, display_order) VALUES
(1, 'Electronics', 'https://example.com/icons/electronics.png', 1),
(1, 'Fashion', 'https://example.com/icons/fashion.png', 2),
(1, 'Food & Beverage', 'https://example.com/icons/food.png', 3),
(1, 'Travel', 'https://example.com/icons/travel.png', 4);

-- Insert sample rewards
INSERT INTO reward.items (merchant_id, category_id, name, description, image_url, points_required, stock_quantity, is_featured) VALUES
(1, 1, 'Wireless Earbuds', 'Premium wireless earbuds with noise cancellation', 'https://example.com/rewards/earbuds.jpg', 5000, 100, TRUE),
(1, 2, 'Fashion Voucher 500K', '500,000 VND voucher for fashion items', 'https://example.com/rewards/fashion-voucher.jpg', 3000, 500, TRUE),
(1, 3, 'Coffee Voucher', 'Free coffee at partner cafes', 'https://example.com/rewards/coffee.jpg', 500, 1000, FALSE);

COMMIT;
