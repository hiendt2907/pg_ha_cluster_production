# Database Design - Loyalty Multi-Merchant System

## Kiến trúc tối ưu cho High-Throughput Loyalty System

### 1. Core Principles
- **Append-only ledger**: Point transactions là append-only (không update), đảm bảo audit trail
- **Materialized balance**: Cache số dư trong bảng riêng để query nhanh
- **Partitioning**: Partition transactions theo thời gian (monthly) để tối ưu query và maintenance
- **Idempotency**: Dùng `idempotency_key` để tránh duplicate transactions
- **Indexing strategy**: Composite indexes cho query patterns phổ biến

### 2. Schema Design

#### Schema Organization
```
merchant.*     - Merchant management, API keys, configuration
customer.*     - Customer accounts per merchant
point.*        - Point ledger, balances, expiry rules
voucher.*      - Voucher issuance, redemption
accounting.*   - Daily reconciliation, reports
audit.*        - Audit logs, compliance
```

#### Core Tables

**merchants** (merchant.merchants)
- merchant_id (PK)
- merchant_code (unique, indexed)
- name, email, phone
- api_key_hash (hashed JWT secret)
- status (active/suspended)
- config (JSONB) - rate limits, point expiry rules
- created_at, updated_at

**customers** (customer.customers)
- customer_id (PK)
- merchant_id (FK, indexed)
- external_customer_id (merchant's customer ID, indexed)
- email, phone (nullable, indexed)
- metadata (JSONB) - flexible data
- created_at, updated_at
- UNIQUE(merchant_id, external_customer_id)

**point_ledger** (point.ledger) - **PARTITIONED by created_at (monthly)**
- ledger_id (PK, BIGSERIAL)
- merchant_id (FK, indexed)
- customer_id (FK, indexed)
- transaction_type (ENUM: earn, burn, refund, expire, adjust)
- points (can be +/-)
- idempotency_key (unique, indexed) - prevent duplicates
- reference_id (order_id, voucher_id, etc)
- description
- expired_at (for earned points)
- created_at (partition key)
- metadata (JSONB)

**point_balances** (point.balances) - **Materialized view** (updated via triggers/procedures)
- customer_id (PK)
- merchant_id (indexed)
- total_points (current balance)
- lifetime_earned
- lifetime_burned
- last_updated_at

**vouchers** (voucher.vouchers)
- voucher_id (PK)
- merchant_id (FK, indexed)
- code (unique, indexed)
- type (discount_percent, discount_fixed, free_shipping, etc)
- value
- min_purchase_amount
- max_discount_amount
- usage_limit (total uses allowed)
- usage_count (current uses)
- valid_from, valid_until
- status (active, expired, disabled)
- created_at

**voucher_redemptions** (voucher.redemptions)
- redemption_id (PK)
- voucher_id (FK, indexed)
- customer_id (FK, indexed)
- order_reference
- redeemed_at
- UNIQUE(voucher_id, customer_id) if single-use per customer

**daily_accounting** (accounting.daily_summary) - **Auto-generated each day**
- summary_id (PK)
- merchant_id (FK, indexed)
- business_date (DATE, indexed)
- total_earned_points
- total_burned_points
- total_refunded_points
- total_expired_points
- net_change
- created_at

### 3. Optimization Strategies

#### Indexes
```sql
-- High-cardinality lookups
CREATE INDEX idx_customers_merchant_external ON customer.customers(merchant_id, external_customer_id);
CREATE INDEX idx_ledger_customer_created ON point.ledger(customer_id, created_at DESC);
CREATE INDEX idx_ledger_merchant_created ON point.ledger(merchant_id, created_at DESC);
CREATE INDEX idx_ledger_idempotency ON point.ledger(idempotency_key) WHERE idempotency_key IS NOT NULL;

-- Balance queries
CREATE INDEX idx_balances_merchant ON point.balances(merchant_id);

-- Voucher lookups
CREATE INDEX idx_vouchers_code ON voucher.vouchers(code) WHERE status = 'active';
CREATE INDEX idx_vouchers_merchant_status ON voucher.vouchers(merchant_id, status);
```

#### Partitioning Strategy
```sql
-- Auto-create monthly partitions for point_ledger
CREATE TABLE point.ledger_2025_01 PARTITION OF point.ledger
    FOR VALUES FROM ('2025-01-01') TO ('2025-02-01');
-- ... (automated via pg_partman or cron job)
```

#### Materialized Balance Updates
```sql
-- Function to update balance (called in transaction)
CREATE OR REPLACE FUNCTION point.update_balance(
    p_customer_id INT,
    p_points BIGINT
) RETURNS VOID AS $$
BEGIN
    INSERT INTO point.balances (customer_id, merchant_id, total_points, lifetime_earned, lifetime_burned)
    SELECT p_customer_id, merchant_id,
           CASE WHEN p_points > 0 THEN p_points ELSE 0 END,
           CASE WHEN p_points > 0 THEN p_points ELSE 0 END,
           CASE WHEN p_points < 0 THEN ABS(p_points) ELSE 0 END
    FROM customer.customers WHERE customer_id = p_customer_id
    ON CONFLICT (customer_id) DO UPDATE SET
        total_points = point.balances.total_points + p_points,
        lifetime_earned = point.balances.lifetime_earned + CASE WHEN p_points > 0 THEN p_points ELSE 0 END,
        lifetime_burned = point.balances.lifetime_burned + CASE WHEN p_points < 0 THEN ABS(p_points) ELSE 0 END,
        last_updated_at = NOW();
END;
$$ LANGUAGE plpgsql;
```

### 4. Transaction Patterns

#### Earn Points (Idempotent)
```python
# 1. Check idempotency_key
# 2. INSERT into ledger
# 3. Call update_balance()
# 4. Return transaction
```

#### Burn Points (with expiry FIFO)
```python
# 1. Check balance >= points to burn
# 2. SELECT available points (not expired, FIFO by created_at)
# 3. INSERT burn transaction
# 4. Call update_balance()
# 5. Return transaction
```

#### Refund Points
```python
# 1. Find original burn transaction
# 2. INSERT refund transaction (reverse)
# 3. Call update_balance()
```

### 5. Daily Accounting Job (APScheduler)
- Run at 00:05 daily
- Aggregate yesterday's transactions by merchant
- INSERT into accounting.daily_summary
- Check voucher expiry, mark as expired
- Check point expiry, create expire transactions

### 6. Performance Targets
- **Point transaction insert**: < 10ms (99th percentile)
- **Balance query**: < 5ms
- **Transaction history (paginated)**: < 20ms
- **Voucher validation**: < 15ms
- **Daily accounting**: < 60s for 1M transactions/day

### 7. Security Considerations
- JWT per merchant with scoped claims (merchant_id)
- Rate limiting per merchant (configurable)
- Audit all mutations to audit.logs
- Encrypt sensitive merchant config in JSONB

