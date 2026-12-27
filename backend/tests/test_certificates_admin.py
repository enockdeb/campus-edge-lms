from conftest import auth_headers


def _python_course(client):
    return next(c for c in client.get("/api/courses").json() if "Python" in c["title"])


def test_certificate_eligibility_issue_and_verify(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    course = _python_course(client)
    course_id = course["id"]
    quiz_id = client.get(f"/api/courses/{course_id}/quizzes", headers=student).json()[0]["id"]
    questions = client.get(f"/api/quizzes/{quiz_id}", headers=student).json()["questions"]
    # Student completed 2/4 lessons in seed; cannot claim yet
    assert client.post(f"/api/certificates/{course_id}", headers=student).status_code == 400

    lessons = client.get(f"/api/courses/{course_id}").json()["lessons"]
    for lesson in lessons:
        client.post(
            f"/api/enrollments/{course_id}/lessons/{lesson['id']}/progress",
            headers=student,
            json={"completed": True},
        )
    # Lessons complete but quiz not passed yet
    assert client.post(f"/api/certificates/{course_id}", headers=student).status_code == 400

    answers = {str(q["id"]): q["correct_index"] for q in questions}
    # Need owner view for correct_index
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")
    answers = {
        str(q["id"]): q["correct_index"]
        for q in client.get(f"/api/quizzes/{quiz_id}", headers=instructor).json()["questions"]
    }
    attempt = client.post(f"/api/quizzes/{quiz_id}/attempt", headers=student, json={"answers": answers})
    assert attempt.json()["passed"] is True

    cert = client.post(f"/api/certificates/{course_id}", headers=student)
    assert cert.status_code == 200
    code = cert.json()["code"]
    assert code.startswith("CE-")
    # Idempotent
    assert client.post(f"/api/certificates/{course_id}", headers=student).json()["code"] == code

    mine = client.get("/api/certificates", headers=student).json()
    assert len(mine) == 1
    assert mine[0]["course_title"] == course["title"]
    verified = client.get(f"/api/certificates/verify/{code}").json()
    assert verified["valid"] is True
    assert verified["certificate"]["user_name"] == "Alex Student"
    assert client.get("/api/certificates/verify/CE-DOESNOTEXIST").json()["valid"] is False


def test_admin_analytics_and_user_management(client):
    admin = auth_headers(client, "admin@campusedge.com", "admin123")
    student = auth_headers(client, "student@campusedge.com", "student123")
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")

    assert client.get("/api/admin/analytics", headers=student).status_code == 403
    assert client.get("/api/admin/users", headers=instructor).status_code == 403

    dashboard = client.get("/api/dashboard", headers=admin).json()
    assert dashboard["courses_taught"] == 3
    assert dashboard["total_students"] == 1

    analytics = client.get("/api/admin/analytics", headers=admin).json()
    assert analytics["total_users"] == 4
    assert analytics["total_courses"] == 3
    assert analytics["published_courses"] == 3
    assert analytics["total_enrollments"] == 1
    assert analytics["total_quizzes"] == 1
    assert analytics["total_assignments"] == 1
    assert analytics["average_course_rating"] == 5.0
    assert analytics["enrollments_by_category"]

    users = client.get("/api/admin/users", headers=admin, params={"role": "student"}).json()
    assert len(users) == 1
    user_id = users[0]["id"]
    changed = client.patch(
        f"/api/admin/users/{user_id}", headers=admin, json={"role": "instructor"}
    )
    assert changed.status_code == 200
    assert changed.json()["role"] == "instructor"

    all_courses = client.get("/api/admin/courses", headers=admin).json()
    assert len(all_courses) == 3

    # Promoting the only student reduces the student count to zero
    dashboard = client.get("/api/dashboard", headers=admin).json()
    assert dashboard["total_students"] == 0
