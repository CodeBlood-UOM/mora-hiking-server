import os
import secrets
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

with patch.dict(os.environ, DATABASE_URL="sqlite://", SECRET_KEY=secrets.token_hex(32)):
    from app.core.auth_constants import AccountStatus, RoleName
    from app.core.security import verify_password
    from app.db.base import ClubBase
    from scripts.create_admin import create_or_update_admin


@pytest.fixture
def db_session():
    """Isolated in-memory database session for admin script tests."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ClubBase.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_create_admin_is_idempotent(db_session):
    """Running create_or_update_admin twice creates one active admin with ADMIN role."""
    first = create_or_update_admin(
        db_session,
        email="admin@morahiking.lk",
        password="AdminPassword123",
        full_name="Club Admin",
    )
    assert first.account_status == AccountStatus.ACTIVE
    assert first.is_confirmed is True
    assert first.confirmed_by == first.user_id
    assert first.confirmed_at is not None
    assert RoleName.ADMIN in first.role_names
    assert verify_password("AdminPassword123", first.password_hash)

    # Re-running updates the password without creating a duplicate user or role row.
    second = create_or_update_admin(
        db_session,
        email="admin@morahiking.lk",
        password="UpdatedPassword123",
        full_name="Club Admin",
    )
    assert second.user_id == first.user_id
    assert verify_password("UpdatedPassword123", second.password_hash)
    assert second.role_names == [RoleName.ADMIN]


def test_create_admin_rejects_missing_password(db_session):
    """Missing or short admin password raises a clear ValueError."""
    with pytest.raises(ValueError, match="ADMIN_PASSWORD"):
        create_or_update_admin(
            db_session,
            email="admin@morahiking.lk",
            password="short",
            full_name="Club Admin",
        )
