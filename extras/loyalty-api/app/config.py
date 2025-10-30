"""
Application Configuration
Loads settings from environment variables
"""
import os
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator


class Settings(BaseSettings):
    """Application settings loaded from environment"""
    
    # Application
    APP_NAME: str = "Loyalty API V3"
    ENVIRONMENT: str = "development"
    APP_VERSION: str = "3.0.0"
    DEBUG: bool = True
    
    # Database - Multiple PgPool instances for load balancing
    # Write operations (primary via pgpool-1)
    DATABASE_URL: str = "postgresql+asyncpg://app_readwrite:ChangeMeToSecurePassword789@pgpool-1:5432/loyalty"
    
    # Read operations (load balanced across pgpool-1 and pgpool-2)
    DATABASE_READ_URLS: str = "postgresql+asyncpg://app_readonly:ChangeMeToSecurePassword012@pgpool-1:5432/loyalty,postgresql+asyncpg://app_readonly:ChangeMeToSecurePassword012@pgpool-2:5432/loyalty"
    
    # Database Pool Configuration
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_PRE_PING: bool = True
    
    @property
    def ALLOWED_ORIGINS(self) -> List[str]:
        """Parse CORS origins from string"""
        origins = getattr(self, '_cors_origins', None)
        if origins is None:
            origins_str = getattr(self, 'CORS_ORIGINS', "http://localhost:3000,http://localhost:8000")
            origins = [origin.strip() for origin in origins_str.split(",")]
            self._cors_origins = origins
        return origins
    
    # JWT Settings
    JWT_SECRET_KEY: str = "your-super-secret-jwt-key-change-in-production-min-32-chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    
    # API Keys
    ADMIN_API_KEY: str = "admin-key"
    MERCHANT_API_KEY_SALT: str = "merchant-salt"
    
    # Redis Cache
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str = ""
    CACHE_TTL: int = 300  # 5 minutes
    
    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 100
    RATE_LIMIT_BURST: int = 20
    
    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:8000"
    CORS_ALLOW_CREDENTIALS: bool = True
    
    @field_validator("CORS_ORIGINS")
    @classmethod
    def parse_cors_origins(cls, v: str) -> List[str]:
        """Parse comma-separated CORS origins"""
        return [origin.strip() for origin in v.split(",")]
    
    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"
    
    # Business Logic
    DEFAULT_POINT_EXPIRY_DAYS: int = 365
    RECONCILIATION_BATCH_SIZE: int = 10000
    
    # Pagination
    DEFAULT_PAGE_SIZE: int = 20
    MAX_PAGE_SIZE: int = 100
    
    # Monitoring
    PROMETHEUS_PORT: int = 9090
    
    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(__file__), ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )


# Global settings instance
settings = Settings()
