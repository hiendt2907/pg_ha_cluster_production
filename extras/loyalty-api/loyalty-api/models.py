import uuid
from sqlalchemy import Column, String, BigInteger, TIMESTAMP, func, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    external_id = Column(String, unique=True, index=True, nullable=True)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, nullable=True)
    reward_metadata = Column("metadata",JSONB, default=dict)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now())

    accounts = relationship("Account", back_populates="user", cascade="all, delete-orphan")

class Account(Base):
    __tablename__ = "accounts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    point_code = Column(String, nullable=False, default="LOY")
    balance_bigint = Column(BigInteger, nullable=False, default=0)
    withheld_bigint = Column(BigInteger, nullable=False, default=0)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="accounts")
    snapshot = relationship("AccountSnapshot", back_populates="account", uselist=False, cascade="all, delete-orphan")

class AccountSnapshot(Base):
    __tablename__ = "account_snapshots"
    account_id = Column(UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    balance = Column(BigInteger, nullable=False, default=0)
    withheld = Column(BigInteger, nullable=False, default=0)
    last_ledger_id = Column(UUID(as_uuid=True), nullable=True)
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now())

    account = relationship("Account", back_populates="snapshot")

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor = Column(String, nullable=True)
    action = Column(String, nullable=False)
    target_id = Column(UUID(as_uuid=True), nullable=True)
    target_type = Column(String, nullable=True)
    reason = Column(String, nullable=True)
    payload = Column(JSONB, default=dict)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())

