"""
Member Authentication Router
POST /api/v1/member/register - Register new member
POST /api/v1/member/login - Login member
POST /api/v1/member/refresh - Refresh access token
POST /api/v1/member/logout - Logout (revoke refresh token)
GET /api/v1/member/me - Get current member profile
PUT /api/v1/member/me - Update member profile
"""
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from app.database import get_db_write, get_db_read
from app.models import Customer, Merchant, RefreshToken, Referral
from app.schemas.member import (
    MemberRegisterRequest,
    MemberLoginRequest,
    MemberProfileUpdateRequest,
    TokenResponse,
    RefreshTokenRequest,
    MemberProfileResponse,
)
from app.auth import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_referral_code,
)
from app.dependencies import get_current_member
from app.config import settings
import hashlib


router = APIRouter(prefix="/api/v1/member", tags=["Member Auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_member(
    payload: MemberRegisterRequest,
    db: AsyncSession = Depends(get_db_write)
):
    """
    Register new member account
    
    - Validates merchant exists
    - Checks phone/email uniqueness
    - Creates customer record
    - Handles referral code if provided
    - Returns access + refresh tokens
    """
    # 1. Validate merchant
    result = await db.execute(
        select(Merchant).where(Merchant.merchant_code == payload.merchant_code)
    )
    merchant = result.scalar_one_or_none()
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant not found"
        )
    
    # 2. Check phone uniqueness
    result = await db.execute(
        select(Customer).where(
            and_(
                Customer.merchant_id == merchant.merchant_id,
                Customer.phone == payload.phone
            )
        )
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Phone number already registered"
        )
    
    # 3. Check email uniqueness (if provided)
    if payload.email:
        result = await db.execute(
            select(Customer).where(
                and_(
                    Customer.merchant_id == merchant.merchant_id,
                    Customer.email == payload.email
                )
            )
        )
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered"
            )
    
    # 4. Create customer
    external_customer_id = f"CUST_{payload.phone}_{merchant.merchant_code}"
    new_customer = Customer(
        merchant_id=merchant.merchant_id,
        external_customer_id=external_customer_id,
        phone=payload.phone,
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        is_phone_verified=False,
        is_email_verified=False,
    )
    
    db.add(new_customer)
    await db.flush()  # Get customer_id
    
    # 5. Handle referral code
    if payload.referral_code:
        result = await db.execute(
            select(Referral).where(
                and_(
                    Referral.referral_code == payload.referral_code,
                    Referral.merchant_id == merchant.merchant_id,
                    Referral.status == "pending"
                )
            )
        )
        referral = result.scalar_one_or_none()
        if referral:
            referral.referred_customer_id = new_customer.customer_id
            referral.completed_at = datetime.utcnow()
            referral.status = "completed"
    
    # 6. Create referral code for new customer
    new_referral_code = generate_referral_code(prefix=merchant.merchant_code[:3])
    new_referral = Referral(
        merchant_id=merchant.merchant_id,
        referrer_customer_id=new_customer.customer_id,
        referral_code=new_referral_code,
        status="pending",
        referrer_reward_points=100,  # Default, can be configured
        referred_reward_points=50,
    )
    db.add(new_referral)
    
    await db.commit()
    await db.refresh(new_customer)
    
    # 7. Generate tokens
    access_token = create_access_token({"customer_id": new_customer.customer_id})
    refresh_token_str = create_refresh_token({"customer_id": new_customer.customer_id})
    
    # 8. Store refresh token
    refresh_token_hash = hashlib.sha256(refresh_token_str.encode()).hexdigest()
    refresh_token_record = RefreshToken(
        customer_id=new_customer.customer_id,
        token_hash=refresh_token_hash,
        expires_at=datetime.utcnow() + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_token_record)
    await db.commit()
    
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token_str,
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/login", response_model=TokenResponse)
async def login_member(
    payload: MemberLoginRequest,
    db: AsyncSession = Depends(get_db_write)
):
    """
    Login member with phone/email + password
    """
    # 1. Validate merchant
    result = await db.execute(
        select(Merchant).where(Merchant.merchant_code == payload.merchant_code)
    )
    merchant = result.scalar_one_or_none()
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant not found"
        )
    
    # 2. Find customer by phone or email
    result = await db.execute(
        select(Customer).where(
            and_(
                Customer.merchant_id == merchant.merchant_id,
                (Customer.phone == payload.phone_or_email) | (Customer.email == payload.phone_or_email)
            )
        )
    )
    customer = result.scalar_one_or_none()
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # 3. Verify password
    if not customer.password_hash or not verify_password(payload.password, customer.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # 4. Generate tokens
    access_token = create_access_token({"customer_id": customer.customer_id})
    refresh_token_str = create_refresh_token({"customer_id": customer.customer_id})
    
    # 5. Store refresh token
    refresh_token_hash = hashlib.sha256(refresh_token_str.encode()).hexdigest()
    refresh_token_record = RefreshToken(
        customer_id=customer.customer_id,
        token_hash=refresh_token_hash,
        expires_at=datetime.utcnow() + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_token_record)
    await db.commit()
    
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token_str,
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_access_token(
    payload: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db_write)
):
    """
    Refresh access token using refresh token
    """
    # 1. Decode refresh token
    token_payload = decode_token(payload.refresh_token)
    if not token_payload or token_payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token"
        )
    
    customer_id = token_payload.get("customer_id")
    if not customer_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload"
        )
    
    # 2. Verify refresh token in database
    refresh_token_hash = hashlib.sha256(payload.refresh_token.encode()).hexdigest()
    result = await db.execute(
        select(RefreshToken).where(
            and_(
                RefreshToken.customer_id == customer_id,
                RefreshToken.token_hash == refresh_token_hash,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > datetime.utcnow()
            )
        )
    )
    refresh_token_record = result.scalar_one_or_none()
    
    if not refresh_token_record:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token invalid or expired"
        )
    
    # 3. Generate new access token
    access_token = create_access_token({"customer_id": customer_id})
    
    # 4. Generate new refresh token (rotate)
    new_refresh_token_str = create_refresh_token({"customer_id": customer_id})
    new_refresh_token_hash = hashlib.sha256(new_refresh_token_str.encode()).hexdigest()
    
    # Revoke old refresh token
    refresh_token_record.revoked_at = datetime.utcnow()
    
    # Store new refresh token
    new_refresh_token_record = RefreshToken(
        customer_id=customer_id,
        token_hash=new_refresh_token_hash,
        expires_at=datetime.utcnow() + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(new_refresh_token_record)
    await db.commit()
    
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token_str,
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout_member(
    payload: RefreshTokenRequest,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Logout member by revoking refresh token
    """
    refresh_token_hash = hashlib.sha256(payload.refresh_token.encode()).hexdigest()
    
    result = await db.execute(
        select(RefreshToken).where(
            and_(
                RefreshToken.customer_id == current_member.customer_id,
                RefreshToken.token_hash == refresh_token_hash,
                RefreshToken.revoked_at.is_(None)
            )
        )
    )
    refresh_token_record = result.scalar_one_or_none()
    
    if refresh_token_record:
        refresh_token_record.revoked_at = datetime.utcnow()
        await db.commit()
    
    return None


@router.get("/me", response_model=MemberProfileResponse)
async def get_member_profile(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get current member profile with tier and balance
    """
    # Get balance from cache
    from app.models import BalanceCache, CustomerTier, MembershipTier
    
    result = await db.execute(
        select(BalanceCache).where(BalanceCache.customer_id == current_member.customer_id)
    )
    balance = result.scalar_one_or_none()
    
    # Get tier info
    result = await db.execute(
        select(CustomerTier, MembershipTier)
        .join(MembershipTier, CustomerTier.current_tier_id == MembershipTier.tier_id, isouter=True)
        .where(CustomerTier.customer_id == current_member.customer_id)
    )
    tier_data = result.first()
    
    current_tier_name = tier_data[1].name if tier_data and tier_data[1] else None
    available_points = balance.available_points if balance else 0
    
    return MemberProfileResponse(
        customer_id=current_member.customer_id,
        phone=current_member.phone,
        email=current_member.email,
        full_name=current_member.full_name,
        avatar_url=current_member.avatar_url,
        date_of_birth=current_member.date_of_birth,
        gender=current_member.gender,
        is_email_verified=current_member.is_email_verified,
        is_phone_verified=current_member.is_phone_verified,
        created_at=current_member.created_at,
        current_tier=current_tier_name,
        available_points=available_points,
    )


@router.put("/me", response_model=MemberProfileResponse)
async def update_member_profile(
    payload: MemberProfileUpdateRequest,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Update member profile
    """
    if payload.full_name is not None:
        current_member.full_name = payload.full_name
    
    if payload.email is not None:
        # Check email uniqueness
        result = await db.execute(
            select(Customer).where(
                and_(
                    Customer.merchant_id == current_member.merchant_id,
                    Customer.email == payload.email,
                    Customer.customer_id != current_member.customer_id
                )
            )
        )
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already in use"
            )
        current_member.email = payload.email
        current_member.is_email_verified = False  # Need to re-verify
    
    if payload.date_of_birth is not None:
        current_member.date_of_birth = payload.date_of_birth
    
    if payload.gender is not None:
        current_member.gender = payload.gender
    
    if payload.avatar_url is not None:
        current_member.avatar_url = payload.avatar_url
    
    current_member.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(current_member)
    
    # Return updated profile
    return await get_member_profile(current_member, db)
