from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("", response_model=schemas.DashboardOut)
def dashboard(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    enrolled_courses = (
        db.query(func.count(models.Enrollment.id)).filter(models.Enrollment.user_id == current_user.id).scalar() or 0
    )
    completed_lessons = (
        db.query(func.count(models.LessonProgress.id))
        .filter(models.LessonProgress.user_id == current_user.id, models.LessonProgress.completed == True)  # noqa: E712
        .scalar()
        or 0
    )
    quizzes_passed = (
        db.query(func.count(func.distinct(models.QuizAttempt.quiz_id)))
        .filter(models.QuizAttempt.user_id == current_user.id, models.QuizAttempt.passed == True)  # noqa: E712
        .scalar()
        or 0
    )
    assignments_graded = (
        db.query(func.count(models.AssignmentSubmission.id))
        .filter(
            models.AssignmentSubmission.user_id == current_user.id,
            models.AssignmentSubmission.score.isnot(None),
        )
        .scalar()
        or 0
    )
    certificates_earned = (
        db.query(func.count(models.Certificate.id)).filter(models.Certificate.user_id == current_user.id).scalar() or 0
    )
    enrolled_course_ids = [
        row.course_id
        for row in db.query(models.Enrollment.course_id).filter(models.Enrollment.user_id == current_user.id).all()
    ]
    unread_announcements = 0
    if enrolled_course_ids:
        unread_announcements = (
            db.query(func.count(models.Announcement.id))
            .filter(models.Announcement.course_id.in_(enrolled_course_ids))
            .scalar()
            or 0
        )
    unread_notifications = (
        db.query(func.count(models.Notification.id))
        .filter(models.Notification.user_id == current_user.id, models.Notification.is_read == False)  # noqa: E712
        .scalar()
        or 0
    )

    courses_taught = 0
    total_students = 0
    if current_user.role in ("instructor", "admin"):
        course_query = db.query(models.Course)
        if current_user.role != "admin":
            course_query = course_query.filter(models.Course.instructor_id == current_user.id)
        my_courses = course_query.all()
        courses_taught = len(my_courses)
        course_ids = [c.id for c in my_courses]
        if course_ids:
            total_students = (
                db.query(func.count(func.distinct(models.Enrollment.user_id)))
                .filter(models.Enrollment.course_id.in_(course_ids))
                .scalar()
                or 0
            )
        if current_user.role == "admin":
            courses_taught = db.query(func.count(models.Course.id)).scalar() or 0
            total_students = db.query(func.count(models.User.id)).filter(models.User.role == "student").scalar() or 0

    return {
        "user": current_user,
        "enrolled_courses": enrolled_courses,
        "completed_lessons": completed_lessons,
        "courses_taught": courses_taught,
        "total_students": total_students,
        "quizzes_passed": quizzes_passed,
        "assignments_graded": assignments_graded,
        "certificates_earned": certificates_earned,
        "unread_announcements": unread_announcements,
        "unread_notifications": unread_notifications,
    }
