# PostgreSQL HA Cluster - Railway Deployment Guide

## Overview

Railway deployment strategy for PostgreSQL High Availability cluster with repmgr + pgpool.

## Architecture on Railway

```
Railway Project: pg-ha-cluster
├── Service: pg-primary (PostgreSQL Primary)
├── Service: pg-standby-1 (PostgreSQL Standby)
├── Service: pg-standby-2 (PostgreSQL Standby)
├── Service: pg-standby-3 (PostgreSQL Standby)
├── Service: pgpool-1 (Connection Pooler + Load Balancer)
└── Service: pgpool-2 (Connection Pooler + Load Balancer)
```

## Deployment Steps

### 1. Install Railway CLI

```bash
npm install -g @railway/cli
# or
curl -fsSL https://railway.app/install.sh | sh
```

### 2. Login to Railway

```bash
railway login
```

### 3. Create New Project

```bash
railway init
# Project name: pg-ha-cluster-production
```

### 4. Create Services

Railway doesn't support docker-compose directly. We need to create services manually:

#### Option A: Via Railway Dashboard (Recommended)

1. Go to https://railway.app/dashboard
2. Create new project: "pg-ha-cluster-production"
3. Add service from GitHub repo (push this repo first)
4. Create 6 services manually:
   - `pg-primary`
   - `pg-standby-1`
   - `pg-standby-2`
   - `pg-standby-3`
   - `pgpool-1`
   - `pgpool-2`

#### Option B: Via CLI

```bash
# Create project
railway init

# Link to project
railway link

# Deploy each service (need to configure environment variables for each)
railway up --service pg-primary
railway up --service pg-standby-1
railway up --service pg-standby-2
railway up --service pg-standby-3
railway up --service pgpool-1
railway up --service pgpool-2
```

### 5. Configure Environment Variables

For each PostgreSQL service, set:

**pg-primary:**
```bash
NODE_NAME=pg-1
NODE_ID=1
POSTGRES_PASSWORD=<secure_password>
REPMGR_PASSWORD=<secure_password>
APP_READONLY_PASSWORD=<secure_password>
APP_READWRITE_PASSWORD=<secure_password>
PEERS=pg-standby-1,pg-standby-2,pg-standby-3
RAILWAY_ENVIRONMENT=production
```

**pg-standby-1:**
```bash
NODE_NAME=pg-2
NODE_ID=2
POSTGRES_PASSWORD=<same_as_primary>
REPMGR_PASSWORD=<same_as_primary>
APP_READONLY_PASSWORD=<same_as_primary>
APP_READWRITE_PASSWORD=<same_as_primary>
PEERS=pg-primary,pg-standby-2,pg-standby-3
PRIMARY_HOST=pg-primary
RAILWAY_ENVIRONMENT=production
```

**pg-standby-2:**
```bash
NODE_NAME=pg-3
NODE_ID=3
# ... same pattern
```

**pg-standby-3:**
```bash
NODE_NAME=pg-4
NODE_ID=4
# ... same pattern
```

**pgpool-1:**
```bash
PGPOOL_NODE_ID=1
PGPOOL_HOSTNAME=pgpool-1
OTHER_PGPOOL_HOSTNAME=pgpool-2
OTHER_PGPOOL_PORT=5432
POSTGRES_PASSWORD=<same_as_postgresql>
REPMGR_PASSWORD=<same_as_postgresql>
APP_READONLY_PASSWORD=<same_as_postgresql>
APP_READWRITE_PASSWORD=<same_as_postgresql>
RAILWAY_ENVIRONMENT=production
```

**pgpool-2:**
```bash
PGPOOL_NODE_ID=2
PGPOOL_HOSTNAME=pgpool-2
OTHER_PGPOOL_HOSTNAME=pgpool-1
OTHER_PGPOOL_PORT=5432
# ... same passwords
```

### 6. Configure Internal Networking

Railway provides private networking between services. Update connection strings:

- Services communicate via internal DNS: `<service-name>.railway.internal`
- Example: `pg-primary.railway.internal:5432`

### 7. Persistent Storage

⚠️ **IMPORTANT:** Railway's ephemeral storage is lost on restart!

Options:
1. **Railway Volumes** (Recommended):
   - Attach persistent volume to each PostgreSQL service
   - Mount at `/var/lib/postgresql/data`
   - Size: 10GB+ per service

2. **External PostgreSQL** (Alternative):
   - Use Railway's managed PostgreSQL
   - Or external provider (AWS RDS, DigitalOcean, etc.)

### 8. Health Checks

Railway automatically monitors:
- Port 5432 for PostgreSQL
- Port 9898 for pgpool PCP

Custom health check endpoint can be added if needed.

## Cost Estimation (Railway)

- **Hobby Plan ($5/month)**: 500 hours, shared resources
- **Developer Plan ($20/month)**: Unlimited hours, 8GB RAM, 8 vCPU
- **Team Plan ($20/user/month)**: Advanced features

For 6 services (4 PostgreSQL + 2 pgpool):
- Estimated: $40-60/month on Developer plan
- With persistent volumes: +$5/GB/month

## Alternative: Single Railway Service

If cost is a concern, run simplified setup:

```
1 Service: PostgreSQL (single instance)
1 Service: pgpool (connection pooler)
```

This loses HA features but costs ~$20/month.

## Post-Deployment

### Verify Cluster

```bash
# Connect to pgpool
railway run --service pgpool-1 psql -h pgpool-1 -U app_user -d postgres

# Check replication
SELECT * FROM pg_stat_replication;

# Check pgpool nodes
SHOW pool_nodes;
```

### Connect from Application

```bash
# Get public URL
railway open pgpool-1

# Connection string
postgresql://app_user:password@pgpool-1.railway.app:5432/your_database
```

### Monitoring

- Railway provides basic metrics (CPU, Memory, Network)
- For advanced monitoring, deploy Grafana stack separately

## Limitations on Railway

1. **No Docker Compose**: Services deployed individually
2. **Ephemeral File System**: Must use volumes for persistence
3. **Limited Networking**: Private network only between services
4. **No Custom DNS**: Use Railway's internal DNS
5. **Cost**: Can get expensive with multiple services

## Recommended Alternative: DigitalOcean

For production PostgreSQL HA cluster, consider:
- DigitalOcean Managed Database (built-in HA)
- DigitalOcean Kubernetes (full control)
- AWS RDS Multi-AZ
- Google Cloud SQL HA

Railway is best for:
- Development/staging environments
- Small applications
- Quick prototypes

## Support

For issues:
1. Check Railway logs: `railway logs`
2. Railway Discord: https://discord.gg/railway
3. Documentation: https://docs.railway.app
