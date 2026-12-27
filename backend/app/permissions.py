from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from . import models


def is_course_owner(course: models.Course, user: models.User) -> bool:
    return user.role == "admin" or course.instructor_id == user.id


def get_course_or_404(db: Session, course_id: int) -> models.Course:
    course = db.query(models.Course).filter(models.Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")
    return course


def require_course_owner(course: models.Course, user: models.User) -> None:
    if not is_course_owner(course, user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your course")


def require_enrollment(db: Session, course_id: int, user: models.User) -> models.Enrollment:
    enrollment = (
        db.query(models.Enrollment)
        .filter(models.Enrollment.user_id == user.id, models.Enrollment.course_id == course_id)
        .first()
    )
    if not enrollment:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enroll in the course first")
    return enrollment


def require_course_access(db: Session, course: models.Course, user: models.User) -> None:
    """Owner/admin always have access; everyone else must be enrolled."""
    if not is_course_owner(course, user):
        require_enrollment(db, course.id, user)
