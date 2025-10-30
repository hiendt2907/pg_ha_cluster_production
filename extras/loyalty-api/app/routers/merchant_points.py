"""
Merchant Points Router
POST /api/v1/merchant/points/earn - Award points to customer
POST /api/v1/merchant/points/burn - Deduct points from customer
POST /api/v1/merchant/points/refund - Refund points for cancelled order
GET /api/v1/merchant/points/balance - Get customer balance
GET /api/v1/merchant/points/history - Get customer transaction history
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db_write, get_db_read
from app.models import Merchant
from app.schemas.points import (
    EarnPointsRequest,
    BurnPointsRequest,
    RefundPointsRequest,
    PointBalanceResponse,
    TransactionResponse,
    TransactionHistoryResponse,
)
from app.dependencies import get_current_merchant
from app.services.point_service import PointService


router = APIRouter(prefix="/api/v1/merchant/points", tags=["Merchant Points"])


@router.post("/earn", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
async def earn_points(
    payload: EarnPointsRequest,
    current_merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Award points to customer for a purchase/action
    
    Features:
    - Idempotent (duplicate prevention via idempotency_key)
    - Hot table write (~5ms)
    - Auto-creates customer if not exists
    - Triggers balance cache update
    """
    point_service = PointService(db)
    
    try:
        transaction = await point_service.earn_points(
            merchant_id=current_merchant.merchant_id,
            external_customer_id=payload.external_customer_id,
            points=payload.points,
            order_id=payload.order_id,
            order_amount=payload.order_amount,
            description=payload.description,
            idempotency_key=payload.idempotency_key,
            metadata=payload.metadata,
        )
        
        return TransactionResponse(
            tx_temp_id=transaction.tx_temp_id,
            customer_id=transaction.customer_id,
            merchant_id=transaction.merchant_id,
            external_customer_id=transaction.external_customer_id,
            transaction_type=transaction.transaction_type.value,
            points=transaction.points,
            order_id=transaction.order_id,
            order_amount=float(transaction.order_amount) if transaction.order_amount else None,
            description=transaction.description,
            status=transaction.status.value,
            created_at=transaction.created_at,
            expires_at=transaction.expires_at,
        )
    
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/burn", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
async def burn_points(
    payload: BurnPointsRequest,
    current_merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Deduct points from customer for redemption/usage
    
    Validates:
    - Customer exists
    - Sufficient balance
    - Idempotency
    """
    point_service = PointService(db)
    
    try:
        transaction = await point_service.burn_points(
            merchant_id=current_merchant.merchant_id,
            external_customer_id=payload.external_customer_id,
            points=payload.points,
            order_id=payload.order_id,
            order_amount=payload.order_amount,
            description=payload.description,
            idempotency_key=payload.idempotency_key,
            metadata=payload.metadata,
        )
        
        return TransactionResponse(
            tx_temp_id=transaction.tx_temp_id,
            customer_id=transaction.customer_id,
            merchant_id=transaction.merchant_id,
            external_customer_id=transaction.external_customer_id,
            transaction_type=transaction.transaction_type.value,
            points=transaction.points,
            order_id=transaction.order_id,
            order_amount=float(transaction.order_amount) if transaction.order_amount else None,
            description=transaction.description,
            status=transaction.status.value,
            created_at=transaction.created_at,
            expires_at=transaction.expires_at,
        )
    
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/refund", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
async def refund_points(
    payload: RefundPointsRequest,
    current_merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Refund points for cancelled order
    
    Finds original burn transaction and creates offsetting earn
    """
    point_service = PointService(db)
    
    try:
        transaction = await point_service.refund_points(
            merchant_id=current_merchant.merchant_id,
            original_order_id=payload.original_order_id,
            idempotency_key=payload.idempotency_key,
        )
        
        return TransactionResponse(
            tx_temp_id=transaction.tx_temp_id,
            customer_id=transaction.customer_id,
            merchant_id=transaction.merchant_id,
            external_customer_id=transaction.external_customer_id,
            transaction_type=transaction.transaction_type.value,
            points=transaction.points,
            order_id=transaction.order_id,
            order_amount=float(transaction.order_amount) if transaction.order_amount else None,
            description=transaction.description,
            status=transaction.status.value,
            created_at=transaction.created_at,
            expires_at=transaction.expires_at,
        )
    
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.get("/balance", response_model=PointBalanceResponse)
async def get_customer_balance(
    external_customer_id: str = Query(..., description="Merchant's customer ID"),
    current_merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get customer's point balance (read from cache, <5ms)
    """
    point_service = PointService(db)
    
    try:
        balance = await point_service.get_balance(
            merchant_id=current_merchant.merchant_id,
            external_customer_id=external_customer_id,
        )
        
        return balance
    
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )


@router.get("/history", response_model=TransactionHistoryResponse)
async def get_customer_history(
    external_customer_id: str = Query(..., description="Merchant's customer ID"),
    current_merchant: Merchant = Depends(get_current_merchant),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get customer's transaction history (HOT + COLD)
    """
    point_service = PointService(db)
    
    try:
        history = await point_service.get_history(
            merchant_id=current_merchant.merchant_id,
            external_customer_id=external_customer_id,
            page=page,
            page_size=page_size,
        )
        
        return history
    
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
