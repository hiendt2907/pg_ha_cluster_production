# Hot/Cold Table Architecture - Loyalty System

## Vấn đề cần giải quyết

1. **Latency**: Point transactions phải < 10ms, không thể chờ accounting logic phức tạp
2. **Error handling**: Transaction có thể fail, cần retry mechanism
3. **Reconciliation**: Merchant cần realtime data, accounting cần eventual consistency
4. **Reporting**: End-of-day/month reports không ảnh hưởng realtime operations

## Giải pháp: Hot/Cold Table Pattern

```
┌─────────────────────────────────────────────────────────────────┐
│                     MERCHANT API REQUEST                         │
│                  (earn/burn/refund points)                       │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ▼
         ┌───────────────────────────────┐
         │   HOT TABLES (merchant.*)      │
         │   - Instant write (~5ms)       │
         │   - Minimal validation         │
         │   - Error tolerance            │
         └───────────┬───────────────────┘
                     │
                     │ Response immediately
                     ▼
         ┌───────────────────────────────┐
         │   Return success to merchant   │
         └───────────────────────────────┘
                     
                     
      BACKGROUND JOBS (Hourly/Daily)
                     │
                     ▼
         ┌───────────────────────────────┐
         │  RECONCILIATION PROCESS        │
         │  - Validate hot transactions   │
         │  - Handle errors/retries       │
         │  - Move to cold tables         │
         └───────────┬───────────────────┘
                     │
                     ▼
         ┌───────────────────────────────┐
         │   COLD TABLES (accounting.*)   │
         │   - Immutable ledger           │
         │   - Complete audit trail       │
         │   - Reporting optimized        │
         └───────────────────────────────┘
```

## Schema Design

### HOT SCHEMA (merchant.*)
**Mục đích**: Low-latency writes, merchant-facing data

```sql
-- merchant.point_transactions_temp (HOT)
-- Receives all point operations immediately
CREATE TABLE merchant.point_transactions_temp (
    temp_tx_id BIGSERIAL PRIMARY KEY,
    merchant_id INT NOT NULL,
    customer_id INT NOT NULL,
    external_customer_id VARCHAR(255), -- Merchant's customer ID
    transaction_type VARCHAR(20) NOT NULL, -- earn, burn, refund
    points BIGINT NOT NULL,
    idempotency_key VARCHAR(255) UNIQUE,
    reference_id VARCHAR(255), -- order_id, etc
    description TEXT,
    metadata JSONB DEFAULT '{}',
    
    -- Status tracking
    status VARCHAR(20) DEFAULT 'pending', -- pending, reconciled, error, retry
    error_message TEXT,
    retry_count INT DEFAULT 0,
    
    -- Timestamps
    created_at TIMESTAMP DEFAULT NOW(),
    reconciled_at TIMESTAMP,
    
    INDEX idx_temp_merchant_status (merchant_id, status),
    INDEX idx_temp_created (created_at),
    INDEX idx_temp_idempotency (idempotency_key) WHERE idempotency_key IS NOT NULL
);

-- merchant.balances_cache (HOT)
-- Real-time balance for merchant queries
CREATE TABLE merchant.balances_cache (
    customer_id INT PRIMARY KEY,
    merchant_id INT NOT NULL,
    external_customer_id VARCHAR(255),
    available_points BIGINT DEFAULT 0, -- Current usable points
    pending_points BIGINT DEFAULT 0, -- Points in reconciliation
    total_earned BIGINT DEFAULT 0,
    total_burned BIGINT DEFAULT 0,
    last_tx_at TIMESTAMP,
    last_sync_at TIMESTAMP, -- Last reconciliation
    
    INDEX idx_balance_merchant (merchant_id),
    INDEX idx_balance_external (merchant_id, external_customer_id)
);

-- merchant.vouchers_temp (HOT)
-- Active vouchers merchant can query quickly
CREATE TABLE merchant.vouchers_temp (
    voucher_id INT PRIMARY KEY,
    merchant_id INT NOT NULL,
    code VARCHAR(50) UNIQUE NOT NULL,
    type VARCHAR(20),
    value DECIMAL(10,2),
    usage_count INT DEFAULT 0,
    usage_limit INT,
    valid_until TIMESTAMP,
    status VARCHAR(20) DEFAULT 'active',
    
    INDEX idx_voucher_code_active (code) WHERE status = 'active',
    INDEX idx_voucher_merchant (merchant_id, status)
);

-- merchant.transaction_errors (HOT)
-- Capture failed transactions for retry
CREATE TABLE merchant.transaction_errors (
    error_id BIGSERIAL PRIMARY KEY,
    temp_tx_id BIGINT REFERENCES merchant.point_transactions_temp(temp_tx_id),
    merchant_id INT NOT NULL,
    error_type VARCHAR(50), -- validation_error, balance_insufficient, system_error
    error_message TEXT,
    retry_count INT DEFAULT 0,
    max_retries INT DEFAULT 3,
    next_retry_at TIMESTAMP,
    resolved_at TIMESTAMP,
    
    INDEX idx_error_retry (next_retry_at) WHERE resolved_at IS NULL,
    INDEX idx_error_merchant (merchant_id, resolved_at)
);
```

### COLD SCHEMA (accounting.*)
**Mục đích**: Immutable ledger, reporting, compliance

```sql
-- accounting.point_ledger (COLD, PARTITIONED)
-- Final immutable ledger after reconciliation
CREATE TABLE accounting.point_ledger (
    ledger_id BIGSERIAL,
    merchant_id INT NOT NULL,
    customer_id INT NOT NULL,
    transaction_type VARCHAR(20) NOT NULL,
    points BIGINT NOT NULL,
    idempotency_key VARCHAR(255),
    reference_id VARCHAR(255),
    description TEXT,
    
    -- Source tracking
    source_temp_tx_id BIGINT, -- Links back to hot table
    reconciliation_batch_id BIGINT,
    
    -- Timestamps
    transaction_time TIMESTAMP NOT NULL, -- Original time
    reconciled_at TIMESTAMP DEFAULT NOW(),
    
    metadata JSONB DEFAULT '{}',
    
    PRIMARY KEY (ledger_id, transaction_time)
) PARTITION BY RANGE (transaction_time);

-- Monthly partitions (auto-created)
CREATE TABLE accounting.point_ledger_2025_10 PARTITION OF accounting.point_ledger
    FOR VALUES FROM ('2025-10-01') TO ('2025-11-01');
-- ... etc

-- accounting.point_balances (COLD)
-- Reconciled accurate balance (updated hourly/daily)
CREATE TABLE accounting.point_balances (
    customer_id INT PRIMARY KEY,
    merchant_id INT NOT NULL,
    total_points BIGINT DEFAULT 0,
    lifetime_earned BIGINT DEFAULT 0,
    lifetime_burned BIGINT DEFAULT 0,
    last_reconciled_at TIMESTAMP,
    
    INDEX idx_accounting_balance_merchant (merchant_id)
);

-- accounting.daily_summary (COLD)
-- Daily rollups for reporting
CREATE TABLE accounting.daily_summary (
    summary_id SERIAL PRIMARY KEY,
    merchant_id INT NOT NULL,
    business_date DATE NOT NULL,
    total_transactions INT,
    total_earned_points BIGINT,
    total_burned_points BIGINT,
    total_refunded_points BIGINT,
    net_change BIGINT,
    active_customers INT,
    reconciliation_errors INT,
    created_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(merchant_id, business_date),
    INDEX idx_summary_merchant_date (merchant_id, business_date DESC)
);

-- accounting.reconciliation_batches
-- Track reconciliation runs
CREATE TABLE accounting.reconciliation_batches (
    batch_id BIGSERIAL PRIMARY KEY,
    batch_type VARCHAR(20), -- hourly, daily, manual
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL,
    records_processed INT,
    records_success INT,
    records_error INT,
    completed_at TIMESTAMP,
    
    INDEX idx_batch_completed (completed_at DESC)
);
```

## Data Flow

### 1. Real-time Transaction (Merchant API)

```python
# POST /api/v1/points/earn
async def earn_points(request: EarnRequest, merchant: Merchant):
    async with db.begin():
        # 1. Quick idempotency check
        existing = await db.execute(
            select(PointTransactionTemp)
            .where(PointTransactionTemp.idempotency_key == request.idempotency_key)
        )
        if existing:
            return existing  # Return cached result
        
        # 2. Insert to HOT table (< 5ms)
        temp_tx = PointTransactionTemp(
            merchant_id=merchant.id,
            external_customer_id=request.customer_id,
            transaction_type='earn',
            points=request.points,
            idempotency_key=request.idempotency_key,
            status='pending'
        )
        db.add(temp_tx)
        
        # 3. Update cache balance (optimistic)
        await db.execute(
            insert(BalanceCache)
            .values(
                customer_id=get_or_create_customer_id(request.customer_id),
                merchant_id=merchant.id,
                available_points=request.points,
                total_earned=request.points
            )
            .on_conflict(customer_id)
            .do_update(set_={
                'available_points': BalanceCache.available_points + request.points,
                'total_earned': BalanceCache.total_earned + request.points,
                'last_tx_at': now()
            })
        )
        
        await db.commit()
        
    # Return immediately (don't wait for reconciliation)
    return {"status": "success", "temp_tx_id": temp_tx.temp_tx_id, "points": request.points}
```

**Latency: ~5-10ms** ✅

### 2. Background Reconciliation (Hourly Job)

```python
# Runs every hour via APScheduler
async def hourly_reconciliation():
    batch = ReconciliationBatch(
        batch_type='hourly',
        start_time=now() - timedelta(hours=1),
        end_time=now()
    )
    db.add(batch)
    await db.flush()
    
    # Get pending transactions
    pending_txs = await db.execute(
        select(PointTransactionTemp)
        .where(
            PointTransactionTemp.status == 'pending',
            PointTransactionTemp.created_at >= batch.start_time,
            PointTransactionTemp.created_at < batch.end_time
        )
    )
    
    success_count = 0
    error_count = 0
    
    for temp_tx in pending_txs:
        try:
            # Validate transaction
            await validate_transaction(temp_tx)
            
            # Move to COLD ledger
            ledger_entry = PointLedger(
                merchant_id=temp_tx.merchant_id,
                customer_id=temp_tx.customer_id,
                transaction_type=temp_tx.transaction_type,
                points=temp_tx.points,
                idempotency_key=temp_tx.idempotency_key,
                source_temp_tx_id=temp_tx.temp_tx_id,
                reconciliation_batch_id=batch.batch_id,
                transaction_time=temp_tx.created_at
            )
            db.add(ledger_entry)
            
            # Update temp status
            temp_tx.status = 'reconciled'
            temp_tx.reconciled_at = now()
            
            success_count += 1
            
        except ValidationError as e:
            # Log error for retry
            error = TransactionError(
                temp_tx_id=temp_tx.temp_tx_id,
                merchant_id=temp_tx.merchant_id,
                error_type='validation_error',
                error_message=str(e),
                next_retry_at=now() + timedelta(minutes=10)
            )
            db.add(error)
            
            temp_tx.status = 'error'
            temp_tx.error_message = str(e)
            error_count += 1
    
    # Update accounting balances
    await sync_accounting_balances(batch.start_time, batch.end_time)
    
    batch.records_processed = success_count + error_count
    batch.records_success = success_count
    batch.records_error = error_count
    batch.completed_at = now()
    
    await db.commit()
```

### 3. End-of-Day Accounting (Daily Job at 00:05)

```python
async def daily_accounting(business_date: date):
    # 1. Ensure all hourly reconciliations completed
    await wait_for_hourly_jobs()
    
    # 2. Aggregate from COLD ledger
    summary = await db.execute(
        select(
            PointLedger.merchant_id,
            func.count(PointLedger.ledger_id).label('total_transactions'),
            func.sum(case(
                (PointLedger.points > 0, PointLedger.points),
                else_=0
            )).label('total_earned'),
            func.sum(case(
                (PointLedger.points < 0, abs(PointLedger.points)),
                else_=0
            )).label('total_burned')
        )
        .where(
            func.date(PointLedger.transaction_time) == business_date
        )
        .group_by(PointLedger.merchant_id)
    )
    
    # 3. Insert daily summary
    for row in summary:
        daily = DailySummary(
            merchant_id=row.merchant_id,
            business_date=business_date,
            total_transactions=row.total_transactions,
            total_earned_points=row.total_earned,
            total_burned_points=row.total_burned,
            net_change=row.total_earned - row.total_burned
        )
        db.add(daily)
    
    # 4. Cleanup old HOT records (keep 7 days)
    await db.execute(
        delete(PointTransactionTemp)
        .where(
            PointTransactionTemp.status == 'reconciled',
            PointTransactionTemp.reconciled_at < now() - timedelta(days=7)
        )
    )
    
    await db.commit()
```

## Benefits

| Aspect | Hot Tables | Cold Tables |
|--------|-----------|-------------|
| **Write Speed** | ~5ms | ~50ms (with validation) |
| **Consistency** | Eventually consistent | Strongly consistent |
| **Use Case** | Merchant API queries | Accounting, reports, audit |
| **Data Retention** | 7-30 days | Permanent (partitioned) |
| **Error Handling** | Retry queue | Immutable once written |

## API Behavior

### Merchant Queries (Always use HOT tables)

```python
# GET /api/v1/points/balance/{customer_id}
# Returns from merchant.balances_cache
{
  "customer_id": "CUST123",
  "available_points": 1000,
  "pending_points": 50,  # In reconciliation
  "last_updated": "2025-10-29T10:30:00Z"
}

# GET /api/v1/points/history/{customer_id}
# Returns from merchant.point_transactions_temp (recent only)
# + accounting.point_ledger (historical)
```

### Admin/Reporting Queries (Use COLD tables)

```python
# GET /api/v1/admin/reports/daily?date=2025-10-28
# Returns from accounting.daily_summary

# GET /api/v1/admin/ledger?customer_id=123
# Returns from accounting.point_ledger (complete audit trail)
```

## Migration Strategy

1. **Phase 1**: Deploy hot tables, API writes to both hot + old schema
2. **Phase 2**: Enable reconciliation jobs
3. **Phase 3**: Migrate merchant queries to hot tables
4. **Phase 4**: Drop old schema when confident

## Monitoring

```sql
-- Check reconciliation lag
SELECT 
    COUNT(*) as pending_count,
    MAX(created_at) as oldest_pending
FROM merchant.point_transactions_temp
WHERE status = 'pending';

-- Error rate
SELECT 
    error_type,
    COUNT(*) as count
FROM merchant.transaction_errors
WHERE created_at > NOW() - INTERVAL '1 hour'
GROUP BY error_type;
```

## Performance Targets

- **Merchant API latency**: < 10ms (p99)
- **Reconciliation lag**: < 1 hour
- **Daily accounting completion**: < 5 minutes
- **Error rate**: < 0.1%
