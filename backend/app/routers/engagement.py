from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user, require_roles
from ..permissions import (
    get_course_or_404,
    is_course_owner,
    require_course_access,
    require_course_owner,
    require_enrollment,
)
from ..serializers import notify_course_students

router = APIRouter(tags=["engagement"])


def _announcement_out(a: models.Announcement) -> dict:
    return {
        "id": a.id,
        "course_id": a.course_id,
        "author_id": a.author_id,
        "author_name": a.author.name if a.author else "",
        "title": a.title,
        "body": a.body,
        "pinned": a.pinned,
        "created_at": a.created_at,
    }


def _reply_out(r: models.DiscussionReply) -> dict:
    return {
        "id": r.id,
        "discussion_id": r.discussion_id,
        "author_id": r.author_id,
        "author_name": r.author.name if r.author else "",
        "body": r.body,
        "created_at": r.created_at,
    }


def _discussion_out(d: models.Discussion) -> dict:
    return {
        "id": d.id,
        "course_id": d.course_id,
        "author_id": d.author_id,
        "author_name": d.author.name if d.author else "",
        "title": d.title,
        "body": d.body,
        "created_at": d.created_at,
        "updated_at": d.updated_at,
        "replies": [_reply_out(r) for r in d.replies],
    }


def _review_out(r: models.Review) -> dict:
    return {
        "id": r.id,
        "course_id": r.course_id,
        "user_id": r.user_id,
        "user_name": r.user.name if r.user else "",
        "rating": r.rating,
        "comment": r.comment,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
    }


def _get_announcement(db: Session, announcement_id: int) -> models.Announcement:
    obj = db.query(models.Announcement).filter(models.Announcement.id == announcement_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Announcement not found")
    return obj


def _get_discussion(db: Session, discussion_id: int) -> models.Discussion:
    obj = db.query(models.Discussion).filter(models.Discussion.id == discussion_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Discussion not found")
    return obj


# -------------------------
# Announcements
# -------------------------
@router.get("/api/courses/{course_id}/announcements", response_model=List[schemas.AnnouncementOut])
def list_announcements(course_id: int, db: Session = Depends(get_db)):
    get_course_or_404(db, course_id)
    items = (
        db.query(models.Announcement)
        .filter(models.Announcement.course_id == course_id)
        .order_by(models.Announcement.pinned.desc(), models.Announcement.created_at.desc())
        .all()
    )
    return [_announcement_out(a) for a in items]


@router.post("/api/courses/{course_id}/announcements", response_model=schemas.AnnouncementOut, status_code=status.HTTP_201_CREATED)
def create_announcement(
    course_id: int,
    payload: schemas.AnnouncementCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    ann = models.Announcement(
        course_id=course.id,
        author_id=current_user.id,
        title=payload.title,
        body=payload.body,
        pinned=payload.pinned,
    )
    db.add(ann)
    db.flush()
    notify_course_students(
        db,
        course_id=course.id,
        title=f"New announcement: {course.title}",
        message=ann.title,
        type="announcement",
        link=f"course:{course.id}:announcements",
        exclude_user_id=current_user.id,
    )
    db.commit()
    db.refresh(ann)
    return _announcement_out(ann)


@router.put("/api/announcements/{announcement_id}", response_model=schemas.AnnouncementOut)
def update_announcement(
    announcement_id: int,
    payload: schemas.AnnouncementUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    ann = _get_announcement(db, announcement_id)
    require_course_owner(get_course_or_404(db, ann.course_id), current_user)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(ann, key, value)
    db.commit()
    db.refresh(ann)
    return _announcement_out(ann)


@router.delete("/api/announcements/{announcement_id}")
def delete_announcement(
    announcement_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    ann = _get_announcement(db, announcement_id)
    require_course_owner(get_course_or_404(db, ann.course_id), current_user)
    db.delete(ann)
    db.commit()
    return {"ok": True}


# -------------------------
# Discussions
# -------------------------
@router.get("/api/courses/{course_id}/discussions", response_model=List[schemas.DiscussionOut])
def list_discussions(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    require_course_access(db, course, current_user)
    items = (
        db.query(models.Discussion)
        .filter(models.Discussion.course_id == course_id)
        .order_by(models.Discussion.created_at.desc())
        .all()
    )
    return [_discussion_out(d) for d in items]


@router.post("/api/courses/{course_id}/discussions", response_model=schemas.DiscussionOut, status_code=status.HTTP_201_CREATED)
def create_discussion(
    course_id: int,
    payload: schemas.DiscussionCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    require_course_access(db, course, current_user)
    discussion = models.Discussion(
        course_id=course.id, author_id=current_user.id, title=payload.title, body=payload.body
    )
    db.add(discussion)
    db.commit()
    db.refresh(discussion)
    return _discussion_out(discussion)


@router.get("/api/discussions/{discussion_id}", response_model=schemas.DiscussionOut)
def get_discussion(
    discussion_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    discussion = _get_discussion(db, discussion_id)
    require_course_access(db, get_course_or_404(db, discussion.course_id), current_user)
    return _discussion_out(discussion)


@router.put("/api/discussions/{discussion_id}", response_model=schemas.DiscussionOut)
def update_discussion(
    discussion_id: int,
    payload: schemas.DiscussionUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    discussion = _get_discussion(db, discussion_id)
    course = get_course_or_404(db, discussion.course_id)
    if discussion.author_id != current_user.id and not is_course_owner(course, current_user):
        raise HTTPException(status_code=403, detail="Not your post")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(discussion, key, value)
    db.commit()
    db.refresh(discussion)
    return _discussion_out(discussion)


@router.delete("/api/discussions/{discussion_id}")
def delete_discussion(
    discussion_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    discussion = _get_discussion(db, discussion_id)
    course = get_course_or_404(db, discussion.course_id)
    if discussion.author_id != current_user.id and not is_course_owner(course, current_user):
        raise HTTPException(status_code=403, detail="Not your post")
    db.delete(discussion)
    db.commit()
    return {"ok": True}


@router.post("/api/discussions/{discussion_id}/replies", response_model=schemas.DiscussionReplyOut, status_code=status.HTTP_201_CREATED)
def create_reply(
    discussion_id: int,
    payload: schemas.ReplyCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    discussion = _get_discussion(db, discussion_id)
    require_course_access(db, get_course_or_404(db, discussion.course_id), current_user)
    reply = models.DiscussionReply(
        discussion_id=discussion.id, author_id=current_user.id, body=payload.body
    )
    db.add(reply)
    db.commit()
    db.refresh(reply)
    return _reply_out(reply)


@router.delete("/api/discussions/{discussion_id}/replies/{reply_id}")
def delete_reply(
    discussion_id: int,
    reply_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    discussion = _get_discussion(db, discussion_id)
    course = get_course_or_404(db, discussion.course_id)
    reply = (
        db.query(models.DiscussionReply)
        .filter(models.DiscussionReply.id == reply_id, models.DiscussionReply.discussion_id == discussion_id)
        .first()
    )
    if not reply:
        raise HTTPException(status_code=404, detail="Reply not found")
    if reply.author_id != current_user.id and not is_course_owner(course, current_user):
        raise HTTPException(status_code=403, detail="Not your reply")
    db.delete(reply)
    db.commit()
    return {"ok": True}


# -------------------------
# Reviews
# -------------------------
@router.get("/api/courses/{course_id}/reviews", response_model=List[schemas.ReviewOut])
def list_reviews(course_id: int, db: Session = Depends(get_db)):
    get_course_or_404(db, course_id)
    reviews = (
        db.query(models.Review)
        .filter(models.Review.course_id == course_id)
        .order_by(models.Review.created_at.desc())
        .all()
    )
    return [_review_out(r) for r in reviews]


@router.post("/api/courses/{course_id}/reviews", response_model=schemas.ReviewOut)
def upsert_review(
    course_id: int,
    payload: schemas.ReviewCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    if course.instructor_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot review your own course")
    require_enrollment(db, course_id, current_user)
    review = (
        db.query(models.Review)
        .filter(models.Review.user_id == current_user.id, models.Review.course_id == course_id)
        .first()
    )
    if not review:
        review = models.Review(user_id=current_user.id, course_id=course_id)
        db.add(review)
    review.rating = payload.rating
    review.comment = payload.comment
    db.commit()
    db.refresh(review)
    return _review_out(review)


@router.delete("/api/courses/{course_id}/reviews/mine")
def delete_my_review(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    review = (
        db.query(models.Review)
        .filter(models.Review.user_id == current_user.id, models.Review.course_id == course_id)
        .first()
    )
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    db.delete(review)
    db.commit()
    return {"ok": True}
