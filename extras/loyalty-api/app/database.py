"""
Database Configuration
Async SQLAlchemy with dual PgPool load balancing
- Write: pgpool-1 (routes to PRIMARY)
- Read: pgpool-1 + pgpool-2 (round-robin load balancing)
"""
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool
import random
from typing import AsyncGenerator
from app.config import settings

# Base class for models
Base = declarative_base()

# WRITE engine - connects to pgpool-1 (routes to PRIMARY)
engine_write = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_pre_ping=settings.DB_POOL_PRE_PING,
    pool_recycle=3600,  # Recycle connections after 1 hour
)

# READ engines - multiple pgpool instances for load balancing
read_urls = [url.strip() for url in settings.DATABASE_READ_URLS.split(",")]

read_engines = [
    create_async_engine(
        url,
        echo=settings.DEBUG,
        pool_size=30,  # More connections for read queries
        max_overflow=15,
        pool_pre_ping=settings.DB_POOL_PRE_PING,
        pool_recycle=3600,
    )
    for url in read_urls
]

# Session factories for write
AsyncSessionWrite = async_sessionmaker(
    bind=engine_write,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)

# Session factories for read (one per engine)
read_session_makers = [
    async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )
    for engine in read_engines
]

# Alias for backward compatibility
async_session_maker = AsyncSessionWrite
engine = engine_write


async def get_db_write() -> AsyncGenerator[AsyncSession, None]:
    """
    Get database session for WRITE operations
    Routes to PRIMARY via pgpool-1
    """
    async with AsyncSessionWrite() as session:
        try:
            yield session
        finally:
            await session.close()


async def get_db_read() -> AsyncGenerator[AsyncSession, None]:
    """
    Get database session for READ operations
    Load balances across pgpool-1 and pgpool-2 (round-robin)
    """
    # Round-robin selection of read session maker
    session_maker = random.choice(read_session_makers)
    
    async with session_maker() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """
    Initialize database tables
    Only for development - use Alembic in production
    """
    async with engine_write.begin() as conn:
        # Create tables if they don't exist
        await conn.run_sync(Base.metadata.create_all)


async def close_db():
    """Close all database connections"""
    await engine_write.dispose()
    for engine in read_engines:
        await engine.dispose()
