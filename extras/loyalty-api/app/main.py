"""
Loyalty API V3 - Main Application
FastAPI app with scheduler for reconciliation jobs
"""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from datetime import datetime

from app.config import settings
from app.database import engine
from app.routers import (
    member_auth_router,
    member_points_router,
    member_rewards_router,
    member_vouchers_router,
    member_tier_router,
    member_referral_router,
    member_notifications_router,
    member_gamification_router,
    merchant_auth_router,
    merchant_points_router,
    merchant_admin_router,
)
from app.services.reconciliation_service import ReconciliationService

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize scheduler
scheduler = AsyncIOScheduler()


async def hourly_reconciliation():
    """
    Run reconciliation every hour at :05 minutes
    Moves pending transactions from HOT to COLD table
    """
    logger.info("Starting hourly reconciliation...")
    try:
        from app.database import async_session_maker
        async with async_session_maker() as session:
            recon_service = ReconciliationService(session)
            batch = await recon_service.reconcile_hot_to_cold()
            logger.info(
                f"Reconciliation completed: batch_id={batch.batch_id}, "
                f"processed={batch.records_processed}, status={batch.status}"
            )
    except Exception as e:
        logger.error(f"Hourly reconciliation failed: {e}", exc_info=True)


async def daily_accounting():
    """
    Generate daily summary reports at midnight
    """
    logger.info("Starting daily accounting...")
    try:
        from app.database import async_session_maker
        async with async_session_maker() as session:
            recon_service = ReconciliationService(session)
            summary = await recon_service.generate_daily_summary()
            logger.info(
                f"Daily summary generated: date={summary.summary_date}, "
                f"earned={summary.total_earned}, burned={summary.total_burned}"
            )
    except Exception as e:
        logger.error(f"Daily accounting failed: {e}", exc_info=True)


async def retry_failed_transactions():
    """
    Retry failed transactions every 10 minutes
    """
    logger.info("Retrying failed transactions...")
    try:
        from app.database import async_session_maker
        from sqlalchemy import select, update
        from app.models import PointTransactionTemp
        
        async with async_session_maker() as session:
            # Find error transactions
            result = await session.execute(
                select(PointTransactionTemp).where(
                    PointTransactionTemp.status == "error"
                ).limit(100)
            )
            failed_txs = result.scalars().all()
            
            # Reset to pending for retry
            for tx in failed_txs:
                await session.execute(
                    update(PointTransactionTemp)
                    .where(PointTransactionTemp.tx_temp_id == tx.tx_temp_id)
                    .values(status="pending", error_message=None)
                )
            
            await session.commit()
            logger.info(f"Retried {len(failed_txs)} failed transactions")
    
    except Exception as e:
        logger.error(f"Retry failed transactions error: {e}", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Startup and shutdown events
    """
    # Startup
    logger.info("Starting Loyalty API V3...")
    logger.info(f"Environment: {settings.ENVIRONMENT}")
    logger.info(f"Database: {settings.DATABASE_URL.split('@')[1] if '@' in settings.DATABASE_URL else 'local'}")
    
    # Start scheduler
    scheduler.add_job(
        hourly_reconciliation,
        trigger=CronTrigger(minute=5),  # Every hour at :05
        id="hourly_reconciliation",
        name="Hourly HOT→COLD reconciliation",
        replace_existing=True,
    )
    
    scheduler.add_job(
        daily_accounting,
        trigger=CronTrigger(hour=0, minute=5),  # Daily at 00:05
        id="daily_accounting",
        name="Daily summary generation",
        replace_existing=True,
    )
    
    scheduler.add_job(
        retry_failed_transactions,
        trigger=IntervalTrigger(minutes=10),  # Every 10 minutes
        id="retry_failed",
        name="Retry failed transactions",
        replace_existing=True,
    )
    
    scheduler.start()
    logger.info("Scheduler started with 3 jobs")
    
    yield
    
    # Shutdown
    logger.info("Shutting down Loyalty API V3...")
    scheduler.shutdown()
    await engine.dispose()
    logger.info("Cleanup completed")


# Initialize FastAPI app
app = FastAPI(
    title="Loyalty API V3",
    description="High-performance loyalty platform with Hot/Cold architecture",
    version="3.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": str(exc) if settings.ENVIRONMENT == "development" else "An error occurred"
        }
    )


# Health check
@app.get("/health", tags=["Health"])
async def health_check():
    """
    Health check endpoint for load balancer
    """
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "3.0.0",
        "environment": settings.ENVIRONMENT,
        "scheduler": {
            "running": scheduler.running,
            "jobs": len(scheduler.get_jobs()),
        }
    }


@app.get("/", tags=["Root"])
async def root():
    """
    API root endpoint
    """
    return {
        "name": "Loyalty API V3",
        "version": "3.0.0",
        "docs": "/api/docs",
        "health": "/health",
        "features": [
            "Hot/Cold architecture (<10ms API latency)",
            "Dual JWT authentication (Member + Merchant)",
            "Points earn/burn/refund with idempotency",
            "Rewards catalog & redemptions",
            "Membership tiers with auto-upgrade",
            "Referral program",
            "Gamification (lucky draws, challenges)",
            "Push notifications",
            "Hourly reconciliation + Daily accounting",
        ]
    }


# Register Member routers
app.include_router(member_auth_router)
app.include_router(member_points_router)
app.include_router(member_rewards_router)
app.include_router(member_vouchers_router)
app.include_router(member_tier_router)
app.include_router(member_referral_router)
app.include_router(member_notifications_router)
app.include_router(member_gamification_router)

# Register Merchant routers
app.include_router(merchant_auth_router)
app.include_router(merchant_points_router)
app.include_router(merchant_admin_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.ENVIRONMENT == "development",
        log_level="info",
    )
