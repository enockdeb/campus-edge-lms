from conftest import auth_headers


def _python_course(client):
    return next(c for c in client.get("/api/courses").json() if "Python" in c["title"])


def test_quiz_taking_and_gradebook(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")
    course = _python_course(client)
    course_id = course["id"]

    quizzes = client.get(f"/api/courses/{course_id}/quizzes", headers=student).json()
    assert len(quizzes) == 1
    quiz_id = quizzes[0]["id"]

    detail = client.get(f"/api/quizzes/{quiz_id}", headers=student).json()
    assert len(detail["questions"]) == 3
    assert all(q["correct_index"] is None for q in detail["questions"])
    owner_detail = client.get(f"/api/quizzes/{quiz_id}", headers=instructor).json()
    assert all(q["correct_index"] is not None for q in owner_detail["questions"])

    # Wrong answers -> fail
    wrong = {str(q["id"]): 0 for q in owner_detail["questions"]}
    attempt = client.post(f"/api/quizzes/{quiz_id}/attempt", headers=student, json={"answers": wrong})
    assert attempt.status_code == 201
    assert attempt.json()["passed"] is False

    # Correct answers -> 4/4 = 100%
    correct = {str(q["id"]): q["correct_index"] for q in owner_detail["questions"]}
    attempt2 = client.post(f"/api/quizzes/{quiz_id}/attempt", headers=student, json={"answers": correct})
    assert attempt2.status_code == 201
    assert attempt2.json()["score"] == 4
    assert attempt2.json()["max_score"] == 4
    assert attempt2.json()["percentage"] == 100.0
    assert attempt2.json()["passed"] is True

    attempts = client.get(f"/api/quizzes/{quiz_id}/attempts", headers=student).json()
    assert len(attempts) == 2

    gb = client.get(f"/api/courses/{course_id}/gradebook", headers=student).json()
    assert gb["quiz_attempts"]
    assert gb["overall_percent"] > 0

    owner_gb = client.get(f"/api/courses/{course_id}/gradebook", headers=instructor).json()
    assert len(owner_gb["rows"]) == 1
    assert owner_gb["rows"][0]["user_name"] == "Alex Student"


def test_quiz_authoring_and_assignment_grading(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")
    course_id = _python_course(client)["id"]

    quiz_payload = {
        "title": "Functions Quiz",
        "description": "Short check",
        "passing_score": 50.0,
        "published": True,
        "questions": [
            {"prompt": "Keyword?", "options": ["def", "func"], "correct_index": 0, "points": 2, "order": 1}
        ],
    }
    assert client.post(f"/api/courses/{course_id}/quizzes", headers=student, json=quiz_payload).status_code == 403
    created = client.post(f"/api/courses/{course_id}/quizzes", headers=instructor, json=quiz_payload)
    assert created.status_code == 201
    quiz_id = created.json()["id"]
    assert created.json()["questions"][0]["correct_index"] == 0

    assert client.put(f"/api/quizzes/{quiz_id}", headers=instructor, json={"title": "Updated Quiz"}).status_code == 200
    assert client.delete(f"/api/quizzes/{quiz_id}", headers=instructor).status_code == 200

    assignments = client.get(f"/api/courses/{course_id}/assignments", headers=student).json()
    assert len(assignments) == 1
    assignment_id = assignments[0]["id"]

    assert client.get(f"/api/assignments/{assignment_id}/submissions/mine", headers=student).status_code == 404
    submitted = client.post(
        f"/api/assignments/{assignment_id}/submissions",
        headers=student,
        json={"content": "print('Hello')", "attachment_url": ""},
    )
    assert submitted.status_code == 200
    submission_id = submitted.json()["id"]

    # Resubmit before grading updates submission
    resub = client.post(
        f"/api/assignments/{assignment_id}/submissions",
        headers=student,
        json={"content": "print('Hello, Campus Edge!')"},
    )
    assert resub.status_code == 200
    assert resub.json()["id"] == submission_id

    all_subs = client.get(f"/api/assignments/{assignment_id}/submissions", headers=instructor).json()
    assert len(all_subs) == 1
    assert client.post(f"/api/submissions/{submission_id}/grade", headers=student, json={"score": 90}).status_code == 403
    assert client.post(
        f"/api/submissions/{submission_id}/grade", headers=instructor, json={"score": 150}
    ).status_code == 400
    graded = client.post(
        f"/api/submissions/{submission_id}/grade",
        headers=instructor,
        json={"score": 92, "feedback": "Great work!"},
    )
    assert graded.status_code == 200
    assert graded.json()["score"] == 92
    assert graded.json()["feedback"] == "Great work!"

    # Cannot resubmit once graded
    assert client.post(
        f"/api/assignments/{assignment_id}/submissions", headers=student, json={"content": "late"}
    ).status_code == 400
