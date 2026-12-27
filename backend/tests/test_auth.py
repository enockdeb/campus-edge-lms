from conftest import auth_headers


def test_register_login_and_me(client):
    res = client.post(
        "/api/auth/register",
        json={"name": "New Learner", "email": "learner@example.com", "password": "secret123", "role": "student"},
    )
    assert res.status_code == 200
    token = res.json()["access_token"]
    assert res.json()["user"]["role"] == "student"

    headers = {"Authorization": "Bearer " + token}
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "learner@example.com"

    login = client.post("/api/auth/login", json={"email": "learner@example.com", "password": "secret123"})
    assert login.status_code == 200
    assert login.json()["user"]["name"] == "New Learner"


def test_duplicate_email_and_bad_credentials(client):
    res = client.post(
        "/api/auth/register",
        json={"name": "Alex Again", "email": "student@campusedge.com", "password": "secret123"},
    )
    assert res.status_code == 400
    bad = client.post("/api/auth/login", json={"email": "student@campusedge.com", "password": "wrong"})
    assert bad.status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_public_registration_cannot_create_admin(client):
    res = client.post(
        "/api/auth/register",
        json={"name": "Sneaky Admin", "email": "sneaky@example.com", "password": "secret123", "role": "admin"},
    )
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "student"


def test_profile_update(client):
    headers = auth_headers(client, "student@campusedge.com", "student123")
    res = client.put("/api/auth/me", headers=headers, json={"name": "Alex Updated", "bio": "CS student"})
    assert res.status_code == 200
    assert res.json()["name"] == "Alex Updated"
    assert res.json()["bio"] == "CS student"


def test_inactive_user_blocked(client):
    admin = auth_headers(client, "admin@campusedge.com", "admin123")
    student = auth_headers(client, "student@campusedge.com", "student123")
    me = client.get("/api/auth/me", headers=student).json()
    res = client.patch(f"/api/admin/users/{me['id']}", headers=admin, json={"is_active": False})
    assert res.status_code == 200
    assert client.get("/api/auth/me", headers=student).status_code == 403
    blocked_login = client.post(
        "/api/auth/login", json={"email": "student@campusedge.com", "password": "student123"}
    )
    assert blocked_login.status_code == 403
