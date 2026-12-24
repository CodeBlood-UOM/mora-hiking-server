import os
import secrets
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

# Provide safe in-memory settings before importing the FastAPI app.
with patch.dict(os.environ, DATABASE_URL="sqlite://", SECRET_KEY=secrets.token_hex(32)):
    from app.core.auth_constants import AccountStatus, RoleName
    from app.core.database import get_db
    from app.db.base import ClubBase
    from app.db.models import Role, User, UserRole
    from app.deps import require_admin
    from app.main import app


@pytest.fixture
def client():
    """Create an isolated in-memory SQLite database for each test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ClubBase.metadata.create_all(engine)

    with Session(engine) as db:
        app.dependency_overrides[get_db] = lambda: db
        with TestClient(app, base_url="http://testserver/api/v1/") as test_client:
            test_client.db = db
            try:
                yield test_client
            finally:
                app.dependency_overrides.pop(get_db, None)

    engine.dispose()


def test_register_login_and_me_flow(client):
    """A new member can register, log in, and fetch their own profile."""
    register_res = client.post(
        "/auth/register",
        json={
            "full_name": "Dumindu Yasith",
            "email": "Dumindu@Example.com",
            "password": "password123",
            "phone": "0771234567",
        },
    )
    assert register_res.status_code == 201
    user = register_res.json()
    assert user["email"] == "dumindu@example.com"
    assert user["account_status"] == AccountStatus.PENDING
    assert user["is_confirmed"] is False
    assert user["roles"] == [RoleName.MEMBER]
    assert "password_hash" not in user

    login_res = client.post(
        "/auth/login",
        json={"email": "dumindu@example.com", "password": "password123"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    assert login_res.json()["token_type"] == "bearer"

    me_res = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["user_id"] == user["user_id"]
    assert me_res.json()["roles"] == [RoleName.MEMBER]


def test_duplicate_email_returns_409(client):
    """Registering the same email twice returns 409 Conflict."""
    payload = {
        "full_name": "Test Hiker",
        "email": "hiker@example.com",
        "password": "password123",
    }
    first = client.post("/auth/register", json=payload)
    assert first.status_code == 201

    second = client.post("/auth/register", json=payload)
    assert second.status_code == 409


def test_bad_registration_input_returns_422(client):
    """Invalid email, short password, or blank name returns 422 (never 500)."""
    bad_email = client.post(
        "/auth/register",
        json={"full_name": "Hiker", "email": "not-an-email", "password": "password123"},
    )
    assert bad_email.status_code == 422

    short_password = client.post(
        "/auth/register",
        json={"full_name": "Hiker", "email": "hiker@example.com", "password": "short"},
    )
    assert short_password.status_code == 422

    blank_name = client.post(
        "/auth/register",
        json={"full_name": "   ", "email": "hiker@example.com", "password": "password123"},
    )
    assert blank_name.status_code == 422


def test_wrong_password_and_missing_token_return_401(client):
    """Invalid credentials and unauthenticated /me calls return 401."""
    client.post(
        "/auth/register",
        json={"full_name": "Hiker", "email": "hiker@example.com", "password": "password123"},
    )

    bad_login = client.post(
        "/auth/login",
        json={"email": "hiker@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    unauth_me = client.get("/auth/me")
    assert unauth_me.status_code == 401


def test_suspended_user_is_blocked_with_403(client):
    """A suspended user receives 403 on login and /me."""
    reg = client.post(
        "/auth/register",
        json={"full_name": "Blocked User", "email": "blocked@example.com", "password": "password123"},
    )
    user_id = reg.json()["user_id"]
    token = client.post(
        "/auth/login",
        json={"email": "blocked@example.com", "password": "password123"},
    ).json()["access_token"]

    user = client.db.get(User, user_id)
    user.account_status = AccountStatus.SUSPENDED
    client.db.commit()

    assert client.post(
        "/auth/login",
        json={"email": "blocked@example.com", "password": "password123"},
    ).status_code == 403
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_require_admin_checks_roles_table(client):
    """require_admin rejects regular members with 403 and allows ADMIN users."""
    reg = client.post(
        "/auth/register",
        json={"full_name": "Member User", "email": "member@example.com", "password": "password123"},
    )
    user = client.db.get(User, reg.json()["user_id"])

    with pytest.raises(HTTPException) as exc_info:
        require_admin(user)
    assert exc_info.value.status_code == 403

    admin_role = Role(role_name=RoleName.ADMIN, description="Administrator")
    client.db.add(admin_role)
    client.db.flush()
    client.db.add(UserRole(user_id=user.user_id, role_id=admin_role.role_id))
    client.db.commit()
    client.db.refresh(user)

    assert require_admin(user).user_id == user.user_id
