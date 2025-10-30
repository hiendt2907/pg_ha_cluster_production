"""
Admin Portal - Internal Management Dashboard
Features:
- Merchant management (CRUD, API key generation)
- Customer lookup & management
- Rewards & Vouchers configuration
- Campaign creation (lucky draws, challenges)
- Analytics & reports
- Reconciliation monitoring
- System configuration
"""
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
import logging

from admin_portal.routers import (
    merchants_router,
    customers_router,
    rewards_router,
    vouchers_router,
    campaigns_router,
    analytics_router,
    reconciliation_router,
    system_router,
)
from admin_portal.auth import get_current_admin_user

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="Loyalty Admin Portal",
    description="Internal admin dashboard for loyalty platform management",
    version="1.0.0",
    docs_url="/admin/docs",
    redoc_url="/admin/redoc",
)

# CORS for admin portal
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],  # Admin UI origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=HTMLResponse)
async def admin_home():
    """
    Admin portal home page
    """
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Loyalty Admin Portal</title>
        <style>
            body { font-family: Arial, sans-serif; max-width: 1200px; margin: 50px auto; padding: 20px; }
            h1 { color: #333; }
            .section { background: #f5f5f5; padding: 20px; margin: 20px 0; border-radius: 8px; }
            .link-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 15px; }
            .link-card { background: white; padding: 15px; border-radius: 5px; text-decoration: none; color: #333; border: 1px solid #ddd; }
            .link-card:hover { background: #e8f4f8; border-color: #007bff; }
            .link-card h3 { margin: 0 0 10px 0; color: #007bff; }
            .link-card p { margin: 0; font-size: 14px; color: #666; }
        </style>
    </head>
    <body>
        <h1>🎯 Loyalty Admin Portal</h1>
        <p>Internal management dashboard for loyalty platform</p>
        
        <div class="section">
            <h2>📚 Quick Links</h2>
            <div class="link-grid">
                <a href="/admin/docs" class="link-card">
                    <h3>📖 API Documentation</h3>
                    <p>Interactive API docs with Swagger UI</p>
                </a>
                <a href="/admin/merchants" class="link-card">
                    <h3>🏪 Merchants</h3>
                    <p>Manage merchant accounts & API keys</p>
                </a>
                <a href="/admin/customers" class="link-card">
                    <h3>👥 Customers</h3>
                    <p>Search & view customer data</p>
                </a>
                <a href="/admin/rewards" class="link-card">
                    <h3>🎁 Rewards</h3>
                    <p>Configure reward catalog & categories</p>
                </a>
                <a href="/admin/vouchers" class="link-card">
                    <h3>🎫 Vouchers</h3>
                    <p>Create & manage voucher campaigns</p>
                </a>
                <a href="/admin/campaigns" class="link-card">
                    <h3>🎰 Campaigns</h3>
                    <p>Lucky draws & challenges setup</p>
                </a>
                <a href="/admin/analytics" class="link-card">
                    <h3>📊 Analytics</h3>
                    <p>View reports & dashboards</p>
                </a>
                <a href="/admin/reconciliation" class="link-card">
                    <h3>🔄 Reconciliation</h3>
                    <p>Monitor HOT→COLD sync jobs</p>
                </a>
                <a href="/admin/system" class="link-card">
                    <h3>⚙️ System Config</h3>
                    <p>Global settings & maintenance</p>
                </a>
            </div>
        </div>
        
        <div class="section">
            <h2>🚀 Features</h2>
            <ul>
                <li><strong>Merchant Management:</strong> Create merchants, generate API keys, manage status</li>
                <li><strong>Customer Lookup:</strong> Search by ID/phone/email, view balance & history</li>
                <li><strong>Rewards Configuration:</strong> Create categories, add items, manage stock</li>
                <li><strong>Voucher Campaigns:</strong> Create discount vouchers with usage limits</li>
                <li><strong>Gamification:</strong> Setup lucky draws with prizes, create challenges</li>
                <li><strong>Analytics:</strong> Daily/monthly reports, top customers, redemption stats</li>
                <li><strong>Reconciliation:</strong> Monitor batch jobs, view error logs, retry failed</li>
                <li><strong>System Config:</strong> Point expiry rules, tier thresholds, notification templates</li>
            </ul>
        </div>
        
        <div class="section">
            <h2>🔐 Authentication</h2>
            <p>All endpoints require admin JWT token. Use <code>POST /admin/auth/login</code> to authenticate.</p>
        </div>
    </body>
    </html>
    """


@app.get("/health")
async def health_check():
    """Health check for admin portal"""
    return {"status": "healthy", "service": "admin_portal"}


# Register routers
app.include_router(merchants_router)
app.include_router(customers_router)
app.include_router(rewards_router)
app.include_router(vouchers_router)
app.include_router(campaigns_router)
app.include_router(analytics_router)
app.include_router(reconciliation_router)
app.include_router(system_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "admin_portal.main:app",
        host="0.0.0.0",
        port=8001,
        reload=True,
        log_level="info",
    )
