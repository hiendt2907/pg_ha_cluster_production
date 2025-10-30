# Database Load Balancing Configuration

## Architecture

```
┌──────────────┐
│ Loyalty API  │
└──────┬───────┘
       │
       ├─────── WRITE ──────► pgpool-1:5432 ──────► pg-1 (PRIMARY)
       │
       └─────── READ ───────┬─► pgpool-1:5432 ─┬──► pg-2 (STANDBY)
                            │                  │
                            └─► pgpool-2:5432 ─┴──► pg-3 (STANDBY)
                                                   └► pg-4 (STANDBY)
```

## Configuration

### Write Operations (Primary)
- **Target**: `pgpool-1:5432`
- **User**: `app_readwrite`
- **Pool Size**: 20 connections
- **Max Overflow**: 10
- **Routes to**: pg-1 (PRIMARY)

### Read Operations (Load Balanced)
- **Targets**: 
  - `pgpool-1:5432` (Round-robin selection)
  - `pgpool-2:5432` (Round-robin selection)
- **User**: `app_readonly`
- **Pool Size**: 30 connections per pgpool instance
- **Max Overflow**: 15 per instance
- **Routes to**: pg-2, pg-3, pg-4 (STANDBYS)

## Load Balancing Strategy

### Application-Level (Python)
```python
# Random selection between pgpool-1 and pgpool-2 for each read request
read_engines = [
    create_async_engine("postgresql+asyncpg://...@pgpool-1:5432/loyalty"),
    create_async_engine("postgresql+asyncpg://...@pgpool-2:5432/loyalty"),
]

# Round-robin via random.choice()
async def get_db_read():
    session_maker = random.choice(read_session_makers)
    async with session_maker() as session:
        yield session
```

### PgPool-Level (Backend)
Each pgpool instance further load balances across available STANDBY nodes:
- **pgpool-1**: Distributes reads to pg-2, pg-3, pg-4
- **pgpool-2**: Distributes reads to pg-2, pg-3, pg-4

## Benefits

1. **Double Load Balancing**: 
   - Application level: Distributes requests across 2 pgpool instances
   - PgPool level: Each pgpool distributes to 3 standby nodes

2. **High Availability**:
   - If pgpool-1 fails, app can still use pgpool-2
   - If one standby fails, traffic automatically rerouted

3. **Scalability**:
   - Total read capacity: 2 pgpool × 3 standbys = 6x read throughput
   - Easy to add more pgpool instances

4. **Connection Pooling**:
   - 30 connections × 2 pgpool = 60 concurrent read connections
   - Reduces database connection overhead

## Environment Variables

```bash
# Write (PRIMARY via pgpool-1)
DATABASE_URL=postgresql+asyncpg://app_readwrite:password@pgpool-1:5432/loyalty

# Read (STANDBYS via pgpool-1 + pgpool-2)
DATABASE_READ_URLS=postgresql+asyncpg://app_readonly:password@pgpool-1:5432/loyalty,postgresql+asyncpg://app_readonly:password@pgpool-2:5432/loyalty
```

## Monitoring

### Check Load Distribution
```bash
# Check pgpool-1 stats
docker exec pgpool-1 psql -U postgres -c "SHOW POOL_NODES;"

# Check pgpool-2 stats
docker exec pgpool-2 psql -U postgres -c "SHOW POOL_NODES;"

# Check active connections per backend
docker exec pgpool-1 psql -U postgres -c "SHOW POOL_PROCESSES;"
docker exec pgpool-2 psql -U postgres -c "SHOW POOL_PROCESSES;"
```

### Health Check
```bash
# Test write (should hit pg-1)
curl -X POST http://localhost:8000/api/v1/merchant/points/earn \
  -H "Authorization: Bearer TOKEN" \
  -d '{"external_customer_id": "TEST", "points": 100, "idempotency_key": "test-1"}'

# Test read (should distribute across pg-2, pg-3, pg-4 via both pgpools)
for i in {1..10}; do
  curl http://localhost:8000/api/v1/member/points/balance \
    -H "Authorization: Bearer TOKEN"
done
```

## Performance Expectations

- **Write latency**: ~5-8ms (pgpool-1 → pg-1)
- **Read latency**: ~3-7ms (pgpool-1/2 → pg-2/3/4)
- **Read throughput**: 6x primary (2 pgpool × 3 standbys)
- **Concurrent read connections**: 60 (30 per pgpool × 2)

## Failover Scenarios

### Scenario 1: pgpool-1 fails
- Write operations: ❌ **FAIL** (need manual intervention or VIP failover)
- Read operations: ✅ **CONTINUE** (via pgpool-2)

### Scenario 2: pgpool-2 fails
- Write operations: ✅ **CONTINUE** (via pgpool-1)
- Read operations: ✅ **DEGRADED** (50% capacity, via pgpool-1 only)

### Scenario 3: One standby (e.g., pg-2) fails
- Write operations: ✅ **CONTINUE**
- Read operations: ✅ **DEGRADED** (66% capacity, pg-3 + pg-4 remain)

## Future Improvements

1. **Virtual IP (VIP)** for write failover:
   - Use Keepalived to create VIP for pgpool-1/pgpool-2
   - Automatic failover if pgpool-1 dies

2. **Weighted Load Balancing**:
   - Assign different weights to pgpool instances
   - Route more traffic to stronger nodes

3. **Health-based Routing**:
   - Check pgpool health before selection
   - Skip unhealthy instances automatically

4. **Metrics Collection**:
   - Track requests per pgpool instance
   - Monitor connection pool utilization
   - Alert on imbalanced distribution
