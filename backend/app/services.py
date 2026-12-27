import base64
import hashlib
import hmac
import json
import os
import secrets
import smtplib
import struct
import time
from email.message import EmailMessage
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from .utils import utcnow


def get_setting(db: Session, key: str, default: str = "") -> str:
    row = db.query(models.PlatformSetting).filter(models.PlatformSetting.key == key).first()
    return row.value if row else default


def set_setting(db: Session, key: str, value: str) -> models.PlatformSetting:
    row = db.query(models.PlatformSetting).filter(models.PlatformSetting.key == key).first()
    if row:
        row.value = value
    else:
        row = models.PlatformSetting(key=key, value=value)
        db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_settings_map(db: Session) -> dict:
    return {r.key: r.value for r in db.query(models.PlatformSetting).all()}


def audit_log(
    db: Session,
    *,
    user_id: Optional[int],
    action: str,
    entity_type: str = "",
    entity_id: str = "",
    detail: str = "",
    ip_address: str = "",
):
    db.add(models.AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id else "",
        detail=detail[:2000],
        ip_address=(ip_address or "")[:64],
    ))


def notify(
    db: Session,
    *,
    user_id: int,
    title: str,
    message: str = "",
    type: str = "info",
    link: str = "",
    send_email: bool = False,
):
    n = models.Notification(user_id=user_id, title=title, message=message, type=type, link=link)
    db.add(n)
    if send_email:
        user = db.query(models.User).filter(models.User.id == user_id).first()
        if user and user.email:
            try_send_email(db, user.email, title, message or title)
    return n


def smtp_configured(db: Session) -> bool:
    host = os.getenv("SMTP_HOST") or get_setting(db, "smtp_host")
    return bool(host)


def try_send_email(db: Session, to_email: str, subject: str, body: str) -> bool:
    host = os.getenv("SMTP_HOST") or get_setting(db, "smtp_host")
    if not host:
        return False
    port = int(os.getenv("SMTP_PORT") or get_setting(db, "smtp_port", "587"))
    user = os.getenv("SMTP_USER") or get_setting(db, "smtp_user")
    password = os.getenv("SMTP_PASSWORD") or get_setting(db, "smtp_password")
    sender = os.getenv("SMTP_FROM") or get_setting(db, "smtp_from") or user or "no-reply@campusedge.local"
    use_tls = (os.getenv("SMTP_TLS") or get_setting(db, "smtp_tls", "true")).lower() != "false"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(body)

    try:
        with smtplib.SMTP(host, port, timeout=10) as s:
            if use_tls:
                s.starttls()
            if user:
                s.login(user, password or "")
            s.send_message(msg)
        return True
    except Exception:
        return False


# -------- MFA (TOTP, no external dependency) --------
def generate_mfa_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("utf-8").replace("=", "")


def totp_code(secret: str, for_time: Optional[int] = None, step: int = 30, digits: int = 6) -> str:
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    counter = int((for_time if for_time is not None else time.time()) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    num = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(num % (10 ** digits)).zfill(digits)


def verify_totp(secret: str, code: str, window: int = 1) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit():
        return False
    now = int(time.time())
    for w in range(-window, window + 1):
        if totp_code(secret, for_time=now + (w * 30)) == code:
            return True
    return False


def build_otpauth_uri(secret: str, email: str, issuer: str = "CampusEdge") -> str:
    from urllib.parse import quote
    label = quote(f"{issuer}:{email}")
    issuer_q = quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer_q}&algorithm=SHA1&digits=6&period=30"
