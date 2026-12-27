import time
import io

from app.main import app
from app.services import totp_code
from tests.conftest import auth_headers, ADMIN_EMAIL, STUDENT_EMAIL


def test_messaging_flow(client):
    student = auth_headers(client, STUDENT_EMAIL, "student123")
    admin = auth_headers(client, ADMIN_EMAIL, "admin123")
    res = client.post("/api/messages", headers=student, json={
        "recipient_email": ADMIN_EMAIL, "subject": "Help", "body": "Need assistance"
    })
    assert res.status_code == 200, res.text
    msg = res.json()
    assert msg["subject"] == "Help"

    unread = client.get("/api/messages/unread-count", headers=admin)
    assert unread.status_code == 200
    assert unread.json()["count"] >= 1

    inbox = client.get("/api/messages/inbox", headers=admin)
    assert any(m["id"] == msg["id"] for m in inbox.json())

    read = client.post(f"/api/messages/{msg['id']}/read", headers=admin)
    assert read.status_code == 200
    assert read.json()["is_read"] is True

    sent = client.get("/api/messages/sent", headers=student)
    assert any(m["id"] == msg["id"] for m in sent.json())


def test_settings_and_registration_toggle(client):
    admin = auth_headers(client, ADMIN_EMAIL, "admin123")
    pub = client.get("/api/settings/public")
    assert pub.status_code == 200
    assert pub.json()["site_name"] == "Campus Edge"

    res = client.put("/api/settings", headers=admin, json={"settings": {"allow_registration": "false", "site_name": "Test Campus"}})
    assert res.status_code == 200, res.text
    assert client.get("/api/settings/public").json()["site_name"] == "Test Campus"

    reg = client.post("/api/auth/register", json={"name": "Blocked User", "email": "blocked@example.com", "password": "secret123", "role": "student"})
    assert reg.status_code == 403

    assert client.put("/api/settings", headers=admin, json={"settings": {"allow_registration": "true"}}).status_code == 200
    reg = client.post("/api/auth/register", json={"name": "Allowed User", "email": "blocked@example.com", "password": "secret123", "role": "student"})
    assert reg.status_code == 200


def test_audit_logs_admin_only(client):
    student = auth_headers(client, STUDENT_EMAIL, "student123")
    admin = auth_headers(client, ADMIN_EMAIL, "admin123")
    assert client.get("/api/admin/audit-logs", headers=student).status_code == 403
    logs = client.get("/api/admin/audit-logs", headers=admin)
    assert logs.status_code == 200
    assert any(row["action"] == "auth.login" for row in logs.json())


def test_password_change_and_reset(client):
    student = auth_headers(client, STUDENT_EMAIL, "student123")
    bad = client.post("/api/auth/change-password", headers=student, json={"current_password": "wrong", "new_password": "newpass123"})
    assert bad.status_code == 400
    ok = client.post("/api/auth/change-password", headers=student, json={"current_password": "student123", "new_password": "newpass123"})
    assert ok.status_code == 200
    assert client.post("/api/auth/login", json={"email": STUDENT_EMAIL, "password": "newpass123"}).status_code == 200

    req = client.post("/api/auth/forgot-password", json={"email": STUDENT_EMAIL})
    assert req.status_code == 200
    token = req.json()["dev_reset_token"]
    assert client.post("/api/auth/reset-password", json={"token": "invalidtoken12345", "new_password": "resetpass123"}).status_code == 400
    reset = client.post("/api/auth/reset-password", json={"token": token, "new_password": "resetpass123"})
    assert reset.status_code == 200, reset.text
    assert client.post("/api/auth/login", json={"email": STUDENT_EMAIL, "password": "resetpass123"}).status_code == 200
    # reset token cannot be reused
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "another123"}).status_code == 400


def test_mfa_setup_enable_and_login(client):
    student = auth_headers(client, STUDENT_EMAIL, "student123")
    setup = client.post("/api/auth/mfa/setup", headers=student)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert client.post("/api/auth/mfa/enable", headers=student, json={"code": "000000"}).status_code == 400
    code = totp_code(secret, int(time.time()))
    enabled = client.post("/api/auth/mfa/enable", headers=student, json={"code": code})
    assert enabled.status_code == 200, enabled.text

    login = client.post("/api/auth/login", json={"email": STUDENT_EMAIL, "password": "student123"})
    assert login.status_code == 200
    assert login.json()["mfa_required"] is True
    mfa_token = login.json()["mfa_token"]
    assert client.post("/api/auth/mfa/verify-login", json={"mfa_token": mfa_token, "code": "000000"}).status_code == 401
    verify = client.post("/api/auth/mfa/verify-login", json={"mfa_token": mfa_token, "code": totp_code(secret, int(time.time()))})
    assert verify.status_code == 200, verify.text
    assert verify.json()["access_token"]

    new_headers = {"Authorization": "Bearer " + verify.json()["access_token"]}
    assert client.post("/api/auth/mfa/disable", headers=new_headers, json={"code": totp_code(secret, int(time.time()))}).status_code == 200
    assert client.post("/api/auth/login", json={"email": STUDENT_EMAIL, "password": "student123"}).json()["mfa_required"] is False


def test_file_upload(client):
    student = auth_headers(client, STUDENT_EMAIL, "student123")
    bad = client.post("/api/uploads", headers=student, files={"file": ("virus.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 400
    ok = client.post("/api/uploads", headers=student, files={"file": ("notes.txt", b"hello upload", "text/plain")})
    assert ok.status_code == 200, ok.text
    url = ok.json()["url"]
    fetched = client.get(url)
    assert fetched.status_code == 200
    assert fetched.content == b"hello upload"
