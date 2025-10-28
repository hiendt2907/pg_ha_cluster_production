# PostgreSQL High Availability Cluster - Complete Documentation

## 📋 Table of Contents
1. [Project Overview](#project-overview)
2. [Architecture](#architecture)
3. [Core Components](#core-components)
4. [Algorithms & Logic](#algorithms--logic)
5. [Password Handling](#password-handling)
6. [Failover Mechanism](#failover-mechanism)
7. [Full Cluster Recovery](#full-cluster-recovery)
8. [Testing Guide](#testing-guide)
9. [Troubleshooting](#troubleshooting)
10. [Production Deployment](#production-deployment)

---

## 🎯 Project Overview

### Purpose
Production-ready PostgreSQL High Availability (HA) cluster with automatic failover, self-healing capabilities, and full cluster recovery support.

### Key Features
- ✅ **Automatic Failover**: Primary failure triggers automatic promotion of standby (15-30 seconds)
- ✅ **Self-Healing**: Failed nodes automatically rejoin cluster
- ✅ **Full Cluster Recovery**: Automatic bootstrap from last-known-primary after complete outage
- ✅ **Special Character Support**: Handles complex passwords with special characters (`;:*#!` etc.)
- ✅ **Monitoring Stack**: Prometheus, Grafana, Loki, Tempo, Mimir integration
- ✅ **Connection Pooling**: PgPool-II for load balancing

### Technology Stack
- **PostgreSQL**: 17.6 (Debian-based)
- **Replication Manager**: repmgr 5.x
- **Authentication**: SCRAM-SHA-256
- **Container Platform**: Docker Compose
- **Monitoring**: Prometheus, Grafana, Loki, Tempo, Mimir
- **Load Balancer**: PgPool-II

---

## 🏗 Architecture

### Cluster Topology
```
┌─────────────────────────────────────────────────────────┐
│                    Client Applications                   │
└───────────────────┬─────────────────────────────────────┘
                    │
        ┌───────────┴───────────┐
        │                       │
    ┌───▼────┐            ┌────▼───┐
    │PgPool-1│            │PgPool-2│
    └───┬────┘            └────┬───┘
        │                      │
        └──────────┬───────────┘
                   │
    ┌──────────────┼──────────────┬──────────────┐
    │              │              │              │
┌───▼───┐      ┌──▼────┐     ┌───▼───┐     ┌───▼───┐
│ pg-1  │◄─────│ pg-2  │────►│ pg-3  │────►│ pg-4  │
│Primary│      │Standby│     │Standby│     │Standby│
│Pri:199│      │Pri:198│     │Pri:197│     │Pri:196│
└───────┘      └───────┘     └───────┘     └───────┘
    │              │              │              │
    └──────────────┴──────────────┴──────────────┘
                   │
               ┌───▼────┐
               │Witness │
               │(Quorum)│
               └────────┘
```

### Node Roles
- **Primary (pg-1)**: Read/Write node, replication source
- **Standbys (pg-2, pg-3, pg-4)**: Read-only replicas with priority-based promotion
- **Witness**: Quorum node (no data) for split-brain prevention
- **PgPool**: Connection pooling and load balancing

### Priority System
- **pg-1**: Priority 199 (highest - default primary)
- **pg-2**: Priority 198 (first failover candidate)
- **pg-3**: Priority 197 (second failover candidate)
- **pg-4**: Priority 196 (third failover candidate)

---

## 🔧 Core Components

### 1. entrypoint.sh
**Purpose**: Container initialization and cluster join logic

**Key Responsibilities**:
- Generate `.pgpass` file with properly escaped passwords
- Detect cluster state (new vs existing data)
- Primary initialization or standby cloning
- Rejoin failed nodes with pg_rewind
- Bootstrap from last-known-primary after full outage
- Start repmgrd daemon for monitoring

**Critical Functions**:
```bash
write_pgpass()         # Atomic write with proper escaping (\ and :)
read_last_primary()    # Read last-known-primary (tail -n 1 for latest)
write_last_primary()   # Atomic write using tmp file + mv
find_primary()         # Discover current primary via repmgr
find_new_primary()     # Enhanced with port readiness check
wait_for_port()        # Check PostgreSQL port availability
is_primary()           # Check if node is primary (pg_is_in_recovery)
attempt_rewind()       # Try pg_rewind for timeline divergence
```

### 2. monitor.sh
**Purpose**: Real-time cluster health monitoring and event handling

**Key Responsibilities**:
- Refresh last-known-primary file (every 5 seconds)
- Detect and handle failover events
- Monitor cluster health (GREEN/YELLOW/RED)
- Automatic cleanup of failed nodes
- Update repmgr metadata

**Monitoring Layers**:
```bash
REFRESH_INTERVAL=5      # Update last-known-primary
EVENT_INTERVAL=30       # Check for failover/promotion events  
HEALTH_INTERVAL=60      # Overall cluster health assessment
```

**Event Detection**:
```bash
# Detect failover
if events | grep 'promote|failover'; then
  # Extract promoted node
  # Update last-known-primary
  # Cleanup unreachable nodes
  # Trigger rejoin if needed
fi
```

### 3. Dockerfile
**Build Process**:
```dockerfile
FROM postgres:17
RUN apt-get install postgresql-17-repmgr gosu
COPY entrypoint.sh monitor.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/*.sh
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
```

**Important**: Build context is **ROOT directory**, not subdirectories!

### 4. docker-compose.yml
**Key Configurations**:
- Volume mounts for persistent data
- Network configuration (pg_ha_cluster_production_default)
- Environment variables (NODE_NAME, NODE_ID, etc.)
- Health checks
- Dependency management

---

## 🧮 Algorithms & Logic

### Algorithm 1: Password Escaping for .pgpass

**Problem**: PostgreSQL `.pgpass` format requires escaping `\` and `:` characters, but bash heredoc consumes backslashes.

**Solution**: Use `printf` instead of heredoc

```bash
write_pgpass() {
  local password="$1"
  # Escape backslash first, then colon
  local escaped="${password//\\/\\\\}"  # \ → \\
  escaped="${escaped//:/\\:}"           # : → \:
  
  # Use printf (NOT heredoc which eats backslashes)
  printf '%s:%s:%s:%s:%s\n' \
    "*" "*" "*" "repmgr" "$escaped" > /var/lib/postgresql/.pgpass
  
  chmod 600 /var/lib/postgresql/.pgpass
  chown postgres:postgres /var/lib/postgresql/.pgpass
}
```

**Example**:
```
Password: 0N;W(s9;JOyGJWUO#*:U+!8>o2V=zSD
Escaped:  0N;W(s9;JOyGJWUO#*\:U+!8>o2V=zSD
```

### Algorithm 2: Primary Discovery

**Problem**: Detect current primary in cluster, handling network delays and unready nodes.

**Solution**: Two-stage check with port readiness + role verification

```bash
find_new_primary() {
  local nodes="pg-1 pg-2 pg-3 pg-4"
  
  for node in $nodes; do
    # Stage 1: Check port availability (pg_isready)
    if ! wait_for_port "$node" 5432 10; then
      continue  # Node unreachable
    fi
    
    # Stage 2: Verify primary role (NOT in recovery)
    if is_primary "$node"; then
      echo "${node}:5432"
      return 0
    fi
  done
  
  return 1  # No primary found
}

wait_for_port() {
  local host=$1 port=$2 timeout=$3
  for i in $(seq 1 $timeout); do
    if gosu postgres pg_isready -h "$host" -p "$port" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

is_primary() {
  local host=$1 port=$2
  # Use .pgpass for authentication
  gosu postgres psql -h "$host" -p "$port" \
    -U "$REPMGR_USER" -d "$REPMGR_DB" \
    -tAc "SELECT NOT pg_is_in_recovery();" 2>/dev/null | grep -q t
}
```

**Flow**:
1. Try each node in priority order
2. Check if PostgreSQL port is listening (`pg_isready`)
3. Query `pg_is_in_recovery()` to verify primary role
4. Return first node where `pg_is_in_recovery() = false`

### Algorithm 3: Last-Known-Primary Tracking

**Problem**: After full cluster outage, determine which node should bootstrap as primary.

**Solution**: Atomic file write with latest value only

```bash
# Write (atomic, overwrites previous)
write_last_primary() {
  local host="$1"
  local tmp="${LAST_PRIMARY_FILE}.tmp"
  
  printf "%s\n" "$host" > "$tmp"
  chmod 600 "$tmp"
  chown postgres:postgres "$tmp"
  mv -f "$tmp" "$LAST_PRIMARY_FILE"  # Atomic replace
  sync
}

# Read (only last line - most recent)
read_last_primary() {
  if [[ -s "$LAST_PRIMARY_FILE" ]]; then
    tail -n 1 "$LAST_PRIMARY_FILE"  # Latest entry only!
  else
    echo ""
  fi
}
```

**Why `tail -n 1`?**
- File may accumulate multiple lines if monitor.sh runs before cleanup
- We only care about **most recent** primary
- Example file content:
  ```
  pg-1
  pg-2
  ```
  → Returns `pg-2` (latest)

### Algorithm 4: Full Cluster Recovery

**Problem**: All nodes stopped simultaneously. Which node should start as primary?

**Solution**: Last-known-primary bootstrap with timeout

```bash
# In entrypoint.sh - when node has existing data but no primary found
if [ -z "$current_primary" ]; then
  lk_primary="$(read_last_primary)"
  
  if [ -n "$lk_primary" ] && [ "$NODE_NAME" = "$lk_primary" ]; then
    log "This node is last-known-primary → bootstrap after timeout"
    
    # Wait for other nodes to check if they become primary
    for i in $(seq 1 $RETRY_ROUNDS); do
      sleep $RETRY_INTERVAL
      current_primary=$(find_new_primary || true)
      [ -n "$current_primary" ] && break
    done
    
    if [ -z "$current_primary" ]; then
      # No other node became primary → bootstrap this node
      gosu postgres pg_ctl -D "$PGDATA" -w start
      gosu postgres repmgr -f "$REPMGR_CONF" primary register --force
      write_last_primary "$NODE_NAME"
      log "Bootstrapped as primary (last-known-primary)"
    else
      # Another node became primary → rejoin as standby
      attempt_rewind "$current_primary"
      gosu postgres repmgr node rejoin --force --force-rewind
    fi
  else
    log "Not last-known-primary; waiting for '$lk_primary' to bootstrap"
    # Wait indefinitely for last-known-primary to start
    while [ -z "$current_primary" ]; do
      sleep 15
      current_primary=$(find_new_primary || true)
    done
    # Rejoin as standby
    attempt_rewind "$current_primary"
    gosu postgres repmgr node rejoin --force
  fi
fi
```

**Flow**:
1. **All nodes stopped** → No primary found
2. **Node checks**: Am I the last-known-primary?
3. **If YES**: Wait `RETRY_ROUNDS × RETRY_INTERVAL` (e.g., 3 × 10s = 30s)
4. **If still no primary**: Bootstrap self as primary
5. **If NO**: Wait for last-known-primary to bootstrap, then rejoin

**Prevents Split-Brain**:
- Only last-known-primary can auto-bootstrap
- Other nodes MUST wait for last-known-primary
- Timeout allows manual intervention if needed

### Algorithm 5: pg_rewind Strategy

**Problem**: Node timeline diverged from primary (e.g., after being old primary)

**Solution**: Attempt rewind before full clone

```bash
attempt_rewind() {
  local target_primary="$1"
  local target_host="${target_primary%:*}"
  local target_port="${target_primary#*:}"
  
  log "Attempting pg_rewind to sync with $target_host"
  
  # Stop local PostgreSQL
  gosu postgres pg_ctl -D "$PGDATA" stop -m fast || true
  
  # Attempt rewind
  if gosu postgres pg_rewind \
      --target-pgdata="$PGDATA" \
      --source-server="host=$target_host port=$target_port \
                       user=$REPMGR_USER dbname=$REPMGR_DB" \
      --progress; then
    log "pg_rewind successful"
    return 0
  else
    log "pg_rewind failed; will need full clone"
    return 1
  fi
}
```

**When pg_rewind works**:
- Node was previously in same cluster (shared timeline history)
- Timeline divergence (e.g., old primary on timeline 1, new primary on timeline 2)
- Much faster than full pg_basebackup

**When pg_rewind fails**:
- Node never connected to this primary
- Data corruption
- Falls back to full clone (pg_basebackup)

---

## 🔐 Password Handling

### Special Characters Support

**Supported Characters**:
```
! @ # $ % ^ & * ( ) - _ = + [ ] { } | \ ; : ' " , . < > ? / ~
```

### Escaping Rules by Context

#### 1. .pgpass File Format
```
hostname:port:database:username:password
```

**Escape Requirements**:
- `\` → `\\` (backslash doubled)
- `:` → `\:` (colon escaped)

**Implementation**:
```bash
local escaped="${password//\\/\\\\}"  # First: escape backslash
escaped="${escaped//:/\\:}"           # Second: escape colon
printf '*:*:*:repmgr:%s\n' "$escaped" > .pgpass
```

**Example**:
```
Original:  Pass:word\test
Escaped:   Pass\:word\\test
Result:    *:*:*:repmgr:Pass\:word\\test
```

#### 2. repmgr.conf conninfo
```
conninfo='host=pg-1 dbname=repmgr user=repmgr password=...'
```

**Escape Requirements**:
- Wrap in single quotes: `password='...'`
- No special escaping needed inside single quotes
- **DO NOT** use double escaping like `'\''`

**Implementation**:
```bash
password='${REPMGR_PASSWORD}'
# NOT: password='\''${REPMGR_PASSWORD//\'/\\'\\''\\''}'\''
```

#### 3. Environment Variables
```yaml
environment:
  - REPMGR_PASSWORD=0N;W(s9;JOyGJWUO#*:U+!8>o2V=zSD
```

**No escaping needed** in docker-compose.yml or Dockerfile ENV directives.

### Password Generation

**Recommended**:
```bash
# Generate strong password with special characters
openssl rand -base64 32 | tr -d '\n' | head -c 32
```

**Example passwords tested**:
```
0N;W(s9;JOyGJWUO#*:U+!8>o2V=zSD
P@ssw0rd:123;test*
Test\\Path:123
```

---

## ⚡ Failover Mechanism

### Automatic Failover Process

**Trigger**: Primary node failure/stop

**Timeline** (15-30 seconds):
```
T+0s:   Primary (pg-1) fails
T+5s:   repmgrd on witness/standbys detect failure
T+10s:  Election: pg-2 selected (highest priority among standbys)
T+15s:  pg-2 promotes to primary (pg_promote)
T+20s:  pg-3, pg-4 update upstream to pg-2
T+25s:  Cluster operational with pg-2 as primary
T+30s:  last-known-primary updated to pg-2
```

**Detailed Flow**:

1. **Failure Detection** (repmgrd)
   ```
   [repmgrd] Unable to connect to node "pg-1"
   [repmgrd] Node "pg-1" marked as failed
   ```

2. **Election** (Priority-based)
   ```
   Candidates: pg-2 (198), pg-3 (197), pg-4 (196)
   Winner: pg-2 (highest priority)
   ```

3. **Promotion** (pg-2)
   ```sql
   SELECT pg_promote();
   ```

4. **Timeline Increment**
   ```
   Old timeline: 1
   New timeline: 2
   ```

5. **Standby Reorientation** (pg-3, pg-4)
   ```
   Old upstream: pg-1
   New upstream: pg-2
   Action: Restart replication from pg-2 on timeline 2
   ```

6. **Metadata Update**
   ```sql
   -- repmgr database on pg-2
   UPDATE repmgr.nodes SET active = false WHERE node_id = 1;
   UPDATE repmgr.nodes SET type = 'primary' WHERE node_id = 2;
   UPDATE repmgr.events SET event = 'promote', successful = true;
   ```

### Rejoin Process (Old Primary Returns)

**Scenario**: pg-1 restarted after pg-2 became primary

**Algorithm**:
```
1. pg-1 starts
2. entrypoint.sh detects existing data
3. find_new_primary() → discovers pg-2 (timeline 2)
4. Compare timelines:
   - Local: timeline 1
   - Primary: timeline 2
   → Timeline divergence!
5. Attempt pg_rewind:
   pg_rewind --target-pgdata=/var/lib/postgresql/data \
             --source-server='host=pg-2 dbname=repmgr'
6. If rewind successful:
   repmgr node rejoin --force --force-rewind
7. If rewind failed:
   Full clone: repmgr standby clone -h pg-2 --force
8. Register as standby:
   repmgr standby register --force --upstream-node-id=2
```

**Result**: pg-1 becomes standby of pg-2 on timeline 2

---

## 🔄 Full Cluster Recovery

### Scenario: Complete Power Outage

**Initial State**:
```
pg-1: Primary (timeline 2) - STOPPED
pg-2: Standby of pg-1 - STOPPED  
pg-3: Standby of pg-1 - STOPPED
pg-4: Standby of pg-1 - STOPPED
witness: STOPPED

last_known_primary file: pg-1
```

**Recovery Flow**:

#### Phase 1: All Nodes Start (T+0s)
```bash
docker-compose up -d
# All nodes start simultaneously
```

#### Phase 2: Primary Discovery (T+0 to T+30s)

Each node executes:
```bash
# entrypoint.sh
current_primary=$(find_new_primary)  # Returns empty - no node running yet
lk_primary=$(read_last_primary)      # Returns "pg-1"
```

**pg-1** (last-known-primary):
```bash
if [ "$NODE_NAME" = "$lk_primary" ]; then
  log "I am last-known-primary, waiting 30s before bootstrap"
  
  for i in 1 2 3; do  # RETRY_ROUNDS=3
    sleep 10          # RETRY_INTERVAL=10
    current_primary=$(find_new_primary)
    [ -n "$current_primary" ] && break  # Another node became primary
  done
  
  if [ -z "$current_primary" ]; then
    # Bootstrap as primary
    gosu postgres pg_ctl -D "$PGDATA" -w start
    gosu postgres repmgr -f "$REPMGR_CONF" primary register --force
    write_last_primary "pg-1"
  fi
fi
```

**pg-2, pg-3, pg-4** (not last-known-primary):
```bash
else
  log "Waiting for last-known-primary '$lk_primary' to start"
  
  while [ -z "$current_primary" ]; do
    sleep 15
    current_primary=$(find_new_primary)
    log "Still waiting for primary..."
  done
  
  # Once primary found, rejoin
  attempt_rewind "$current_primary"
  gosu postgres repmgr node rejoin --force
fi
```

#### Phase 3: Cluster Operational (T+45s)
```
pg-1: Primary (timeline 2) - RUNNING
pg-2: Standby → pg-1 - RUNNING
pg-3: Standby → pg-1 - RUNNING  
pg-4: Standby → pg-1 - RUNNING
```

### Edge Cases Handled

#### Case 1: Last-Known-Primary File Missing
```bash
lk_primary="$(read_last_primary)"
if [ -z "$lk_primary" ]; then
  log "No last-known-primary; cannot auto-bootstrap"
  log "Manual intervention required"
  exit 1
fi
```

#### Case 2: Last-Known-Primary Node Missing
```bash
# If pg-1 (last-known-primary) is deleted/removed
# Other nodes will wait indefinitely
# Solution: Manually update last_known_primary file on another node
docker exec pg-2 bash -c 'echo "pg-2" > /var/lib/postgresql/data/last_known_primary'
docker restart pg-2
```

#### Case 3: Split-Brain Prevention
- Only last-known-primary can auto-bootstrap
- Other nodes MUST wait for last-known-primary
- Witness node can help detect network partitions (requires quorum configuration)

---

## 🧪 Testing Guide

### Test Environment Setup

```bash
cd /root/pg_ha_cluster_production

# 1. Build images
docker-compose build --no-cache

# 2. Start cluster
docker-compose up -d pg-1 pg-2 pg-3 pg-4 witness

# 3. Wait for initialization (60 seconds)
sleep 60

# 4. Verify cluster
docker exec pg-1 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
```

**Expected Output**:
```
 ID | Name | Role    | Status    | Upstream | Priority | Timeline
----+------+---------+-----------+----------+----------+---------
 1  | pg-1 | primary | * running |          | 199      | 1
 2  | pg-2 | standby |   running | pg-1     | 198      | 1
 3  | pg-3 | standby |   running | pg-1     | 197      | 1
 4  | pg-4 | standby |   running | pg-1     | 196      | 1
```

### Test Case 1: Primary Failover (Automatic)

**Objective**: Verify automatic promotion when primary fails

**Steps**:
```bash
# 1. Create test data
docker exec pg-1 gosu postgres psql -c "
  CREATE TABLE IF NOT EXISTS failover_test (
    id SERIAL PRIMARY KEY,
    test_time TIMESTAMP DEFAULT NOW(),
    message TEXT
  );
  INSERT INTO failover_test (message) VALUES ('Before failover');
"

# 2. Stop primary
docker stop pg-1

# 3. Wait for failover (30 seconds)
sleep 30

# 4. Check cluster status
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# 5. Verify data on new primary
docker exec pg-2 gosu postgres psql -c "
  INSERT INTO failover_test (message) VALUES ('After failover on pg-2');
  SELECT * FROM failover_test ORDER BY id;
"

# 6. Check last_known_primary
docker exec pg-2 cat /var/lib/postgresql/data/last_known_primary
```

**Expected Results**:
- ✅ pg-2 becomes primary (timeline 2)
- ✅ pg-3, pg-4 follow pg-2
- ✅ Data accessible on pg-2
- ✅ New inserts successful
- ✅ last_known_primary = `pg-2`
- ⏱ Failover time: 15-30 seconds

### Test Case 2: Old Primary Rejoin

**Objective**: Verify old primary can rejoin as standby

**Prerequisites**: Test Case 1 completed (pg-2 is primary)

**Steps**:
```bash
# 1. Start old primary
docker start pg-1

# 2. Wait for rejoin (30 seconds)
sleep 30

# 3. Check cluster status
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# 4. Verify pg-1 replication
docker exec pg-1 gosu postgres psql -c "
  SELECT * FROM failover_test ORDER BY id;
"

# 5. Check pg-1 recovery status
docker exec pg-1 gosu postgres psql -c "SELECT pg_is_in_recovery();"
```

**Expected Results**:
- ✅ pg-1 role: standby
- ✅ pg-1 upstream: pg-2
- ✅ pg-1 timeline: 2 (matches pg-2)
- ✅ pg-1 has all data from pg-2
- ✅ `pg_is_in_recovery()` returns `t` (true)
- ⏱ Rejoin time: 10-30 seconds

### Test Case 3: Full Cluster Outage Recovery

**Objective**: Verify cluster can recover from complete shutdown

**Prerequisites**: Test Cases 1 & 2 completed (pg-2 is primary, last_known_primary = pg-2)

**Steps**:
```bash
# 1. Add more test data
docker exec pg-2 gosu postgres psql -c "
  INSERT INTO failover_test (message) VALUES ('Before full outage');
  SELECT COUNT(*) FROM failover_test;
"

# 2. Stop ALL nodes
docker stop pg-1 pg-2 pg-3 pg-4 witness

# 3. Simulate recovery: Down + Up
docker-compose down
docker-compose up -d pg-1 pg-2 pg-3 pg-4 witness

# 4. Wait for recovery (60 seconds)
sleep 60

# 5. Monitor pg-2 bootstrap (it's last-known-primary)
docker logs pg-2 --tail 50 | grep -E "\[entrypoint\].*last-known-primary"

# 6. Check cluster status
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# 7. Verify data integrity
docker exec pg-2 gosu postgres psql -c "
  SELECT COUNT(*) FROM failover_test;
  SELECT * FROM failover_test ORDER BY id;
"

# 8. Verify all nodes joined
docker exec pg-2 gosu postgres psql -c "
  SELECT client_addr, state FROM pg_stat_replication;
"
```

**Expected Results**:
- ✅ pg-2 bootstraps as primary (last-known-primary)
- ✅ pg-1, pg-3, pg-4 rejoin as standbys
- ✅ All data intact (no loss)
- ✅ Timeline preserved (timeline 2)
- ✅ 3 replication connections in pg_stat_replication
- ⏱ Full recovery time: 45-90 seconds

**Log Verification**:
```bash
# pg-2 should show:
[entrypoint] last-known-primary is 'pg-2'
[entrypoint] This node is the last-known-primary → will bootstrap as primary
[entrypoint] Bootstrapped this node as primary (last-known-primary)

# pg-1, pg-3, pg-4 should show:
[entrypoint] Not last-known-primary; waiting for 'pg-2' to bootstrap
[entrypoint] Primary found: pg-2:5432
[entrypoint] Node successfully rejoined cluster as standby
```

### Test Case 4: Network Partition Simulation

**Objective**: Test split-brain prevention

**Steps**:
```bash
# 1. Create network partition (isolate pg-1)
docker network disconnect pg_ha_cluster_production_default pg-1

# 2. Wait for pg-2 promotion (30 seconds)
sleep 30

# 3. Check cluster from pg-2 perspective
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# 4. Reconnect pg-1
docker network connect pg_ha_cluster_production_default pg-1

# 5. Wait for pg-1 detection and rejoin (30 seconds)
sleep 30

# 6. Verify pg-1 rejoined as standby
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
```

**Expected Results**:
- ✅ During partition: pg-2 promoted, pg-3/pg-4 follow pg-2
- ✅ pg-1 isolated (cannot become primary alone - no quorum)
- ✅ After reconnect: pg-1 rejoins as standby
- ✅ No split-brain (two primaries)

### Test Case 5: Cascading Failure

**Objective**: Verify promotion chain works

**Steps**:
```bash
# 1. Stop primary
docker stop pg-1
sleep 30

# 2. Stop new primary
docker stop pg-2  
sleep 30

# 3. Check if pg-3 promoted
docker exec pg-3 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# 4. Restart in order
docker start pg-1
sleep 20
docker start pg-2
sleep 20

# 5. Verify cascade rejoin
docker exec pg-3 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
```

**Expected Results**:
- ✅ pg-3 becomes primary (priority 197)
- ✅ pg-4 follows pg-3
- ✅ pg-1 rejoins as standby to pg-3
- ✅ pg-2 rejoins as standby to pg-3

---

## 🔍 Troubleshooting

### Issue 1: Password Authentication Failed

**Symptoms**:
```
FATAL: password authentication failed for user "repmgr"
```

**Cause**: Special characters in password not escaped properly

**Solution**:
```bash
# Check .pgpass file
docker exec pg-1 cat /var/lib/postgresql/.pgpass

# Should see escaped format:
*:*:*:repmgr:0N;W(s9;JOyGJWUO#*\:U+!8>o2V=zSD
#                               ^^
#                               Colon escaped

# If wrong, rebuild:
docker-compose build --no-cache
docker-compose up -d --force-recreate
```

### Issue 2: Cluster Stuck After Full Outage

**Symptoms**:
```
[entrypoint] Still waiting for last-known-primary 'pg-1\npg-2' or any primary...
```

**Cause**: Multi-line last_known_primary file (old bug before `tail -n 1` fix)

**Solution**:
```bash
# Fix last_known_primary file
docker exec pg-2 bash -c 'tail -n 1 /var/lib/postgresql/data/last_known_primary > /tmp/lkp && mv /tmp/lkp /var/lib/postgresql/data/last_known_primary'

# Or rebuild with fixed code
docker-compose build --no-cache
docker-compose down
docker-compose up -d
```

### Issue 3: pg_rewind Failed

**Symptoms**:
```
pg_rewind: error: could not open file "/var/lib/postgresql/data/global/pg_control"
```

**Cause**: Timeline divergence too large, or corrupted data

**Solution**: Full clone
```bash
docker exec pg-1 bash
# Inside container:
rm -rf /var/lib/postgresql/data/*
gosu postgres repmgr -h pg-2 -U repmgr -d repmgr standby clone --force
gosu postgres pg_ctl -D /var/lib/postgresql/data start
gosu postgres repmgr standby register --force
```

### Issue 4: Container Running but PostgreSQL Not Started

**Symptoms**:
```
docker ps  # Shows container running
docker exec pg-1 gosu postgres pg_isready  # Connection refused
```

**Cause**: Entrypoint stuck in wait loop

**Check**:
```bash
# See what entrypoint is doing
docker exec pg-1 ps aux | grep entrypoint
docker logs pg-1 --tail 100 | grep "\[entrypoint\]"

# Check if stuck at sleep
docker exec pg-1 ps aux | grep sleep
```

**Solution**: Restart container
```bash
docker stop pg-1
docker start pg-1
# OR force recreate
docker-compose up -d --force-recreate pg-1
```

### Issue 5: Witness Node Failed

**Symptoms**:
```
WARNING: following issues were detected
  - unable to connect to node "witness" (ID: 100)
```

**Impact**: Quorum reduced, but cluster still operational

**Solution**:
```bash
# Restart witness
docker restart witness

# Verify
docker exec witness gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
```

### Issue 6: Standby Not Following New Primary

**Symptoms**:
```
pg-3 | standby | running | pg-1  # Still pointing to old primary
```

**Cause**: Replication lag or misconfigured upstream

**Solution**:
```bash
# Force follow new primary
docker exec pg-3 bash
gosu postgres repmgr standby follow --upstream-node-id=2 --force
gosu postgres repmgr standby register --force
```

### Issue 7: Cannot Connect to repmgr Database

**Symptoms**:
```
could not connect to database "repmgr"
```

**Check**:
```bash
# 1. Verify PostgreSQL running
docker exec pg-1 gosu postgres pg_isready

# 2. Check repmgr database exists
docker exec pg-1 gosu postgres psql -l | grep repmgr

# 3. Check pg_hba.conf
docker exec pg-1 cat /var/lib/postgresql/data/pg_hba.conf | grep repmgr

# 4. Test connection
docker exec pg-1 gosu postgres psql -U repmgr -d repmgr -c "SELECT 1;"
```

**Solution**: Recreate repmgr database
```bash
docker exec pg-1 gosu postgres psql -c "DROP DATABASE IF EXISTS repmgr;"
docker exec pg-1 gosu postgres psql -c "CREATE DATABASE repmgr OWNER repmgr;"
docker restart pg-1
```

---

## 🚀 Production Deployment

### Pre-Deployment Checklist

- [ ] Change all default passwords
- [ ] Configure external volumes for data persistence
- [ ] Set up external monitoring (Prometheus/Grafana)
- [ ] Configure backup strategy
- [ ] Test failover procedures
- [ ] Document recovery procedures
- [ ] Set up log aggregation
- [ ] Configure alerts
- [ ] Review security settings
- [ ] Performance tuning (shared_buffers, max_connections, etc.)

### Production Configuration

#### 1. Secure Passwords

```bash
# Generate strong passwords
export POSTGRES_PASSWORD=$(openssl rand -base64 32)
export REPMGR_PASSWORD=$(openssl rand -base64 32)

# Store in secure location (e.g., HashiCorp Vault, AWS Secrets Manager)
```

#### 2. External Volumes

```yaml
# docker-compose.prod.yml
volumes:
  pg-1_data:
    driver: local
    driver_opts:
      type: nfs
      o: addr=nfs-server.example.com,rw
      device: ":/mnt/pg-1-data"
```

#### 3. Resource Limits

```yaml
services:
  pg-1:
    deploy:
      resources:
        limits:
          cpus: '4'
          memory: 8G
        reservations:
          cpus: '2'
          memory: 4G
```

#### 4. PostgreSQL Tuning

```bash
# postgresql.conf additions
shared_buffers = 2GB
effective_cache_size = 6GB
maintenance_work_mem = 512MB
checkpoint_completion_target = 0.9
wal_buffers = 16MB
default_statistics_target = 100
random_page_cost = 1.1
effective_io_concurrency = 200
work_mem = 20MB
min_wal_size = 1GB
max_wal_size = 4GB
max_worker_processes = 4
max_parallel_workers_per_gather = 2
max_parallel_workers = 4
```

### Backup Strategy

#### WAL Archiving

```sql
-- postgresql.conf
wal_level = replica
archive_mode = on
archive_command = 'rsync -a %p backup-server:/backup/wal/%f'
```

#### Daily Base Backups

```bash
#!/bin/bash
# /usr/local/bin/pg-backup.sh

BACKUP_DIR="/backup/base"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

docker exec pg-1 gosu postgres pg_basebackup \
  -D "$BACKUP_DIR/backup_$TIMESTAMP" \
  -Ft -z -P

# Keep last 7 days
find "$BACKUP_DIR" -type d -mtime +7 -exec rm -rf {} \;
```

#### Point-in-Time Recovery (PITR)

```bash
# Restore to specific point in time
# 1. Stop PostgreSQL
docker exec pg-1 gosu postgres pg_ctl stop

# 2. Restore base backup
tar -xzf /backup/base/backup_20250128.tar.gz -C /var/lib/postgresql/data

# 3. Create recovery.signal
docker exec pg-1 touch /var/lib/postgresql/data/recovery.signal

# 4. Configure recovery target
docker exec pg-1 bash -c 'cat >> /var/lib/postgresql/data/postgresql.conf << EOF
restore_command = "cp /backup/wal/%f %p"
recovery_target_time = "2025-01-28 14:30:00"
EOF'

# 5. Start PostgreSQL
docker exec pg-1 gosu postgres pg_ctl start
```

### Monitoring Setup

#### Prometheus Alerts

```yaml
# alerts/postgresql.yml
groups:
  - name: postgresql
    interval: 30s
    rules:
      - alert: PostgreSQLDown
        expr: pg_up == 0
        for: 1m
        labels:
          severity: critical
        annotations:
          summary: "PostgreSQL is down on {{ $labels.instance }}"
          
      - alert: ReplicationLag
        expr: pg_replication_lag_seconds > 60
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Replication lag > 60s on {{ $labels.instance }}"
          
      - alert: HighConnectionUsage
        expr: (pg_stat_activity_count / pg_settings_max_connections) > 0.8
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "High connection usage on {{ $labels.instance }}"
```

#### Grafana Dashboards

Pre-configured dashboards in `monitoring/config/grafana/dashboards/`:
- **PostgreSQL Overview**: Cluster health, connections, transactions
- **Replication Monitoring**: Lag, WAL generation, streaming status
- **Infrastructure**: CPU, Memory, Disk I/O
- **ProxySQL**: Connection pooling stats

### Disaster Recovery Plan

#### Scenario 1: Single Node Failure
**RTO**: 30 seconds | **RPO**: 0 (no data loss)
```
Action: None required (automatic failover)
Verify: Check cluster status, validate new primary
```

#### Scenario 2: Primary Data Corruption
**RTO**: 5 minutes | **RPO**: Last backup (max 24 hours)
```
1. Stop corrupted primary
2. Promote healthy standby
3. Restore corrupted node from backup
4. Rejoin as standby
```

#### Scenario 3: Complete Data Center Failure
**RTO**: 30 minutes | **RPO**: Last WAL archive (max 1 minute)
```
1. Spin up new cluster in DR site
2. Restore latest base backup
3. Apply WAL archives up to failure point
4. Promote primary
5. Update application connection strings
```

#### Scenario 4: Accidental Data Deletion
**RTO**: 15 minutes | **RPO**: Transaction-level (PITR)
```
1. Identify deletion time
2. Create PITR recovery on standby
3. Restore to time before deletion
4. Extract missing data
5. Import back to production
```

---

## 📊 Performance Metrics

### Expected Performance

#### Failover Metrics
- **Detection Time**: 5-10 seconds
- **Promotion Time**: 5-10 seconds
- **Reorientation Time**: 5-10 seconds
- **Total Failover Time**: 15-30 seconds

#### Recovery Metrics
- **Rejoin Time (pg_rewind)**: 10-30 seconds
- **Rejoin Time (full clone)**: 1-10 minutes (depends on data size)
- **Full Cluster Recovery**: 45-90 seconds

#### Replication Metrics
- **Lag (normal)**: < 1 second
- **Lag (acceptable)**: < 60 seconds
- **Lag (warning)**: > 60 seconds

### Benchmarking

```bash
# pgbench test on primary
docker exec pg-1 gosu postgres pgbench -i -s 100 postgres
docker exec pg-1 gosu postgres pgbench -c 10 -j 2 -t 10000 postgres

# Measure replication lag during load
docker exec pg-2 gosu postgres psql -c "
  SELECT 
    now() - pg_last_xact_replay_timestamp() AS replication_lag
  FROM pg_stat_replication;
"
```

---

## 📝 Change Log

### Version 2.0 (2025-01-28)
- ✅ Fixed password escaping for special characters (`:` and `\`)
- ✅ Implemented atomic last-known-primary tracking
- ✅ Added full cluster recovery support
- ✅ Enhanced primary discovery with port readiness check
- ✅ Fixed multi-line last_known_primary bug (`tail -n 1`)
- ✅ Improved pg_rewind logic for timeline divergence
- ✅ Added comprehensive monitoring and alerting

### Version 1.0 (2025-01-20)
- Initial release
- Basic repmgr cluster setup
- Manual failover support
- Docker Compose orchestration

---

## 🔗 References

### Documentation
- [PostgreSQL Documentation](https://www.postgresql.org/docs/17/)
- [repmgr Documentation](https://www.repmgr.org/docs/current/)
- [PgPool-II Documentation](https://www.pgpool.net/docs/latest/en/html/)
- [Docker Compose Specification](https://docs.docker.com/compose/compose-file/)

### Related Files
- `entrypoint.sh` - Main initialization script
- `monitor.sh` - Cluster monitoring daemon
- `docker-compose.yml` - Orchestration configuration
- `repmgr.conf` - Repmgr configuration template
- `postgresql.conf` - PostgreSQL tuning parameters

### Support
- GitHub Issues: [Report bugs](https://github.com/hiendt2907/pg_ha_cluster_production/issues)
- Email: hiendt2907@example.com

---

**Document Version**: 2.0  
**Last Updated**: 2025-01-28  
**Author**: hiendt2907  
**License**: MIT
