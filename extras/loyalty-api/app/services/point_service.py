"""
Point Service - Hot/Cold Table Operations
Handles realtime merchant operations with eventual consistency
"""
from datetime import datetime, timedelta
from typing import Optional, List
from sqlalchemy import select, insert, update, delete, func, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.models import (
    PointTransactionTemp, BalanceCache, TransactionError,
    PointLedger, PointBalance, Customer
)
from app.schemas import (
    EarnPointsRequest, BurnPointsRequest, RefundPointsRequest,
    PointBalanceResponse, TransactionResponse
)


class PointService:
    """Service for point operations with hot/cold architecture"""
    
    @staticmethod
    async def earn_points(
        db: AsyncSession,
        merchant_id: int,
        request: EarnPointsRequest
    ) -> TransactionResponse:
        """
        Earn points - Write to HOT table with low latency
        Returns immediately, reconciliation happens in background
        """
        async with db.begin():
            # 1. Check idempotency
            if request.idempotency_key:
                existing = await db.execute(
                    select(PointTransactionTemp)
                    .where(
                        PointTransactionTemp.idempotency_key == request.idempotency_key,
                        PointTransactionTemp.merchant_id == merchant_id
                    )
                )
                existing_tx = existing.scalar_one_or_none()
                if existing_tx:
                    # Return cached result
                    return TransactionResponse(
                        temp_tx_id=existing_tx.temp_tx_id,
                        transaction_type="earn",
                        points=existing_tx.points,
                        status=existing_tx.status,
                        created_at=existing_tx.created_at,
                        idempotency_key=existing_tx.idempotency_key
                    )
            
            # 2. Get or create customer_id
            customer = await db.execute(
                select(Customer)
                .where(
                    Customer.merchant_id == merchant_id,
                    Customer.external_customer_id == request.external_customer_id
                )
            )
            customer = customer.scalar_one_or_none()
            
            if not customer:
                # Create customer on-the-fly
                customer = Customer(
                    merchant_id=merchant_id,
                    external_customer_id=request.external_customer_id,
                    email=request.customer_email,
                    full_name=request.customer_name
                )
                db.add(customer)
                await db.flush()
            
            # 3. Insert to HOT table (fast write ~5ms)
            temp_tx = PointTransactionTemp(
                merchant_id=merchant_id,
                customer_id=customer.customer_id,
                external_customer_id=request.external_customer_id,
                transaction_type="earn",
                points=request.points,
                idempotency_key=request.idempotency_key,
                reference_id=request.reference_id,
                description=request.description,
                metadata=request.metadata or {},
                status="pending"
            )
            db.add(temp_tx)
            await db.flush()
            
            # 4. Balance cache will be updated by trigger
            # (optimistic update happens automatically)
            
        return TransactionResponse(
            temp_tx_id=temp_tx.temp_tx_id,
            transaction_type="earn",
            points=request.points,
            status="pending",
            created_at=temp_tx.created_at,
            idempotency_key=request.idempotency_key,
            message="Points earned successfully, reconciliation pending"
        )
    
    @staticmethod
    async def burn_points(
        db: AsyncSession,
        merchant_id: int,
        request: BurnPointsRequest
    ) -> TransactionResponse:
        """
        Burn points - Check cache balance then write to HOT table
        """
        async with db.begin():
            # 1. Check idempotency
            if request.idempotency_key:
                existing = await db.execute(
                    select(PointTransactionTemp)
                    .where(
                        PointTransactionTemp.idempotency_key == request.idempotency_key,
                        PointTransactionTemp.merchant_id == merchant_id
                    )
                )
                existing_tx = existing.scalar_one_or_none()
                if existing_tx:
                    return TransactionResponse(
                        temp_tx_id=existing_tx.temp_tx_id,
                        transaction_type="burn",
                        points=existing_tx.points,
                        status=existing_tx.status,
                        created_at=existing_tx.created_at,
                        idempotency_key=existing_tx.idempotency_key
                    )
            
            # 2. Get customer
            customer = await db.execute(
                select(Customer)
                .where(
                    Customer.merchant_id == merchant_id,
                    Customer.external_customer_id == request.external_customer_id
                )
            )
            customer = customer.scalar_one_or_none()
            
            if not customer:
                raise ValueError(f"Customer {request.external_customer_id} not found")
            
            # 3. Check balance from cache (fast read)
            balance = await db.execute(
                select(BalanceCache)
                .where(BalanceCache.customer_id == customer.customer_id)
            )
            balance = balance.scalar_one_or_none()
            
            if not balance or balance.available_points < request.points:
                raise ValueError(
                    f"Insufficient balance. Available: {balance.available_points if balance else 0}, "
                    f"Required: {request.points}"
                )
            
            # 4. Insert burn transaction (negative points)
            temp_tx = PointTransactionTemp(
                merchant_id=merchant_id,
                customer_id=customer.customer_id,
                external_customer_id=request.external_customer_id,
                transaction_type="burn",
                points=-abs(request.points),  # Negative
                idempotency_key=request.idempotency_key,
                reference_id=request.reference_id,
                description=request.description,
                metadata=request.metadata or {},
                status="pending"
            )
            db.add(temp_tx)
            await db.flush()
            
        return TransactionResponse(
            temp_tx_id=temp_tx.temp_tx_id,
            transaction_type="burn",
            points=abs(request.points),
            status="pending",
            created_at=temp_tx.created_at,
            idempotency_key=request.idempotency_key,
            message="Points burned successfully, reconciliation pending"
        )
    
    @staticmethod
    async def refund_points(
        db: AsyncSession,
        merchant_id: int,
        request: RefundPointsRequest
    ) -> TransactionResponse:
        """
        Refund points - Reverse a burn transaction
        """
        async with db.begin():
            # 1. Find original burn transaction
            original_tx = await db.execute(
                select(PointTransactionTemp)
                .where(
                    PointTransactionTemp.temp_tx_id == request.original_temp_tx_id,
                    PointTransactionTemp.merchant_id == merchant_id,
                    PointTransactionTemp.transaction_type == "burn"
                )
            )
            original_tx = original_tx.scalar_one_or_none()
            
            if not original_tx:
                raise ValueError(f"Original burn transaction {request.original_temp_tx_id} not found")
            
            # 2. Check if already refunded
            existing_refund = await db.execute(
                select(PointTransactionTemp)
                .where(
                    PointTransactionTemp.reference_id == str(request.original_temp_tx_id),
                    PointTransactionTemp.transaction_type == "refund",
                    PointTransactionTemp.merchant_id == merchant_id
                )
            )
            if existing_refund.scalar_one_or_none():
                raise ValueError("Transaction already refunded")
            
            # 3. Create refund transaction (reverse points)
            refund_tx = PointTransactionTemp(
                merchant_id=merchant_id,
                customer_id=original_tx.customer_id,
                external_customer_id=original_tx.external_customer_id,
                transaction_type="refund",
                points=abs(original_tx.points),  # Positive (reverses negative)
                idempotency_key=request.idempotency_key,
                reference_id=str(request.original_temp_tx_id),
                description=request.reason or f"Refund of transaction {request.original_temp_tx_id}",
                metadata={"original_temp_tx_id": request.original_temp_tx_id},
                status="pending"
            )
            db.add(refund_tx)
            await db.flush()
            
        return TransactionResponse(
            temp_tx_id=refund_tx.temp_tx_id,
            transaction_type="refund",
            points=abs(original_tx.points),
            status="pending",
            created_at=refund_tx.created_at,
            idempotency_key=request.idempotency_key,
            message="Points refunded successfully"
        )
    
    @staticmethod
    async def get_balance(
        db: AsyncSession,
        merchant_id: int,
        external_customer_id: str
    ) -> PointBalanceResponse:
        """
        Get balance from HOT cache (fast read <5ms)
        """
        # Get customer
        customer = await db.execute(
            select(Customer)
            .where(
                Customer.merchant_id == merchant_id,
                Customer.external_customer_id == external_customer_id
            )
        )
        customer = customer.scalar_one_or_none()
        
        if not customer:
            return PointBalanceResponse(
                external_customer_id=external_customer_id,
                available_points=0,
                pending_points=0,
                total_earned=0,
                total_burned=0,
                last_updated=None
            )
        
        # Get from cache
        balance = await db.execute(
            select(BalanceCache)
            .where(BalanceCache.customer_id == customer.customer_id)
        )
        balance = balance.scalar_one_or_none()
        
        if not balance:
            return PointBalanceResponse(
                external_customer_id=external_customer_id,
                available_points=0,
                pending_points=0,
                total_earned=0,
                total_burned=0,
                last_updated=None
            )
        
        return PointBalanceResponse(
            external_customer_id=external_customer_id,
            available_points=balance.available_points,
            pending_points=balance.pending_points,
            total_earned=balance.total_earned,
            total_burned=balance.total_burned,
            last_updated=balance.last_tx_at,
            last_sync=balance.last_sync_at
        )
    
    @staticmethod
    async def get_transaction_history(
        db: AsyncSession,
        merchant_id: int,
        external_customer_id: str,
        limit: int = 20,
        offset: int = 0,
        include_pending: bool = True
    ) -> List[TransactionResponse]:
        """
        Get transaction history
        - Recent pending from HOT table
        - Historical reconciled from COLD table
        """
        # Get customer
        customer = await db.execute(
            select(Customer)
            .where(
                Customer.merchant_id == merchant_id,
                Customer.external_customer_id == external_customer_id
            )
        )
        customer = customer.scalar_one_or_none()
        
        if not customer:
            return []
        
        transactions = []
        
        # Get pending from HOT
        if include_pending:
            hot_txs = await db.execute(
                select(PointTransactionTemp)
                .where(
                    PointTransactionTemp.customer_id == customer.customer_id,
                    PointTransactionTemp.status.in_(['pending', 'error'])
                )
                .order_by(PointTransactionTemp.created_at.desc())
                .limit(limit)
            )
            for tx in hot_txs.scalars():
                transactions.append(TransactionResponse(
                    temp_tx_id=tx.temp_tx_id,
                    transaction_type=tx.transaction_type,
                    points=abs(tx.points),
                    status=tx.status,
                    created_at=tx.created_at,
                    description=tx.description,
                    reference_id=tx.reference_id
                ))
        
        # Get reconciled from COLD
        cold_txs = await db.execute(
            select(PointLedger)
            .where(PointLedger.customer_id == customer.customer_id)
            .order_by(PointLedger.transaction_time.desc())
            .limit(limit - len(transactions))
            .offset(offset)
        )
        for tx in cold_txs.scalars():
            transactions.append(TransactionResponse(
                ledger_id=tx.ledger_id,
                transaction_type=tx.transaction_type,
                points=abs(tx.points),
                status="reconciled",
                created_at=tx.transaction_time,
                description=tx.description,
                reference_id=tx.reference_id
            ))
        
        return transactions
