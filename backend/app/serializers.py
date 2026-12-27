from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models


def notify_user(db: Session, user_id: int, title: str, message: str = "", type: str = "info", link: str = "") -> None:
    db.add(models.Notification(user_id=user_id, title=title, message=message, type=type, link=link))


def notify_course_students(db: Session, course_id: int, title: str, message: str = "", type: str = "info", link: str = "", exclude_user_id: Optional[int] = None) -> None:
    enrollments = db.query(models.Enrollment).filter(models.Enrollment.course_id == course_id).all()
    for e in enrollments:
        if exclude_user_id and e.user_id == exclude_user_id:
            continue
        notify_user(db, e.user_id, title=title, message=message, type=type, link=link)


def course_to_out(course: models.Course, db: Session) -> dict:
    lessons_count, total_duration = (
        db.query(func.count(models.Lesson.id), func.coalesce(func.sum(models.Lesson.duration_minutes), 0))
        .filter(models.Lesson.course_id == course.id)
        .one()
    )
    enrolled_count = (
        db.query(func.count(models.Enrollment.id)).filter(models.Enrollment.course_id == course.id).scalar() or 0
    )
    quiz_count = db.query(func.count(models.Quiz.id)).filter(models.Quiz.course_id == course.id).scalar() or 0
    assignment_count = (
        db.query(func.count(models.Assignment.id)).filter(models.Assignment.course_id == course.id).scalar() or 0
    )
    review_count, avg_rating = (
        db.query(func.count(models.Review.id), func.avg(models.Review.rating))
        .filter(models.Review.course_id == course.id)
        .one()
    )
    return {
        "id": course.id,
        "title": course.title,
        "description": course.description,
        "category": course.category,
        "level": course.level,
        "thumbnail_url": course.thumbnail_url,
        "published": course.published,
        "instructor_id": course.instructor_id,
        "instructor_name": course.instructor.name if course.instructor else "",
        "lessons_count": int(lessons_count or 0),
        "enrolled_count": int(enrolled_count or 0),
        "total_duration_minutes": int(total_duration or 0),
        "quiz_count": int(quiz_count or 0),
        "assignment_count": int(assignment_count or 0),
        "rating": round(float(avg_rating), 1) if avg_rating is not None else None,
        "review_count": int(review_count or 0),
        "created_at": course.created_at,
        "updated_at": course.updated_at,
    }


def course_progress_data(db: Session, course_id: int, user_id: int) -> dict:
    lessons = (
        db.query(models.Lesson)
        .filter(models.Lesson.course_id == course_id)
        .order_by(models.Lesson.order.asc(), models.Lesson.id.asc())
        .all()
    )
    lesson_ids = [l.id for l in lessons]
    total = len(lesson_ids)
    progress_map = {}
    if lesson_ids:
        records = (
            db.query(models.LessonProgress)
            .filter(
                models.LessonProgress.user_id == user_id,
                models.LessonProgress.lesson_id.in_(lesson_ids),
            )
            .all()
        )
        progress_map = {r.lesson_id: r for r in records}
    completed = sum(1 for r in progress_map.values() if r.completed)
    lessons_out = [
        {
            "lesson_id": lid,
            "completed": bool(progress_map[lid].completed) if lid in progress_map else False,
            "completed_at": progress_map[lid].completed_at if lid in progress_map else None,
        }
        for lid in lesson_ids
    ]
    percent = round(completed / total * 100, 1) if total > 0 else 0.0
    return {
        "course_id": course_id,
        "total_lessons": total,
        "completed_lessons": completed,
        "percent": percent,
        "lessons": lessons_out,
    }


def certificate_eligible(db: Session, course_id: int, user_id: int) -> bool:
    """A certificate is earned when all lessons are complete and all published quizzes are passed."""
    progress = course_progress_data(db, course_id, user_id)
    if progress["total_lessons"] == 0 or progress["percent"] < 100:
        return False
    quizzes = db.query(models.Quiz.id).filter(
        models.Quiz.course_id == course_id, models.Quiz.published == True  # noqa: E712
    ).all()
    for quiz in quizzes:
        passed = (
            db.query(models.QuizAttempt.id)
            .filter(
                models.QuizAttempt.quiz_id == quiz.id,
                models.QuizAttempt.user_id == user_id,
                models.QuizAttempt.passed == True,  # noqa: E712
            )
            .first()
        )
        if not passed:
            return False
    return True


def certificate_to_out(cert: models.Certificate) -> dict:
    return {
        "id": cert.id,
        "user_id": cert.user_id,
        "user_name": cert.user.name if cert.user else "",
        "course_id": cert.course_id,
        "course_title": cert.course.title if cert.course else "",
        "instructor_name": cert.course.instructor.name if cert.course and cert.course.instructor else "",
        "code": cert.code,
        "issued_at": cert.issued_at,
    }


def overall_grade_percent(lessons_percent: float, quiz_average: Optional[float], assignment_average: Optional[float]) -> float:
    parts = [lessons_percent]
    if quiz_average is not None:
        parts.append(quiz_average)
    if assignment_average is not None:
        parts.append(assignment_average)
    return round(sum(parts) / len(parts), 1)
