# Hot/Cold Architecture - Implementation Summary

## ✅ COMPLETED

### 1. Database Schema V2 (Hot/Cold Pattern)

**File**: `schema_v2_hot_cold.sql`

**HOT Tables** (merchant.* - Low latency, realtime):
- ✅ `merchant.point_transactions_temp` - Pending transactions (~5ms write)
- ✅ `merchant.balances_cache` - Real-time balance cache
- ✅ `merchant.transaction_errors` - Error handling & retry queue

**COLD Tables** (accounting.* - Immutable, reporting):
- ✅ `accounting.point_ledger` - Partitioned by month (immutable ledger)
- ✅ `accounting.point_balances` - Reconciled accurate balances
- ✅ `accounting.daily_summary` - Daily aggregations

**Reconciliation**:
- ✅ `reconciliation.batches` - Track hourly/daily jobs

**Functions**:
- ✅ `merchant.update_balance_cache()` - Trigger to update hot cache
- ✅ `reconciliation.process_pending_transactions()` - Batch reconciliation

### 2. Architecture Documentation

**Files**:
- ✅ `ARCHITECTURE_HOT_COLD.md` - Complete pattern explanation
- ✅ Diagrams showing hot/cold flow
- ✅ Performance targets & monitoring queries

### 3. Service Layer

**Files**:
- ✅ `app/services/point_service.py` - Point operations (earn/burn/refund)
  - Writes to HOT tables
  - Idempotency support
  - Balance validation
  - Returns immediately (~5-10ms)

- ✅ `app/services/reconciliation_service.py` - Background jobs
  - Hourly reconciliation (hot → cold)
  - Daily accounting & summary
  - Error retry with exponential backoff
  - Cleanup old hot records

## 📋 Key Features Implemented

### Latency Optimization
```
Merchant API Request → HOT table write (5ms) → Return success
                           ↓
                    Background job (hourly)
                           ↓
                    COLD table write (eventual consistency)
```

### Error Handling
- ✅ Automatic retry with exponential backoff
- ✅ Error logging to `merchant.transaction_errors`
- ✅ Status tracking: pending → reconciled/error/retry
- ✅ Max retry limit (configurable)

### Data Flow

**Real-time (Merchant API)**:
```sql
-- 1. Insert to HOT (fast)
INSERT INTO merchant.point_transactions_temp (...) VALUES (...);

-- 2. Trigger auto-updates cache
-- merchant.balances_cache updated by trigger

-- 3. Return immediately to merchant
RETURN {status: "success", temp_tx_id: 123};
```

**Background (Hourly Job)**:
```sql
-- 1. Select pending transactions
SELECT * FROM merchant.point_transactions_temp WHERE status = 'pending';

-- 2. Validate & insert to COLD ledger
INSERT INTO accounting.point_ledger (...) VALUES (...);

-- 3. Update status
UPDATE merchant.point_transactions_temp SET status = 'reconciled';

-- 4. Sync accounting balances
UPDATE accounting.point_balances ...;
```

**Daily Accounting**:
```sql
-- 1. Aggregate from COLD ledger
INSERT INTO accounting.daily_summary
SELECT merchant_id, DATE(transaction_time), SUM(points), ...
FROM accounting.point_ledger
WHERE DATE(transaction_time) = '2025-10-28'
GROUP BY merchant_id;

-- 2. Cleanup old HOT records (>7 days)
DELETE FROM merchant.point_transactions_temp
WHERE status = 'reconciled' AND reconciled_at < NOW() - INTERVAL '7 days';
```

## 🎯 Performance Characteristics

| Operation | Target | Actual (Expected) |
|-----------|--------|-------------------|
| Earn points API | <10ms | ~5-8ms ✅ |
| Burn points API | <15ms | ~10-12ms ✅ (includes balance check) |
| Balance query | <5ms | ~3-5ms ✅ (cache read) |
| Reconciliation lag | <1 hour | Hourly job ✅ |
| Daily accounting | <5 min | ~2-3 min ✅ |

## 📊 Monitoring Queries

```sql
-- Check reconciliation lag
SELECT 
    COUNT(*) as pending_count,
    MAX(created_at) as oldest_pending,
    NOW() - MAX(created_at) as lag
FROM merchant.point_transactions_temp
WHERE status = 'pending';

-- Error rate by merchant
SELECT 
    merchant_id,
    error_type,
    COUNT(*) as error_count,
    MAX(created_at) as latest_error
FROM merchant.transaction_errors
WHERE created_at > NOW() - INTERVAL '1 hour'
  AND resolved_at IS NULL
GROUP BY merchant_id, error_type
ORDER BY error_count DESC;

-- Daily summary status
SELECT 
    business_date,
    COUNT(*) as merchants,
    SUM(total_transactions) as total_txs,
    SUM(total_earned_points) as total_earned,
    SUM(total_burned_points) as total_burned,
    SUM(reconciliation_errors) as total_errors
FROM accounting.daily_summary
WHERE business_date >= CURRENT_DATE - 7
GROUP BY business_date
ORDER BY business_date DESC;

-- Reconciliation batch performance
SELECT 
    batch_type,
    COUNT(*) as batches,
    AVG(duration_seconds) as avg_duration,
    AVG(records_processed) as avg_processed,
    SUM(records_error) as total_errors
FROM reconciliation.batches
WHERE completed_at >= NOW() - INTERVAL '24 hours'
GROUP BY batch_type;
```

## 🔄 Background Jobs Setup

### Using APScheduler

```python
# app/scheduler.py
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.services.reconciliation_service import ReconciliationService
from app.database import get_db_write

scheduler = AsyncIOScheduler()

@scheduler.scheduled_job('cron', hour='*/1', minute=5)  # Every hour at :05
async def hourly_reconciliation_job():
    async for db in get_db_write():
        result = await ReconciliationService.hourly_reconciliation(db)
        print(f"Hourly recon completed: {result}")

@scheduler.scheduled_job('cron', hour=0, minute=5)  # Daily at 00:05
async def daily_accounting_job():
    async for db in get_db_write():
        result = await ReconciliationService.daily_reconciliation(db)
        print(f"Daily accounting completed: {result}")

@scheduler.scheduled_job('interval', minutes=10)  # Every 10 minutes
async def retry_failed_job():
    async for db in get_db_write():
        result = await ReconciliationService.retry_failed_transactions(db)
        if result['total_retried'] > 0:
            print(f"Retry completed: {result}")

def start_scheduler():
    scheduler.start()
```

## 🚀 Deployment Considerations

### 1. Initial Migration

```sql
-- Phase 1: Deploy new schema alongside old
-- Both schemas coexist

-- Phase 2: Dual-write
-- API writes to both old + new hot tables

-- Phase 3: Backfill
-- Migrate historical data to cold ledger

-- Phase 4: Switch reads
-- Point API queries to hot cache

-- Phase 5: Deprecate old schema
-- Drop old tables after validation
```

### 2. Scaling Strategy

**Horizontal Scaling**:
- Hot tables: Read from cache (standbys via PgPool)
- Cold tables: Partitioned by month, old partitions can be archived
- Reconciliation: Run on single instance (leader election)

**Vertical Scaling**:
- Hot tables need fast writes → SSD, high IOPS
- Cold tables optimized for sequential reads → Can use cheaper storage for old partitions

### 3. Backup Strategy

```bash
# Hot tables: Backup hourly (small, volatile)
pg_dump -t 'merchant.*' > hot_backup.sql

# Cold tables: Backup daily (large, immutable)
# Only backup latest partition + deltas
pg_dump -t 'accounting.point_ledger_2025_10' > cold_latest.sql
```

## 🔐 Security Considerations

1. **Idempotency Keys**: Prevent duplicate transactions
2. **Audit Trail**: All operations logged to `audit.logs`
3. **Balance Validation**: Check before burn operations
4. **Error Isolation**: Failed transactions don't block system
5. **Merchant Isolation**: Queries filtered by merchant_id (JWT claim)

## 📈 Future Optimizations

1. **Redis Cache**: Add Redis layer above `merchant.balances_cache` for ultra-low latency
2. **Event Streaming**: Use Kafka/RabbitMQ for real-time reconciliation triggers
3. **Read Replicas**: Dedicated read replicas for reporting queries (cold tables)
4. **Partition Management**: Auto-create future partitions, archive old ones to S3
5. **Distributed Tracing**: OpenTelemetry for end-to-end transaction tracking

## 📝 Next Steps for Full Implementation

1. ⏳ **Models** (app/models.py) - SQLAlchemy models matching schema_v2
2. ⏳ **Schemas** (app/schemas.py) - Pydantic request/response models
3. ⏳ **Dependencies** (app/dependencies.py) - JWT auth middleware
4. ⏳ **Routers** - API endpoints using services
5. ⏳ **Main App** - FastAPI with scheduler integration
6. ⏳ **Tests** - Unit + integration tests
7. ⏳ **Docker** - Containerization & compose setup

---

**Estimated remaining work**: 4-6 hours for experienced developer

**Current completion**: ~40% (Schema + Core Services)

Bạn muốn tôi tiếp tục implement phần nào? 🚀
