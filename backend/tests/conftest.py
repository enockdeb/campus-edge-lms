import os
import sys
import tempfile
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

# Isolate tests from any local database and keep signing keys deterministic
_TEST_DIR = Path(tempfile.mkdtemp(prefix="campusedge_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DIR / 'test.db'}"
os.environ["SECRET_KEY"] = "campusedge-test-secret-key-at-least-32-bytes"
os.environ["APP_ENV"] = "test"
os.environ["BCRYPT_ROUNDS"] = "4"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app, ensure_schema


@pytest.fixture(scope="session", autouse=True)
def setup_schema():
    ensure_schema()


@pytest.fixture
def client():
    # Clear all rows between tests (child tables first to respect foreign keys)
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    with TestClient(app) as test_client:
        yield test_client


def auth_headers(client: TestClient, email: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": "Bearer " + res.json()["access_token"]}


ADMIN_EMAIL = "admin@campusedge.com"
INSTRUCTOR_EMAIL = "instructor@campusedge.com"
STUDENT_EMAIL = "student@campusedge.com"
