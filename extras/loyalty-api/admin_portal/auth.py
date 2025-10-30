"""
Admin Authentication
Simple admin user management with JWT
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from datetime import datetime, timedelta
from pydantic import BaseModel

# Simple in-memory admin users (production: use database)
ADMIN_USERS = {
    "admin": {
        "username": "admin",
        "password_hash": "$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LeXJUqJlLmNz.xvYy",  # "admin123"
        "role": "super_admin",
        "email": "admin@loyalty.com"
    }
}

SECRET_KEY = "your-admin-secret-key-change-in-production"
ALGORITHM = "HS256"

security = HTTPBearer()


class AdminUser(BaseModel):
    username: str
    role: str
    email: str


def create_admin_token(username: str) -> str:
    """Create JWT token for admin user"""
    payload = {
        "sub": username,
        "exp": datetime.utcnow() + timedelta(hours=8),
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


async def get_current_admin_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> AdminUser:
    """Dependency to get current authenticated admin user"""
    token = credentials.credentials
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        
        if username is None or username not in ADMIN_USERS:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials"
            )
        
        user_data = ADMIN_USERS[username]
        return AdminUser(
            username=user_data["username"],
            role=user_data["role"],
            email=user_data["email"]
        )
    
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials"
        )
