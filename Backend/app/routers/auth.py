
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.users import User
from app.models.email_verification import EmailVerification

from app.schemas.auth import (
    RegisterRequest,
    RegisterResponse,
    LoginRequest,
    LoginResponse,
    UserProfileResponse,
)

from app.schemas.auth import (
    RegisterRequest,
    RegisterResponse,
    LoginRequest,
    LoginResponse,
    UserProfileResponse,
    UpdateProfileRequest,
)

from app.security.auth import (
    get_current_user,
    hash_password,
    verify_password,
    create_access_token,
)

from app.email_service import send_otp_email


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


# ==================================================
# REQUEST MODELS - QUÊN MẬT KHẨU
# ==================================================

class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    email: str
    otp: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=6)


# ==================================================
# DATABASE
# ==================================================

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ==================================================
# ĐĂNG KÝ TÀI KHOẢN
# ==================================================

@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED
)
def register(
    user_data: RegisterRequest,
    db: Session = Depends(get_db)
):
    email = user_data.email.lower().strip()

    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user and existing_user.is_active:
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )

    if existing_user:
        db.query(EmailVerification).filter(
            EmailVerification.user_id == existing_user.id
        ).delete()

        existing_user.full_name = user_data.full_name
        existing_user.password_hash = hash_password(
            user_data.password
        )
        existing_user.is_active = False
        new_user = existing_user

    else:
        new_user = User(
            full_name=user_data.full_name,
            email=email,
            password_hash=hash_password(user_data.password),
            is_active=False
        )

        db.add(new_user)

    db.commit()
    db.refresh(new_user)

    otp = f"{secrets.randbelow(1000000):06d}"

    verification = db.query(EmailVerification).filter(
        EmailVerification.user_id == new_user.id
    ).first()

    if verification:
        verification.otp_hash = hash_password(otp)
        verification.expires_at = (
            datetime.now(timezone.utc) + timedelta(minutes=5)
        )
        verification.attempts = 0
    else:
        verification = EmailVerification(
            user_id=new_user.id,
            otp_hash=hash_password(otp),
            expires_at=(
                datetime.now(timezone.utc) + timedelta(minutes=5)
            ),
            attempts=0
        )
        db.add(verification)

    db.commit()

    try:
        send_otp_email(email, otp)

    except Exception as e:
        print("RESEND ERROR:", repr(e))

        raise HTTPException(
            status_code=503,
            detail="Email sending failed"
        )

    return {
        "id": new_user.id,
        "full_name": new_user.full_name,
        "email": new_user.email,
        "message": "Registration successful. Please verify your email."
    }


# ==================================================
# XÁC MINH EMAIL
# ==================================================

@router.post("/verify-email")
def verify_email(
    email: str,
    otp: str,
    db: Session = Depends(get_db)
):
    email = email.lower().strip()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="Account not found"
        )

    if user.is_active:
        return {"message": "Email already verified"}

    verification = db.query(EmailVerification).filter(
        EmailVerification.user_id == user.id
    ).first()

    if not verification:
        raise HTTPException(
            status_code=400,
            detail="Verification code not found"
        )

    if verification.attempts >= 5:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Please request a new code."
        )

    expires_at = verification.expires_at

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > expires_at:
        raise HTTPException(
            status_code=400,
            detail="Verification code expired"
        )

    if not verify_password(otp, verification.otp_hash):
        verification.attempts += 1
        db.commit()

        raise HTTPException(
            status_code=400,
            detail="Incorrect verification code"
        )

    user.is_active = True

    db.delete(verification)
    db.commit()

    return {
        "message": "Email verified successfully. You can now log in."
    }


# ==================================================
# ĐĂNG NHẬP
# ==================================================

@router.post(
    "/login",
    response_model=LoginResponse
)
def login(
    user_data: LoginRequest,
    db: Session = Depends(get_db)
):
    email = user_data.email.lower().strip()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if not user or not verify_password(
        user_data.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password"
        )

    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="Please verify your email before logging in."
        )

    access_token = create_access_token(user.id)

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "message": "Login successful"
    }


# ==================================================
# QUÊN MẬT KHẨU - GỬI OTP
# ==================================================

@router.post("/forgot-password")
def forgot_password(
    request: ForgotPasswordRequest,
    db: Session = Depends(get_db)
):
    email = request.email.lower().strip()

    user = db.query(User).filter(
        User.email == email
    ).first()

    # Không tiết lộ email có tồn tại trong hệ thống hay không
    if not user or not user.is_active:
        return {
            "message": "If this email is registered, a reset code has been sent."
        }

    # Tạo OTP 6 chữ số
    otp = f"{secrets.randbelow(1000000):06d}"

    verification = db.query(EmailVerification).filter(
        EmailVerification.user_id == user.id
    ).first()

    if verification:
        verification.otp_hash = hash_password(otp)
        verification.expires_at = (
            datetime.now(timezone.utc) + timedelta(minutes=5)
        )
        verification.attempts = 0
    else:
        verification = EmailVerification(
            user_id=user.id,
            otp_hash=hash_password(otp),
            expires_at=(
                datetime.now(timezone.utc) + timedelta(minutes=5)
            ),
            attempts=0
        )
        db.add(verification)

    db.commit()

    try:
        send_otp_email(email, otp)

    except Exception as e:
        print("RESEND ERROR:", repr(e))

        raise HTTPException(
            status_code=503,
            detail="Email sending failed"
        )

    return {
        "message": "Password reset code has been sent to your email."
    }


# ==================================================
# ĐẶT LẠI MẬT KHẨU
# ==================================================

@router.post("/reset-password")
def reset_password(
    request: ResetPasswordRequest,
    db: Session = Depends(get_db)
):
    email = request.email.lower().strip()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=400,
            detail="Invalid email or verification code"
        )

    verification = db.query(EmailVerification).filter(
        EmailVerification.user_id == user.id
    ).first()

    if not verification:
        raise HTTPException(
            status_code=400,
            detail="Verification code not found. Please request a new code."
        )

    if verification.attempts >= 5:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Please request a new code."
        )

    expires_at = verification.expires_at

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > expires_at:
        db.delete(verification)
        db.commit()

        raise HTTPException(
            status_code=400,
            detail="Verification code expired. Please request a new code."
        )

    if not verify_password(
        request.otp,
        verification.otp_hash
    ):
        verification.attempts += 1
        db.commit()

        raise HTTPException(
            status_code=400,
            detail="Incorrect verification code"
        )

    # Cập nhật mật khẩu mới
    user.password_hash = hash_password(
        request.new_password
    )

    # OTP chỉ được sử dụng một lần
    db.delete(verification)
    db.commit()

    return {
        "message": "Password reset successfully. You can now log in."
    }


# ==================================================
# THÔNG TIN NGƯỜI DÙNG
# ==================================================

@router.get(
    "/me",
    response_model=UserProfileResponse
)
def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    return {
        "id": current_user.id,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "role": current_user.role,
        "is_active": current_user.is_active,
        "created_at": current_user.created_at
    }


@router.put("/me")
def update_my_profile(
    profile_data: UpdateProfileRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    current_user.full_name = profile_data.full_name.strip()

    db.commit()
    db.refresh(current_user)

    return {
        "id": current_user.id,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "role": current_user.role,
        "is_active": current_user.is_active,
        "created_at": current_user.created_at
    }

