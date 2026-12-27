import csv
import io
import json

from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..utils import utcnow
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
from ..serializers import (
    certificate_eligible,
    certificate_to_out,
    course_progress_data,
    notify_user,
    overall_grade_percent,
)

router = APIRouter(tags=["assessments"])


# -------------------------
# Serializers
# -------------------------
def _question_out(q: models.Question, show_answer: bool) -> dict:
    try:
        options = json.loads(q.options_json or "[]")
    except (ValueError, TypeError):
        options = []
    return {
        "id": q.id,
        "quiz_id": q.quiz_id,
        "prompt": q.prompt,
        "options": options,
        "correct_index": q.correct_index if show_answer else None,
        "points": q.points,
        "order": q.order,
    }


def quiz_to_out(quiz: models.Quiz, db: Session, show_answer: bool = False, with_questions: bool = False) -> dict:
    questions = (
        db.query(models.Question)
        .filter(models.Question.quiz_id == quiz.id)
        .order_by(models.Question.order.asc(), models.Question.id.asc())
        .all()
    )
    data = {
        "id": quiz.id,
        "course_id": quiz.course_id,
        "title": quiz.title,
        "description": quiz.description,
        "passing_score": quiz.passing_score,
        "published": quiz.published,
        "created_at": quiz.created_at,
        "questions_count": len(questions),
        "total_points": sum(q.points for q in questions),
    }
    if with_questions:
        data["questions"] = [_question_out(q, show_answer) for q in questions]
    return data


def attempt_to_out(attempt: models.QuizAttempt, db: Session) -> dict:
    quiz = db.query(models.Quiz).filter(models.Quiz.id == attempt.quiz_id).first()
    user = db.query(models.User).filter(models.User.id == attempt.user_id).first()
    try:
        answers = json.loads(attempt.answers_json or "{}")
    except (ValueError, TypeError):
        answers = {}
    return {
        "id": attempt.id,
        "quiz_id": attempt.quiz_id,
        "quiz_title": quiz.title if quiz else "",
        "user_id": attempt.user_id,
        "user_name": user.name if user else "",
        "score": attempt.score,
        "max_score": attempt.max_score,
        "percentage": attempt.percentage,
        "passed": attempt.passed,
        "answers": answers,
        "submitted_at": attempt.submitted_at,
    }


def assignment_to_out(assignment: models.Assignment) -> dict:
    return {
        "id": assignment.id,
        "course_id": assignment.course_id,
        "title": assignment.title,
        "description": assignment.description,
        "due_at": assignment.due_at,
        "max_score": assignment.max_score,
        "published": assignment.published,
        "created_at": assignment.created_at,
    }


def submission_to_out(sub: models.AssignmentSubmission, db: Session) -> dict:
    assignment = db.query(models.Assignment).filter(models.Assignment.id == sub.assignment_id).first()
    user = db.query(models.User).filter(models.User.id == sub.user_id).first()
    return {
        "id": sub.id,
        "assignment_id": sub.assignment_id,
        "assignment_title": assignment.title if assignment else "",
        "user_id": sub.user_id,
        "user_name": user.name if user else "",
        "content": sub.content,
        "attachment_url": sub.attachment_url,
        "submitted_at": sub.submitted_at,
        "score": sub.score,
        "feedback": sub.feedback,
        "graded_at": sub.graded_at,
        "graded_by_id": sub.graded_by_id,
    }


def _set_questions(db: Session, quiz: models.Quiz, questions: List[schemas.QuestionInput]) -> None:
    db.query(models.Question).filter(models.Question.quiz_id == quiz.id).delete(synchronize_session=False)
    for idx, q in enumerate(questions, start=1):
        if q.correct_index >= len(q.options):
            raise HTTPException(status_code=400, detail=f"Invalid correct_index for question {idx}")
        db.add(
            models.Question(
                quiz_id=quiz.id,
                prompt=q.prompt,
                options_json=json.dumps(q.options),
                correct_index=q.correct_index,
                points=q.points,
                order=q.order or idx,
            )
        )


def _get_quiz_or_404(db: Session, quiz_id: int) -> models.Quiz:
    quiz = db.query(models.Quiz).filter(models.Quiz.id == quiz_id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    return quiz


def _get_assignment_or_404(db: Session, assignment_id: int) -> models.Assignment:
    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    return assignment


# -------------------------
# Quizzes
# -------------------------
@router.get("/api/courses/{course_id}/quizzes", response_model=List[schemas.QuizOut])
def list_quizzes(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    query = db.query(models.Quiz).filter(models.Quiz.course_id == course_id)
    if not is_course_owner(course, current_user):
        query = query.filter(models.Quiz.published == True)  # noqa: E712
    quizzes = query.order_by(models.Quiz.created_at.desc()).all()
    return [quiz_to_out(q, db) for q in quizzes]


@router.post("/api/courses/{course_id}/quizzes", response_model=schemas.QuizDetail, status_code=status.HTTP_201_CREATED)
def create_quiz(
    course_id: int,
    payload: schemas.QuizCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    questions = payload.questions
    quiz = models.Quiz(
        course_id=course.id,
        title=payload.title,
        description=payload.description,
        passing_score=payload.passing_score,
        published=payload.published,
    )
    db.add(quiz)
    db.flush()
    _set_questions(db, quiz, questions)
    db.commit()
    db.refresh(quiz)
    return quiz_to_out(quiz, db, show_answer=True, with_questions=True)


@router.get("/api/quizzes/{quiz_id}", response_model=schemas.QuizDetail)
def get_quiz(
    quiz_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    quiz = _get_quiz_or_404(db, quiz_id)
    course = get_course_or_404(db, quiz.course_id)
    owner = is_course_owner(course, current_user)
    if not quiz.published and not owner:
        raise HTTPException(status_code=404, detail="Quiz not found")
    return quiz_to_out(quiz, db, show_answer=owner, with_questions=True)


@router.put("/api/quizzes/{quiz_id}", response_model=schemas.QuizDetail)
def update_quiz(
    quiz_id: int,
    payload: schemas.QuizUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    quiz = _get_quiz_or_404(db, quiz_id)
    require_course_owner(get_course_or_404(db, quiz.course_id), current_user)
    data = payload.model_dump(exclude_unset=True)
    questions = data.pop("questions", None)
    for key, value in data.items():
        setattr(quiz, key, value)
    if questions is not None:
        _set_questions(db, quiz, questions)
    db.commit()
    db.refresh(quiz)
    return quiz_to_out(quiz, db, show_answer=True, with_questions=True)


@router.delete("/api/quizzes/{quiz_id}")
def delete_quiz(
    quiz_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    quiz = _get_quiz_or_404(db, quiz_id)
    require_course_owner(get_course_or_404(db, quiz.course_id), current_user)
    db.delete(quiz)
    db.commit()
    return {"ok": True}


@router.post("/api/quizzes/{quiz_id}/attempt", response_model=schemas.QuizAttemptOut, status_code=status.HTTP_201_CREATED)
def submit_quiz_attempt(
    quiz_id: int,
    payload: schemas.QuizSubmission,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    quiz = _get_quiz_or_404(db, quiz_id)
    if not quiz.published:
        raise HTTPException(status_code=404, detail="Quiz not found")
    require_enrollment(db, quiz.course_id, current_user)

    questions = (
        db.query(models.Question)
        .filter(models.Question.quiz_id == quiz.id)
        .order_by(models.Question.order.asc(), models.Question.id.asc())
        .all()
    )
    if not questions:
        raise HTTPException(status_code=400, detail="Quiz has no questions")

    score = 0.0
    max_score = 0.0
    clean_answers = {}
    for q in questions:
        max_score += q.points
        selected = payload.answers.get(str(q.id))
        if selected is not None:
            clean_answers[str(q.id)] = selected
            if selected == q.correct_index:
                score += q.points

    percentage = round(score / max_score * 100, 1) if max_score > 0 else 0.0
    attempt = models.QuizAttempt(
        quiz_id=quiz.id,
        user_id=current_user.id,
        score=score,
        max_score=max_score,
        percentage=percentage,
        passed=percentage >= quiz.passing_score,
        answers_json=json.dumps(clean_answers),
        submitted_at=utcnow(),
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return attempt_to_out(attempt, db)


@router.get("/api/quizzes/{quiz_id}/attempts", response_model=List[schemas.QuizAttemptOut])
def list_quiz_attempts(
    quiz_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    quiz = _get_quiz_or_404(db, quiz_id)
    course = get_course_or_404(db, quiz.course_id)
    owner = is_course_owner(course, current_user)
    query = db.query(models.QuizAttempt).filter(models.QuizAttempt.quiz_id == quiz.id)
    if not owner:
        query = query.filter(models.QuizAttempt.user_id == current_user.id)
    attempts = query.order_by(models.QuizAttempt.submitted_at.desc()).all()
    return [attempt_to_out(a, db) for a in attempts]


# -------------------------
# Assignments
# -------------------------
@router.get("/api/courses/{course_id}/assignments", response_model=List[schemas.AssignmentOut])
def list_assignments(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    query = db.query(models.Assignment).filter(models.Assignment.course_id == course_id)
    if not is_course_owner(course, current_user):
        query = query.filter(models.Assignment.published == True)  # noqa: E712
    return [assignment_to_out(a) for a in query.order_by(models.Assignment.created_at.desc()).all()]


@router.post("/api/courses/{course_id}/assignments", response_model=schemas.AssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(
    course_id: int,
    payload: schemas.AssignmentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    course = get_course_or_404(db, course_id)
    require_course_owner(course, current_user)
    assignment = models.Assignment(course_id=course.id, **payload.model_dump())
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment_to_out(assignment)


@router.put("/api/assignments/{assignment_id}", response_model=schemas.AssignmentOut)
def update_assignment(
    assignment_id: int,
    payload: schemas.AssignmentUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    assignment = _get_assignment_or_404(db, assignment_id)
    require_course_owner(get_course_or_404(db, assignment.course_id), current_user)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(assignment, key, value)
    db.commit()
    db.refresh(assignment)
    return assignment_to_out(assignment)


@router.delete("/api/assignments/{assignment_id}")
def delete_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    assignment = _get_assignment_or_404(db, assignment_id)
    require_course_owner(get_course_or_404(db, assignment.course_id), current_user)
    db.delete(assignment)
    db.commit()
    return {"ok": True}


@router.post("/api/assignments/{assignment_id}/submissions", response_model=schemas.SubmissionOut)
def submit_assignment(
    assignment_id: int,
    payload: schemas.SubmissionCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    assignment = _get_assignment_or_404(db, assignment_id)
    if not assignment.published:
        raise HTTPException(status_code=404, detail="Assignment not found")
    require_enrollment(db, assignment.course_id, current_user)

    submission = (
        db.query(models.AssignmentSubmission)
        .filter(
            models.AssignmentSubmission.assignment_id == assignment_id,
            models.AssignmentSubmission.user_id == current_user.id,
        )
        .first()
    )
    if submission and submission.score is not None:
        raise HTTPException(status_code=400, detail="Assignment already graded; cannot resubmit")
    if not submission:
        submission = models.AssignmentSubmission(
            assignment_id=assignment_id, user_id=current_user.id
        )
        db.add(submission)
    submission.content = payload.content
    submission.attachment_url = payload.attachment_url
    submission.submitted_at = utcnow()
    db.flush()
    course = db.query(models.Course).filter(models.Course.id == assignment.course_id).first()
    if course and course.instructor_id != current_user.id:
        notify_user(db, user_id=course.instructor_id, title=f"New submission: {assignment.title}", message=f"{current_user.name} submitted an assignment.", type="assignment", link=f"course:{assignment.course_id}:assignments")
    db.commit()
    db.refresh(submission)
    return submission_to_out(submission, db)


@router.get("/api/assignments/{assignment_id}/submissions/mine", response_model=schemas.SubmissionOut)
def my_submission(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    submission = (
        db.query(models.AssignmentSubmission)
        .filter(
            models.AssignmentSubmission.assignment_id == assignment_id,
            models.AssignmentSubmission.user_id == current_user.id,
        )
        .first()
    )
    if not submission:
        raise HTTPException(status_code=404, detail="No submission yet")
    return submission_to_out(submission, db)


@router.get("/api/assignments/{assignment_id}/submissions", response_model=List[schemas.SubmissionOut])
def list_submissions(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    assignment = _get_assignment_or_404(db, assignment_id)
    require_course_owner(get_course_or_404(db, assignment.course_id), current_user)
    submissions = (
        db.query(models.AssignmentSubmission)
        .filter(models.AssignmentSubmission.assignment_id == assignment_id)
        .order_by(models.AssignmentSubmission.submitted_at.desc())
        .all()
    )
    return [submission_to_out(s, db) for s in submissions]


@router.post("/api/submissions/{submission_id}/grade", response_model=schemas.SubmissionOut)
def grade_submission(
    submission_id: int,
    payload: schemas.GradeSubmission,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("instructor", "admin")),
):
    submission = (
        db.query(models.AssignmentSubmission)
        .filter(models.AssignmentSubmission.id == submission_id)
        .first()
    )
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")
    assignment = _get_assignment_or_404(db, submission.assignment_id)
    require_course_owner(get_course_or_404(db, assignment.course_id), current_user)
    if payload.score > assignment.max_score:
        raise HTTPException(status_code=400, detail=f"Score cannot exceed {assignment.max_score}")
    submission.score = payload.score
    submission.feedback = payload.feedback
    submission.graded_at = utcnow()
    submission.graded_by_id = current_user.id
    notify_user(
        db,
        user_id=submission.user_id,
        title=f"Assignment graded: {assignment.title}",
        message=f"You scored {payload.score}/{assignment.max_score}.",
        type="grade",
        link=f"course:{assignment.course_id}:assignments",
    )
    db.commit()
    db.refresh(submission)
    return submission_to_out(submission, db)


# -------------------------
# Gradebook
# -------------------------
@router.get("/api/courses/{course_id}/gradebook", response_model=Union[schemas.CourseGradebookOut, schemas.StudentGradebookOut])
def course_gradebook(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    if is_course_owner(course, current_user):
        enrollments = (
            db.query(models.Enrollment).filter(models.Enrollment.course_id == course_id).all()
        )
        quiz_ids = [
            q.id for q in db.query(models.Quiz.id).filter(models.Quiz.course_id == course_id).all()
        ]
        assignment_ids = [
            a.id for a in db.query(models.Assignment.id).filter(models.Assignment.course_id == course_id).all()
        ]
        rows = []
        for enrollment in enrollments:
            user = enrollment.user
            progress = course_progress_data(db, course_id, user.id)
            quiz_avg = None
            if quiz_ids:
                best_per_quiz = {}
                for att in (
                    db.query(models.QuizAttempt)
                    .filter(
                        models.QuizAttempt.user_id == user.id,
                        models.QuizAttempt.quiz_id.in_(quiz_ids),
                    )
                    .all()
                ):
                    if att.quiz_id not in best_per_quiz or att.percentage > best_per_quiz[att.quiz_id]:
                        best_per_quiz[att.quiz_id] = att.percentage
                if best_per_quiz:
                    quiz_avg = round(sum(best_per_quiz.values()) / len(best_per_quiz), 1)
            assignment_avg = None
            if assignment_ids:
                scores = [
                    s.score / s.assignment.max_score * 100
                    for s in (
                        db.query(models.AssignmentSubmission)
                        .filter(
                            models.AssignmentSubmission.user_id == user.id,
                            models.AssignmentSubmission.assignment_id.in_(assignment_ids),
                            models.AssignmentSubmission.score.isnot(None),
                        )
                        .all()
                    )
                    if s.assignment and s.assignment.max_score > 0
                ]
                if scores:
                    assignment_avg = round(sum(scores) / len(scores), 1)
            cert = (
                db.query(models.Certificate)
                .filter(models.Certificate.user_id == user.id, models.Certificate.course_id == course_id)
                .first()
            )
            rows.append(
                {
                    "user_id": user.id,
                    "user_name": user.name,
                    "email": user.email,
                    "lessons_percent": progress["percent"],
                    "quiz_average": quiz_avg,
                    "assignment_average": assignment_avg,
                    "overall_percent": overall_grade_percent(progress["percent"], quiz_avg, assignment_avg),
                    "certificate_issued": cert is not None,
                }
            )
        rows.sort(key=lambda r: (-r["overall_percent"], r["user_name"].lower()))
        return {"course_id": course_id, "course_title": course.title, "rows": rows}

    require_course_access(db, course, current_user)
    progress = course_progress_data(db, course_id, current_user.id)
    attempts = (
        db.query(models.QuizAttempt)
        .join(models.Quiz, models.Quiz.id == models.QuizAttempt.quiz_id)
        .filter(models.Quiz.course_id == course_id, models.QuizAttempt.user_id == current_user.id)
        .order_by(models.QuizAttempt.submitted_at.desc())
        .all()
    )
    submissions = (
        db.query(models.AssignmentSubmission)
        .join(models.Assignment, models.Assignment.id == models.AssignmentSubmission.assignment_id)
        .filter(
            models.Assignment.course_id == course_id,
            models.AssignmentSubmission.user_id == current_user.id,
        )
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
    cert = (
        db.query(models.Certificate)
        .filter(models.Certificate.user_id == current_user.id, models.Certificate.course_id == course_id)
        .first()
    )
    return {
        "course_id": course_id,
        "course_title": course.title,
        "lessons_percent": progress["percent"],
        "completed_lessons": progress["completed_lessons"],
        "total_lessons": progress["total_lessons"],
        "quiz_attempts": [attempt_to_out(a, db) for a in attempts],
        "submissions": [submission_to_out(s, db) for s in submissions],
        "overall_percent": overall_grade_percent(progress["percent"], quiz_avg, assignment_avg),
        "certificate": certificate_to_out(cert) if cert else None,
        "certificate_eligible": certificate_eligible(db, course_id, current_user.id),
    }

@router.get("/api/courses/{course_id}/gradebook.csv")
def course_gradebook_csv(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    course = get_course_or_404(db, course_id)
    if not is_course_owner(course, current_user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    enrollments = db.query(models.Enrollment).filter(models.Enrollment.course_id == course_id).all()
    quiz_ids = [q.id for q in db.query(models.Quiz.id).filter(models.Quiz.course_id == course_id).all()]
    assignment_ids = [a.id for a in db.query(models.Assignment.id).filter(models.Assignment.course_id == course_id).all()]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["user_id", "user_name", "email", "lessons_percent", "quiz_average", "assignment_average", "overall_percent", "certificate_issued"])
    for enrollment in enrollments:
        user = enrollment.user
        progress = course_progress_data(db, course_id, user.id)
        quiz_avg = None
        if quiz_ids:
            best_per_quiz = {}
            for att in db.query(models.QuizAttempt).filter(models.QuizAttempt.user_id == user.id, models.QuizAttempt.quiz_id.in_(quiz_ids)).all():
                if att.quiz_id not in best_per_quiz or att.percentage > best_per_quiz[att.quiz_id]:
                    best_per_quiz[att.quiz_id] = att.percentage
            if best_per_quiz:
                quiz_avg = round(sum(best_per_quiz.values()) / len(best_per_quiz), 1)
        assignment_avg = None
        if assignment_ids:
            scores = [s.score / s.assignment.max_score * 100 for s in db.query(models.AssignmentSubmission).filter(models.AssignmentSubmission.user_id == user.id, models.AssignmentSubmission.assignment_id.in_(assignment_ids), models.AssignmentSubmission.score.isnot(None)).all() if s.assignment and s.assignment.max_score > 0]
            if scores:
                assignment_avg = round(sum(scores) / len(scores), 1)
        cert = db.query(models.Certificate).filter(models.Certificate.user_id == user.id, models.Certificate.course_id == course_id).first()
        overall = overall_grade_percent(progress["percent"], quiz_avg, assignment_avg)
        writer.writerow([user.id, user.name, user.email, progress["percent"], quiz_avg if quiz_avg is not None else "", assignment_avg if assignment_avg is not None else "", overall, "yes" if cert else "no"])
    buf.seek(0)
    safe_name = "".join(ch for ch in course.title if ch.isalnum() or ch in (" ", "-", "_")).strip().replace(" ", "_")[:40] or "course"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=gradebook_{course_id}_{safe_name}.csv"})
