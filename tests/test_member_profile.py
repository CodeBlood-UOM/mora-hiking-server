from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.membership_auth import require_membership_user
from app.routers.membership import router

from app.core.membership_constants import MembershipStatus
from app.db.models import (
    User,
    MemberProfile,
    Membership,
    MembershipCategory,
)
from app.schemas.membership import MemberProfileUpdate
from app.services.membership import (
    get_current_membership,
    get_member_profile,
    update_member_profile,
)

from unittest.mock import patch

from sqlalchemy.exc import SQLAlchemyError


@pytest.fixture
def member(db):
    """Create a temporary user and member profile."""

    user = User(
        full_name="Test Member",
        email="profile-test@example.com",
        password_hash="test-placeholder-hash",
        phone="+94 77 123 4567",
    )

    db.add(user)
    db.flush()

    profile = MemberProfile(
        user_id=user.user_id,
        university_id="TEST240001",
        faculty="Engineering",
        department="Computer Science",
        batch="24",
        date_of_birth=date(2004, 5, 15),
        emergency_contact_name="Test Contact",
        emergency_contact_phone="+94 71 123 4567",
    )

    db.add(profile)
    db.flush()

    return user


@pytest.fixture
def category(db):
    """Create a temporary membership category."""

    category = MembershipCategory(
        category_name="Test Profile Annual Membership",
        description="Temporary profile test category",
        membership_fee=Decimal("100.00"),
        duration_months=12,
        is_active=True,
    )

    db.add(category)
    db.flush()

    return category


def test_returns_combined_member_profile(db, member):
    result = get_member_profile(db, member.user_id)

    assert result is not None
    assert result.user_id == member.user_id
    assert result.full_name == "Test Member"
    assert result.email == "profile-test@example.com"
    assert result.phone == "+94 77 123 4567"
    assert result.university_id == "TEST240001"
    assert result.faculty == "Engineering"
    assert result.department == "Computer Science"
    assert result.batch == "24"
    assert result.date_of_birth == date(2004, 5, 15)
    assert result.emergency_contact_name == "Test Contact"
    assert result.emergency_contact_phone == "+94 71 123 4567"


def test_profile_does_not_expose_password(db, member):
    result = get_member_profile(db, member.user_id)

    assert result is not None
    assert "password_hash" not in result.model_dump()


def test_returns_none_for_nonexistent_user(db):
    result = get_member_profile(db, -1)

    assert result is None


def test_returns_none_when_profile_is_missing(db):
    user = User(
        full_name="User Without Profile",
        email="missing-profile@example.com",
        password_hash="test-placeholder-hash",
    )

    db.add(user)
    db.flush()

    assert get_member_profile(db, user.user_id) is None


def test_profile_without_membership(db, member):
    result = get_member_profile(db, member.user_id)

    assert result is not None
    assert result.membership is None


def test_profile_includes_membership_and_category(
    db, member, category
):
    membership = Membership(
        user_id=member.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.PENDING,
    )

    db.add(membership)
    db.flush()

    result = get_member_profile(db, member.user_id)

    assert result is not None
    assert result.membership is not None

    assert (
        result.membership.membership_id
        == membership.membership_id
    )

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    assert result.membership.start_date is None
    assert result.membership.end_date is None

    assert (
        result.membership.category.category_id
        == category.category_id
    )

    assert (
        result.membership.category.membership_fee
        == Decimal("100.00")
    )


def test_open_membership_takes_priority(
    db, member, category
):
    pending = Membership(
        user_id=member.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.PENDING,
        created_at=datetime(
            2026, 1, 1, tzinfo=timezone.utc
        ),
    )

    rejected = Membership(
        user_id=member.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.REJECTED,
        created_at=datetime(
            2026, 2, 1, tzinfo=timezone.utc
        ),
    )

    db.add_all([pending, rejected])
    db.flush()

    result = get_current_membership(db, member.user_id)

    assert result is not None
    assert result.membership_id == pending.membership_id


def test_returns_latest_historical_membership(
    db, member, category
):
    older = Membership(
        user_id=member.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.REJECTED,
        created_at=datetime(
            2026, 1, 1, tzinfo=timezone.utc
        ),
    )

    newer = Membership(
        user_id=member.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.CANCELLED,
        created_at=datetime(
            2026, 2, 1, tzinfo=timezone.utc
        ),
    )

    db.add_all([older, newer])
    db.flush()

    result = get_current_membership(db, member.user_id)

    assert result is not None
    assert result.membership_id == newer.membership_id
    assert (
        result.membership_status
        == MembershipStatus.CANCELLED
    )

def test_updates_all_editable_profile_fields(db, member):
    data = MemberProfileUpdate(
        full_name="Updated Member",
        phone="+94 76 987 6543",
        faculty="Information Technology",
        department="Information Systems",
        batch="25",
        date_of_birth=date(2003, 8, 20),
        emergency_contact_name="Updated Contact",
        emergency_contact_phone="+94 70 987 6543",
    )

    result = update_member_profile(
        db, member.user_id, data
    )

    assert result is not None
    assert result.full_name == "Updated Member"
    assert result.phone == "+94 76 987 6543"
    assert result.faculty == "Information Technology"
    assert result.department == "Information Systems"
    assert result.batch == "25"
    assert result.date_of_birth == date(2003, 8, 20)
    assert result.emergency_contact_name == "Updated Contact"
    assert result.emergency_contact_phone == "+94 70 987 6543"

def test_profile_updates_are_flushed_to_database(db, member):
    user_id = member.user_id

    data = MemberProfileUpdate(
        full_name="Database Updated Member",
        phone="+94 75 123 4567",
        faculty="Science",
        department="Mathematics",
        batch="23",
    )

    update_member_profile(db, user_id, data)

    db.expire_all()

    saved_user = db.get(User, user_id)
    saved_profile = db.get(MemberProfile, user_id)

    assert saved_user is not None
    assert saved_profile is not None

    assert saved_user.full_name == "Database Updated Member"
    assert saved_user.phone == "+94 75 123 4567"
    assert saved_profile.faculty == "Science"
    assert saved_profile.department == "Mathematics"
    assert saved_profile.batch == "23"

def test_profile_update_preserves_read_only_fields(
    db, member, category
):
    membership = Membership(
        user_id=member.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.PENDING,
    )

    db.add(membership)
    db.flush()

    original_user_id = member.user_id
    original_email = member.email
    original_password_hash = member.password_hash
    original_account_status = member.account_status
    original_membership_id = membership.membership_id
    original_category_id = membership.category_id

    data = MemberProfileUpdate(
        full_name="Changed Name",
        faculty="Science",
    )

    result = update_member_profile(
        db, original_user_id, data
    )

    assert result is not None
    assert result.user_id == original_user_id
    assert result.email == original_email
    assert result.university_id == "TEST240001"

    assert member.password_hash == original_password_hash
    assert member.account_status == original_account_status

    assert result.membership is not None

    assert (
        result.membership.membership_id
        == original_membership_id
    )

    assert (
        result.membership.category.category_id
        == original_category_id
    )

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    assert result.membership.start_date is None
    assert result.membership.end_date is None

def test_profile_update_clears_optional_fields(db, member):
    data = MemberProfileUpdate(
        full_name="Test Member",
        phone=None,
        faculty=None,
        department=None,
        batch=None,
        date_of_birth=None,
        emergency_contact_name=None,
        emergency_contact_phone=None,
    )

    result = update_member_profile(
        db, member.user_id, data
    )

    assert result is not None
    assert result.phone is None
    assert result.faculty is None
    assert result.department is None
    assert result.batch is None
    assert result.date_of_birth is None
    assert result.emergency_contact_name is None
    assert result.emergency_contact_phone is None

def test_update_returns_none_for_nonexistent_user(db):
    data = MemberProfileUpdate(
        full_name="Updated Member",
    )

    result = update_member_profile(db, -1, data)

    assert result is None

def test_update_returns_none_when_profile_is_missing(db):
    user = User(
        full_name="Original Name",
        email="update-missing-profile@example.com",
        password_hash="test-placeholder-hash",
    )

    db.add(user)
    db.flush()

    data = MemberProfileUpdate(
        full_name="Changed Name",
    )

    result = update_member_profile(
        db, user.user_id, data
    )

    assert result is None
    assert user.full_name == "Original Name"

@pytest.fixture
def test_app(db):
    """Create an isolated app for profile endpoint tests."""

    app = FastAPI()

    app.include_router(
        router,
        prefix="/api/v1",
    )

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db

    try:
        yield app
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def client(test_app):
    """Client without an authenticated identity."""

    with TestClient(test_app) as test_client:
        yield test_client


@pytest.fixture
def authenticated_client(test_app, member):
    """Client with a test-only authenticated identity."""

    test_app.dependency_overrides[
        require_membership_user
    ] = lambda: member

    with TestClient(test_app) as test_client:
        yield test_client

def test_get_profile_requires_authentication(client):
    response = client.get("/api/v1/members/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"
    assert response.headers["www-authenticate"] == "Bearer"


def test_get_profile_returns_authenticated_member(
    authenticated_client, member
):
    response = authenticated_client.get(
        "/api/v1/members/me"
    )

    assert response.status_code == 200

    result = response.json()

    assert result["user_id"] == member.user_id
    assert result["full_name"] == "Test Member"
    assert result["email"] == member.email
    assert result["university_id"] == "TEST240001"
    assert result["membership"] is None
    assert "password_hash" not in result


def test_get_profile_returns_nested_membership(
    db, authenticated_client, member, category
):
    membership = Membership(
        user_id=member.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.PENDING,
    )

    db.add(membership)
    db.flush()

    response = authenticated_client.get(
        "/api/v1/members/me"
    )

    assert response.status_code == 200

    result = response.json()["membership"]

    assert result["membership_id"] == membership.membership_id
    assert result["membership_status"] == "PENDING"
    assert result["category"]["category_id"] == category.category_id
    assert result["category"]["membership_fee"] == "100.00"


def test_get_profile_returns_404_when_missing(
    db, test_app, client
):
    user = User(
        full_name="Missing Profile",
        email="api-missing-profile@example.com",
        password_hash="test-placeholder-hash",
    )

    db.add(user)
    db.flush()

    test_app.dependency_overrides[
        require_membership_user
    ] = lambda: user

    response = client.get("/api/v1/members/me")

    assert response.status_code == 404
    assert response.json()["detail"] == "Member profile not found"

def test_put_profile_requires_authentication(client):
    response = client.put(
        "/api/v1/members/me",
        json={"full_name": "Unauthorized Update"},
    )

    assert response.status_code == 401


def test_put_profile_updates_authenticated_member(
    db, authenticated_client, member
):
    user_id = member.user_id

    response = authenticated_client.put(
        "/api/v1/members/me",
        json={
            "full_name": "API Updated Member",
            "phone": "+94 76 987 6543",
            "faculty": "Science",
            "department": "Mathematics",
            "batch": "25",
            "date_of_birth": "2003-08-20",
            "emergency_contact_name": "Updated Contact",
            "emergency_contact_phone": "+94 70 987 6543",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["user_id"] == user_id
    assert result["full_name"] == "API Updated Member"
    assert result["faculty"] == "Science"
    assert result["date_of_birth"] == "2003-08-20"

    db.expire_all()

    saved_user = db.get(User, user_id)
    saved_profile = db.get(MemberProfile, user_id)

    assert saved_user.full_name == "API Updated Member"
    assert saved_profile.faculty == "Science"
    assert saved_profile.department == "Mathematics"


def test_put_profile_rejects_invalid_phone(
    authenticated_client
):
    response = authenticated_client.put(
        "/api/v1/members/me",
        json={
            "full_name": "Test Member",
            "phone": "invalid-phone",
        },
    )

    assert response.status_code == 422


def test_put_profile_rejects_missing_name(
    authenticated_client
):
    response = authenticated_client.put(
        "/api/v1/members/me",
        json={"faculty": "Science"},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "protected_field, value",
    [
        ("user_id", 999),
        ("email", "changed@example.com"),
        ("university_id", "CHANGED001"),
        ("membership_status", "ACTIVE"),
        ("category_id", 999),
        ("account_status", "ACTIVE"),
        ("password_hash", "changed-hash"),
    ],
)
def test_put_profile_rejects_protected_fields(
    authenticated_client,
    protected_field,
    value,
):
    response = authenticated_client.put(
        "/api/v1/members/me",
        json={
            "full_name": "Unauthorized Change",
            protected_field: value,
        },
    )

    assert response.status_code == 422


def test_put_profile_returns_404_when_missing(
    db, test_app, client
):
    user = User(
        full_name="Original Name",
        email="api-update-missing@example.com",
        password_hash="test-placeholder-hash",
    )

    db.add(user)
    db.flush()

    test_app.dependency_overrides[
        require_membership_user
    ] = lambda: user

    response = client.put(
        "/api/v1/members/me",
        json={"full_name": "Changed Name"},
    )

    assert response.status_code == 404

    assert response.json()["detail"] == "Member profile not found"

def test_profile_update_does_not_modify_another_member(
    db, authenticated_client, member
):
    other_user = User(
        full_name="Other Member",
        email="other-api-member@example.com",
        password_hash="test-placeholder-hash",
    )

    db.add(other_user)
    db.flush()

    other_user_id = other_user.user_id

    other_profile = MemberProfile(
        user_id=other_user_id,
        university_id="OTHER240001",
        faculty="Engineering",
    )

    db.add(other_profile)
    db.flush()

    response = authenticated_client.put(
        "/api/v1/members/me",
        json={
            "full_name": "Updated Own Profile",
            "faculty": "Science",
        },
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == member.user_id

    db.expire_all()

    saved_other_user = db.get(User, other_user_id)
    saved_other_profile = db.get(
        MemberProfile,
        other_user_id,
    )

    assert saved_other_user.full_name == "Other Member"
    assert saved_other_profile.faculty == "Engineering"

def test_put_profile_commits_successful_update(
    db, authenticated_client
):
    with patch.object(
        db, "commit", wraps=db.commit
    ) as commit_mock:
        response = authenticated_client.put(
            "/api/v1/members/me",
            json={
                "full_name": "Committed Member",
                "faculty": "Science",
            },
        )

        assert response.status_code == 200
        commit_mock.assert_called_once()

def test_put_profile_rolls_back_when_commit_fails(
    db, test_app, member
):
    user_id = member.user_id
    original_name = member.full_name

    # Preserve the test setup inside the outer transaction.
    db.commit()

    test_app.dependency_overrides[
        require_membership_user
    ] = lambda: member

    with TestClient(
        test_app,
        raise_server_exceptions=False,
    ) as test_client:

        with patch.object(
            db,
            "commit",
            side_effect=SQLAlchemyError(
                "Simulated commit failure"
            ),
        ):
            with patch.object(
                db,
                "rollback",
                wraps=db.rollback,
            ) as rollback_mock:

                response = test_client.put(
                    "/api/v1/members/me",
                    json={
                        "full_name": "Failed Update",
                        "faculty": "Science",
                    },
                )

                assert response.status_code == 500
                rollback_mock.assert_called_once()

    db.expire_all()

    saved_user = db.get(User, user_id)
    saved_profile = db.get(MemberProfile, user_id)

    assert saved_user.full_name == original_name
    assert saved_profile.faculty == "Engineering"