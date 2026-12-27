from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import require_roles
from ..permissions import get_course_or_404, require_course_owner
from ..serializers import course_to_out
from ..seed import seed_sample_courses

router = APIRouter(prefix="/api/courses", tags=["courses"])


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    rows = (
        db.query(models.Course.category)
        .filter(models.Course.published == True, models.Course.category != None, models.Course.category != "")  # noqa: E712
        .distinct()
        .order_by(models.Course.category)
        .all()
    )
    return {
        "categories": [r[0] for r in rows if r[0]],
        "course_count": db.query(models.Course).filter(models.Course.published == True).count(),  # noqa: E712
    }


@router.post("/seed-sample")
def seed_sample_catalog(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("instructor", "admin")),
):
    created = seed_sample_courses(db, force=True)
    return {"created": created, "message": f"{created} sample course(s) seeded."}


@router.get("", response_model=List[schemas.CourseOut])
def list_courses(
    q: Optional[str] = Query(None, description="Search by title or description"),
    category: Optional[str] = None,
    level: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(models.Course).filter(models.Course.published == True)  # noqa: E712
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((models.Course.title.ilike(like)) | (models.Course.description.ilike(like)))
    if category:
        query = query.filter(models.Course.category == category)
    if level:
        query = query.filter(models.Course.level == level)
    courses = query.order_by(models.Course.created_at.desc()).all()
    return [course_to_out(c, db) for c in courses]


@router.get("/mine", response_model=List[schemas.CourseOut])
def my_courses(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    query = db.query(models.Course)
    if current_user.role != "admin":
        query = query.filter(models.Course.instructor_id == current_user.id)
    courses = query.order_by(models.Course.created_at.desc()).all()
    return [course_to_out(c, db) for c in courses]


@router.get("/{course_id}", response_model=schemas.CourseDetail)
def get_course(course_id: int, db: Session = Depends(get_db)):
    course = get_course_or_404(db, course_id)
    data = course_to_out(course, db)
    lessons = (
        db.query(models.Lesson)
        .filter(models.Lesson.course_id == course.id)
        .order_by(models.Lesson.order.asc(), models.Lesson.id.asc())
        .all()
    )
    data["lessons"] = lessons
    return data


@router.post("", response_model=schemas.CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(
    payload: schemas.CourseCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = models.Course(**payload.model_dump(), instructor_id=current_user.id)
    db.add(course)
    db.commit()
    db.refresh(course)
    return course_to_out(course, db)


@router.put("/{course_id}", response_model=schemas.CourseOut)
def update_course(
    course_id: int,
    payload: schemas.CourseUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(course, key, value)
    db.commit()
    db.refresh(course)
    return course_to_out(course, db)


@router.delete("/{course_id}")
def delete_course(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    db.delete(course)
    db.commit()
    return {"ok": True}


# -------------------------
# Lessons
# -------------------------
@router.post("/{course_id}/lessons", response_model=schemas.LessonOut, status_code=status.HTTP_201_CREATED)
def create_lesson(
    course_id: int,
    payload: schemas.LessonCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    lesson = models.Lesson(course_id=course.id, **payload.model_dump())
    db.add(lesson)
    db.commit()
    db.refresh(lesson)
    return lesson


@router.put("/{course_id}/lessons/{lesson_id}", response_model=schemas.LessonOut)
def update_lesson(
    course_id: int,
    lesson_id: int,
    payload: schemas.LessonUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    lesson = (
        db.query(models.Lesson)
        .filter(models.Lesson.id == lesson_id, models.Lesson.course_id == course_id)
        .first()
    )
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(lesson, key, value)
    db.commit()
    db.refresh(lesson)
    return lesson


@router.delete("/{course_id}/lessons/{lesson_id}")
def delete_lesson(
    course_id: int,
    lesson_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    lesson = (
        db.query(models.Lesson)
        .filter(models.Lesson.id == lesson_id, models.Lesson.course_id == course_id)
        .first()
    )
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found")
    db.delete(lesson)
    db.commit()
    return {"ok": True}
