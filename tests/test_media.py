import asyncio
import os
import secrets
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

with patch.dict(os.environ, DATABASE_URL="sqlite://", SECRET_KEY=secrets.token_hex(32)):
    from app.core.auth_constants import AccountStatus, RoleName
    from app.core.config import settings
    from app.core.database import get_db
    from app.core.security import create_access_token
    from app.db.models import AwardWinner, GalleryAlbum, MediaItem, Role, User, UserRole
    from app.main import app
    from scripts.seed import seed_gallery_items

GALLERY = "/api/v1/gallery"
NEWS = "/api/v1/announcements"
PHOTO = {"title": "Ridge", "image_url": "https://example.org/photo.jpg"}
WIN = {"title": "Trail award", "content": "Congratulations!", "winner_id": 1}


class MediaClient:
    async def request(self, method, path, **options):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **options)

    def get(self, path):
        return asyncio.run(self.request("GET", path))

    def post(self, path, **options):
        return asyncio.run(self.request("POST", path, **options))


@pytest.fixture
def setup(monkeypatch):
    # Only disposable tables are used. The project database is never queried.
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    from app.db.models import CompetitionResult, WinnerAnnouncement
    for model in (User, Role, UserRole, GalleryAlbum, MediaItem, AwardWinner,
                  CompetitionResult, WinnerAnnouncement):
        model.__table__.create(engine)
    monkeypatch.setattr(settings, "secret_key", secrets.token_hex(32))
    with Session(engine) as db:
        db.add_all([User(user_id=i, full_name="Test", email=f"{i}@example.org",
                         password_hash="unused", account_status=AccountStatus.ACTIVE) for i in (1, 2)])
        db.add_all([Role(role_id=1, role_name=RoleName.ADMIN), UserRole(user_id=1, role_id=1),
                    AwardWinner(winner_id=1, nomination_id=1, approval_status="APPROVED")])
        db.commit()
        monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
        yield MediaClient(), db
    engine.dispose()


def auth(user_id=1):
    token = create_access_token(user_id)
    return {"Authorization": "Bearer " + token}


@pytest.mark.parametrize("path,data", [(GALLERY, PHOTO), (NEWS, WIN)])
def test_admin_only(setup, path, data):
    client, _ = setup
    assert client.get(path).json() == []
    assert client.post(path, json=data).status_code == 401
    assert client.post(path, json=data, headers=auth(2)).status_code == 403


def test_photo_visibility(setup):
    client, db = setup
    response = client.post(GALLERY, json=PHOTO, headers=auth())
    assert response.status_code == 201
    assert response.json()["image_url"] == PHOTO["image_url"]
    assert client.get(GALLERY).json() == [response.json()]
    photo = db.scalar(select(MediaItem))
    photo.publication_status = "DRAFT"
    db.commit()
    assert client.get(GALLERY).json() == []
    photo.publication_status = "PUBLISHED"
    db.scalar(select(GalleryAlbum)).visibility = "PRIVATE"
    db.commit()
    assert client.get(GALLERY).json() == []


def test_announcement(setup):
    client, _ = setup
    response = client.post(NEWS, json=WIN, headers=auth())
    assert response.status_code == 201
    assert client.get(NEWS).json() == [response.json()]
    assert response.json()["content"] == WIN["content"]


@pytest.mark.parametrize("path,data,code", [
    (GALLERY, dict(PHOTO, image_url="invalid"), 422),
    (GALLERY, dict(PHOTO, title="  "), 422),
    (NEWS, dict(WIN, competition_result_id=2), 422),
    (NEWS, dict(WIN, winner_id=None), 422),
    (NEWS, dict(WIN, winner_id=999), 404),
])
def test_invalid_inputs(setup, path, data, code):
    client, _ = setup
    assert client.post(path, json=data, headers=auth()).status_code == code


def test_repeat_seed(setup):
    client, db = setup
    seed_gallery_items(db, {})
    seed_gallery_items(db, {})
    db.commit()
    assert len(client.get(GALLERY).json()) == 1

def test_suspended_admin(setup):
    client, db = setup
    db.get(User, 1).account_status = AccountStatus.SUSPENDED
    db.commit()
    assert client.post(GALLERY, json=PHOTO, headers=auth()).status_code == 403


def test_bad_token(setup):
    client, _ = setup
    assert client.post(NEWS, json=WIN, headers={"Authorization": "Bearer invalid"}).status_code == 401
