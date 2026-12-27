from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user, require_roles
from ..serializers import course_to_out, certificate_to_out, course_progress_data, overall_grade_percent, certificate_eligible
from ..utils import utcnow

router = APIRouter(prefix="/api/parents", tags=["parents"])


def _link_out(link: models.ParentLink) -> dict:
    return {
        "id": link.id,
        "parent_id": link.parent_id,
        "parent_name": link.parent.name if link.parent else "",
        "parent_email": link.parent.email if link.parent else "",
        "student_id": link.student_id,
        "student_name": link.student.name if link.student else "",
        "student_email": link.student.email if link.student else "",
        "relationship_label": link.relationship_label,
        "created_at": link.created_at,
    }


def _require_linked_parent(db: Session, parent: models.User, student_id: int) -> models.ParentLink:
    link = db.query(models.ParentLink).filter(
        models.ParentLink.parent_id == parent.id, models.ParentLink.student_id == student_id
    ).first()
    if not link:
        raise HTTPException(status_code=403, detail="Not linked to this student")
    return link


@router.get("/children", response_model=List[schemas.ParentChildSummary])
def my_children(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("parent", "admin")),
):
    if current_user.role == "admin":
        # admin sees nothing by default here; use /links
        links = []
    else:
        links = db.query(models.ParentLink).filter(models.ParentLink.parent_id == current_user.id).all()
    result = []
    for link in links:
        student = link.student
        if not student:
            continue
        enrollments = (
            db.query(models.Enrollment)
            .filter(models.Enrollment.user_id == student.id)
            .order_by(models.Enrollment.enrolled_at.desc())
            .all()
        )
        enrollment_out = []
        course_ids = []
        for e in enrollments:
            course = db.query(models.Course).filter(models.Course.id == e.course_id).first()
            if course:
                course_ids.append(course.id)
            enrollment_out.append({
                "id": e.id,
                "user_id": e.user_id,
                "course_id": e.course_id,
                "enrolled_at": e.enrolled_at,
                "course": course_to_out(course, db) if course else None,
            })
        certs = db.query(models.Certificate).filter(models.Certificate.user_id == student.id).all()
        events = []
        if course_ids:
            events = (
                db.query(models.CourseEvent)
                .filter(models.CourseEvent.course_id.in_(course_ids), models.CourseEvent.starts_at >= utcnow())
                .order_by(models.CourseEvent.starts_at.asc())
                .limit(20)
                .all()
            )
        # shape events
        event_out = []
        for ev in events:
            course = db.query(models.Course).filter(models.Course.id == ev.course_id).first()
            creator = db.query(models.User).filter(models.User.id == ev.created_by_id).first() if ev.created_by_id else None
            event_out.append({
                "id": ev.id, "course_id": ev.course_id, "course_title": course.title if course else "",
                "title": ev.title, "description": ev.description or "", "event_type": ev.event_type,
                "starts_at": ev.starts_at, "ends_at": ev.ends_at, "location": ev.location or "",
                "meeting_url": ev.meeting_url or "", "created_by_id": ev.created_by_id,
                "created_by_name": creator.name if creator else "", "created_at": ev.created_at,
            })
        result.append({
            "student": student,
            "relationship_label": link.relationship_label,
            "enrollments": enrollment_out,
            "certificates": [certificate_to_out(c) for c in certs],
            "upcoming_events": event_out,
        })
    return result


@router.get("/children/{student_id}/courses/{course_id}/gradebook", response_model=schemas.StudentGradebookOut)
def child_course_gradebook(
    student_id: int,
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("parent", "admin")),
):
    if current_user.role == "parent":
        _require_linked_parent(db, current_user, student_id)
    student = db.query(models.User).filter(models.User.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    course = db.query(models.Course).filter(models.Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    progress = course_progress_data(db, course_id, student.id)
    attempts = (
        db.query(models.QuizAttempt)
        .join(models.Quiz, models.Quiz.id == models.QuizAttempt.quiz_id)
        .filter(models.Quiz.course_id == course_id, models.QuizAttempt.user_id == student.id)
        .order_by(models.QuizAttempt.submitted_at.desc())
        .all()
    )
    submissions = (
        db.query(models.AssignmentSubmission)
        .join(models.Assignment, models.Assignment.id == models.AssignmentSubmission.assignment_id)
        .filter(models.Assignment.course_id == course_id, models.AssignmentSubmission.user_id == student.id)
        .order_by(models.AssignmentSubmission.submitted_at.desc())
        .all()
    )
    best_per_quiz = {}
    for att in attempts:
        if att.quiz_id not in best_per_quiz or att.percentage > best_per_quiz[att.quiz_id]:
            best_per_quiz[att.quiz_id] = att.percentage
    quiz_avg = round(sum(best_per_quiz.values()) / len(best_per_quiz), 1) if best_per_quiz else None
    graded = [s.score / s.assignment.max_score * 100 for s in submissions if s.score is not None and s.assignment.max_score > 0]
    assignment_avg = round(sum(graded) / len(graded), 1) if graded else None
    cert = db.query(models.Certificate).filter(models.Certificate.user_id == student.id, models.Certificate.course_id == course_id).first()
    def attempt_out(a):
        quiz = db.query(models.Quiz).filter(models.Quiz.id == a.quiz_id).first()
        return {"id": a.id, "quiz_id": a.quiz_id, "quiz_title": quiz.title if quiz else "", "user_id": a.user_id, "user_name": student.name, "score": a.score, "max_score": a.max_score, "percentage": a.percentage, "passed": a.passed, "answers": {}, "submitted_at": a.submitted_at}
    def sub_out(s):
        assignment = db.query(models.Assignment).filter(models.Assignment.id == s.assignment_id).first()
        return {"id": s.id, "assignment_id": s.assignment_id, "assignment_title": assignment.title if assignment else "", "user_id": s.user_id, "user_name": student.name, "content": s.content, "attachment_url": s.attachment_url, "submitted_at": s.submitted_at, "score": s.score, "feedback": s.feedback, "graded_at": s.graded_at, "graded_by_id": s.graded_by_id}
    return {
        "course_id": course_id,
        "course_title": course.title,
        "lessons_percent": progress["percent"],
        "completed_lessons": progress["completed_lessons"],
        "total_lessons": progress["total_lessons"],
        "quiz_attempts": [attempt_out(a) for a in attempts],
        "submissions": [sub_out(s) for s in submissions],
        "overall_percent": overall_grade_percent(progress["percent"], quiz_avg, assignment_avg),
        "certificate": certificate_to_out(cert) if cert else None,
        "certificate_eligible": certificate_eligible(db, course_id, student.id),
    }


@router.post("/links", response_model=schemas.ParentLinkOut, status_code=status.HTTP_201_CREATED)
def create_link(
    payload: schemas.ParentLinkCreate,
    parent_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("admin")),
):
    parent = db.query(models.User).filter(models.User.id == parent_id, models.User.role == "parent").first()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent user not found")
    student = db.query(models.User).filter(models.User.email == payload.student_email.lower()).first()
    if not student or student.role != "student":
        raise HTTPException(status_code=404, detail="Student not found")
    existing = db.query(models.ParentLink).filter(
        models.ParentLink.parent_id == parent_id, models.ParentLink.student_id == student.id
    ).first()
    if existing:
        return _link_out(existing)
    link = models.ParentLink(parent_id=parent_id, student_id=student.id, relationship_label=payload.relationship_label)
    db.add(link)
    db.commit()
    db.refresh(link)
    return _link_out(link)


@router.get("/links", response_model=List[schemas.ParentLinkOut])
def list_links(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    q = db.query(models.ParentLink)
    if current_user.role == "parent":
        q = q.filter(models.ParentLink.parent_id == current_user.id)
    elif current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return [_link_out(l) for l in q.order_by(models.ParentLink.created_at.desc()).all()]


@router.delete("/links/{link_id}")
def delete_link(
    link_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("admin")),
):
    link = db.query(models.ParentLink).filter(models.ParentLink.id == link_id).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link not found")
    db.delete(link)
    db.commit()
    return {"ok": True}
