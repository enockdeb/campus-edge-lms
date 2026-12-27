from conftest import auth_headers


def _course_id(client):
    return next(c["id"] for c in client.get("/api/courses").json() if "Python" in c["title"])


def test_announcements(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")
    course_id = _course_id(client)

    items = client.get(f"/api/courses/{course_id}/announcements").json()
    assert len(items) == 2
    assert items[0]["pinned"] is True

    payload = {"title": "New office hours", "body": "Fridays 2 PM", "pinned": True}
    assert client.post(f"/api/courses/{course_id}/announcements", headers=student, json=payload).status_code == 403
    created = client.post(f"/api/courses/{course_id}/announcements", headers=instructor, json=payload)
    assert created.status_code == 201
    ann_id = created.json()["id"]
    assert client.put(f"/api/announcements/{ann_id}", headers=instructor, json={"pinned": False}).json()["pinned"] is False
    assert client.delete(f"/api/announcements/{ann_id}", headers=instructor).status_code == 200


def test_discussions_and_replies(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")
    course_id = _course_id(client)

    # Not enrolled in the Python course by default? Demo student IS enrolled in course1 (Python)
    threads = client.get(f"/api/courses/{course_id}/discussions", headers=student).json()
    assert len(threads) == 1
    assert len(threads[0]["replies"]) == 1

    thread = client.post(
        f"/api/courses/{course_id}/discussions",
        headers=student,
        json={"title": "Loop question", "body": "How do nested loops work?"},
    )
    assert thread.status_code == 201
    thread_id = thread.json()["id"]

    reply = client.post(f"/api/discussions/{thread_id}/replies", headers=instructor, json={"body": "Think of a clock."})
    assert reply.status_code == 201
    assert reply.json()["author_name"] == "Dr. Jane Smith"
    assert len(client.get(f"/api/discussions/{thread_id}", headers=student).json()["replies"]) == 1

    assert client.delete(f"/api/discussions/{thread_id}", headers=instructor).status_code == 200  # owner moderation


def test_reviews_upsert_and_course_rating(client):
    student = auth_headers(client, "student@campusedge.com", "student123")
    instructor = auth_headers(client, "instructor@campusedge.com", "instructor123")
    course_id = _course_id(client)

    # Demo student already has a 5-star review; upsert to 4 stars
    assert client.post(
        f"/api/courses/{course_id}/reviews", headers=instructor, json={"rating": 1}
    ).status_code == 400  # cannot review own course
    res = client.post(
        f"/api/courses/{course_id}/reviews", headers=student, json={"rating": 4, "comment": "Solid course"}
    )
    assert res.status_code == 200
    assert res.json()["rating"] == 4
    assert len(client.get(f"/api/courses/{course_id}/reviews").json()) == 1
    assert client.get(f"/api/courses/{course_id}").json()["rating"] == 4.0

    assert client.delete(f"/api/courses/{course_id}/reviews/mine", headers=student).status_code == 200
    assert client.get(f"/api/courses/{course_id}").json()["rating"] is None
