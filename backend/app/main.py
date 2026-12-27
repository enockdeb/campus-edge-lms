import json
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from sqlalchemy import inspect, text

from .utils import utcnow
from .database import Base, engine, SessionLocal
from . import models
from .seed import seed_sample_courses
from .auth import hash_password
from .routers import auth, courses, enrollments, dashboard, assessments, engagement, certificates, admin, calendar, notifications, parents, messages, settings, uploads

APP_ENV = os.getenv("APP_ENV", "development")
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
FRONTEND_PATH = Path(os.getenv("FRONTEND_PATH", str(Path(__file__).resolve().parents[2] / "frontend" / "index.html")))


def ensure_schema():
    """Create tables and add columns introduced in newer versions to existing SQLite databases."""
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    if inspector.has_table("users"):
        columns = {col["name"] for col in inspector.get_columns("users")}
        stmts = []
        if "is_active" not in columns:
            stmts.append("ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1")
        if "mfa_enabled" not in columns:
            stmts.append("ALTER TABLE users ADD COLUMN mfa_enabled BOOLEAN NOT NULL DEFAULT 0")
        if "mfa_secret" not in columns:
            stmts.append("ALTER TABLE users ADD COLUMN mfa_secret VARCHAR(64) NOT NULL DEFAULT ''")
        if stmts:
            with engine.begin() as conn:
                for stmt in stmts:
                    conn.execute(text(stmt))


def seed_demo_data():
    """Seed demo accounts, courses, and sample LMS activity if the DB is empty."""
    db = SessionLocal()
    try:
        if db.query(models.User).count() > 0:
            return

        admin = models.User(
            name="Admin User",
            email="admin@campusedge.com",
            hashed_password=hash_password("admin123"),
            role="admin",
            bio="Platform administrator.",
        )
        instructor = models.User(
            name="Dr. Jane Smith",
            email="instructor@campusedge.com",
            hashed_password=hash_password("instructor123"),
            role="instructor",
            bio="Computer science instructor with 10+ years of teaching experience.",
        )
        student = models.User(
            name="Alex Student",
            email="student@campusedge.com",
            hashed_password=hash_password("student123"),
            role="student",
            bio="Eager learner.",
        )
        db.add_all([admin, instructor, student])
        db.commit()
        db.refresh(instructor)
        db.refresh(student)

        course1 = models.Course(
            title="Introduction to Python Programming",
            description="Learn Python from scratch. This course covers variables, data types, control flow, functions, and basic problem solving with hands-on examples.",
            category="Programming",
            level="Beginner",
            thumbnail_url="https://images.unsplash.com/photo-1526379095098-d400fd0bf935?w=800&q=80",
            published=True,
            instructor_id=instructor.id,
        )
        course2 = models.Course(
            title="Web Development Fundamentals",
            description="Build modern websites using HTML, CSS, and JavaScript. Understand how the web works and create responsive, accessible pages.",
            category="Web Development",
            level="Beginner",
            thumbnail_url="https://images.unsplash.com/photo-1461749280684-dccba630e2f6?w=800&q=80",
            published=True,
            instructor_id=instructor.id,
        )
        course3 = models.Course(
            title="Data Structures & Algorithms",
            description="A practical introduction to core data structures and algorithms used in software engineering and technical interviews.",
            category="Computer Science",
            level="Intermediate",
            thumbnail_url="https://images.unsplash.com/photo-1515879218367-8466d910aaa4?w=800&q=80",
            published=True,
            instructor_id=instructor.id,
        )
        db.add_all([course1, course2, course3])
        db.commit()
        for c in (course1, course2, course3):
            db.refresh(c)

        lessons = [
            models.Lesson(course_id=course1.id, title="Welcome & Setup", order=1, duration_minutes=10,
                          content="In this lesson you'll install Python, set up your editor, and run your first program.\n\nGoals:\n- Install Python 3\n- Configure VS Code\n- Run 'Hello, World!'\n\nTry it:\nprint(\"Hello, Campus Edge!\")"),
            models.Lesson(course_id=course1.id, title="Variables and Data Types", order=2, duration_minutes=20,
                          content="Learn about numbers, strings, booleans, and how to store values in variables.\n\nExample:\nname = \"Alex\"\nage = 20\nis_student = True\nprint(name, age, is_student)"),
            models.Lesson(course_id=course1.id, title="Control Flow", order=3, duration_minutes=25,
                          content="Use if/elif/else and loops to control your program.\n\nExample:\nfor i in range(5):\n    print(i)\n\nPractice writing a program that checks if a number is even or odd."),
            models.Lesson(course_id=course1.id, title="Functions", order=4, duration_minutes=25,
                          content="Functions help you organize and reuse code.\n\nExample:\ndef greet(name):\n    return f\"Hello, {name}!\"\n\nprint(greet(\"Campus Edge\"))"),

            models.Lesson(course_id=course2.id, title="How the Web Works", order=1, duration_minutes=15,
                          content="Understand clients, servers, HTTP, and what happens when you open a website.\n\nKey concepts: DNS, HTTP requests, responses, browsers, and servers."),
            models.Lesson(course_id=course2.id, title="HTML Basics", order=2, duration_minutes=30,
                          content="Learn the structure of a web page with HTML tags.\n\nTopics: headings, paragraphs, links, images, lists, and semantic elements."),
            models.Lesson(course_id=course2.id, title="CSS Fundamentals", order=3, duration_minutes=30,
                          content="Style your pages with CSS.\n\nTopics: selectors, colors, the box model, flexbox, and responsive design basics."),
            models.Lesson(course_id=course2.id, title="JavaScript Basics", order=4, duration_minutes=35,
                          content="Add interactivity with JavaScript.\n\nTopics: variables, functions, DOM selection, events, and simple dynamic behavior."),

            models.Lesson(course_id=course3.id, title="Big O Notation", order=1, duration_minutes=20,
                          content="Learn how to measure algorithm efficiency using time and space complexity.\n\nCommon complexities: O(1), O(log n), O(n), O(n log n), O(n^2)."),
            models.Lesson(course_id=course3.id, title="Arrays and Linked Lists", order=2, duration_minutes=30,
                          content="Compare arrays and linked lists, their operations, and trade-offs.\n\nFocus: indexing, insertion, deletion, and memory layout."),
            models.Lesson(course_id=course3.id, title="Stacks and Queues", order=3, duration_minutes=25,
                          content="Understand LIFO and FIFO data structures and where they are used.\n\nExamples: undo systems, task scheduling, BFS."),
        ]
        db.add_all(lessons)
        db.flush()

        enrollment = models.Enrollment(user_id=student.id, course_id=course1.id)
        db.add(enrollment)
        db.add_all([
            models.LessonProgress(user_id=student.id, lesson_id=lessons[0].id, completed=True, completed_at=utcnow()),
            models.LessonProgress(user_id=student.id, lesson_id=lessons[1].id, completed=True, completed_at=utcnow()),
        ])

        # Announcements
        db.add_all([
            models.Announcement(
                course_id=course1.id, author_id=instructor.id, title="Welcome to Introduction to Python!",
                body="Welcome everyone! Office hours are Thursdays 3-4 PM. Please introduce yourself in the discussions.",
                pinned=True,
            ),
            models.Announcement(
                course_id=course1.id, author_id=instructor.id, title="Quiz 1 is now open",
                body="The Python basics quiz is live. Aim for at least 60% to pass and progress toward your certificate.",
                pinned=False,
            ),
        ])

        # Discussions
        intro_thread = models.Discussion(
            course_id=course1.id, author_id=instructor.id,
            title="Introduce yourself & ask questions here",
            body="What are you hoping to build with Python? Post your questions about the lessons in this thread.",
        )
        db.add(intro_thread)
        db.flush()
        db.add(models.DiscussionReply(
            discussion_id=intro_thread.id, author_id=student.id,
            body="Hi! I'm Alex, looking to automate some campus workflows. Excited to start!",
        ))

        # Quiz with questions
        quiz = models.Quiz(
            course_id=course1.id, title="Python Basics Quiz",
            description="Check your understanding of variables, types, and control flow.",
            passing_score=60.0, published=True,
        )
        db.add(quiz)
        db.flush()
        db.add_all([
            models.Question(
                quiz_id=quiz.id, order=1, points=1,
                prompt="Which keyword defines a function in Python?",
                options_json=json.dumps(["func", "def", "function", "define"]),
                correct_index=1,
            ),
            models.Question(
                quiz_id=quiz.id, order=2, points=1,
                prompt="What is the type of the value True in Python?",
                options_json=json.dumps(["int", "str", "bool", "float"]),
                correct_index=2,
            ),
            models.Question(
                quiz_id=quiz.id, order=3, points=2,
                prompt="What does range(5) produce in a for loop?",
                options_json=json.dumps(["1 through 5", "0 through 4", "0 through 5", "5 elements starting at 1"]),
                correct_index=1,
            ),
        ])

        # Assignment
        assignment = models.Assignment(
            course_id=course1.id, title="Build a Personal Greeting Program",
            description="Write a Python script that asks for your name and prints a personalized greeting with today's day count.",
            due_at=utcnow() + timedelta(days=14),
            max_score=100.0, published=True,
        )
        db.add(assignment)

        # Sample review
        db.add(models.Review(
            course_id=course1.id, user_id=student.id, rating=5,
            comment="Clear lessons and great examples. The quiz really helped me check my understanding.",
        ))

        # Sample parent/guardian + link
        parent = models.User(
            name="Pat Parent",
            email="parent@campusedge.com",
            hashed_password=hash_password("parent123"),
            role="parent",
            bio="Parent/guardian account.",
        )
        db.add(parent)
        db.flush()
        db.add(models.ParentLink(parent_id=parent.id, student_id=student.id, relationship_label="guardian"))

        # Sample calendar events
        db.add_all([
            models.CourseEvent(
                course_id=course1.id, title="Live Q&A Session", description="Bring your Python questions.",
                event_type="live", starts_at=utcnow() + timedelta(days=2), ends_at=utcnow() + timedelta(days=2, hours=1),
                location="Online", meeting_url="https://meet.example.com/python-qa", created_by_id=instructor.id,
            ),
            models.CourseEvent(
                course_id=course1.id, title="Assignment 1 Due", description="Submit your greeting program.",
                event_type="deadline", starts_at=utcnow() + timedelta(days=14), created_by_id=instructor.id,
            ),
        ])

        # Sample notification
        db.add(models.Notification(
            user_id=student.id, title="Welcome to Campus Edge", message="Check your calendar for upcoming sessions.",
            type="info", link="course:1:announcements",
        ))

        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_schema()
    seed_demo_data()
    db = SessionLocal()
    try:
        seed_sample_courses(db)
    finally:
        db.close()
    yield


app = FastAPI(title="Campus Edge LMS API", version="4.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials="*" not in ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/api/", "/docs", "/openapi.json", "/redoc", "/health", "/info")):
        response.headers.setdefault("Cache-Control", "no-store, no-cache, must-revalidate")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if APP_ENV.lower() == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response

app.include_router(auth.router)
app.include_router(courses.router)
app.include_router(enrollments.router)
app.include_router(dashboard.router)
app.include_router(assessments.router)
app.include_router(engagement.router)
app.include_router(certificates.router)
app.include_router(admin.router)
app.include_router(calendar.router)
app.include_router(notifications.router)
app.include_router(parents.router)
app.include_router(messages.router)
app.include_router(settings.router)
app.include_router(uploads.router)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/info")
def app_info():
    return {
        "name": "Campus Edge LMS",
        "version": "4.0.0",
        "status": "running",
        "environment": APP_ENV,
        "message": "ok",
    }


@app.get("/info")
def app_info_legacy():
    return app_info()


@app.get("/", response_class=HTMLResponse)
def home():
    from fastapi.responses import Response
    if FRONTEND_PATH.exists():
        content = FRONTEND_PATH.read_text(encoding="utf-8")
    else:
        content = "<h1>Campus Edge LMS</h1><p>Frontend not found. API is running.</p>"
    return Response(
        content=content,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache", "Expires": "0"},
    )
