"""
Reconciliation Service - Hot to Cold Table Sync
Hourly/Daily jobs to move pending transactions to immutable ledger
"""
from datetime import datetime, timedelta
from typing import Tuple, Dict
from sqlalchemy import select, insert, update, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    PointTransactionTemp, PointLedger, PointBalance,
    BalanceCache, TransactionError, ReconciliationBatch,
    DailySummary, Customer
)


class ReconciliationService:
    """Service for reconciling hot -> cold tables"""
    
    @staticmethod
    async def hourly_reconciliation(db: AsyncSession) -> Dict:
        """
        Hourly reconciliation job
        - Process pending transactions from last hour
        - Move to cold ledger
        - Update accounting balances
        - Log errors for retry
        """
        now = datetime.utcnow()
        start_time = now - timedelta(hours=1)
        end_time = now
        
        # Create batch record
        batch = ReconciliationBatch(
            batch_type='hourly',
            start_time=start_time,
            end_time=end_time,
            triggered_by='system_cron'
        )
        db.add(batch)
        await db.flush()
        
        success_count = 0
        error_count = 0
        skipped_count = 0
        
        # Get pending transactions
        result = await db.execute(
            select(PointTransactionTemp)
            .where(
                PointTransactionTemp.status == 'pending',
                PointTransactionTemp.created_at >= start_time,
                PointTransactionTemp.created_at < end_time
            )
            .order_by(PointTransactionTemp.created_at)
        )
        pending_txs = result.scalars().all()
        
        for temp_tx in pending_txs:
            try:
                # Validate customer exists
                if not temp_tx.customer_id:
                    raise ValueError(f"Missing customer_id for temp_tx {temp_tx.temp_tx_id}")
                
                # Insert to cold ledger
                ledger_entry = PointLedger(
                    merchant_id=temp_tx.merchant_id,
                    customer_id=temp_tx.customer_id,
                    transaction_type=temp_tx.transaction_type,
                    points=temp_tx.points,
                    idempotency_key=temp_tx.idempotency_key,
                    reference_id=temp_tx.reference_id,
                    description=temp_tx.description,
                    source_temp_tx_id=temp_tx.temp_tx_id,
                    reconciliation_batch_id=batch.batch_id,
                    transaction_time=temp_tx.created_at,
                    metadata=temp_tx.metadata
                )
                db.add(ledger_entry)
                
                # Update temp status
                temp_tx.status = 'reconciled'
                temp_tx.reconciled_at = now
                
                success_count += 1
                
            except Exception as e:
                # Log error
                error = TransactionError(
                    temp_tx_id=temp_tx.temp_tx_id,
                    merchant_id=temp_tx.merchant_id,
                    error_type='reconciliation_error',
                    error_message=str(e),
                    retry_count=temp_tx.retry_count + 1,
                    next_retry_at=now + timedelta(minutes=10)
                )
                db.add(error)
                
                # Update temp status
                temp_tx.status = 'error'
                temp_tx.error_message = str(e)
                temp_tx.retry_count += 1
                
                error_count += 1
        
        # Sync accounting balances
        await ReconciliationService._sync_accounting_balances(db, start_time, end_time)
        
        # Update batch
        batch.records_processed = len(pending_txs)
        batch.records_success = success_count
        batch.records_error = error_count
        batch.records_skipped = skipped_count
        batch.completed_at = datetime.utcnow()
        batch.duration_seconds = int((batch.completed_at - batch.started_at).total_seconds())
        
        await db.commit()
        
        return {
            "batch_id": batch.batch_id,
            "batch_type": "hourly",
            "processed": len(pending_txs),
            "success": success_count,
            "error": error_count,
            "duration_seconds": batch.duration_seconds
        }
    
    @staticmethod
    async def daily_reconciliation(db: AsyncSession, business_date: datetime.date = None) -> Dict:
        """
        Daily reconciliation and accounting
        - Run at end of day (00:05)
        - Generate daily summary
        - Cleanup old hot records
        - Expire vouchers/points
        """
        if not business_date:
            business_date = (datetime.utcnow() - timedelta(days=1)).date()
        
        now = datetime.utcnow()
        
        # Create batch
        batch = ReconciliationBatch(
            batch_type='daily',
            start_time=datetime.combine(business_date, datetime.min.time()),
            end_time=datetime.combine(business_date, datetime.max.time()),
            triggered_by='system_cron'
        )
        db.add(batch)
        await db.flush()
        
        # 1. Ensure hourly recon completed
        pending_count = await db.scalar(
            select(func.count())
            .select_from(PointTransactionTemp)
            .where(
                PointTransactionTemp.status == 'pending',
                func.date(PointTransactionTemp.created_at) == business_date
            )
        )
        
        if pending_count > 0:
            # Run final reconciliation for the day
            await ReconciliationService.hourly_reconciliation(db)
        
        # 2. Generate daily summary per merchant
        summary_query = await db.execute(
            select(
                PointLedger.merchant_id,
                func.count(PointLedger.ledger_id).label('total_transactions'),
                func.count(func.distinct(PointLedger.customer_id)).label('total_customers'),
                func.sum(
                    func.case((PointLedger.points > 0, PointLedger.points), else_=0)
                ).label('total_earned'),
                func.sum(
                    func.case((PointLedger.points < 0, func.abs(PointLedger.points)), else_=0)
                ).label('total_burned')
            )
            .where(func.date(PointLedger.transaction_time) == business_date)
            .group_by(PointLedger.merchant_id)
        )
        
        summaries = summary_query.all()
        
        for row in summaries:
            # Check for errors
            error_count = await db.scalar(
                select(func.count())
                .select_from(TransactionError)
                .where(
                    TransactionError.merchant_id == row.merchant_id,
                    func.date(TransactionError.created_at) == business_date,
                    TransactionError.resolved_at.is_(None)
                )
            )
            
            summary = DailySummary(
                merchant_id=row.merchant_id,
                business_date=business_date,
                total_transactions=row.total_transactions or 0,
                total_customers=row.total_customers or 0,
                total_earned_points=row.total_earned or 0,
                total_burned_points=row.total_burned or 0,
                net_change=(row.total_earned or 0) - (row.total_burned or 0),
                reconciliation_errors=error_count or 0
            )
            db.add(summary)
        
        # 3. Cleanup old reconciled records from HOT table (keep 7 days)
        cutoff_date = now - timedelta(days=7)
        deleted = await db.execute(
            PointTransactionTemp.__table__.delete()
            .where(
                PointTransactionTemp.status == 'reconciled',
                PointTransactionTemp.reconciled_at < cutoff_date
            )
        )
        
        # 4. Update batch
        batch.records_processed = len(summaries)
        batch.records_success = len(summaries)
        batch.completed_at = now
        batch.duration_seconds = int((now - batch.started_at).total_seconds())
        batch.notes = f"Cleaned up {deleted.rowcount} old hot records"
        
        await db.commit()
        
        return {
            "batch_id": batch.batch_id,
            "batch_type": "daily",
            "business_date": str(business_date),
            "summaries_created": len(summaries),
            "old_records_cleaned": deleted.rowcount,
            "duration_seconds": batch.duration_seconds
        }
    
    @staticmethod
    async def retry_failed_transactions(db: AsyncSession) -> Dict:
        """
        Retry transactions that failed reconciliation
        - Process errors with retry_count < max_retries
        - Update next_retry_at
        """
        now = datetime.utcnow()
        
        # Get errors ready for retry
        result = await db.execute(
            select(TransactionError)
            .where(
                TransactionError.resolved_at.is_(None),
                TransactionError.retry_count < TransactionError.max_retries,
                TransactionError.next_retry_at <= now
            )
        )
        errors = result.scalars().all()
        
        success_count = 0
        still_failed = 0
        
        for error in errors:
            try:
                # Get temp transaction
                temp_tx = await db.get(PointTransactionTemp, error.temp_tx_id)
                if not temp_tx:
                    error.resolved_at = now
                    error.resolution_note = "Temp transaction not found"
                    continue
                
                # Retry reconciliation
                ledger_entry = PointLedger(
                    merchant_id=temp_tx.merchant_id,
                    customer_id=temp_tx.customer_id,
                    transaction_type=temp_tx.transaction_type,
                    points=temp_tx.points,
                    idempotency_key=temp_tx.idempotency_key,
                    reference_id=temp_tx.reference_id,
                    description=temp_tx.description,
                    source_temp_tx_id=temp_tx.temp_tx_id,
                    transaction_time=temp_tx.created_at,
                    metadata=temp_tx.metadata
                )
                db.add(ledger_entry)
                
                # Mark as reconciled
                temp_tx.status = 'reconciled'
                temp_tx.reconciled_at = now
                
                # Resolve error
                error.resolved_at = now
                error.resolution_note = f"Retry successful on attempt {error.retry_count + 1}"
                
                success_count += 1
                
            except Exception as e:
                # Still failed, schedule next retry
                error.retry_count += 1
                error.error_message = str(e)
                error.next_retry_at = now + timedelta(minutes=10 * (2 ** error.retry_count))  # Exponential backoff
                still_failed += 1
        
        await db.commit()
        
        return {
            "total_retried": len(errors),
            "success": success_count,
            "still_failed": still_failed
        }
    
    @staticmethod
    async def _sync_accounting_balances(
        db: AsyncSession,
        start_time: datetime,
        end_time: datetime
    ):
        """
        Sync accounting.point_balances from cold ledger
        Update with transactions in time window
        """
        # Get affected customers
        result = await db.execute(
            select(func.distinct(PointLedger.customer_id))
            .where(
                PointLedger.transaction_time >= start_time,
                PointLedger.transaction_time < end_time
            )
        )
        customer_ids = [row[0] for row in result.all()]
        
        for customer_id in customer_ids:
            # Calculate totals from cold ledger
            totals = await db.execute(
                select(
                    func.sum(func.case((PointLedger.points > 0, PointLedger.points), else_=0)).label('earned'),
                    func.sum(func.case((PointLedger.points < 0, func.abs(PointLedger.points)), else_=0)).label('burned'),
                    func.sum(PointLedger.points).label('total')
                )
                .where(PointLedger.customer_id == customer_id)
            )
            row = totals.first()
            
            # Upsert accounting balance
            await db.execute(
                insert(PointBalance)
                .values(
                    customer_id=customer_id,
                    merchant_id=(await db.get(Customer, customer_id)).merchant_id,
                    total_points=row.total or 0,
                    lifetime_earned=row.earned or 0,
                    lifetime_burned=row.burned or 0,
                    last_reconciled_at=datetime.utcnow()
                )
                .on_conflict_do_update(
                    index_elements=['customer_id'],
                    set_={
                        'total_points': row.total or 0,
                        'lifetime_earned': row.earned or 0,
                        'lifetime_burned': row.burned or 0,
                        'last_reconciled_at': datetime.utcnow()
                    }
                )
            )
        
        # Sync cache with accounting
        for customer_id in customer_ids:
            accounting_balance = await db.get(PointBalance, customer_id)
            if accounting_balance:
                await db.execute(
                    update(BalanceCache)
                    .where(BalanceCache.customer_id == customer_id)
                    .values(
                        available_points=accounting_balance.total_points,
                        pending_points=0,
                        last_sync_at=datetime.utcnow()
                    )
                )
