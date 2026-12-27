
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..utils import utcnow
from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user
from ..permissions import get_course_or_404, require_enrollment
from ..serializers import course_progress_data, course_to_out
from ..services import notify, audit_log

router = APIRouter(prefix="/api/enrollments", tags=["enrollments"])


@router.post("/{course_id}", response_model=schemas.EnrollmentOut)
def enroll(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = db.query(models.Course).filter(
        models.Course.id == course_id, models.Course.published == True  # noqa: E712
    ).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    existing = (
        db.query(models.Enrollment)
        .filter(models.Enrollment.user_id == current_user.id, models.Enrollment.course_id == course_id)
        .first()
    )
    if existing:
        return existing
    enrollment = models.Enrollment(user_id=current_user.id, course_id=course_id)
    db.add(enrollment)
    db.flush()
    notify(db, user_id=current_user.id, title="Enrollment confirmed", message=f"You are enrolled in '{course.title}'.", type="enrollment", link=f"course:{course_id}:lessons")
    if course.instructor_id != current_user.id:
        notify(db, user_id=course.instructor_id, title="New enrollment", message=f"{current_user.name} enrolled in '{course.title}'.", type="enrollment", link=f"course:{course_id}:gradebook")
    audit_log(db, user_id=current_user.id, action="enrollment.created", entity_type="course", entity_id=course_id, detail=course.title)
    db.commit()
    db.refresh(enrollment)
    return enrollment


@router.delete("/{course_id}")
def unenroll(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    enrollment = (
        db.query(models.Enrollment)
        .filter(models.Enrollment.user_id == current_user.id, models.Enrollment.course_id == course_id)
        .first()
    )
    if not enrollment:
        raise HTTPException(status_code=404, detail="Not enrolled")
    lesson_ids = [l.id for l in db.query(models.Lesson.id).filter(models.Lesson.course_id == course_id).all()]
    if lesson_ids:
        db.query(models.LessonProgress).filter(
            models.LessonProgress.user_id == current_user.id,
            models.LessonProgress.lesson_id.in_(lesson_ids),
        ).delete(synchronize_session=False)
    # Remove course-specific assessment records created by the learner
    quiz_ids = [q.id for q in db.query(models.Quiz.id).filter(models.Quiz.course_id == course_id).all()]
    if quiz_ids:
        db.query(models.QuizAttempt).filter(
            models.QuizAttempt.user_id == current_user.id,
            models.QuizAttempt.quiz_id.in_(quiz_ids),
        ).delete(synchronize_session=False)
    assignment_ids = [
        a.id for a in db.query(models.Assignment.id).filter(models.Assignment.course_id == course_id).all()
    ]
    if assignment_ids:
        db.query(models.AssignmentSubmission).filter(
            models.AssignmentSubmission.user_id == current_user.id,
            models.AssignmentSubmission.assignment_id.in_(assignment_ids),
        ).delete(synchronize_session=False)
    db.query(models.Certificate).filter(
        models.Certificate.user_id == current_user.id, models.Certificate.course_id == course_id
    ).delete(synchronize_session=False)
    db.delete(enrollment)
    db.commit()
    return {"ok": True}


@router.get("/me", response_model=List[schemas.EnrollmentOut])
def my_enrollments(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    enrollments = (
        db.query(models.Enrollment)
        .filter(models.Enrollment.user_id == current_user.id)
        .order_by(models.Enrollment.enrolled_at.desc())
        .all()
    )
    result = []
    for e in enrollments:
        course = db.query(models.Course).filter(models.Course.id == e.course_id).first()
        result.append(
            {
                "id": e.id,
                "user_id": e.user_id,
                "course_id": e.course_id,
                "enrolled_at": e.enrolled_at,
                "course": course_to_out(course, db) if course else None,
            }
        )
    return result


@router.get("/{course_id}/status")
def enrollment_status(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    existing = (
        db.query(models.Enrollment)
        .filter(models.Enrollment.user_id == current_user.id, models.Enrollment.course_id == course_id)
        .first()
    )
    return {"enrolled": existing is not None}


@router.get("/{course_id}/progress", response_model=schemas.CourseProgressOut)
def course_progress(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    get_course_or_404(db, course_id)
    return course_progress_data(db, course_id, current_user.id)


@router.post("/{course_id}/lessons/{lesson_id}/progress", response_model=schemas.LessonProgressOut)
def set_lesson_progress(
    course_id: int,
    lesson_id: int,
    payload: schemas.ProgressUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    require_enrollment(db, course_id, current_user)
    lesson = (
        db.query(models.Lesson)
        .filter(models.Lesson.id == lesson_id, models.Lesson.course_id == course_id)
        .first()
    )
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found")

    record = (
        db.query(models.LessonProgress)
        .filter(models.LessonProgress.user_id == current_user.id, models.LessonProgress.lesson_id == lesson_id)
        .first()
    )
    if not record:
        record = models.LessonProgress(user_id=current_user.id, lesson_id=lesson_id)
        db.add(record)

    record.completed = payload.completed
    record.completed_at = utcnow() if payload.completed else None
    db.commit()
    db.refresh(record)
    return {"lesson_id": lesson_id, "completed": record.completed, "completed_at": record.completed_at}
