"""Idempotent sample catalog seeding for fresh or emptied databases."""
import json
from datetime import timedelta

from sqlalchemy.orm import Session

from . import models
from .utils import utcnow


def seed_sample_courses(db: Session, *, force: bool = False) -> int:
    """Seed three realistic courses when the catalog is empty (or force=True).

    Returns the number of courses created.
    """
    if not force and db.query(models.Course).count() > 0:
        return 0

    owner = (
        db.query(models.User)
        .filter(models.User.role == "instructor", models.User.is_active == True)  # noqa: E712
        .first()
    )
    if not owner:
        owner = (
            db.query(models.User)
            .filter(models.User.role == "admin", models.User.is_active == True)  # noqa: E712
            .first()
        )
    if not owner:
        return 0

    existing_titles = {t for (t,) in db.query(models.Course.title).all()}
    specs = [
        {
            "title": "Introduction to Python Programming",
            "description": "Learn Python from scratch. This course covers variables, data types, control flow, functions, and basic problem solving with hands-on examples.",
            "category": "Programming",
            "level": "Beginner",
            "thumbnail_url": "https://images.unsplash.com/photo-1526379095098-d400fd0bf935?w=800&q=80",
            "lessons": [
                ("Welcome & Setup", 10, "Install Python 3, configure your editor, and run your first program.\n\nTry it:\nprint(\"Hello, Campus Edge!\")"),
                ("Variables and Data Types", 20, "Learn about numbers, strings, booleans, and how to store values in variables."),
                ("Control Flow", 25, "Use if/elif/else and loops to control your program."),
                ("Functions", 25, "Organize and reuse code with functions."),
            ],
        },
        {
            "title": "Web Development Fundamentals",
            "description": "Build modern websites using HTML, CSS, and JavaScript. Understand how the web works and create responsive, accessible pages.",
            "category": "Web Development",
            "level": "Beginner",
            "thumbnail_url": "https://images.unsplash.com/photo-1461749280684-dccba630e2f6?w=800&q=80",
            "lessons": [
                ("How the Web Works", 15, "Understand clients, servers, HTTP, DNS, and browsers."),
                ("HTML Basics", 30, "Learn the structure of a web page with semantic HTML tags."),
                ("CSS Fundamentals", 30, "Style pages with selectors, the box model, flexbox, and responsive design."),
                ("JavaScript Basics", 35, "Add interactivity with variables, functions, DOM selection, and events."),
            ],
        },
        {
            "title": "Data Structures & Algorithms",
            "description": "A practical introduction to core data structures and algorithms used in software engineering and technical interviews.",
            "category": "Computer Science",
            "level": "Intermediate",
            "thumbnail_url": "https://images.unsplash.com/photo-1515879218367-8466d910aaa4?w=800&q=80",
            "lessons": [
                ("Big O Notation", 20, "Measure time and space complexity: O(1), O(log n), O(n), O(n log n), O(n^2)."),
                ("Arrays and Linked Lists", 30, "Compare arrays and linked lists, their operations, and trade-offs."),
                ("Stacks and Queues", 25, "Understand LIFO and FIFO data structures and where they are used."),
            ],
        },
    ]

    created = []
    for spec in specs:
        if spec["title"] in existing_titles:
            continue
        course = models.Course(
            title=spec["title"],
            description=spec["description"],
            category=spec["category"],
            level=spec["level"],
            thumbnail_url=spec["thumbnail_url"],
            published=True,
            instructor_id=owner.id,
        )
        db.add(course)
        db.flush()
        for idx, (title, minutes, content) in enumerate(spec["lessons"], start=1):
            db.add(models.Lesson(
                course_id=course.id, title=title, order=idx,
                duration_minutes=minutes, content=content,
            ))
        if spec["title"].startswith("Introduction to Python"):
            db.add(models.Announcement(
                course_id=course.id, author_id=owner.id,
                title="Welcome to Introduction to Python!",
                body="Welcome everyone! Office hours are Thursdays 3-4 PM. Please introduce yourself in the discussions.",
                pinned=True,
            ))
            quiz = models.Quiz(
                course_id=course.id, title="Python Basics Quiz",
                description="Check your understanding of variables, types, and control flow.",
                passing_score=60.0, published=True,
            )
            db.add(quiz)
            db.flush()
            db.add_all([
                models.Question(quiz_id=quiz.id, order=1, points=1, prompt="Which keyword defines a function in Python?",
                                options_json=json.dumps(["func", "def", "function", "define"]), correct_index=1),
                models.Question(quiz_id=quiz.id, order=2, points=1, prompt="What is the type of the value True in Python?",
                                options_json=json.dumps(["int", "str", "bool", "float"]), correct_index=2),
                models.Question(quiz_id=quiz.id, order=3, points=2, prompt="What does range(5) produce in a for loop?",
                                options_json=json.dumps(["1 through 5", "0 through 4", "0 through 5", "5 elements starting at 1"]), correct_index=1),
            ])
            db.add(models.Assignment(
                course_id=course.id, title="Build a Personal Greeting Program",
                description="Write a Python script that asks for your name and prints a personalized greeting.",
                due_at=utcnow() + timedelta(days=14), max_score=100.0, published=True,
            ))
            db.add(models.CourseEvent(
                course_id=course.id, title="Live Q&A Session", description="Bring your Python questions.",
                event_type="live", starts_at=utcnow() + timedelta(days=2),
                ends_at=utcnow() + timedelta(days=2, hours=1),
                location="Online", meeting_url="https://meet.example.com/python-qa", created_by_id=owner.id,
            ))
        created.append(spec["title"])
    db.commit()
    return len(created)
