# Railway Deployment - Environment Variables Guide

## 📋 DANH SÁCH ENVIRONMENT VARIABLES CẦN THIẾT

### 🔐 COMMON VARIABLES (Dùng chung cho tất cả services)

**Passwords (phải giống nhau trên tất cả services):**
```bash
POSTGRES_PASSWORD=your_secure_postgres_password
REPMGR_PASSWORD=your_secure_repmgr_password
APP_READONLY_PASSWORD=your_secure_readonly_password
APP_READWRITE_PASSWORD=your_secure_readwrite_password
```

---

## 🗄️ POSTGRESQL SERVICES

### Service: `pg-primary` (Primary Node)

```bash
# Node Identity (REQUIRED)
NODE_NAME=pg-1
NODE_ID=1

# Passwords (REQUIRED)
POSTGRES_PASSWORD=<same_as_above>
REPMGR_PASSWORD=<same_as_above>
APP_READONLY_PASSWORD=<same_as_above>
APP_READWRITE_PASSWORD=<same_as_above>

# Cluster Configuration (REQUIRED)
PEERS=pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal

# Optional (có defaults trong entrypoint.sh)
PGDATA=/var/lib/postgresql/data
REPMGR_DB=repmgr
REPMGR_USER=repmgr
POSTGRES_USER=postgres
PG_PORT=5432
PRIMARY_HINT=pg-1
RETRY_INTERVAL=5
RETRY_ROUNDS=180
IS_WITNESS=false
```

**❗ QUAN TRỌNG:**
- `NODE_NAME` và `NODE_ID` là **BẮT BUỘC** (script sẽ exit nếu thiếu)
- `PEERS` phải dùng Railway internal DNS: `<service-name>.railway.internal`
- Passwords phải giống hệt nhau trên tất cả nodes

---

### Service: `pg-standby-1` (Standby Node 1)

```bash
# Node Identity (REQUIRED)
NODE_NAME=pg-2
NODE_ID=2

# Passwords (REQUIRED - same as primary)
POSTGRES_PASSWORD=<same_as_primary>
REPMGR_PASSWORD=<same_as_primary>
APP_READONLY_PASSWORD=<same_as_primary>
APP_READWRITE_PASSWORD=<same_as_primary>

# Cluster Configuration (REQUIRED)
PEERS=pg-primary.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
PRIMARY_HINT=pg-primary.railway.internal

# Optional
PGDATA=/var/lib/postgresql/data
REPMGR_DB=repmgr
REPMGR_USER=repmgr
POSTGRES_USER=postgres
PG_PORT=5432
RETRY_INTERVAL=5
RETRY_ROUNDS=180
IS_WITNESS=false
```

**❗ KHÁC BIỆT với Primary:**
- `NODE_NAME=pg-2` (khác pg-1)
- `NODE_ID=2` (khác 1)
- `PEERS` không có chính nó, có `pg-primary.railway.internal`
- Có `PRIMARY_HINT` để biết Primary node

---

### Service: `pg-standby-2` (Standby Node 2)

```bash
# Node Identity (REQUIRED)
NODE_NAME=pg-3
NODE_ID=3

# Passwords (REQUIRED - same as primary)
POSTGRES_PASSWORD=<same_as_primary>
REPMGR_PASSWORD=<same_as_primary>
APP_READONLY_PASSWORD=<same_as_primary>
APP_READWRITE_PASSWORD=<same_as_primary>

# Cluster Configuration (REQUIRED)
PEERS=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-3.railway.internal
PRIMARY_HINT=pg-primary.railway.internal

# Optional (same as above)
PGDATA=/var/lib/postgresql/data
# ... rest same as pg-standby-1
```

---

### Service: `pg-standby-3` (Standby Node 3)

```bash
# Node Identity (REQUIRED)
NODE_NAME=pg-4
NODE_ID=4

# Passwords (REQUIRED - same as primary)
POSTGRES_PASSWORD=<same_as_primary>
REPMGR_PASSWORD=<same_as_primary>
APP_READONLY_PASSWORD=<same_as_primary>
APP_READWRITE_PASSWORD=<same_as_primary>

# Cluster Configuration (REQUIRED)
PEERS=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal
PRIMARY_HINT=pg-primary.railway.internal

# Optional (same as above)
PGDATA=/var/lib/postgresql/data
# ... rest same as pg-standby-1
```

---

## 🔀 PGPOOL SERVICES

### Service: `pgpool-1` (Load Balancer 1)

```bash
# Pgpool Identity (REQUIRED)
PGPOOL_NODE_ID=1
PGPOOL_HOSTNAME=pgpool-1

# Other Pgpool Node (REQUIRED)
OTHER_PGPOOL_HOSTNAME=pgpool-2.railway.internal
OTHER_PGPOOL_PORT=5432

# Passwords (REQUIRED - same as PostgreSQL)
POSTGRES_PASSWORD=<same_as_postgresql>
REPMGR_PASSWORD=<same_as_postgresql>
APP_READONLY_PASSWORD=<same_as_postgresql>
APP_READWRITE_PASSWORD=<same_as_postgresql>

# Optional (có defaults trong entrypoint.sh)
PGPOOL_PORT=5432
PCP_PORT=9898
```

**❗ QUAN TRỌNG:**
- `PGPOOL_NODE_ID` phải unique (1 cho pgpool-1, 2 cho pgpool-2)
- `OTHER_PGPOOL_HOSTNAME` dùng Railway internal DNS
- Pgpool sẽ tự động discover PostgreSQL nodes (pg-1, pg-2, pg-3, pg-4)

---

### Service: `pgpool-2` (Load Balancer 2)

```bash
# Pgpool Identity (REQUIRED)
PGPOOL_NODE_ID=2
PGPOOL_HOSTNAME=pgpool-2

# Other Pgpool Node (REQUIRED)
OTHER_PGPOOL_HOSTNAME=pgpool-1.railway.internal
OTHER_PGPOOL_PORT=5432

# Passwords (REQUIRED - same as PostgreSQL)
POSTGRES_PASSWORD=<same_as_postgresql>
REPMGR_PASSWORD=<same_as_postgresql>
APP_READONLY_PASSWORD=<same_as_postgresql>
APP_READWRITE_PASSWORD=<same_as_postgresql>

# Optional
PGPOOL_PORT=5432
PCP_PORT=9898
```

**❗ KHÁC BIỆT với pgpool-1:**
- `PGPOOL_NODE_ID=2` (khác 1)
- `PGPOOL_HOSTNAME=pgpool-2` (khác pgpool-1)
- `OTHER_PGPOOL_HOSTNAME=pgpool-1.railway.internal` (trỏ ngược lại)

---

## 🎯 RAILWAY-SPECIFIC MODIFICATIONS

### 1. Internal DNS Names

**Local (docker-compose):**
```bash
PEERS=pg-2,pg-3,pg-4
```

**Railway (PHẢI ĐỔI):**
```bash
PEERS=pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
```

### 2. Service Discovery

**Trong entrypoint.sh hiện tại:**
```bash
# Line 54-61: find_primary() function
find_primary() {
  IFS=',' read -ra peers <<<"$PEERS"
  for p in "${peers[@]}"; do
    local host=${p%:*}; local port=${p#*:}; [ "$host" = "$port" ] && port=5432
    # ...
  done
}
```

**Cần update cho Railway:**
```bash
# Pgpool entrypoint.sh line 59-75
find_primary() {
  local nodes="pg-1 pg-2 pg-3 pg-4"  # ← Cần đổi thành Railway DNS
  for node in $nodes; do
    # ...
  done
}
```

**❗ FIX REQUIRED:**
Đổi thành:
```bash
find_primary() {
  local nodes="pg-primary.railway.internal pg-standby-1.railway.internal pg-standby-2.railway.internal pg-standby-3.railway.internal"
  for node in $nodes; do
    # ...
  done
}
```

### 3. Hardcoded Node Names

**Trong pgpool/entrypoint.sh:**
```bash
# Line 59: Hardcoded nodes
local nodes="pg-1 pg-2 pg-3 pg-4"
```

**Cần thay bằng environment variable:**
```bash
# Thêm vào đầu file:
POSTGRESQL_NODES=${POSTGRESQL_NODES:-"pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal"}

# Trong function:
find_primary() {
  IFS=',' read -ra nodes <<<"$POSTGRESQL_NODES"
  for node in "${nodes[@]}"; do
    # ...
  done
}
```

**Thêm vào Railway env:**
```bash
POSTGRESQL_NODES=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
```

---

## ⚙️ VARIABLES ANALYZED FROM CODE

### From `entrypoint.sh` (PostgreSQL)

**Lines 6-20 - Required Variables:**
```bash
PGDATA                  # Default: /var/lib/postgresql/data
REPMGR_DB              # Default: repmgr
REPMGR_USER            # Default: repmgr
REPMGR_PASSWORD        # REQUIRED (line 8: ?ERROR)
POSTGRES_USER          # Default: postgres
POSTGRES_PASSWORD      # REQUIRED (line 10: ?ERROR)
APP_READONLY_PASSWORD  # REQUIRED (line 11: ?ERROR)
APP_READWRITE_PASSWORD # REQUIRED (line 12: ?ERROR)
PG_PORT                # Default: 5432
REPMGR_CONF            # Default: /etc/repmgr/repmgr.conf
IS_WITNESS             # Default: false
PRIMARY_HINT           # Default: pg-1 (cần đổi thành Railway DNS)
RETRY_INTERVAL         # Default: 5 (seconds)
RETRY_ROUNDS           # Default: 180 (total ~15 minutes)
LAST_PRIMARY_FILE      # Default: $PGDATA/last_known_primary
```

**Lines 23-32 - Mandatory Variables:**
```bash
NODE_NAME              # REQUIRED - Script exits if not set (line 24-27)
NODE_ID                # REQUIRED - Script exits if not set (line 29-32)
```

**Line 95 - PEERS Variable Usage:**
```bash
IFS=',' read -ra peers <<<"$PEERS"
# Format: host1:port,host2:port,host3:port
# Railway format: service1.railway.internal:5432,service2.railway.internal:5432
```

### From `pgpool/entrypoint.sh`

**Lines 7-14 - Required Variables:**
```bash
PGPOOL_NODE_ID          # Default: 1
PGPOOL_HOSTNAME         # Default: pgpool-1
OTHER_PGPOOL_HOSTNAME   # Default: pgpool-2
OTHER_PGPOOL_PORT       # Default: 9999
POSTGRES_PASSWORD       # REQUIRED (line 11: ?ERROR)
REPMGR_PASSWORD         # REQUIRED (line 12: ?ERROR)
APP_READONLY_PASSWORD   # REQUIRED (line 13: ?ERROR)
APP_READWRITE_PASSWORD  # REQUIRED (line 14: ?ERROR)
```

**Line 59 - Hardcoded Discovery (NEED FIX):**
```bash
local nodes="pg-1 pg-2 pg-3 pg-4"
# Cần đổi thành Railway DNS hoặc environment variable
```

---

## 🛠️ CODE CHANGES NEEDED FOR RAILWAY

### Change 1: PostgreSQL entrypoint.sh

**File:** `entrypoint.sh`
**Line 17:** Update PRIMARY_HINT default

**Before:**
```bash
: "${PRIMARY_HINT:=pg-1}"
```

**After:**
```bash
: "${PRIMARY_HINT:=${PRIMARY_HINT:-pg-1}}"
# Railway sẽ set: PRIMARY_HINT=pg-primary.railway.internal
```

### Change 2: Pgpool entrypoint.sh

**File:** `pgpool/entrypoint.sh`
**Lines 59-75:** Make node discovery configurable

**Before:**
```bash
find_primary() {
  local nodes="pg-1 pg-2 pg-3 pg-4"
  for node in $nodes; do
```

**After:**
```bash
find_primary() {
  # Get nodes from environment or use default
  local nodes_env="${POSTGRESQL_NODES:-pg-1,pg-2,pg-3,pg-4}"
  IFS=',' read -ra nodes <<<"$nodes_env"
  for node in "${nodes[@]}"; do
```

**Thêm vào đầu file (line 7):**
```bash
POSTGRESQL_NODES=${POSTGRESQL_NODES:-"pg-1,pg-2,pg-3,pg-4"}
```

**Railway env cho pgpool:**
```bash
POSTGRESQL_NODES=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
```

---

## 📝 COMPLETE RAILWAY ENV TEMPLATE

### `.env.railway` file:

```bash
# ============================================
# PostgreSQL HA Cluster - Railway Configuration
# ============================================

# -----------------
# COMMON PASSWORDS
# -----------------
# Generate strong passwords: openssl rand -base64 32
POSTGRES_PASSWORD=your_postgres_password_here_32chars
REPMGR_PASSWORD=your_repmgr_password_here_32chars
APP_READONLY_PASSWORD=your_readonly_password_here_32chars
APP_READWRITE_PASSWORD=your_readwrite_password_here_32chars

# -----------------
# SERVICE: pg-primary
# -----------------
# Copy these to Railway dashboard → pg-primary → Variables
NODE_NAME=pg-1
NODE_ID=1
PEERS=pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
PRIMARY_HINT=pg-primary.railway.internal
# + Add POSTGRES_PASSWORD, REPMGR_PASSWORD, APP_READONLY_PASSWORD, APP_READWRITE_PASSWORD

# -----------------
# SERVICE: pg-standby-1
# -----------------
NODE_NAME=pg-2
NODE_ID=2
PEERS=pg-primary.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
PRIMARY_HINT=pg-primary.railway.internal
# + Add all passwords (same as primary)

# -----------------
# SERVICE: pg-standby-2
# -----------------
NODE_NAME=pg-3
NODE_ID=3
PEERS=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-3.railway.internal
PRIMARY_HINT=pg-primary.railway.internal
# + Add all passwords

# -----------------
# SERVICE: pg-standby-3
# -----------------
NODE_NAME=pg-4
NODE_ID=4
PEERS=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal
PRIMARY_HINT=pg-primary.railway.internal
# + Add all passwords

# -----------------
# SERVICE: pgpool-1
# -----------------
PGPOOL_NODE_ID=1
PGPOOL_HOSTNAME=pgpool-1
OTHER_PGPOOL_HOSTNAME=pgpool-2.railway.internal
OTHER_PGPOOL_PORT=5432
POSTGRESQL_NODES=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
# + Add all passwords

# -----------------
# SERVICE: pgpool-2
# -----------------
PGPOOL_NODE_ID=2
PGPOOL_HOSTNAME=pgpool-2
OTHER_PGPOOL_HOSTNAME=pgpool-1.railway.internal
OTHER_PGPOOL_PORT=5432
POSTGRESQL_NODES=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
# + Add all passwords
```

---

## 🔍 VALIDATION CHECKLIST

### Before Deployment:

- [ ] All passwords are set and identical across services
- [ ] NODE_NAME is unique per service (pg-1, pg-2, pg-3, pg-4)
- [ ] NODE_ID is unique per service (1, 2, 3, 4)
- [ ] PEERS contains Railway internal DNS (`.railway.internal`)
- [ ] PRIMARY_HINT points to `pg-primary.railway.internal`
- [ ] PGPOOL_NODE_ID is unique (1 for pgpool-1, 2 for pgpool-2)
- [ ] OTHER_PGPOOL_HOSTNAME uses Railway DNS
- [ ] POSTGRESQL_NODES contains all PostgreSQL services with Railway DNS
- [ ] Persistent volumes attached to all PostgreSQL services
- [ ] entrypoint.sh updated for Railway DNS support (see changes above)

### After Deployment:

```bash
# Connect to pgpool-1
railway run --service pgpool-1 -- bash

# Check cluster status
PGPASSWORD=$REPMGR_PASSWORD psql -h pg-primary.railway.internal -U repmgr -d repmgr -c "SELECT * FROM repmgr.nodes;"

# Check pgpool backend nodes
psql -h localhost -p 5432 -U postgres -c "SHOW pool_nodes;"
```

---

## 🚨 CRITICAL ISSUES FOUND

### Issue 1: Hardcoded Node Names in Pgpool
**Location:** `pgpool/entrypoint.sh:59`
**Impact:** Pgpool cannot discover nodes on Railway
**Fix:** Add `POSTGRESQL_NODES` environment variable (see Change 2 above)

### Issue 2: Missing Railway DNS Support
**Location:** Multiple places using `pg-1`, `pg-2`, etc.
**Impact:** Services cannot communicate on Railway
**Fix:** Update all PEERS, PRIMARY_HINT to use `.railway.internal`

### Issue 3: No Retry Logic for Railway Startup
**Location:** `entrypoint.sh` startup sequence
**Impact:** Services may fail if dependencies not ready
**Fix:** Already has retry logic (RETRY_ROUNDS=180), should work

---

## 📊 SUMMARY

**Total Variables Required:**

| Service | Required Vars | Optional Vars | Total |
|---------|--------------|---------------|-------|
| pg-primary | 7 | 8 | 15 |
| pg-standby-1 | 8 | 7 | 15 |
| pg-standby-2 | 8 | 7 | 15 |
| pg-standby-3 | 8 | 7 | 15 |
| pgpool-1 | 9 | 2 | 11 |
| pgpool-2 | 9 | 2 | 11 |
| **TOTAL** | **49** | **33** | **82** |

**Code Changes Required:** 2 files
1. `entrypoint.sh` - Minor (PRIMARY_HINT default)
2. `pgpool/entrypoint.sh` - Medium (add POSTGRESQL_NODES support)
