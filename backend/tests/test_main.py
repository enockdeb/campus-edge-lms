import unittest
from fastapi.testclient import TestClient

from app.main import app


class TestMain(unittest.TestCase):
    def test_health_endpoint(self):
        with TestClient(app) as client:
            res = client.get("/health")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["status"], "ok")

    def test_info_endpoint(self):
        with TestClient(app) as client:
            res = client.get("/info")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["name"], "Campus Edge LMS")
            self.assertEqual(res.json()["version"], "4.0.0")

    def test_api_info_endpoint(self):
        with TestClient(app) as client:
            res = client.get("/api/info")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["status"], "running")

    def test_homepage_serves_frontend(self):
        with TestClient(app) as client:
            res = client.get("/")
            self.assertEqual(res.status_code, 200)
            self.assertIn("Campus Edge LMS", res.text)
            self.assertIn("charset=utf-8", res.headers["content-type"].lower())
            self.assertIn("no-store", res.headers.get("cache-control", ""))
            self.assertIn('<meta charset="UTF-8" />', res.text)
            self.assertIn('<meta name="app-version" content="4.0.0" />', res.text)
            self.assertNotIn("\u00e2\u20ac\u2014", res.text)
            self.assertNotIn("\u00c2\u00b7", res.text)

    def test_categories_endpoint(self):
        with TestClient(app) as client:
            res = client.get("/api/courses/categories")
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertIn("categories", data)
            self.assertIn("course_count", data)
            self.assertIsInstance(data["categories"], list)

    def test_seed_sample_catalog_requires_staff(self):
        with TestClient(app) as client:
            res = client.post("/api/courses/seed-sample")
            self.assertEqual(res.status_code, 401)
            login = client.post("/api/auth/login", json={
                "email": "admin@campusedge.com", "password": "admin123",
            })
            self.assertEqual(login.status_code, 200)
            token = login.json()["access_token"]
            res = client.post("/api/courses/seed-sample", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(res.status_code, 200)
            self.assertIn("created", res.json())
