# Implementation Roadmap - Loyalty Multi-Merchant API

## ✅ COMPLETED

1. **Database Schema** (`schema.sql`)
   - All tables với partitioning, indexes, triggers
   - Schemas: merchant, customer, point, voucher, accounting, audit
   - Functions: update_balance_trigger(), expire_points()

2. **DB Design Documentation** (`DB_DESIGN.md`)
   - Architecture rationale
   - Optimization strategies
   - Performance targets

3. **Project Structure** (app/)
   - config.py - Pydantic settings ✅
   - database.py - Async SQLAlchemy với read/write engines ✅
   - __init__.py ✅

4. **Reference Code** (`reference_core_fastapi/`)
   - Copied from /root/core_fastapi
   - Patterns for auth, routers, dependencies

## 🔄 IN PROGRESS - Core Implementation

### Step 1: Models (app/models.py)

```python
"""
Complete SQLAlchemy models matching schema.sql
Key models: Merchant, Customer, PointLedger, PointBalance, Voucher, VoucherRedemption, DailySummary, AuditLog
"""
```

**Action needed:**
- Create models.py with all relationships
- Match schema.sql exactly (schemas, table names, columns)
- Use AsyncAttrs from database.Base

### Step 2: Schemas (app/schemas.py)

```python
"""
Pydantic schemas for request/response
Examples:
- MerchantAuth (merchant_code, api_key)
- TokenResponse (access_token, token_type)
- EarnPointsRequest (customer_id, points, idempotency_key, reference_id, description)
- PointBalanceResponse (customer_id, total_points, lifetime_earned, lifetime_burned)
- VoucherCreateRequest, VoucherRedeemRequest, etc
"""
```

### Step 3: Dependencies (app/dependencies.py)

```python
"""
JWT authentication dependency
- get_current_merchant(token: str) -> Merchant
- Validates JWT, extracts merchant_id claim
- Returns Merchant object from DB
"""
```

### Step 4: Services (app/services/)

**point_service.py**
```python
async def earn_points(db, merchant_id, customer_id, points, idempotency_key, ...):
    # Check idempotency
    # Insert ledger entry
    # Balance auto-updated via trigger
    # Return transaction

async def burn_points(db, merchant_id, customer_id, points, ...):
    # Check balance
    # Insert burn transaction
    # Return transaction

async def refund_points(db, merchant_id, original_ledger_id):
    # Find original burn
    # Insert refund (reverse points)
    # Return transaction

async def get_balance(db, customer_id):
    # Query point.balances
    # Return balance object

async def get_history(db, customer_id, limit, offset):
    # Query point.ledger with pagination
    # Return list of transactions
```

**voucher_service.py**
```python
async def create_voucher(db, merchant_id, code, type, value, ...):
    # Insert voucher
    # Return voucher

async def validate_voucher(db, code, merchant_id):
    # Check status, dates, usage_limit
    # Return validation result

async def redeem_voucher(db, code, customer_id, order_ref, ...):
    # Validate
    # Insert redemption
    # Increment usage_count
    # Return redemption
```

**accounting_service.py**
```python
async def run_daily_accounting(db, business_date):
    # Aggregate ledger by merchant for date
    # Insert daily_summary
    # Call expire_points()
    # Mark expired vouchers
```

### Step 5: Routers (app/routers/)

**auth.py**
```python
@router.post("/auth/token")
async def get_token(merchant_code: str, api_key: str):
    # Lookup merchant by code
    # Verify api_key (bcrypt)
    # Generate JWT with merchant_id claim
    # Return token
```

**points.py**
```python
@router.post("/api/v1/points/earn")
async def earn_points(request: EarnPointsRequest, merchant=Depends(get_current_merchant)):
    # Call point_service.earn_points()
    # Log to audit
    # Return transaction

@router.post("/api/v1/points/burn")
@router.post("/api/v1/points/refund")
@router.get("/api/v1/points/balance/{customer_id}")
@router.get("/api/v1/points/history/{customer_id}")
```

**vouchers.py**
```python
@router.post("/api/v1/vouchers")
@router.get("/api/v1/vouchers/{code}/validate")
@router.post("/api/v1/vouchers/{code}/redeem")
```

**customers.py**
```python
@router.post("/api/v1/customers")
@router.get("/api/v1/customers/{external_customer_id}")
@router.put("/api/v1/customers/{customer_id}")
```

**admin.py**
```python
@router.post("/api/v1/admin/accounting/daily")
async def trigger_daily_accounting():
    # Call accounting_service.run_daily_accounting()
    
@router.get("/api/v1/admin/accounting/reports")
@router.get("/api/v1/admin/merchants")  # List all merchants
```

### Step 6: Main App (app/main.py)

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import init_db, close_db
from app.routers import auth, points, vouchers, customers, admin

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, tags=["Auth"])
app.include_router(points.router, tags=["Points"])
app.include_router(vouchers.router, tags=["Vouchers"])
app.include_router(customers.router, tags=["Customers"])
app.include_router(admin.router, tags=["Admin"])

@app.on_event("startup")
async def startup():
    # Initialize DB (dev only - use Alembic in prod)
    if settings.APP_ENV == "dev":
        await init_db()

@app.on_event("shutdown")
async def shutdown():
    await close_db()

@app.get("/")
async def health():
    return {"status": "ok", "service": "loyalty-api"}
```

## 📦 TODO - Deployment

### Docker Integration

**requirements.txt**
```
fastapi==0.104.1
uvicorn[standard]==0.24.0
sqlalchemy==2.0.23
asyncpg==0.29.0
pydantic-settings==2.1.0
python-jose[cryptography]==3.3.0
passlib[bcrypt]==1.7.4
python-multipart==0.0.6
apscheduler==3.10.4
```

**Dockerfile**
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**.env.example**
```
DATABASE_URL=postgresql+asyncpg://app_readwrite:password@pgpool-1:5432/loyalty_db
DATABASE_READ_URL=postgresql+asyncpg://app_readonly:password@pgpool-1:5432/loyalty_db
JWT_SECRET=change-me-in-production
APP_ENV=production
DEBUG=false
```

### docker-compose.yml (standalone test)

```yaml
version: '3.8'
services:
  loyalty-api:
    build: .
    ports:
      - "8000:8000"
    env_file:
      - .env
    depends_on:
      - pgpool-1  # Assumes pg_ha_cluster running
    networks:
      - pg_ha_network

networks:
  pg_ha_network:
    external: true
```

## 🧪 Testing

**tests/test_points.py**
```python
import pytest
from httpx import AsyncClient
from app.main import app

@pytest.mark.asyncio
async def test_earn_points():
    async with AsyncClient(app=app, base_url="http://test") as ac:
        # Get token
        token_resp = await ac.post("/auth/token", json={
            "merchant_code": "MERCHANT001",
            "api_key": "secret123"
        })
        token = token_resp.json()["access_token"]
        
        # Earn points
        resp = await ac.post("/api/v1/points/earn", headers={
            "Authorization": f"Bearer {token}"
        }, json={
            "customer_id": 1,
            "points": 100,
            "idempotency_key": "test-123",
            "description": "Test earn"
        })
        
        assert resp.status_code == 200
        data = resp.json()
        assert data["points"] == 100
```

## 📋 Summary

**Files to create:**
1. ✅ `schema.sql` - Complete
2. ✅ `DB_DESIGN.md` - Complete
3. ✅ `README.md` - Complete
4. ✅ `app/config.py` - Complete
5. ✅ `app/database.py` - Complete
6. ⏳ `app/models.py` - **NEED TO CREATE**
7. ⏳ `app/schemas.py` - **NEED TO CREATE**
8. ⏳ `app/dependencies.py` - **NEED TO CREATE**
9. ⏳ `app/services/point_service.py` - **NEED TO CREATE**
10. ⏳ `app/services/voucher_service.py` - **NEED TO CREATE**
11. ⏳ `app/services/accounting_service.py` - **NEED TO CREATE**
12. ⏳ `app/routers/auth.py` - **NEED TO CREATE**
13. ⏳ `app/routers/points.py` - **NEED TO CREATE**
14. ⏳ `app/routers/vouchers.py` - **NEED TO CREATE**
15. ⏳ `app/routers/customers.py` - **NEED TO CREATE**
16. ⏳ `app/routers/admin.py` - **NEED TO CREATE**
17. ⏳ `app/main.py` - **NEED TO CREATE**
18. ⏳ `requirements.txt` - **NEED TO CREATE**
19. ⏳ `Dockerfile` - **NEED TO CREATE**
20. ⏳ `.env.example` - **NEED TO CREATE**

**Estimated completion time:** 2-3 hours for a skilled developer

**Next immediate action:** Create `app/models.py` với complete SQLAlchemy models.

Bạn muốn tôi:
A) Tiếp tục tạo từng file còn lại (models, schemas, services, routers)?
B) Tạo 1 script để generate toàn bộ boilerplate code?
C) Tạo simplified version với minimum viable features trước?
