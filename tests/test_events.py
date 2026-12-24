import os
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

with patch.dict(os.environ, DATABASE_URL="sqlite://", SECRET_KEY=secrets.token_hex(32)):
    from app.core.config import settings
    from app.core.database import Base, get_db
    from app.models import Event, User
    from app.main import app


class EventTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.session = sessionmaker(engine)
        with self.session.begin() as db:
            for i, role in enumerate(["admin", "member", "member", "member"], 1):
                db.add(User(
                    id=i, full_name="Tester", email=f"user{i}@example.org",
                    password_hash="unused", role=role, status="pending" if i == 4 else "active",
                ))

        def database():
            with self.session() as db:
                yield db

        overrides = patch.dict(app.dependency_overrides, {get_db: database})
        overrides.start()
        self.addCleanup(overrides.stop)
        self.client = TestClient(app, base_url="http://testserver/api/v1/")
        self.addCleanup(self.client.close)
        self.future = datetime.now(timezone.utc) + timedelta(days=2)
        self.payload = {
            "title": "  Hanthana Sunrise  ", "location": "Kandy", "category": "Hiking",
            "event_date": self.future.isoformat(),
        }

    def auth(self, user_id, expires=600):
        token = jwt.encode(
            {"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(seconds=expires)},
            settings.secret_key, algorithm="HS256",
        )
        return {"Authorization": f"Bearer {token}"}

    def create(self, **changes):
        return self.client.post("/events", json={**self.payload, **changes}, headers=self.auth(1))

    def test_create_list_and_detail(self):
        self.assertEqual(self.client.get("/events").json(), [])
        later = self.create(event_date=(self.future + timedelta(days=1)).isoformat())
        self.assertEqual(later.status_code, 201)
        earlier = self.create(event_date=self.future.astimezone(timezone(timedelta(hours=5.5))).isoformat())
        self.assertEqual(earlier.json()["title"], "Hanthana Sunrise")
        self.assertEqual(datetime.fromisoformat(earlier.json()["event_date"]), self.future)
        self.assertEqual(self.client.get("/events").json(), [earlier.json(), later.json()])
        self.assertEqual(self.client.get("/events/1").json(), later.json())
        self.assertEqual(self.client.get("/events/999").status_code, 404)
        with self.session() as db:
            self.assertEqual(db.scalar(select(Event.created_by)), 1)

    def test_reject_invalid_events(self):
        for changes in [
            {"title": "  "}, {"category": "x" * 51}, {"location": ""},
            {"event_date": "2020-01-01T08:00:00Z"}, {"event_date": "2099-01-01T08:00:00"},
            {"created_by": 2},
        ]:
            with self.subTest(changes=changes):
                self.assertEqual(self.create(**changes).status_code, 422)
        self.assertEqual(self.client.get("/events").json(), [])

    def test_permissions(self):
        for headers, expected in [
            ({}, 401), ({"Authorization": "Bearer invalid"}, 401), (self.auth(1, -60), 401),
            (self.auth(99), 401), (self.auth(2), 403), (self.auth(4), 403),
        ]:
            result = self.client.post("/events", json=self.payload, headers=headers)
            self.assertEqual(result.status_code, expected)
        self.assertEqual(self.client.get("/applications/me").status_code, 401)

    def test_public_api_paths(self):
        paths = app.openapi()["paths"]
        for path in ["/events", "/events/{event_id}", "/events/{event_id}/apply", "/applications/me"]:
            self.assertIn("/api/v1" + path, paths)

    def test_application_requires_valid_login(self):
        self.create()
        for headers in [{}, {"Authorization": "Bearer invalid"}, self.auth(2, -60), self.auth(99)]:
            with self.subTest(headers_present=bool(headers)):
                response = self.client.post("/events/1/apply", headers=headers)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["www-authenticate"], "Bearer")
                self.assertEqual(self.client.get("/applications/me", headers=headers).status_code, 401)
        self.assertEqual(self.client.get("/applications/me", headers=self.auth(2)).json(), [])

    def test_pending_member_can_apply_after_login(self):
        event = self.create().json()
        result = self.client.post("/events/1/apply", headers=self.auth(4))
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json()["event"], event)
        self.assertEqual(self.client.get("/applications/me", headers=self.auth(4)).json(), [result.json()])

    def test_member_applications_are_private_and_unique(self):
        event = self.create().json()
        path = "/events/1/apply"
        self.assertEqual(self.client.post(path).status_code, 401)
        self.assertEqual(self.client.post("/events/99/apply", headers=self.auth(2)).status_code, 404)
        result = self.client.post(path, headers=self.auth(2))
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json()["event"], event)
        self.assertEqual(result.json()["status"], "applied")
        self.assertEqual(self.client.post(path, headers=self.auth(2)).status_code, 409)
        mine = "/applications/me"
        self.assertEqual(self.client.get(mine, headers=self.auth(2)).json(), [result.json()])
        self.assertEqual(self.client.get("/events/applications/me", headers=self.auth(2)).json(), [result.json()])
        self.assertEqual(self.client.get(mine, headers=self.auth(3)).json(), [])
        self.assertEqual(self.client.post(path, headers=self.auth(3)).status_code, 201)

    def test_closed_event(self):
        with self.session.begin() as db:
            db.add(Event(title="Past hike", event_date=datetime.now(timezone.utc) - timedelta(days=1)))
        self.assertEqual(self.client.post("/events/1/apply", headers=self.auth(2)).status_code, 409)
