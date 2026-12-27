from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user, require_roles
from ..permissions import get_course_or_404, require_course_owner
from ..utils import utcnow

router = APIRouter(tags=["calendar"])


def _event_out(event: models.CourseEvent, db: Session) -> dict:
    course = event.course or db.query(models.Course).filter(models.Course.id == event.course_id).first()
    creator = event.created_by or (db.query(models.User).filter(models.User.id == event.created_by_id).first() if event.created_by_id else None)
    return {
        "id": event.id,
        "course_id": event.course_id,
        "course_title": course.title if course else "",
        "title": event.title,
        "description": event.description or "",
        "event_type": event.event_type,
        "starts_at": event.starts_at,
        "ends_at": event.ends_at,
        "location": event.location or "",
        "meeting_url": event.meeting_url or "",
        "created_by_id": event.created_by_id,
        "created_by_name": creator.name if creator else "",
        "created_at": event.created_at,
    }


@router.get("/api/courses/{course_id}/events", response_model=List[schemas.CourseEventOut])
def list_course_events(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    # published course events visible to authenticated users; drafts only owner? keep simple: visible to all authenticated
    events = (
        db.query(models.CourseEvent)
        .filter(models.CourseEvent.course_id == course_id)
        .order_by(models.CourseEvent.starts_at.asc())
        .all()
    )
    return [_event_out(e, db) for e in events]


@router.post("/api/courses/{course_id}/events", response_model=schemas.CourseEventOut, status_code=status.HTTP_201_CREATED)
def create_course_event(
    course_id: int,
    payload: schemas.CourseEventCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    event = models.CourseEvent(course_id=course.id, created_by_id=current_user.id, **payload.model_dump())
    db.add(event)
    db.commit()
    db.refresh(event)
    return _event_out(event, db)


@router.put("/api/events/{event_id}", response_model=schemas.CourseEventOut)
def update_event(
    event_id: int,
    payload: schemas.CourseEventUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    event = db.query(models.CourseEvent).filter(models.CourseEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    require_course_owner(get_course_or_404(db, event.course_id), current_user)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(event, key, value)
    db.commit()
    db.refresh(event)
    return _event_out(event, db)


@router.delete("/api/events/{event_id}")
def delete_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    event = db.query(models.CourseEvent).filter(models.CourseEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    require_course_owner(get_course_or_404(db, event.course_id), current_user)
    db.delete(event)
    db.commit()
    return {"ok": True}


@router.get("/api/calendar", response_model=List[schemas.CourseEventOut])
def my_calendar(
    upcoming_only: bool = True,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Events for courses the user is enrolled in, teaches, or (for parents) their children's courses."""
    course_ids = set()

    # enrolled
    for row in db.query(models.Enrollment.course_id).filter(models.Enrollment.user_id == current_user.id).all():
        course_ids.add(row.course_id)
    # teaching/admin
    if current_user.role in ("instructor", "admin"):
        q = db.query(models.Course.id)
        if current_user.role != "admin":
            q = q.filter(models.Course.instructor_id == current_user.id)
        for row in q.all():
            course_ids.add(row.id)
    # parent: children's enrollments
    if current_user.role == "parent":
        child_ids = [r.student_id for r in db.query(models.ParentLink).filter(models.ParentLink.parent_id == current_user.id).all()]
        if child_ids:
            for row in db.query(models.Enrollment.course_id).filter(models.Enrollment.user_id.in_(child_ids)).all():
                course_ids.add(row.course_id)

    if not course_ids:
        return []
    q = db.query(models.CourseEvent).filter(models.CourseEvent.course_id.in_(course_ids))
    if upcoming_only:
        q = q.filter(models.CourseEvent.starts_at >= utcnow())
    events = q.order_by(models.CourseEvent.starts_at.asc()).limit(200).all()
    return [_event_out(e, db) for e in events]
