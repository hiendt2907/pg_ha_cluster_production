"""
Reconciliation Monitoring Router
Monitor HOT→COLD sync jobs and error logs
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, and_
from pydantic import BaseModel
from datetime import datetime, timedelta
from typing import Optional

from app.database import get_db_read, get_db_write
from app.models import ReconciliationBatch, PointTransactionTemp
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/reconciliation", tags=["Admin - Reconciliation"])


class BatchResponse(BaseModel):
    batch_id: int
    status: str
    records_processed: int
    records_success: int
    records_error: int
    started_at: str
    completed_at: Optional[str]
    error_message: Optional[str]


class BatchListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[BatchResponse]


class ErrorTransaction(BaseModel):
    tx_temp_id: int
    customer_id: int
    external_customer_id: str
    transaction_type: str
    points: int
    order_id: Optional[str]
    error_message: Optional[str]
    created_at: str


@router.get("/batches", response_model=BatchListResponse)
async def list_reconciliation_batches(
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    List reconciliation batches
    """
    query = select(ReconciliationBatch)
    
    if status_filter:
        query = query.where(ReconciliationBatch.status == status_filter)
    
    # Count
    count_result = await db.execute(
        select(func.count()).select_from(ReconciliationBatch)
    )
    total = count_result.scalar()
    
    # Paginate
    offset = (page - 1) * page_size
    result = await db.execute(
        query.order_by(desc(ReconciliationBatch.created_at))
        .limit(page_size)
        .offset(offset)
    )
    batches = result.scalars().all()
    
    items = [
        BatchResponse(
            batch_id=b.batch_id,
            status=b.status,
            records_processed=b.records_processed,
            records_success=b.records_success,
            records_error=b.records_error,
            started_at=b.created_at.isoformat(),
            completed_at=b.completed_at.isoformat() if b.completed_at else None,
            error_message=b.error_message
        )
        for b in batches
    ]
    
    return BatchListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items
    )


@router.get("/batches/{batch_id}")
async def get_batch_detail(
    batch_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """Get reconciliation batch details"""
    result = await db.execute(
        select(ReconciliationBatch).where(ReconciliationBatch.batch_id == batch_id)
    )
    batch = result.scalar_one_or_none()
    
    if not batch:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Batch not found")
    
    return BatchResponse(
        batch_id=batch.batch_id,
        status=batch.status,
        records_processed=batch.records_processed,
        records_success=batch.records_success,
        records_error=batch.records_error,
        started_at=batch.created_at.isoformat(),
        completed_at=batch.completed_at.isoformat() if batch.completed_at else None,
        error_message=batch.error_message
    )


@router.get("/errors")
async def list_error_transactions(
    merchant_id: Optional[int] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    List transactions with errors
    """
    query = select(PointTransactionTemp).where(
        PointTransactionTemp.status == "error"
    )
    
    if merchant_id:
        query = query.where(PointTransactionTemp.merchant_id == merchant_id)
    
    # Count
    count_result = await db.execute(
        select(func.count()).select_from(PointTransactionTemp).where(
            PointTransactionTemp.status == "error"
        )
    )
    total = count_result.scalar()
    
    # Paginate
    offset = (page - 1) * page_size
    result = await db.execute(
        query.order_by(desc(PointTransactionTemp.created_at))
        .limit(page_size)
        .offset(offset)
    )
    errors = result.scalars().all()
    
    items = [
        ErrorTransaction(
            tx_temp_id=tx.tx_temp_id,
            customer_id=tx.customer_id,
            external_customer_id=tx.external_customer_id,
            transaction_type=tx.transaction_type.value,
            points=tx.points,
            order_id=tx.order_id,
            error_message=tx.error_message,
            created_at=tx.created_at.isoformat()
        )
        for tx in errors
    ]
    
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items
    }


@router.post("/retry-failed")
async def retry_failed_transactions(
    merchant_id: Optional[int] = None,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Reset error transactions to pending for retry
    """
    from sqlalchemy import update
    
    query = update(PointTransactionTemp).where(
        PointTransactionTemp.status == "error"
    ).values(
        status="pending",
        error_message=None
    )
    
    if merchant_id:
        query = query.where(PointTransactionTemp.merchant_id == merchant_id)
    
    result = await db.execute(query)
    await db.commit()
    
    return {
        "message": f"Reset {result.rowcount} error transactions to pending",
        "count": result.rowcount
    }


@router.get("/stats")
async def get_reconciliation_stats(
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get reconciliation statistics
    """
    # Latest batch
    latest_result = await db.execute(
        select(ReconciliationBatch)
        .order_by(desc(ReconciliationBatch.created_at))
        .limit(1)
    )
    latest_batch = latest_result.scalar_one_or_none()
    
    # Pending transactions
    pending_result = await db.execute(
        select(func.count()).select_from(PointTransactionTemp).where(
            PointTransactionTemp.status == "pending"
        )
    )
    pending_count = pending_result.scalar()
    
    # Error transactions
    error_result = await db.execute(
        select(func.count()).select_from(PointTransactionTemp).where(
            PointTransactionTemp.status == "error"
        )
    )
    error_count = error_result.scalar()
    
    # Batches in last 24 hours
    yesterday = datetime.utcnow() - timedelta(hours=24)
    batches_24h_result = await db.execute(
        select(func.count()).select_from(ReconciliationBatch).where(
            ReconciliationBatch.created_at >= yesterday
        )
    )
    batches_24h = batches_24h_result.scalar()
    
    return {
        "latest_batch": {
            "batch_id": latest_batch.batch_id if latest_batch else None,
            "status": latest_batch.status if latest_batch else None,
            "started_at": latest_batch.created_at.isoformat() if latest_batch else None,
        },
        "pending_transactions": pending_count,
        "error_transactions": error_count,
        "batches_last_24h": batches_24h
    }


@router.post("/trigger-reconciliation")
async def trigger_manual_reconciliation(
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Manually trigger reconciliation (use with caution!)
    """
    from app.services.reconciliation_service import ReconciliationService
    
    try:
        recon_service = ReconciliationService(db)
        batch = await recon_service.reconcile_hot_to_cold()
        
        return {
            "message": "Reconciliation triggered successfully",
            "batch_id": batch.batch_id,
            "records_processed": batch.records_processed,
            "status": batch.status
        }
    except Exception as e:
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=str(e))
