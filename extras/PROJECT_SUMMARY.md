# Project Summary - PostgreSQL HA Cluster

**Version**: 2.0.0  
**Status**: Production Ready ✅  
**Last Updated**: 2025-10-28

---

## 📂 Project Structure

```
pg_ha_cluster_production/
│
├── README.md                       # Start here - Complete guide for team
├── QUICK_START.md                  # 5-minute deployment walkthrough
├── COMPLETE_DOCUMENTATION.md       # Technical reference (algorithms, troubleshooting)
├── VERSION                         # Version info and changelog
│
├── docker-compose.yml              # Main orchestration file
├── .env                            # Passwords (generated, not in Git)
├── .env.example                    # Template for .env
│
├── entrypoint.sh                   # Core cluster logic (shared by all nodes)
├── monitor.sh                      # Health monitoring & last-known-primary
│
├── pg-1/, pg-2/, pg-3/, pg-4/      # PostgreSQL nodes (4 data nodes)
│   ├── Dockerfile
│   ├── entrypoint.sh → ../entrypoint.sh
│   └── monitor.sh → ../monitor.sh
│
├── witness/                        # Quorum node (no data, votes only)
│   ├── Dockerfile
│   ├── entrypoint.sh → ../entrypoint.sh
│   └── monitor.sh → ../monitor.sh
│
├── pgpool/                         # PgPool-II (2 instances for HA)
│   ├── Dockerfile
│   ├── pgpool.conf                 # Load balancing, health check
│   ├── pool_hba.conf               # Authentication
│   ├── pcp.conf                    # PCP admin
│   ├── entrypoint.sh               # Dynamic primary discovery
│   └── monitor.sh
│
├── scripts/
│   ├── generate-passwords.sh       # ⭐ Auto-generate .env
│   ├── show-credentials.sh         # ⭐ Display all credentials
│   └── test_full_flow.sh           # Automated failover tests
│
├── monitoring/                     # Grafana, Prometheus, Loki, Tempo
│   ├── docker-compose.yml
│   ├── start.sh / stop.sh
│   └── config/                     # Pre-configured dashboards
│
└── docs/                           # Additional documentation
    ├── DEPLOYMENT.md               # Production deployment
    ├── PGPOOL_DEPLOYMENT.md        # PgPool tuning
    ├── SCALING_GUIDE.md            # Add/remove nodes
    └── SECURITY.md                 # Security hardening
```

---

## 🎯 What This Cluster Does

### Core Capabilities

1. **High Availability**
   - 4 PostgreSQL 17.6 data nodes (1 primary + 3 standbys)
   - Automatic failover in 15-30 seconds
   - Self-healing: Failed nodes auto-rejoin

2. **Full Cluster Recovery**
   - Entire cluster down? Auto-bootstrap from last-known-primary
   - No manual intervention needed
   - Tested and working (see COMPLETE_DOCUMENTATION.md Section 7)

3. **Connection Pooling & Load Balancing**
   - 2 PgPool-II instances for HA
   - Read/write splitting (writes → primary, reads → standbys)
   - Dynamic primary discovery after failover

4. **Security**
   - SCRAM-SHA-256 authentication
   - Auto-generated 24-char passwords
   - Separate app users (readonly vs readwrite)
   - Passwords never committed to Git

5. **Monitoring**
   - Grafana dashboards (PostgreSQL, PgPool, Infrastructure)
   - Prometheus metrics
   - Loki log aggregation
   - Tempo distributed tracing

---

## 🚀 Quick Start for Team Members

### First Time Setup (5 minutes)

```bash
# 1. Clone repo
git clone <repo-url>
cd pg_ha_cluster_production

# 2. Generate passwords
./scripts/generate-passwords.sh

# 3. Start cluster
docker-compose up -d

# 4. Wait 30-60s, then check status
docker exec pg-1 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show

# 5. Get connection info
./scripts/show-credentials.sh
```

### Connect to Database

**Via PgPool (Recommended)**
```bash
# Get password first
./scripts/show-credentials.sh

# Connect
PGPASSWORD=<password> psql -h localhost -p 15432 -U app_readwrite postgres
```

**Direct to Node (Admin Only)**
```bash
PGPASSWORD=<password> psql -h localhost -p 5401 -U postgres
```

---

## 🧪 Testing Scenarios

### Test 1: Primary Failover
```bash
docker stop pg-1                    # Kill primary
# Wait 15-30s
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
# pg-2 should be new primary

docker start pg-1                   # Old primary rejoins as standby
```

### Test 2: Full Cluster Down
```bash
docker-compose down                 # Kill all
docker-compose up -d                # Restart all
# Wait 60-90s
docker exec pg-2 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
# Last primary bootstraps, others follow
```

### Test 3: Load Balancing
```bash
# Run in scripts/show-credentials.sh to get password
for i in {1..20}; do 
  docker exec pgpool-1 sh -c 'PGPASSWORD=<password> psql -h localhost -p 5432 -U app_readwrite -d postgres -t -A -c "SELECT inet_server_addr();"'
done | sort | uniq -c
# Should see queries distributed across standbys
```

---

## 📚 Documentation Guide

| File | When to Read |
|------|--------------|
| **README.md** | First stop - overview, quick start, common ops |
| **QUICK_START.md** | Step-by-step deployment walkthrough |
| **COMPLETE_DOCUMENTATION.md** | Deep dive - algorithms, failover logic, troubleshooting |
| **docs/DEPLOYMENT.md** | Production deployment (Docker Swarm, K8s) |
| **docs/PGPOOL_DEPLOYMENT.md** | PgPool tuning and configuration |
| **docs/SCALING_GUIDE.md** | Add/remove nodes |
| **docs/SECURITY.md** | Security hardening checklist |

---

## 🔑 Key Files to Understand

### 1. `entrypoint.sh` (Core Logic)
- Container initialization
- Cluster join/rejoin
- Primary detection
- Full cluster recovery
- **Most important file!**

### 2. `monitor.sh` (Health Tracking)
- Tracks last-known-primary
- Updates every 30s
- Critical for full cluster recovery

### 3. `pgpool/entrypoint.sh` (Dynamic Discovery)
- Finds primary on startup
- Queries `pg_is_in_recovery()` on all nodes
- Sets up PgPool users

### 4. `pgpool/pgpool.conf` (Load Balancing)
- Backend configuration
- Health check settings
- Read/write splitting rules
- **Tune this for performance**

### 5. `docker-compose.yml` (Orchestration)
- All services defined here
- Port mappings
- Environment variables
- Volume mounts

---

## 🛠️ Common Tasks

### View Cluster Status
```bash
docker exec pg-1 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show
```

### View Logs
```bash
docker logs -f pg-1                 # PostgreSQL logs
docker logs -f pgpool-1             # PgPool logs
```

### Restart Services
```bash
docker-compose restart              # All services
docker-compose restart pgpool-1     # Just PgPool
```

### Check Replication Lag
```bash
docker exec pg-1 psql -U postgres -c "SELECT client_addr, state, replay_lsn, sync_state FROM pg_stat_replication;"
```

### Manual Switchover (Zero Downtime)
```bash
docker exec pg-2 gosu postgres repmgr standby switchover -f /etc/repmgr/repmgr.conf
```

---

## ⚠️ Important Notes for Team

### DO's ✅
- Always use `./scripts/generate-passwords.sh` first time
- Use `./scripts/show-credentials.sh` to get passwords
- Connect via PgPool (ports 15432/15433) for applications
- Test failover scenarios in dev before production
- Read COMPLETE_DOCUMENTATION.md for troubleshooting

### DON'Ts ❌
- Never commit `.env` file to Git (it's in `.gitignore`)
- Don't use `postgres` superuser for applications
- Don't expose direct node ports in production (use PgPool only)
- Don't modify `entrypoint.sh` without understanding impact
- Don't skip monitoring setup

### Production Checklist
- [ ] Generate secure passwords
- [ ] Enable TLS/SSL in PgPool
- [ ] Set up automated backups
- [ ] Configure firewall rules
- [ ] Set resource limits
- [ ] Enable monitoring alerts
- [ ] Test disaster recovery
- [ ] Document runbooks

See **docs/DEPLOYMENT.md** for full checklist.

---

## 🐛 Troubleshooting Quick Reference

| Issue | Solution |
|-------|----------|
| Node won't start | Check `docker logs pg-X` for errors |
| Node won't rejoin | `docker exec pg-X gosu postgres repmgr node rejoin -f /etc/repmgr/repmgr.conf --force-rewind` |
| PgPool can't find primary | Restart PgPool: `docker-compose restart pgpool-1 pgpool-2` |
| Replication lag high | Check `pg_stat_replication`, may need to adjust `delay_threshold` in pgpool.conf |
| Password doesn't work | Re-run `./scripts/generate-passwords.sh` and rebuild: `docker-compose up -d --build` |
| Full cluster won't start | Check logs for last_known_primary file corruption, may need to manually bootstrap |

See **COMPLETE_DOCUMENTATION.md Section 9** for detailed troubleshooting.

---

## 🔗 External Resources

- [PostgreSQL 17 Docs](https://www.postgresql.org/docs/17/)
- [Repmgr Docs](https://repmgr.org/docs/current/)
- [PgPool-II Docs](https://www.pgpool.net/docs/latest/en/html/)
- [Docker Compose Docs](https://docs.docker.com/compose/)

---

## 📞 Getting Help

1. Check **README.md** for common tasks
2. Read **COMPLETE_DOCUMENTATION.md** for algorithms
3. Search logs: `docker logs pg-X | grep ERROR`
4. Check repmgr status: `docker exec pg-X gosu postgres repmgr cluster show`
5. Review PgPool status: `docker exec pgpool-1 psql -h localhost -p 5432 -U postgres -c "SHOW POOL_NODES;"`

---

**Last Updated**: 2025-10-28  
**Maintained By**: DevOps Team  
**Contact**: <team-contact>
