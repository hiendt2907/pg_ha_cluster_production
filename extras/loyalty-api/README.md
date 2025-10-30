# Loyalty Multi-Merchant API

Production-ready FastAPI application for multi-merchant loyalty points system with:
- JWT merchant authentication
- Point earn/burn/refund operations (idempotent)
- Voucher issuance and redemption
- Daily accounting jobs
- PgPool HA PostgreSQL integration

## Architecture

```
loyalty-api/
├── app/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app entry
│   ├── config.py               # Pydantic settings
│   ├── database.py             # Async SQLAlchemy
│   ├── models.py               # DB models
│   ├── schemas.py              # Pydantic schemas
│   ├── dependencies.py         # JWT auth dependencies
│   ├── services/               # Business logic
│   │   ├── point_service.py
│   │   ├── voucher_service.py
│   │   └── accounting_service.py
│   └── routers/                # API endpoints
│       ├── auth.py
│       ├── points.py
│       ├── vouchers.py
│       ├── customers.py
│       └── admin.py
├── schema.sql                  # DB schema
├── .env                        # Environment variables
├── requirements.txt
├── Dockerfile
└── README.md
```

## Quick Start

### 1. Setup Database

```bash
# Run schema.sql against your PostgreSQL cluster
psql -h pgpool-1 -p 5432 -U postgres -f schema.sql
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your settings
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Run Application

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## API Documentation

Once running, visit:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Key Features

### Merchant Authentication (JWT)
- Each merchant has `merchant_code` and `api_key`
- JWT tokens with `merchant_id` claim
- All endpoints scoped to authenticated merchant

### Point Operations
- **Earn**: `POST /api/v1/points/earn` - Award points (idempotent with `idempotency_key`)
- **Burn**: `POST /api/v1/points/burn` - Deduct points (FIFO expiry)
- **Refund**: `POST /api/v1/points/refund` - Reverse burn transaction
- **Balance**: `GET /api/v1/points/balance/{customer_id}` - Get current balance
- **History**: `GET /api/v1/points/history/{customer_id}` - Transaction history

### Voucher Operations
- **Create**: `POST /api/v1/vouchers` - Issue new voucher
- **Validate**: `GET /api/v1/vouchers/{code}/validate` - Check if usable
- **Redeem**: `POST /api/v1/vouchers/{code}/redeem` - Use voucher

### Accounting
- **Daily Summary**: `POST /api/v1/admin/accounting/daily` - Run daily accounting job
- **Reports**: `GET /api/v1/admin/accounting/reports` - Get summaries

## Database Design Highlights

- **Partitioned ledger**: `point.ledger` partitioned by month for scalability
- **Materialized balances**: `point.balances` updated via trigger for fast reads
- **Idempotency**: Duplicate transactions prevented via `idempotency_key`
- **Audit trail**: All mutations logged to `audit.logs`

## Performance Targets

- Point transaction: <10ms (p99)
- Balance query: <5ms
- Concurrent requests: 1000+ req/s per merchant

## Production Deployment

See `Dockerfile` for containerized deployment.

Connect to PgPool for automatic failover:
```
DATABASE_URL=postgresql+asyncpg://app_readwrite:password@pgpool-1:5432/loyalty_db
DATABASE_READ_URL=postgresql+asyncpg://app_readonly:password@pgpool-1:5432/loyalty_db
```

## Background Jobs

Daily accounting job runs at 00:05:
- Aggregate yesterday's transactions
- Expire vouchers
- Expire points
- Generate `accounting.daily_summary`

## Security

- JWT secret per merchant (hashed in DB)
- Rate limiting per merchant (configurable)
- Audit logs for compliance
- Input validation via Pydantic

## Testing

```bash
pytest tests/ -v
```

## License

MIT
