"""
SQLAlchemy Models for Loyalty System
Maps to the database schema designed in LOYALTY_SCHEMA.sql
"""
from sqlalchemy import (
    Column, BigInteger, Integer, String, Text, Boolean, 
    TIMESTAMP, Date, ForeignKey, CheckConstraint, Index, DECIMAL
)
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, INET
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base


class Customer(Base):
    """Customer table - core entity"""
    __tablename__ = "customers"
    
    customer_id = Column(BigInteger, primary_key=True, index=True)
    external_id = Column(String(100), unique=True, nullable=False, index=True)
    phone_number = Column(String(20), unique=True, index=True)
    email = Column(String(255), unique=True, index=True)
    full_name = Column(String(255), nullable=False)
    tier_id = Column(Integer, ForeignKey("loyalty_tiers.tier_id"))
    
    # Cached balances (denormalized for performance)
    current_points = Column(BigInteger, default=0, nullable=False)
    lifetime_points = Column(BigInteger, default=0, nullable=False)
    points_to_expire_30d = Column(BigInteger, default=0, nullable=False)
    
    # Metadata
    status = Column(String(20), default='ACTIVE', nullable=False)
    registered_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    last_activity_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now())
    
    __table_args__ = (
        CheckConstraint("current_points >= 0", name="chk_positive_balance"),
        CheckConstraint("status IN ('ACTIVE', 'SUSPENDED', 'CLOSED')", name="chk_status"),
        CheckConstraint("phone_number IS NOT NULL OR email IS NOT NULL", name="chk_contact"),
    )
    
    # Relationships
    tier = relationship("LoyaltyTier", back_populates="customers")
    transactions = relationship("PointTransaction", back_populates="customer")


class LoyaltyTier(Base):
    """Loyalty tier configuration"""
    __tablename__ = "loyalty_tiers"
    
    tier_id = Column(Integer, primary_key=True)
    tier_code = Column(String(20), unique=True, nullable=False)
    tier_name = Column(String(100), nullable=False)
    min_lifetime_points = Column(BigInteger, nullable=False)
    earn_rate = Column(DECIMAL(5, 2), default=1.00)
    benefits = Column(JSONB)
    priority_order = Column(Integer, nullable=False)
    is_active = Column(Boolean, default=True)
    
    # Relationships
    customers = relationship("Customer", back_populates="tier")


class PointTransaction(Base):
    """Point transactions - partitioned by created_at"""
    __tablename__ = "point_transactions"
    
    transaction_id = Column(BigInteger, primary_key=True)
    customer_id = Column(BigInteger, ForeignKey("customers.customer_id"), nullable=False, index=True)
    transaction_type = Column(String(20), nullable=False)
    
    # Points
    points = Column(BigInteger, nullable=False)
    balance_after = Column(BigInteger, nullable=False)
    
    # Reference
    order_id = Column(String(100), index=True)
    reference_id = Column(String(100), index=True)
    source_system = Column(String(50), default='POS')
    
    # Expiry tracking
    expires_at = Column(TIMESTAMP(timezone=True))
    expired_from_transaction_id = Column(BigInteger)
    
    # Metadata
    description = Column(Text)
    metadata = Column(JSONB)
    processed_by = Column(String(100))
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), primary_key=True)
    
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('EARN', 'BURN', 'REFUND', 'EXPIRE', 'ADJUST')",
            name="chk_transaction_type"
        ),
        Index("idx_pt_customer_created", "customer_id", "created_at"),
        Index("idx_pt_type_created", "transaction_type", "created_at"),
        Index("idx_pt_expires_at", "expires_at"),
    )
    
    # Relationships
    customer = relationship("Customer", back_populates="transactions")


class VoucherTemplate(Base):
    """Voucher template configuration"""
    __tablename__ = "voucher_templates"
    
    template_id = Column(Integer, primary_key=True)
    template_code = Column(String(50), unique=True, nullable=False)
    template_name = Column(String(255), nullable=False)
    
    # Value
    voucher_type = Column(String(20), nullable=False)
    discount_value = Column(DECIMAL(10, 2))
    max_discount_amount = Column(DECIMAL(10, 2))
    
    # Validity
    valid_from = Column(TIMESTAMP(timezone=True), nullable=False)
    valid_until = Column(TIMESTAMP(timezone=True), nullable=False)
    
    # Usage rules
    min_order_amount = Column(DECIMAL(10, 2), default=0)
    max_usage_per_customer = Column(Integer, default=1)
    total_quantity = Column(Integer)
    issued_count = Column(Integer, default=0)
    
    # Targeting
    applicable_tiers = Column(ARRAY(Integer))
    applicable_categories = Column(JSONB)
    
    # Metadata
    terms_and_conditions = Column(Text)
    is_active = Column(Boolean, default=True)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    
    __table_args__ = (
        CheckConstraint(
            "voucher_type IN ('DISCOUNT_PERCENT', 'DISCOUNT_AMOUNT', 'FREE_ITEM', 'CASHBACK')",
            name="chk_voucher_type"
        ),
    )
    
    # Relationships
    customer_vouchers = relationship("CustomerVoucher", back_populates="template")


class CustomerVoucher(Base):
    """Customer vouchers - issued to customers"""
    __tablename__ = "customer_vouchers"
    
    voucher_id = Column(BigInteger, primary_key=True)
    template_id = Column(Integer, ForeignKey("voucher_templates.template_id"), nullable=False, index=True)
    customer_id = Column(BigInteger, ForeignKey("customers.customer_id"), nullable=False, index=True)
    
    voucher_code = Column(String(50), unique=True, nullable=False, index=True)
    
    # Status tracking
    status = Column(String(20), default='ACTIVE', nullable=False)
    
    # Validity
    valid_from = Column(TIMESTAMP(timezone=True), nullable=False)
    valid_until = Column(TIMESTAMP(timezone=True), nullable=False)
    
    # Usage tracking
    used_at = Column(TIMESTAMP(timezone=True))
    used_in_order_id = Column(String(100))
    
    # Metadata
    issued_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    issued_by = Column(String(100))
    cancellation_reason = Column(Text)
    
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'USED', 'EXPIRED', 'CANCELLED')",
            name="chk_voucher_status"
        ),
        Index("idx_cv_customer_status", "customer_id", "status"),
        Index("idx_cv_valid_until", "valid_until"),
    )
    
    # Relationships
    template = relationship("VoucherTemplate", back_populates="customer_vouchers")


class DailyAccounting(Base):
    """Daily accounting summary"""
    __tablename__ = "daily_accounting"
    
    accounting_id = Column(BigInteger, primary_key=True)
    accounting_date = Column(Date, unique=True, nullable=False, index=True)
    
    # Totals
    total_customers_active = Column(BigInteger)
    total_points_earned = Column(BigInteger)
    total_points_burned = Column(BigInteger)
    total_points_refunded = Column(BigInteger)
    total_points_expired = Column(BigInteger)
    total_points_outstanding = Column(BigInteger)
    
    # Vouchers
    total_vouchers_issued = Column(Integer)
    total_vouchers_used = Column(Integer)
    total_vouchers_expired = Column(Integer)
    
    # Performance metrics
    avg_points_per_transaction = Column(DECIMAL(10, 2))
    top_spending_customers = Column(JSONB)
    
    # Processing
    processed_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    processing_duration_ms = Column(BigInteger)


class AuditLog(Base):
    """Audit logs for compliance"""
    __tablename__ = "audit_logs"
    
    log_id = Column(BigInteger, primary_key=True)
    entity_type = Column(String(50), nullable=False, index=True)
    entity_id = Column(BigInteger, nullable=False, index=True)
    action = Column(String(50), nullable=False)
    old_values = Column(JSONB)
    new_values = Column(JSONB)
    changed_by = Column(String(100), nullable=False)
    changed_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), primary_key=True)
    ip_address = Column(INET)
    user_agent = Column(Text)
    
    __table_args__ = (
        Index("idx_audit_entity", "entity_type", "entity_id", "changed_at"),
    )


class Merchant(Base):
    """Merchant accounts for API access"""
    __tablename__ = "merchants"
    
    merchant_id = Column(Integer, primary_key=True)
    merchant_code = Column(String(50), unique=True, nullable=False, index=True)
    merchant_name = Column(String(255), nullable=False)
    
    # API Credentials
    api_key = Column(String(100), unique=True, nullable=False, index=True)
    api_secret = Column(String(255), nullable=False)  # Hashed
    
    # Configuration
    callback_url = Column(String(500))
    webhook_secret = Column(String(255))
    allowed_ips = Column(ARRAY(String))
    
    # Rate limiting
    rate_limit_per_minute = Column(Integer, default=100)
    
    # Status
    is_active = Column(Boolean, default=True)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now())
