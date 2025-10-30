# PostgreSQL High Availability Cluster

Production-ready PostgreSQL 17.6 HA cluster with automatic failover, self-healing, and full cluster recovery.

**Built with:** PostgreSQL 17.6 • Repmgr • PgPool-II • Docker Compose

---

## 📁 Project Structure

```
pg_ha_cluster_production/
├── docker-compose.yml           # Main orchestration
├── .env                        # Environment variables
├── README.md                   # This file
├── QUICK_START.md             # Quick start guide
├── VERSION                    # Version info
├── RESTRUCTURE_SUMMARY.md     # Project structure changes
│
├── postgresql/                 # PostgreSQL nodes (pg-1, pg-2, pg-3, pg-4)
│   ├── Dockerfile              # PostgreSQL + repmgr image
│   ├── entrypoint.sh           # Cluster logic & auto-recovery
│   └── monitor.sh              # Health monitoring
│
├── pgpool/                     # PgPool-II connection pooler
│   ├── Dockerfile              # PgPool image
│   ├── entrypoint.sh           # PgPool startup logic
│   ├── pgpool.conf            # PgPool configuration
│   ├── pool_hba.conf          # PgPool authentication
│   └── pcp.conf               # PCP (PgPool Control Protocol)
│
├── witness/                    # Witness node (quorum voting only)
│   ├── Dockerfile              # Lightweight PostgreSQL
│   ├── entrypoint.sh           # Witness-specific logic
│   └── monitor.sh              # Basic monitoring
│
├── scripts/                    # Utility scripts
│   ├── generate-passwords.sh   # Generate secure passwords
│   ├── setup-monitoring-user.sh
│   ├── setup-app-users.sh
│   └── test_full_flow.sh       # End-to-end testing
│
├── docs/                       # Documentation
│   ├── DEPLOYMENT.md            # Deployment guide
│   ├── SCALING_GUIDE.md         # Scaling instructions
│   └── SECURITY.md              # Security hardening
│
├── monitoring/                 # Observability stack (optional)
│   ├── docker-compose.yml      # Prometheus, Grafana, etc.
│   └── config/                 # Monitoring configs
│
└── extras/                     # Non-core components
    ├── loyalty-api/            # Example FastAPI application
    ├── loyalty-app/            # Example applications
    ├── reference_core_fastapi/ # Reference implementation
    ├── test-app/               # Test applications
    ├── pg-1/ pg-2/ pg-3/ pg-4/ # Legacy node directories
    ├── railway-deployment/     # Railway.app deployment files
    ├── COMPLETE_DOCUMENTATION.md
    └── PROJECT_SUMMARY.md
```

## 🎯 What This Cluster Does

### ✅ Core Features
- **Automatic Failover**: Primary fails → Standby promoted automatically (15-30s)
- **Self-Healing**: Failed nodes auto-rejoin cluster with pg_rewind
- **Full Cluster Recovery**: Entire cluster down → Auto-bootstrap from last-known-primary
- **Connection Pooling**: PgPool-II with read/write splitting
- **Load Balancing**: SELECTs distributed across standbys
- **Zero Data Loss**: Synchronous replication available
- **Special Characters Support**: Passwords with `:;#*!` work correctly

### 📊 Cluster Topology
```
Applications
     │
     ├─── PgPool-1 (port 15432) ──┐
     │                            ├── pg-1 (PRIMARY)   Priority: 199
     └─── PgPool-2 (port 15433) ──┤
                                  ├── pg-2 (STANDBY)  Priority: 198
                                  ├── pg-3 (STANDBY)  Priority: 197
                                  ├── pg-4 (STANDBY)  Priority: 196
                                  └── witness (Quorum only)
```

**Total Capacity**: 4 data nodes + 1 witness + 2 PgPool instances

---

## 🚀 Quick Start (5 minutes)

```bash
# 1. Clone repo
git clone <repo-url> && cd pg_ha_cluster_production

# 2. Generate passwords
./scripts/generate-passwords.sh

# 3. Start cluster
docker-compose up -d

# 4. Check status (wait ~30s for cluster to form)
docker exec pg-1 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# 5. Get connection info
./scripts/show-credentials.sh
```

**Expected output (step 4):**
```
 ID | Name | Role    | Status    | Upstream | Priority
----+------+---------+-----------+----------+----------
 1  | pg-1 | primary | * running |          | 199
 2  | pg-2 | standby |   running | pg-1     | 198
 3  | pg-3 | standby |   running | pg-1     | 197
 4  | pg-4 | standby |   running | pg-1     | 196
```

---

## 💻 How to Connect

### Via PgPool (Recommended for Applications)
```bash
# Connection string
postgresql://app_readwrite:<password>@localhost:15432/postgres

# psql
PGPASSWORD=<password> psql -h localhost -p 15432 -U app_readwrite postgres
```

### Direct to Primary (Admin/Monitoring)
```bash
# Connection string
postgresql://postgres:<password>@localhost:5401/postgres

# psql
PGPASSWORD=<password> psql -h localhost -p 5401 -U postgres
```

**Get passwords:** Run `./scripts/show-credentials.sh`

---

## 🔐 Security & Credentials

All passwords auto-generated (24 chars, random):
```bash
./scripts/generate-passwords.sh   # Creates .env file
./scripts/show-credentials.sh     # View all credentials
```

**Users created:**
- `postgres` - Superuser (admin only)
- `repmgr` - Replication manager
- `app_readwrite` - Application user (read/write)
- `app_readonly` - Application user (read-only)
- `pgpool` - PgPool monitoring

**Security features:**
- ✅ SCRAM-SHA-256 authentication
- ✅ Passwords never in Git (.env in .gitignore)
- ✅ TLS-ready (configure in pgpool.conf)
- ✅ Network isolation via Docker networks

---

## 🧪 Test Scenarios

### 1. Test Automatic Failover
```bash
# Kill primary
docker stop pg-1

# Watch promotion (15-30s)
watch -n 1 'docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show'

# Restart old primary (auto-rejoin as standby)
docker start pg-1
```

**Expected:** pg-2 becomes primary, pg-1 rejoins as standby

### 2. Test Full Cluster Recovery
```bash
# Kill all nodes
docker-compose down

# Restart (auto-bootstrap from last-known-primary)
docker-compose up -d

# Check status (wait ~60s)
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
```

**Expected:** Last primary (pg-2) bootstraps, others follow

### 3. Test PgPool Load Balancing
```bash
# Run 20 SELECT queries, see distribution
for i in {1..20}; do 
  docker exec pgpool-1 sh -c 'PGPASSWORD=<password> psql -h localhost -p 5432 -U app_readwrite -d postgres -t -A -c "SELECT inet_server_addr();"'
done | sort | uniq -c
```

**Expected:** Queries distributed across pg-2, pg-3, pg-4 (standbys)

---

## � Monitoring

### View Cluster Status
```bash
# Repmgr cluster view
docker exec pg-1 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# PgPool backend status
docker exec pgpool-1 sh -c 'PGPASSWORD=<password> psql -h localhost -p 5432 -U postgres -c "SHOW POOL_NODES;"'

# Individual node logs
docker logs -f pg-1
docker logs -f pgpool-1
```

### Grafana Dashboards
```bash
# Start monitoring stack
cd monitoring && ./start.sh

# Access Grafana
http://localhost:3001
# Login: admin/admin (change on first login)
```

**Dashboards included:**
- PostgreSQL Performance
- Replication Lag
- PgPool Metrics
- Node Health

---

## 🛠️ Common Operations

### Add a New Standby Node
```bash
# See docs/SCALING_GUIDE.md
./scripts/add-node.sh pg-5 195
```

### Manual Switchover (No Downtime)
```bash
# Promote pg-2 to primary (pg-1 becomes standby)
docker exec pg-2 gosu postgres repmgr standby switchover -f /etc/repmgr/repmgr.conf
```

### Backup & Restore
```bash
# Backup (from primary)
docker exec pg-1 gosu postgres pg_basebackup -D /backup -Ft -z -P

# Restore
# See docs/DEPLOYMENT.md for PITR setup
```

---

## 📁 Project Structure

```
pg_ha_cluster_production/
├── docker-compose.yml          # Main orchestration
├── .env                        # Passwords (generated, not in Git)
├── entrypoint.sh               # Core cluster logic (shared by all nodes)
├── monitor.sh                  # Health monitoring & last-known-primary tracking
│
├── pg-1/, pg-2/, pg-3/, pg-4/  # Node-specific configs
│   ├── Dockerfile              # PostgreSQL + repmgr
│   ├── entrypoint.sh           # Symlink to root entrypoint.sh
│   └── monitor.sh              # Symlink to root monitor.sh
│
├── pgpool/                     # PgPool-II configuration
│   ├── pgpool.conf             # Load balancing, health check
│   ├── pool_hba.conf           # Authentication
│   └── entrypoint.sh           # Dynamic primary discovery
│
├── witness/                    # Quorum node (no data)
│
├── scripts/                    # Helper scripts
│   ├── generate-passwords.sh  # Auto-generate .env
│   ├── show-credentials.sh    # Display all connection info
│   └── test_full_flow.sh      # Automated failover tests
│
├── monitoring/                 # Grafana, Prometheus, Loki, Tempo
│   └── config/                 # Pre-configured dashboards
│
└── docs/                       # Detailed documentation
    ├── COMPLETE_DOCUMENTATION.md   # Full technical details
    ├── DEPLOYMENT.md               # Production deployment guide
    ├── PGPOOL_DEPLOYMENT.md        # PgPool tuning
    └── SCALING_GUIDE.md            # Add/remove nodes
```

---

## ⚠️ Production Checklist

Before deploying to production:

- [ ] Run `./scripts/generate-passwords.sh` with secure random passwords
- [ ] Change Grafana admin password
- [ ] Configure TLS/SSL in pgpool.conf
- [ ] Set up automated backups (pg_basebackup + WAL archiving)
- [ ] Configure firewall rules (close direct node ports, expose only PgPool)
- [ ] Set resource limits in docker-compose.yml
- [ ] Enable connection limits per user
- [ ] Configure log rotation
- [ ] Set up alerting (Prometheus Alertmanager)
- [ ] Test full disaster recovery procedure
- [ ] Document runbooks for your team

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for details.

---

## 🐛 Troubleshooting

### Node won't rejoin cluster
```bash
# Check repmgr logs
docker logs pg-2 | grep repmgr

# Manual rejoin with pg_rewind
docker exec -it pg-2 bash
gosu postgres repmgr node rejoin -f /etc/repmgr/repmgr.conf --force-rewind
```

### PgPool can't find primary
```bash
# PgPool auto-detects primary on startup
# Check logs
docker logs pgpool-1 | grep "primary node is"

# Restart PgPool if needed
docker-compose restart pgpool-1 pgpool-2
```

### Replication lag too high
```bash
# Check lag (bytes)
docker exec pg-1 psql -U postgres -c "SELECT client_addr, state, sent_lsn, write_lsn, flush_lsn, replay_lsn, sync_state FROM pg_stat_replication;"

# Check PgPool delay threshold (default: 10MB)
docker exec pgpool-1 grep delay_threshold /etc/pgpool-II/pgpool.conf
```

See [docs/COMPLETE_DOCUMENTATION.md](docs/COMPLETE_DOCUMENTATION.md) Section 9 for more.

---

## 📖 Documentation

| File | Purpose |
|------|---------|
| [QUICK_START.md](QUICK_START.md) | 5-minute deployment walkthrough |
| [COMPLETE_DOCUMENTATION.md](COMPLETE_DOCUMENTATION.md) | Full technical reference (algorithms, failover logic, recovery) |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Production deployment (Docker Swarm, K8s, bare metal) |
| [docs/PGPOOL_DEPLOYMENT.md](docs/PGPOOL_DEPLOYMENT.md) | PgPool-II tuning and configuration |
| [docs/SCALING_GUIDE.md](docs/SCALING_GUIDE.md) | Add/remove nodes dynamically |
| [docs/SECURITY.md](docs/SECURITY.md) | Security hardening guide |

---

## 🔗 Technology References

- [PostgreSQL 17 Documentation](https://www.postgresql.org/docs/17/)
- [Repmgr Documentation](https://repmgr.org/docs/current/)
- [PgPool-II Documentation](https://www.pgpool.net/docs/latest/en/html/)

---

## 📝 Key Algorithms

### 1. Password Escaping (Special Characters Support)
- `.pgpass`: Uses `printf` (not heredoc) to preserve `\` and escape `:`
- `repmgr.conf`: Simple quotes `'password'` for SCRAM-SHA-256

### 2. Primary Discovery (PgPool)
- Queries `SELECT pg_is_in_recovery()` on all nodes
- Finds node returning `false` → Sets as primary
- 60 retries × 5s = 5min max wait

### 3. Full Cluster Recovery
- Each node checks `/var/lib/postgresql/last_known_primary`
- Last-known-primary waits 30s, then bootstraps if others not ready
- Other nodes wait for primary, then clone/rejoin

### 4. Last-Known-Primary Tracking
- `monitor.sh` queries primary every 30s
- Atomic write: `printf > tmp → mv → sync`
- Read: `tail -n 1` (handles multi-line corruption)

See [COMPLETE_DOCUMENTATION.md](COMPLETE_DOCUMENTATION.md) for detailed algorithms.

---

## ✅ Tested Scenarios

- ✅ Primary failover (pg-1 down → pg-2 promoted) - **15-30s**
- ✅ Old primary rejoin (pg-1 rejoins as standby) - **Automatic**
- ✅ Full cluster outage + recovery - **60-90s**
- ✅ Manual switchover (zero downtime)
- ✅ PgPool failover (pgpool-1 down → pgpool-2 active)
- ✅ Network partition recovery
- ✅ Special character passwords (`:;#*!` etc.)
- ✅ Timeline divergence handling (pg_rewind)

---

**Status**: ✅ Production Ready  
**Version**: 2.0.0  
**PostgreSQL**: 17.6  
**PgPool-II**: 4.5  
**Repmgr**: 5.x
