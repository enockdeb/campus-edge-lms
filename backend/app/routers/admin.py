import csv
import io
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import require_roles
from ..serializers import course_to_out

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users", response_model=List[schemas.AdminUserOut])
def list_users(
    q: Optional[str] = Query(None, description="Search by name or email"),
    role: Optional[str] = None,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("admin")),
):
    query = db.query(models.User)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((models.User.name.ilike(like)) | (models.User.email.ilike(like)))
    if role:
        query = query.filter(models.User.role == role)
    users = query.order_by(models.User.created_at.desc()).all()
    result = []
    for u in users:
        course_count = db.query(func.count(models.Course.id)).filter(models.Course.instructor_id == u.id).scalar() or 0
        enrollment_count = db.query(func.count(models.Enrollment.id)).filter(models.Enrollment.user_id == u.id).scalar() or 0
        result.append(
            {
                "id": u.id,
                "name": u.name,
                "email": u.email,
                "role": u.role,
                "bio": u.bio,
                "is_active": u.is_active,
                "created_at": u.created_at,
                "course_count": int(course_count),
                "enrollment_count": int(enrollment_count),
            }
        )
    return result


@router.patch("/users/{user_id}", response_model=schemas.AdminUserOut)
def update_user(
    user_id: int,
    payload: schemas.AdminUserUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("admin")),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id:
        if payload.is_active is False or (payload.role and payload.role != "admin"):
            raise HTTPException(status_code=400, detail="You cannot deactivate or demote your own admin account")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, key, value)
    db.commit()
    db.refresh(user)
    course_count = db.query(func.count(models.Course.id)).filter(models.Course.instructor_id == user.id).scalar() or 0
    enrollment_count = db.query(func.count(models.Enrollment.id)).filter(models.Enrollment.user_id == user.id).scalar() or 0
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "bio": user.bio,
        "is_active": user.is_active,
        "created_at": user.created_at,
        "course_count": int(course_count),
        "enrollment_count": int(enrollment_count),
    }


@router.get("/courses", response_model=List[schemas.CourseOut])
def list_all_courses(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("admin")),
):
    courses = db.query(models.Course).order_by(models.Course.created_at.desc()).all()
    return [course_to_out(c, db) for c in courses]


@router.get("/analytics", response_model=schemas.AnalyticsOut)
def analytics(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("admin")),
):
    categories = (
        db.query(models.Course.category, func.count(models.Enrollment.id))
        .outerjoin(models.Enrollment, models.Enrollment.course_id == models.Course.id)
        .group_by(models.Course.category)
        .all()
    )
    recent = (
        db.query(models.Enrollment, models.User, models.Course)
        .join(models.User, models.User.id == models.Enrollment.user_id)
        .join(models.Course, models.Course.id == models.Enrollment.course_id)
        .order_by(models.Enrollment.enrolled_at.desc())
        .limit(10)
        .all()
    )
    avg_rating = db.query(func.avg(models.Review.rating)).scalar()
    return {
        "total_users": db.query(func.count(models.User.id)).scalar() or 0,
        "total_students": db.query(func.count(models.User.id)).filter(models.User.role == "student").scalar() or 0,
        "total_instructors": db.query(func.count(models.User.id)).filter(models.User.role == "instructor").scalar() or 0,
        "total_courses": db.query(func.count(models.Course.id)).scalar() or 0,
        "published_courses": db.query(func.count(models.Course.id)).filter(models.Course.published == True).scalar() or 0,  # noqa: E712
        "total_enrollments": db.query(func.count(models.Enrollment.id)).scalar() or 0,
        "total_lessons": db.query(func.count(models.Lesson.id)).scalar() or 0,
        "total_quizzes": db.query(func.count(models.Quiz.id)).scalar() or 0,
        "total_assignments": db.query(func.count(models.Assignment.id)).scalar() or 0,
        "total_quiz_attempts": db.query(func.count(models.QuizAttempt.id)).scalar() or 0,
        "total_submissions": db.query(func.count(models.AssignmentSubmission.id)).scalar() or 0,
        "total_certificates": db.query(func.count(models.Certificate.id)).scalar() or 0,
        "average_course_rating": round(float(avg_rating), 1) if avg_rating is not None else None,
        "enrollments_by_category": [
            {"category": cat or "General", "enrollments": int(count or 0)} for cat, count in categories
        ],
        "recent_enrollments": [
            {
                "user_name": user.name,
                "course_title": course.title,
                "enrolled_at": enrollment.enrolled_at,
            }
            for enrollment, user, course in recent
        ],
    }

@router.get("/reports/enrollments.csv")
def export_enrollments_csv(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("admin")),
):
    rows = (
        db.query(models.Enrollment, models.User, models.Course)
        .join(models.User, models.User.id == models.Enrollment.user_id)
        .join(models.Course, models.Course.id == models.Enrollment.course_id)
        .order_by(models.Enrollment.enrolled_at.desc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["enrollment_id", "enrolled_at", "user_id", "user_name", "user_email", "course_id", "course_title", "category"])
    for enrollment, user, course in rows:
        writer.writerow([enrollment.id, enrollment.enrolled_at.isoformat() if enrollment.enrolled_at else "", user.id, user.name, user.email, course.id, course.title, course.category])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=enrollments.csv"})


@router.get("/reports/users.csv")
def export_users_csv(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("admin")),
):
    users = db.query(models.User).order_by(models.User.created_at.desc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "name", "email", "role", "is_active", "created_at"])
    for u in users:
        writer.writerow([u.id, u.name, u.email, u.role, u.is_active, u.created_at.isoformat() if u.created_at else ""])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=users.csv"})

@router.get('/audit-logs', response_model=List[schemas.AuditLogOut])
def audit_logs(
    limit: int = 100,
    action: str | None = None,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles('admin')),
):
    limit = max(1, min(limit, 500))
    q = db.query(models.AuditLog).order_by(models.AuditLog.created_at.desc())
    if action:
        q = q.filter(models.AuditLog.action.contains(action))
    rows = q.limit(limit).all()
    out = []
    for r in rows:
        user = db.query(models.User).filter(models.User.id == r.user_id).first() if r.user_id else None
        out.append({
            'id': r.id,
            'user_id': r.user_id,
            'user_name': user.name if user else '',
            'user_email': user.email if user else '',
            'action': r.action,
            'entity_type': r.entity_type or '',
            'entity_id': r.entity_id or '',
            'detail': r.detail or '',
            'ip_address': r.ip_address or '',
            'created_at': r.created_at,
        })
    return out
