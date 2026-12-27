from conftest import auth_headers


def test_catalog_filters_and_detail(client):
    res = client.get("/api/courses")
    assert res.status_code == 200
    courses = res.json()
    assert len(courses) == 3
    python_course = next(c for c in courses if "Python" in c["title"])
    assert python_course["rating"] == 5.0
    assert python_course["review_count"] == 1
    assert python_course["quiz_count"] == 1
    assert python_course["assignment_count"] == 1
    assert python_course["total_duration_minutes"] == 80

    filtered = client.get("/api/courses", params={"q": "python", "level": "Beginner"}).json()
    assert len(filtered) == 1
    assert filtered[0]["id"] == python_course["id"]

    detail = client.get(f"/api/courses/{python_course['id']}").json()
    assert len(detail["lessons"]) == 4
    assert [l["order"] for l in detail["lessons"]] == [1, 2, 3, 4]


def test_course_and_lesson_crud_permissions(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")
    admin = auth_headers(client, "admin@campusedge.com", "admin123")

    payload = {"title": "Testing FastAPI", "description": "Hands-on API testing", "category": "Backend", "level": "Intermediate"}
    assert client.post("/api/courses", headers=student, json=payload).status_code == 403

    created = client.post("/api/courses", headers=instructor, json=payload)
    assert created.status_code == 201
    course_id = created.json()["id"]

    assert client.put(f"/api/courses/{course_id}", headers=student, json={"title": "Hacked"}).status_code == 403
    updated = client.put(f"/api/courses/{course_id}", headers=instructor, json={"published": False})
    assert updated.status_code == 200
    assert updated.json()["published"] is False
    assert all(c["id"] != course_id for c in client.get("/api/courses").json())
    assert any(c["id"] == course_id for c in client.get("/api/courses/mine", headers=instructor).json())

    lesson = client.post(
        f"/api/courses/{course_id}/lessons",
        headers=instructor,
        json={"title": "Lesson 1", "content": "Hello", "order": 1, "duration_minutes": 15},
    )
    assert lesson.status_code == 201
    lesson_id = lesson.json()["id"]
    assert client.put(
        f"/api/courses/{course_id}/lessons/{lesson_id}", headers=student, json={"title": "Nope"}
    ).status_code == 403
    assert client.put(
        f"/api/courses/{course_id}/lessons/{lesson_id}", headers=instructor, json={"title": "Updated lesson"}
    ).status_code == 200
    assert client.delete(f"/api/courses/{course_id}/lessons/{lesson_id}", headers=admin).status_code == 200
    assert client.delete(f"/api/courses/{course_id}", headers=admin).status_code == 200


def test_enrollment_and_progress(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    courses = client.get("/api/courses").json()
    web = next(c for c in courses if "Web" in c["title"])
    course_id = web["id"]

    assert client.get(f"/api/enrollments/{course_id}/status", headers=student).json() == {"enrolled": False}
    assert client.post(
        f"/api/enrollments/{course_id}/lessons/1/progress", headers=student, json={"completed": True}
    ).status_code == 403

    enrolled = client.post(f"/api/enrollments/{course_id}", headers=student)
    assert enrolled.status_code == 200
    assert client.post(f"/api/enrollments/{course_id}", headers=student).status_code == 200  # idempotent
    assert client.get(f"/api/enrollments/{course_id}/status", headers=student).json() == {"enrolled": True}
    assert len(client.get("/api/enrollments/me", headers=student).json()) == 2

    lessons = client.get(f"/api/courses/{course_id}").json()["lessons"]
    first_id = lessons[0]["id"]
    progress = client.post(
        f"/api/enrollments/{course_id}/lessons/{first_id}/progress",
        headers=student,
        json={"completed": True},
    )
    assert progress.status_code == 200
    assert progress.json()["completed"] is True

    summary = client.get(f"/api/enrollments/{course_id}/progress", headers=student).json()
    assert summary["completed_lessons"] == 1
    assert summary["total_lessons"] == 4
    assert summary["percent"] == 25.0

    assert client.delete(f"/api/enrollments/{course_id}", headers=student).status_code == 200
    assert client.get(f"/api/enrollments/{course_id}/progress", headers=student).json()["completed_lessons"] == 0
