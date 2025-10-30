#!/bin/bash
# Railway Deployment Script for PostgreSQL HA Cluster

set -e

echo "🚂 PostgreSQL HA Cluster - Railway Deployment"
echo "=============================================="
echo ""

# Check if Railway CLI is installed
if ! command -v railway &> /dev/null; then
    echo "❌ Railway CLI not found. Installing..."
    npm install -g @railway/cli
fi

# Check login status
echo "📋 Checking Railway login status..."
if ! railway whoami &> /dev/null; then
    echo "❌ Not logged in to Railway"
    echo "Please run: railway login"
    exit 1
fi

echo "✅ Logged in to Railway as: $(railway whoami)"
echo ""

# Initialize project
echo "📦 Initializing Railway project..."
railway init --name pg-ha-cluster-production || true

# Link to project
railway link || true

echo ""
echo "⚠️  IMPORTANT: Railway doesn't support docker-compose directly"
echo "You need to create 6 services manually via Railway Dashboard:"
echo ""
echo "1. pg-primary (PostgreSQL Primary Node)"
echo "2. pg-standby-1 (PostgreSQL Standby Node 1)"
echo "3. pg-standby-2 (PostgreSQL Standby Node 2)"
echo "4. pg-standby-3 (PostgreSQL Standby Node 3)"
echo "5. pgpool-1 (Connection Pooler 1)"
echo "6. pgpool-2 (Connection Pooler 2)"
echo ""
echo "📖 See RAILWAY_DEPLOYMENT.md for detailed instructions"
echo ""

# Generate environment variables template
echo "🔐 Generating environment variables template..."
cat > railway.env.template << 'EOF'
# PostgreSQL HA Cluster - Railway Environment Variables
# Copy this file and fill in your secure passwords

# Common passwords (use the same across all services)
POSTGRES_PASSWORD=your_secure_postgres_password_here
REPMGR_PASSWORD=your_secure_repmgr_password_here
APP_READONLY_PASSWORD=your_secure_readonly_password_here
APP_READWRITE_PASSWORD=your_secure_readwrite_password_here

# For pg-primary service:
# NODE_NAME=pg-1
# NODE_ID=1
# PEERS=pg-standby-1.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal

# For pg-standby-1 service:
# NODE_NAME=pg-2
# NODE_ID=2
# PEERS=pg-primary.railway.internal,pg-standby-2.railway.internal,pg-standby-3.railway.internal
# PRIMARY_HOST=pg-primary.railway.internal

# For pg-standby-2 service:
# NODE_NAME=pg-3
# NODE_ID=3
# PEERS=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-3.railway.internal
# PRIMARY_HOST=pg-primary.railway.internal

# For pg-standby-3 service:
# NODE_NAME=pg-4
# NODE_ID=4
# PEERS=pg-primary.railway.internal,pg-standby-1.railway.internal,pg-standby-2.railway.internal
# PRIMARY_HOST=pg-primary.railway.internal

# For pgpool-1 service:
# PGPOOL_NODE_ID=1
# PGPOOL_HOSTNAME=pgpool-1
# OTHER_PGPOOL_HOSTNAME=pgpool-2.railway.internal
# OTHER_PGPOOL_PORT=5432

# For pgpool-2 service:
# PGPOOL_NODE_ID=2
# PGPOOL_HOSTNAME=pgpool-2
# OTHER_PGPOOL_HOSTNAME=pgpool-1.railway.internal
# OTHER_PGPOOL_PORT=5432
EOF

echo "✅ Created railway.env.template"
echo ""

echo "🎯 Next Steps:"
echo ""
echo "1. Push this repository to GitHub:"
echo "   git init"
echo "   git add ."
echo "   git commit -m 'Initial commit: PostgreSQL HA Cluster'"
echo "   git remote add origin <your-github-repo>"
echo "   git push -u origin main"
echo ""
echo "2. Go to Railway Dashboard: https://railway.app/dashboard"
echo ""
echo "3. Create new project and connect GitHub repo"
echo ""
echo "4. Create 6 services from this repo (one for each component)"
echo ""
echo "5. Configure environment variables for each service (see railway.env.template)"
echo ""
echo "6. Add persistent volumes to PostgreSQL services (10GB+ each)"
echo ""
echo "7. Deploy and verify cluster health"
echo ""
echo "📚 Full documentation: RAILWAY_DEPLOYMENT.md"
echo ""

# Check if git repo exists
if [ ! -d .git ]; then
    echo "💡 Tip: Initialize git repository"
    echo "   Run: git init"
fi

echo "✨ Setup complete!"
