from datetime import timedelta
import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import hash_password, verify_password, create_access_token, get_current_user
from ..services import audit_log, notify, try_send_email, generate_mfa_secret, verify_totp, build_otpauth_uri, get_setting
from ..utils import utcnow
import jwt
import os

router = APIRouter(prefix="/api/auth", tags=["auth"])

SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-in-production")
ALGORITHM = "HS256"


class ProfileUpdate(BaseModel):
    name: str = Field(None, min_length=2, max_length=120)
    bio: str = ""


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _mfa_token(user_id: int) -> str:
    from ..auth import SECRET_KEY as SK
    return jwt.encode({"sub": str(user_id), "purpose": "mfa", "exp": utcnow() + timedelta(minutes=10)}, SK, algorithm=ALGORITHM)


def _verify_mfa_token(token: str) -> int:
    from ..auth import SECRET_KEY as SK
    try:
        payload = jwt.decode(token, SK, algorithms=[ALGORITHM])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired MFA token")
    if payload.get("purpose") != "mfa":
        raise HTTPException(status_code=401, detail="Invalid MFA token")
    return int(payload["sub"])


@router.post("/register", response_model=schemas.Token)
def register(payload: schemas.UserCreate, request: Request, db: Session = Depends(get_db)):
    existing = db.query(models.User).filter(models.User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    # Only allow first user to become admin freely; others can self-register as student/instructor/parent.
    user_count = db.query(models.User).count()
    role = payload.role
    if user_count == 0:
        role = "admin"
    elif role == "admin":
        role = "student"

    allow_reg = get_setting(db, "allow_registration", "true").lower()
    if user_count > 0 and allow_reg == "false":
        raise HTTPException(status_code=403, detail="Registration is currently disabled")

    user = models.User(
        name=payload.name.strip(),
        email=payload.email.lower().strip(),
        hashed_password=hash_password(payload.password),
        role=role,
    )
    db.add(user)
    db.flush()
    audit_log(db, user_id=user.id, action="auth.register", entity_type="user", entity_id=user.id, detail=f"role={role}", ip_address=_client_ip(request))
    notify(db, user_id=user.id, title="Welcome to Campus Edge", message="Your account has been created successfully.", type="system", link="dashboard")
    db.commit()
    db.refresh(user)

    token = create_access_token({"sub": str(user.id), "role": user.role})
    return schemas.Token(access_token=token, user=user)


@router.post("/login", response_model=schemas.Token)
def login(payload: schemas.UserLogin, request: Request, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        audit_log(db, user_id=user.id if user else None, action="auth.login_failed", detail=payload.email.lower(), ip_address=_client_ip(request))
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    if user.mfa_enabled and user.mfa_secret:
        mfa = _mfa_token(user.id)
        audit_log(db, user_id=user.id, action="auth.mfa_challenge", entity_type="user", entity_id=user.id, ip_address=_client_ip(request))
        db.commit()
        return schemas.Token(access_token="", user=None, mfa_required=True, mfa_token=mfa)

    audit_log(db, user_id=user.id, action="auth.login", entity_type="user", entity_id=user.id, ip_address=_client_ip(request))
    db.commit()
    token = create_access_token({"sub": str(user.id), "role": user.role})
    return schemas.Token(access_token=token, user=user)


@router.post("/mfa/verify-login", response_model=schemas.Token)
def verify_mfa_login(payload: schemas.MFALoginRequest, request: Request, db: Session = Depends(get_db)):
    user_id = _verify_mfa_token(payload.mfa_token)
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user or not user.is_active or not user.mfa_enabled or not user.mfa_secret:
        raise HTTPException(status_code=401, detail="Invalid MFA session")
    if not verify_totp(user.mfa_secret, payload.code):
        audit_log(db, user_id=user.id, action="auth.mfa_failed", entity_type="user", entity_id=user.id, ip_address=_client_ip(request))
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid MFA code")
    audit_log(db, user_id=user.id, action="auth.login", entity_type="user", entity_id=user.id, detail="mfa", ip_address=_client_ip(request))
    db.commit()
    token = create_access_token({"sub": str(user.id), "role": user.role})
    return schemas.Token(access_token=token, user=user)


@router.get("/me", response_model=schemas.UserOut)
def me(current_user: models.User = Depends(get_current_user)):
    return current_user


@router.put("/me", response_model=schemas.UserOut)
def update_me(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if payload.name is not None:
        current_user.name = payload.name.strip()
    current_user.bio = payload.bio
    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/change-password")
def change_password(
    payload: schemas.PasswordChange,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.hashed_password = hash_password(payload.new_password)
    audit_log(db, user_id=current_user.id, action="auth.password_changed", entity_type="user", entity_id=current_user.id, ip_address=_client_ip(request))
    notify(db, user_id=current_user.id, title="Password changed", message="Your password was changed successfully.", type="system")
    db.commit()
    return {"ok": True}


@router.post("/forgot-password")
def forgot_password(payload: schemas.PasswordResetRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == payload.email.lower()).first()
    # Always return ok to avoid account enumeration
    if not user:
        return {"ok": True, "message": "If the account exists, a reset token was created."}
    raw = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw.encode()).hexdigest()
    rec = models.PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=utcnow() + timedelta(minutes=30),
    )
    db.add(rec)
    audit_log(db, user_id=user.id, action="auth.password_reset_requested", entity_type="user", entity_id=user.id, ip_address=_client_ip(request))
    db.commit()

    reset_link = f"/?reset_token={raw}"
    body = f"Use this token to reset your Campus Edge password (valid 30 min):\n\n{raw}\n\nOr open: {reset_link}"
    emailed = try_send_email(db, user.email, "Campus Edge password reset", body)
    # Return token in response for local/dev completeness when SMTP not configured.
    # In production with SMTP configured, do not expose token.
    smtp = os.getenv("SMTP_HOST") or get_setting(db, "smtp_host")
    resp = {"ok": True, "message": "If the account exists, a reset token was created.", "email_sent": emailed}
    if not smtp and os.getenv("APP_ENV", "development").lower() != "production":
        resp["dev_reset_token"] = raw
        resp["dev_reset_link"] = reset_link
    return resp


@router.post("/reset-password")
def reset_password(payload: schemas.PasswordResetConfirm, request: Request, db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    rec = db.query(models.PasswordResetToken).filter(models.PasswordResetToken.token_hash == token_hash).first()
    if not rec or rec.used_at is not None or rec.expires_at < utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")
    user = db.query(models.User).filter(models.User.id == rec.user_id).first()
    if not user:
        raise HTTPException(status_code=400, detail="Invalid reset token")
    user.hashed_password = hash_password(payload.new_password)
    rec.used_at = utcnow()
    audit_log(db, user_id=user.id, action="auth.password_reset", entity_type="user", entity_id=user.id, ip_address=_client_ip(request))
    notify(db, user_id=user.id, title="Password reset", message="Your password was reset successfully.", type="system")
    db.commit()
    return {"ok": True}


@router.post("/mfa/setup", response_model=schemas.MFASetupOut)
def mfa_setup(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    secret = generate_mfa_secret()
    current_user.mfa_secret = secret
    current_user.mfa_enabled = False
    db.commit()
    issuer = get_setting(db, "site_name", "CampusEdge")
    return schemas.MFASetupOut(secret=secret, otpauth_uri=build_otpauth_uri(secret, current_user.email, issuer=issuer), issuer=issuer)


@router.post("/mfa/enable")
def mfa_enable(payload: schemas.MFAVerifyRequest, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not current_user.mfa_secret:
        raise HTTPException(status_code=400, detail="No MFA setup in progress")
    if not verify_totp(current_user.mfa_secret, payload.code):
        raise HTTPException(status_code=400, detail="Invalid MFA code")
    current_user.mfa_enabled = True
    audit_log(db, user_id=current_user.id, action="auth.mfa_enabled", entity_type="user", entity_id=current_user.id)
    notify(db, user_id=current_user.id, title="MFA enabled", message="Multi-factor authentication is now enabled on your account.", type="system")
    db.commit()
    return {"ok": True}


@router.post("/mfa/disable")
def mfa_disable(payload: schemas.MFAVerifyRequest, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not current_user.mfa_enabled or not current_user.mfa_secret:
        raise HTTPException(status_code=400, detail="MFA is not enabled")
    if not verify_totp(current_user.mfa_secret, payload.code):
        raise HTTPException(status_code=400, detail="Invalid MFA code")
    current_user.mfa_enabled = False
    current_user.mfa_secret = ""
    audit_log(db, user_id=current_user.id, action="auth.mfa_disabled", entity_type="user", entity_id=current_user.id)
    db.commit()
    return {"ok": True}
