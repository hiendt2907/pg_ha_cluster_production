"""
System Configuration Router
Global settings and maintenance operations
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional

from app.database import get_db_read, get_db_write
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/system", tags=["Admin - System"])


class SystemInfo(BaseModel):
    version: str = "3.0.0"
    environment: str
    database: str
    features: list[str]


class MaintenanceMode(BaseModel):
    enabled: bool
    message: Optional[str] = None


# In-memory config (production: use database or Redis)
MAINTENANCE_MODE = {"enabled": False, "message": None}


@router.get("/info")
async def get_system_info(
    admin: AdminUser = Depends(get_current_admin_user)
):
    """Get system information"""
    from app.config import settings
    
    return SystemInfo(
        version="3.0.0",
        environment=settings.ENVIRONMENT,
        database=settings.DATABASE_URL.split("@")[1] if "@" in settings.DATABASE_URL else "local",
        features=[
            "Hot/Cold Architecture",
            "Dual JWT Authentication",
            "Points Earn/Burn/Refund",
            "Rewards Catalog",
            "Membership Tiers",
            "Referral Program",
            "Gamification",
            "Push Notifications",
            "Automated Reconciliation",
            "Daily Accounting",
        ]
    )


@router.get("/maintenance")
async def get_maintenance_mode(
    admin: AdminUser = Depends(get_current_admin_user)
):
    """Get maintenance mode status"""
    return MAINTENANCE_MODE


@router.post("/maintenance")
async def set_maintenance_mode(
    enabled: bool = Query(...),
    message: Optional[str] = None,
    admin: AdminUser = Depends(get_current_admin_user)
):
    """Enable/disable maintenance mode"""
    MAINTENANCE_MODE["enabled"] = enabled
    MAINTENANCE_MODE["message"] = message
    
    return {
        "message": f"Maintenance mode {'enabled' if enabled else 'disabled'}",
        "maintenance": MAINTENANCE_MODE
    }


@router.get("/database/stats")
async def get_database_stats(
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """Get database table statistics"""
    from sqlalchemy import text
    
    # Table sizes
    result = await db.execute(text("""
        SELECT 
            schemaname,
            tablename,
            pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size,
            pg_total_relation_size(schemaname||'.'||tablename) AS size_bytes
        FROM pg_tables
        WHERE schemaname IN ('merchant', 'customer', 'reward', 'voucher', 'membership', 
                            'referral', 'notification', 'gamification', 'store', 'content',
                            'security', 'audit')
        ORDER BY size_bytes DESC
        LIMIT 20
    """))
    
    tables = [
        {
            "schema": row[0],
            "table": row[1],
            "size": row[2],
            "size_bytes": row[3]
        }
        for row in result
    ]
    
    return {"tables": tables}


@router.get("/database/connections")
async def get_database_connections(
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """Get active database connections"""
    from sqlalchemy import text
    
    result = await db.execute(text("""
        SELECT 
            count(*) FILTER (WHERE state = 'active') AS active,
            count(*) FILTER (WHERE state = 'idle') AS idle,
            count(*) AS total
        FROM pg_stat_activity
        WHERE datname = current_database()
    """))
    
    row = result.first()
    
    return {
        "active": row[0],
        "idle": row[1],
        "total": row[2]
    }


@router.post("/cache/clear")
async def clear_cache(
    cache_type: str = Query(..., regex="^(all|balance|tier)$"),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Clear cache tables (use with caution!)
    """
    from sqlalchemy import delete
    
    if cache_type == "balance":
        from app.models import BalanceCache
        await db.execute(delete(BalanceCache))
        await db.commit()
        return {"message": "Balance cache cleared"}
    
    elif cache_type == "tier":
        from app.models import CustomerTier
        await db.execute(delete(CustomerTier))
        await db.commit()
        return {"message": "Tier cache cleared"}
    
    elif cache_type == "all":
        from app.models import BalanceCache, CustomerTier
        await db.execute(delete(BalanceCache))
        await db.execute(delete(CustomerTier))
        await db.commit()
        return {"message": "All caches cleared"}


@router.get("/scheduler/jobs")
async def get_scheduler_jobs(
    admin: AdminUser = Depends(get_current_admin_user)
):
    """Get scheduled jobs status"""
    # This would connect to the main app's scheduler
    # For now, return static info
    return {
        "jobs": [
            {
                "id": "hourly_reconciliation",
                "name": "Hourly HOT→COLD reconciliation",
                "schedule": "Every hour at :05",
                "next_run": "Check main app logs"
            },
            {
                "id": "daily_accounting",
                "name": "Daily summary generation",
                "schedule": "Daily at 00:05",
                "next_run": "Check main app logs"
            },
            {
                "id": "retry_failed",
                "name": "Retry failed transactions",
                "schedule": "Every 10 minutes",
                "next_run": "Check main app logs"
            }
        ]
    }


@router.post("/seed-data")
async def seed_test_data(
    merchant_id: int = Query(...),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Seed test data for development (rewards, vouchers, etc.)
    """
    from app.models import RewardCategory, RewardItem, Voucher, MembershipTier
    from datetime import datetime, timedelta
    
    # Create reward categories
    categories = [
        RewardCategory(
            merchant_id=merchant_id,
            name="Electronics",
            icon_url="https://example.com/icons/electronics.png",
            display_order=1
        ),
        RewardCategory(
            merchant_id=merchant_id,
            name="Fashion",
            icon_url="https://example.com/icons/fashion.png",
            display_order=2
        ),
    ]
    
    for cat in categories:
        db.add(cat)
    
    await db.commit()
    
    # Create sample rewards
    rewards = [
        RewardItem(
            merchant_id=merchant_id,
            category_id=categories[0].category_id,
            name="Wireless Earbuds",
            description="Premium wireless earbuds",
            points_required=5000,
            stock_quantity=100,
            is_featured=True
        ),
        RewardItem(
            merchant_id=merchant_id,
            category_id=categories[1].category_id,
            name="Fashion Voucher 500K",
            description="500,000 VND voucher",
            points_required=3000,
            stock_quantity=500
        ),
    ]
    
    for reward in rewards:
        db.add(reward)
    
    # Create sample vouchers
    now = datetime.utcnow()
    vouchers = [
        Voucher(
            merchant_id=merchant_id,
            code="WELCOME10",
            type="percentage",
            value=10,
            min_purchase_amount=100000,
            max_discount_amount=50000,
            usage_limit=1000,
            valid_from=now,
            valid_until=now + timedelta(days=30)
        ),
        Voucher(
            merchant_id=merchant_id,
            code="SAVE50K",
            type="fixed",
            value=50000,
            min_purchase_amount=500000,
            usage_limit=500,
            valid_from=now,
            valid_until=now + timedelta(days=30)
        ),
    ]
    
    for voucher in vouchers:
        db.add(voucher)
    
    await db.commit()
    
    return {
        "message": "Test data seeded successfully",
        "created": {
            "categories": len(categories),
            "rewards": len(rewards),
            "vouchers": len(vouchers)
        }
    }
