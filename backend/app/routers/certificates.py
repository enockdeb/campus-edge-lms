import secrets
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user
from ..permissions import get_course_or_404, require_enrollment
from ..serializers import certificate_eligible, certificate_to_out, notify_user

router = APIRouter(prefix="/api/certificates", tags=["certificates"])


@router.get("", response_model=List[schemas.CertificateOut])
def my_certificates(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    certs = (
        db.query(models.Certificate)
        .filter(models.Certificate.user_id == current_user.id)
        .order_by(models.Certificate.issued_at.desc())
        .all()
    )
    return [certificate_to_out(c) for c in certs]


@router.get("/verify/{code}", response_model=schemas.CertificateVerifyOut)
def verify_certificate(code: str, db: Session = Depends(get_db)):
    cert = db.query(models.Certificate).filter(models.Certificate.code == code).first()
    if not cert:
        return {"valid": False, "certificate": None}
    return {"valid": True, "certificate": certificate_to_out(cert)}


@router.post("/{course_id}", response_model=schemas.CertificateOut)
def issue_certificate(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    require_enrollment(db, course_id, current_user)
    existing = (
        db.query(models.Certificate)
        .filter(models.Certificate.user_id == current_user.id, models.Certificate.course_id == course_id)
        .first()
    )
    if existing:
        return certificate_to_out(existing)
    if not certificate_eligible(db, course_id, current_user.id):
        raise HTTPException(
            status_code=400,
            detail="Complete all lessons and pass all published quizzes to earn this certificate",
        )
    cert = models.Certificate(
        user_id=current_user.id,
        course_id=course_id,
        code="CE-" + secrets.token_hex(6).upper(),
    )
    db.add(cert)
    notify_user(
        db,
        user_id=current_user.id,
        title=f"Certificate earned: {course.title}",
        message=f"Your certificate code is {cert.code}.",
        type="system",
        link=f"course:{course_id}:gradebook",
    )
    db.commit()
    db.refresh(cert)
    return certificate_to_out(cert)
