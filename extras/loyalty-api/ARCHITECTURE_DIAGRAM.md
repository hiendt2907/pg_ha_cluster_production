# Loyalty API - Hot/Cold Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          MERCHANT API LAYER                                  │
│                     (FastAPI - Low Latency <10ms)                           │
└──────────────────┬──────────────────────────────────────────────────────────┘
                   │
                   │ JWT Auth (merchant_id claim)
                   ▼
    ┌──────────────────────────────────────────────────┐
    │         Point Service (app/services/)            │
    │  - earn_points()    - burn_points()             │
    │  - refund_points()  - get_balance()             │
    │  - get_history()                                 │
    └──────────┬──────────────────────────────────────┘
               │
               │ Write to HOT tables (~5ms)
               ▼
┌──────────────────────────────────────────────────────────────────┐
│                    HOT TABLES (merchant.*)                        │
│                  PostgreSQL - Write Optimized                    │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  📝 point_transactions_temp                                      │
│     - temp_tx_id (PK)                                            │
│     - merchant_id, customer_id, external_customer_id            │
│     - transaction_type (earn/burn/refund)                       │
│     - points                                                     │
│     - idempotency_key (UNIQUE)                                  │
│     - status (pending/reconciled/error/retry)                   │
│     - created_at                                                 │
│     ┌─────────────────────────────────────────┐                │
│     │ Trigger: update_balance_cache()         │                │
│     └─────────────────────────────────────────┘                │
│                                                                   │
│  ⚡ balances_cache                                               │
│     - customer_id (PK)                                          │
│     - available_points (fast read)                              │
│     - pending_points                                             │
│     - total_earned, total_burned                                │
│     - last_tx_at, last_sync_at                                  │
│                                                                   │
│  ❌ transaction_errors                                           │
│     - error_id (PK)                                             │
│     - temp_tx_id (FK)                                           │
│     - error_type, error_message                                 │
│     - retry_count, next_retry_at                                │
│                                                                   │
└──────────────────────────────────────────────────────────────────┘
                   │
                   │ Response to merchant (<10ms)
                   ▼
         ┌─────────────────────────┐
         │   {"status": "success",  │
         │    "temp_tx_id": 123,   │
         │    "points": 100}        │
         └─────────────────────────┘


═══════════════════════════════════════════════════════════════════


┌──────────────────────────────────────────────────────────────────┐
│              BACKGROUND JOBS (APScheduler)                        │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  ⏰ Hourly Reconciliation (every :05)                            │
│     ┌──────────────────────────────────────────┐                │
│     │ ReconciliationService.hourly()           │                │
│     │ - SELECT pending from hot tables         │                │
│     │ - Validate transactions                   │                │
│     │ - INSERT to cold ledger                   │                │
│     │ - UPDATE status = 'reconciled'           │                │
│     │ - Log errors for retry                    │                │
│     │ - Sync accounting balances                │                │
│     └──────────────────────────────────────────┘                │
│                                                                   │
│  ⏰ Daily Accounting (00:05)                                     │
│     ┌──────────────────────────────────────────┐                │
│     │ ReconciliationService.daily()            │                │
│     │ - Aggregate from cold ledger              │                │
│     │ - Generate daily_summary                  │                │
│     │ - Cleanup old hot records (>7 days)      │                │
│     │ - Expire vouchers/points                  │                │
│     └──────────────────────────────────────────┘                │
│                                                                   │
│  🔄 Retry Failed (every 10 min)                                  │
│     ┌──────────────────────────────────────────┐                │
│     │ ReconciliationService.retry_failed()     │                │
│     │ - SELECT errors with retry_count < max   │                │
│     │ - Retry reconciliation                    │                │
│     │ - Exponential backoff                     │                │
│     └──────────────────────────────────────────┘                │
│                                                                   │
└──────────────────┬──────────────────────────────────────────────┘
                   │
                   │ Move reconciled data
                   ▼
┌──────────────────────────────────────────────────────────────────┐
│                  COLD TABLES (accounting.*)                       │
│                PostgreSQL - Immutable Ledger                     │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  📊 point_ledger (PARTITIONED by transaction_time)              │
│     - ledger_id (PK)                                            │
│     - merchant_id, customer_id                                  │
│     - transaction_type, points                                   │
│     - source_temp_tx_id (link to hot)                           │
│     - reconciliation_batch_id                                    │
│     - transaction_time, reconciled_at                            │
│     ┌────────────────────────────────────┐                      │
│     │ Partitions:                        │                      │
│     │ - point_ledger_2025_10             │                      │
│     │ - point_ledger_2025_11             │                      │
│     │ - point_ledger_2025_12             │                      │
│     │ ... (auto-created monthly)         │                      │
│     └────────────────────────────────────┘                      │
│                                                                   │
│  💰 point_balances                                               │
│     - customer_id (PK)                                          │
│     - total_points (reconciled accurate)                        │
│     - lifetime_earned, lifetime_burned                          │
│     - last_reconciled_at                                         │
│                                                                   │
│  📈 daily_summary                                                │
│     - merchant_id, business_date                                │
│     - total_transactions, total_customers                        │
│     - total_earned/burned/refunded/expired                      │
│     - net_change, reconciliation_errors                         │
│                                                                   │
│  🔍 reconciliation.batches                                       │
│     - batch_id (PK)                                             │
│     - batch_type (hourly/daily/manual/retry)                   │
│     - start_time, end_time                                       │
│     - records_processed/success/error                           │
│     - duration_seconds                                           │
│                                                                   │
└──────────────────────────────────────────────────────────────────┘
                   │
                   │ Read for reports & admin
                   ▼
    ┌───────────────────────────────────────────┐
    │        ADMIN/REPORTING APIs               │
    │  - Daily summaries                         │
    │  - Complete audit trail                    │
    │  - Reconciliation status                   │
    │  - Error reports                           │
    └───────────────────────────────────────────┘


═══════════════════════════════════════════════════════════════════


┌──────────────────────────────────────────────────────────────────┐
│                    DATA FLOW TIMELINE                             │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  00:00 - Merchant calls API: POST /api/v1/points/earn           │
│  00:00.005 - Insert to merchant.point_transactions_temp         │
│  00:00.006 - Trigger updates merchant.balances_cache            │
│  00:00.008 - Return success to merchant ✅                      │
│                                                                   │
│  ... (up to 1 hour later)                                        │
│                                                                   │
│  01:05 - Hourly reconciliation job starts                        │
│  01:05.001 - SELECT pending transactions                         │
│  01:05.010 - INSERT to accounting.point_ledger                   │
│  01:05.015 - UPDATE status = 'reconciled'                       │
│  01:05.020 - Sync accounting.point_balances                      │
│  01:05.030 - Job complete (processed 10,000 txs in 30ms) ✅     │
│                                                                   │
│  ... (end of day)                                                 │
│                                                                   │
│  00:05 - Daily accounting job                                     │
│  00:05.001 - Aggregate ledger for yesterday                      │
│  00:05.100 - INSERT accounting.daily_summary                     │
│  00:05.150 - Cleanup old hot records                             │
│  00:05.200 - Job complete ✅                                     │
│                                                                   │
└──────────────────────────────────────────────────────────────────┘


═══════════════════════════════════════════════════════════════════


PERFORMANCE CHARACTERISTICS:

┌──────────────────────┬──────────────┬───────────────────────┐
│ Operation            │ Target       │ Data Source           │
├──────────────────────┼──────────────┼───────────────────────┤
│ Earn points          │ < 10ms       │ HOT: write + trigger  │
│ Burn points          │ < 15ms       │ HOT: check + write    │
│ Get balance          │ < 5ms        │ HOT: cache read       │
│ Get history (recent) │ < 20ms       │ HOT: temp table       │
│ Get history (full)   │ < 100ms      │ HOT + COLD: join      │
│ Hourly recon         │ < 60s        │ HOT → COLD batch      │
│ Daily accounting     │ < 5 min      │ COLD: aggregate       │
│ Reconciliation lag   │ < 1 hour     │ Scheduled job         │
└──────────────────────┴──────────────┴───────────────────────┘


SCALING:

Horizontal:
  - Read from PgPool standbys (balance queries)
  - Write to PgPool primary (point transactions)
  - Partition cold ledger by month (automatic)
  - Archive old partitions to S3

Vertical:
  - Hot tables: SSD, high IOPS
  - Cold tables: Sequential reads, can use HDD for old partitions
  - Separate reconciliation worker (CPU intensive)


MONITORING:

┌─────────────────────────────────────────────────────────────────┐
│ Key Metrics:                                                     │
│  - Pending transaction count (should be ~0 after hourly recon) │
│  - Error rate by merchant                                       │
│  - Reconciliation lag (time since oldest pending)               │
│  - Daily summary completeness                                    │
│  - Cache vs accounting balance drift                            │
└─────────────────────────────────────────────────────────────────┘
```
