from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.routers.membership import router

from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import MembershipCategory
from app.services.membership import get_membership_categories


@pytest.fixture
def db():
    """Use an isolated test database and roll back test changes."""

    url = make_url(settings.database_url)

    if url.database != "mora_hiking_membership_test":
        pytest.fail("Membership tests require the isolated test database")

    engine = create_engine(url)

    try:
        with engine.connect() as connection:
            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if database_name != "mora_hiking_membership_test":
                pytest.fail("Connected to an unexpected database")

            connection.rollback()
            transaction = connection.begin()

            session = Session(bind=connection)

            try:
                yield session
            finally:
                session.close()

                if transaction.is_active:
                    transaction.rollback()
    finally:
        engine.dispose()


def test_returns_active_membership_categories(db):
    category = MembershipCategory(
        category_name="Test Active Membership",
        description="Temporary category for testing",
        membership_fee=Decimal("100.00"),
        duration_months=12,
        is_active=True,
    )

    db.add(category)
    db.flush()

    categories = get_membership_categories(db)

    category_ids = [
        item.category_id for item in categories
    ]

    assert category.category_id in category_ids


def test_excludes_inactive_membership_categories(db):
    category = MembershipCategory(
        category_name="Test Inactive Membership",
        description="Temporary inactive category",
        membership_fee=Decimal("100.00"),
        duration_months=12,
        is_active=False,
    )

    db.add(category)
    db.flush()

    categories = get_membership_categories(db)

    category_ids = [
        item.category_id for item in categories
    ]

    assert category.category_id not in category_ids


def test_lifetime_membership_has_no_fixed_duration(db):
    category = MembershipCategory(
        category_name="Test Lifetime Membership",
        description="Temporary lifetime category",
        membership_fee=Decimal("200.00"),
        duration_months=None,
        is_active=True,
    )

    db.add(category)
    db.flush()

    categories = get_membership_categories(db)

    result = next(
        item
        for item in categories
        if item.category_id == category.category_id
    )

    assert result.duration_months is None


def test_categories_are_ordered_by_id(db):
    categories = get_membership_categories(db)

    category_ids = [
        item.category_id for item in categories
    ]

    assert category_ids == sorted(category_ids)

@pytest.fixture
def client(db):
    """Create an isolated FastAPI application for endpoint tests."""

    test_app = FastAPI()

    test_app.include_router(
        router,
        prefix="/api/v1",
    )

    def override_get_db():
        yield db

    test_app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(test_app) as test_client:
            yield test_client
    finally:
        test_app.dependency_overrides.clear()


def test_categories_endpoint_returns_success(client):
    response = client.get("/api/v1/membership/categories")

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_categories_endpoint_response_structure(db, client):
    category = MembershipCategory(
        category_name="Test API Annual Membership",
        description="Temporary API test category",
        membership_fee=Decimal("150.00"),
        duration_months=12,
        is_active=True,
    )

    db.add(category)
    db.flush()

    response = client.get("/api/v1/membership/categories")

    assert response.status_code == 200

    result = next(
        item
        for item in response.json()
        if item["category_id"] == category.category_id
    )

    assert result == {
        "category_id": category.category_id,
        "category_name": "Test API Annual Membership",
        "description": "Temporary API test category",
        "membership_fee": "150.00",
        "duration_months": 12,
        "is_active": True,
    }


def test_categories_endpoint_excludes_inactive(db, client):
    category = MembershipCategory(
        category_name="Test API Inactive Membership",
        membership_fee=Decimal("100.00"),
        duration_months=12,
        is_active=False,
    )

    db.add(category)
    db.flush()

    response = client.get("/api/v1/membership/categories")

    assert response.status_code == 200

    category_ids = [
        item["category_id"]
        for item in response.json()
    ]

    assert category.category_id not in category_ids