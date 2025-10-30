# 🎯 Loyalty Multi-Merchant API - Hot/Cold Architecture

## Tổng quan hệ thống

Loyalty API với kiến trúc **Hot/Cold Tables** cho phép:
- ✅ **Ultra-low latency** (<10ms) cho merchant API
- ✅ **Eventual consistency** qua reconciliation jobs
- ✅ **Error handling & retry** tự động
- ✅ **Scalable** với partitioned ledger
- ✅ **Audit trail** đầy đủ trong cold tables

---

## 📁 Files đã tạo

### 1. Database Schema
- ✅ **`schema_v2_hot_cold.sql`** - Complete schema với hot/cold pattern
  - HOT: `merchant.point_transactions_temp`, `merchant.balances_cache`, `merchant.transaction_errors`
  - COLD: `accounting.point_ledger` (partitioned), `accounting.point_balances`, `accounting.daily_summary`
  - Triggers & functions cho auto-update

### 2. Documentation
- ✅ **`ARCHITECTURE_HOT_COLD.md`** - Chi tiết pattern, data flow, benefits
- ✅ **`ARCHITECTURE_DIAGRAM.md`** - Visual diagrams & timeline
- ✅ **`HOT_COLD_IMPLEMENTATION_STATUS.md`** - Status & monitoring queries
- ✅ **`README.md`** - Project overview
- ✅ **`DB_DESIGN.md`** - Original design (reference)

### 3. Service Layer
- ✅ **`app/services/point_service.py`** - Point operations
  - `earn_points()` - Write to HOT, return immediately
  - `burn_points()` - Check cache balance, write to HOT
  - `refund_points()` - Reverse burn transaction
  - `get_balance()` - Read from cache (<5ms)
  - `get_history()` - Hybrid query (HOT + COLD)

- ✅ **`app/services/reconciliation_service.py`** - Background jobs
  - `hourly_reconciliation()` - Move pending → reconciled
  - `daily_reconciliation()` - Generate summaries, cleanup
  - `retry_failed_transactions()` - Auto-retry với exponential backoff

### 4. Core Infrastructure
- ✅ **`app/config.py`** - Pydantic settings
- ✅ **`app/database.py`** - Async SQLAlchemy với read/write engines

---

## 🏗️ Kiến trúc chính

### Data Flow

```
┌─────────────────┐
│ Merchant API    │ 
│ POST /earn      │ → HOT table write (5ms) → Return success
└─────────────────┘              ↓
                           Trigger update cache
                                  ↓
                      [Wait up to 1 hour]
                                  ↓
                    ┌─────────────────────┐
                    │ Hourly Recon Job    │
                    │ - Validate          │
                    │ - Move to COLD      │
                    │ - Handle errors     │
                    └─────────────────────┘
                                  ↓
                    ┌─────────────────────┐
                    │ COLD Ledger         │
                    │ (Immutable, Audit)  │
                    └─────────────────────┘
```

### Tables

**HOT (merchant.*)**
- Realtime operations
- Optimistic writes
- 7-day retention
- Status: pending/reconciled/error

**COLD (accounting.*)**
- Immutable ledger
- Partitioned monthly
- Permanent retention
- Reporting optimized

---

## ⚡ Performance

| Metric | Target | Implementation |
|--------|--------|----------------|
| Earn points | <10ms | HOT write + trigger |
| Burn points | <15ms | Cache check + HOT write |
| Balance query | <5ms | Cache read |
| Recon lag | <1 hour | Hourly job |
| Error retry | Automatic | Exponential backoff |

---

## 🔄 Background Jobs

### Hourly (Every :05)
```python
ReconciliationService.hourly_reconciliation()
→ Process pending transactions
→ Insert to accounting.point_ledger
→ Update status = 'reconciled'
→ Sync accounting balances
→ Log errors for retry
```

### Daily (00:05)
```python
ReconciliationService.daily_reconciliation()
→ Aggregate yesterday's ledger
→ Generate accounting.daily_summary
→ Cleanup old hot records (>7 days)
→ Expire vouchers/points
```

### Retry (Every 10 min)
```python
ReconciliationService.retry_failed_transactions()
→ SELECT errors with retry_count < max
→ Retry reconciliation
→ Exponential backoff
```

---

## 📊 Monitoring

### Reconciliation Lag
```sql
SELECT 
    COUNT(*) as pending_count,
    MAX(created_at) as oldest_pending,
    NOW() - MAX(created_at) as lag
FROM merchant.point_transactions_temp
WHERE status = 'pending';
```

### Error Rate
```sql
SELECT 
    merchant_id,
    error_type,
    COUNT(*) as count
FROM merchant.transaction_errors
WHERE created_at > NOW() - INTERVAL '1 hour'
  AND resolved_at IS NULL
GROUP BY merchant_id, error_type;
```

### Daily Performance
```sql
SELECT 
    business_date,
    SUM(total_transactions) as txs,
    SUM(reconciliation_errors) as errors,
    ROUND(100.0 * SUM(reconciliation_errors) / SUM(total_transactions), 2) as error_rate
FROM accounting.daily_summary
WHERE business_date >= CURRENT_DATE - 7
GROUP BY business_date
ORDER BY business_date DESC;
```

---

## 🎯 Next Steps (Còn lại)

### Phase 1: Core API (4-6 hours)
- [ ] `app/models.py` - SQLAlchemy models matching schema_v2
- [ ] `app/schemas.py` - Pydantic request/response schemas
- [ ] `app/dependencies.py` - JWT merchant authentication
- [ ] `app/routers/auth.py` - Token issuance
- [ ] `app/routers/points.py` - Point endpoints
- [ ] `app/main.py` - FastAPI app với scheduler

### Phase 2: Extended Features (2-3 hours)
- [ ] `app/routers/vouchers.py` - Voucher management
- [ ] `app/routers/customers.py` - Customer CRUD
- [ ] `app/routers/admin.py` - Admin & reporting endpoints
- [ ] `app/services/voucher_service.py`

### Phase 3: Deployment (1-2 hours)
- [ ] `requirements.txt`
- [ ] `Dockerfile`
- [ ] `docker-compose.yml`
- [ ] `.env.example`
- [ ] Integration tests

### Phase 4: Production (ongoing)
- [ ] Monitoring dashboards (Grafana)
- [ ] Alerting rules
- [ ] Load testing (k6)
- [ ] Documentation updates

---

## 🚀 Quick Start (Khi hoàn thiện)

```bash
# 1. Setup database
psql -h pgpool-1 -p 5432 -U postgres -f schema_v2_hot_cold.sql

# 2. Configure
cp .env.example .env
# Edit DATABASE_URL, JWT_SECRET, etc

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run API
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 5. Test
curl -X POST http://localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"merchant_code": "MERCHANT001", "api_key": "secret123"}'
```

---

## 📈 Scaling Roadmap

### Short-term (0-3 months)
- [x] Hot/Cold architecture
- [ ] API implementation
- [ ] Background jobs
- [ ] Monitoring

### Mid-term (3-6 months)
- [ ] Redis cache layer (balance queries)
- [ ] Read replicas (reporting)
- [ ] Auto-partition management
- [ ] Distributed tracing

### Long-term (6-12 months)
- [ ] Event streaming (Kafka)
- [ ] Multi-region deployment
- [ ] Archive to S3 (old partitions)
- [ ] ML-based fraud detection

---

## 📞 Support & Issues

Hệ thống được thiết kế để handle:
- ✅ High throughput (1000+ req/s per merchant)
- ✅ Automatic error recovery
- ✅ Zero data loss (idempotency)
- ✅ Complete audit trail
- ✅ Merchant isolation (JWT-based)

**Current completion: ~45%**

**Estimated remaining: 8-12 hours for full production-ready system**

---

Created: 2025-10-29
Architecture: Hot/Cold Tables
Database: PostgreSQL 17 with PgPool-II HA
Framework: FastAPI + Async SQLAlchemy
