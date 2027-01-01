from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch

import jwt
import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.core.database import get_db
from app.core.config import settings
from app.core.security import ALGORITHM

from app.db.models import (
    User,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
    MembershipHistory,
)

from app.services.membership_activity import (
    get_membership_activity,
)


ACTIVITY_URL = "/api/v1/members/me/activity"

BASE_TIME = datetime(
    2026, 12, 1, 8, 0, tzinfo=timezone.utc
)


# ============================================================
# FIXTURES
# ============================================================


@pytest.fixture
def create_user(db):
    def factory(account_status="PENDING"):
        user = User(
            full_name="Activity Test Member",
            email=f"activity.{uuid4().hex}@example.com",
            password_hash="test-password-hash",
            account_status=account_status,
            is_confirmed=False,
            created_at=BASE_TIME,
        )

        db.add(user)
        db.flush()

        return user

    return factory


@pytest.fixture
def member(create_user):
    return create_user()


@pytest.fixture
def category(db):
    category = MembershipCategory(
        category_name=f"Activity Test {uuid4().hex}",
        membership_fee=Decimal("500.00"),
        duration_months=12,
        is_active=True,
    )

    db.add(category)
    db.flush()

    return category


@pytest.fixture
def create_membership(db, category):
    def factory(user, status="PENDING"):
        membership = Membership(
            user_id=user.user_id,
            category_id=category.category_id,
            membership_status=status,
            created_at=BASE_TIME + timedelta(days=1),
        )

        db.add(membership)
        db.flush()

        return membership

    return factory


@pytest.fixture
def membership(member, create_membership):
    return create_membership(member)


@pytest.fixture
def create_fee(db):
    def factory(membership, status="PENDING"):
        fee = MembershipFee(
            membership_id=membership.membership_id,
            amount_due=Decimal("500.00"),
            fee_status=status,
            created_at=BASE_TIME + timedelta(days=1),
        )

        db.add(fee)
        db.flush()

        return fee

    return factory


@pytest.fixture
def fee(membership, create_fee):
    return create_fee(membership)


@pytest.fixture
def create_payment(db):
    def factory(fee, status="SUBMITTED"):
        payment = MembershipPayment(
            fee_id=fee.fee_id,
            amount_paid=Decimal("500.00"),
            payment_method="TEST",
            payment_reference=f"PRIVATE-{uuid4().hex}",
            receipt_object_key="private/test-receipt.pdf",
            payment_status=status,
            created_at=BASE_TIME + timedelta(days=2),
            verified_at=(
                BASE_TIME + timedelta(days=3)
                if status == "VERIFIED"
                else None
            ),
        )

        db.add(payment)
        db.flush()

        return payment

    return factory


@pytest.fixture
def create_history(db):
    def factory(membership, new_status):
        history = MembershipHistory(
            membership_id=membership.membership_id,
            previous_status="PENDING",
            new_status=new_status,
            change_reason="Private administrative note",
            changed_at=BASE_TIME + timedelta(days=4),
        )

        db.add(history)
        db.flush()

        return history

    return factory


@pytest.fixture
def client(db, monkeypatch):
    def override_get_db():
        yield db

    monkeypatch.setitem(
        app.dependency_overrides,
        get_db,
        override_get_db,
    )

    with TestClient(app) as test_client:
        yield test_client


# ============================================================
# HELPERS
# ============================================================


def auth_headers(user, expired=False):
    expiry = datetime.now(timezone.utc) + timedelta(
        minutes=-10 if expired else 30
    )

    token = jwt.encode(
        {
            "sub": str(user.user_id),
            "exp": expiry,
        },
        settings.secret_key,
        algorithm=ALGORITHM,
    )

    return {
        "Authorization": f"Bearer {token}"
    }


def event_types(result):
    return [
        event.event_type
        for event in result.events
    ]


# ============================================================
# SERVICE TESTS
# ============================================================


def test_account_without_membership(db, member):
    result = get_membership_activity(db, member)

    assert result.membership is None
    assert len(result.events) == 1

    assert result.events[0].event_type == "ACCOUNT_CREATED"
    assert result.events[0].membership_id is None
    assert result.events[0].occurred_at == BASE_TIME


def test_pending_membership_summary(
    db, member, membership, category
):
    result = get_membership_activity(db, member)

    assert result.membership is not None

    assert (
        result.membership.membership_id
        == membership.membership_id
    )

    assert result.membership.membership_status == "PENDING"

    assert (
        result.membership.category_name
        == category.category_name
    )


def test_application_and_fee_events(
    db, member, membership, fee
):
    result = get_membership_activity(db, member)

    assert event_types(result) == [
        "FEE_CREATED",
        "APPLICATION_SUBMITTED",
        "ACCOUNT_CREATED",
    ]

    assert "LKR 500.00" in result.events[0].description

    assert (
        result.events[0].membership_id
        == membership.membership_id
    )


def test_submitted_payment_is_not_verified(
    db, member, fee, create_payment
):
    create_payment(fee, status="SUBMITTED")

    result = get_membership_activity(db, member)

    assert "PAYMENT_RECORDED" in event_types(result)
    assert "PAYMENT_VERIFIED" not in event_types(result)


def test_verified_payment_activity(
    db, member, fee, create_payment
):
    payment = create_payment(
        fee,
        status="VERIFIED",
    )

    result = get_membership_activity(db, member)

    verified_events = [
        event
        for event in result.events
        if event.event_type == "PAYMENT_VERIFIED"
    ]

    assert len(verified_events) == 1

    assert (
        verified_events[0].occurred_at
        == payment.verified_at
    )


def test_verified_status_without_timestamp(
    db, member, fee, create_payment
):
    payment = create_payment(
        fee,
        status="VERIFIED",
    )

    payment.verified_at = None
    db.flush()

    result = get_membership_activity(db, member)

    assert "PAYMENT_RECORDED" in event_types(result)
    assert "PAYMENT_VERIFIED" not in event_types(result)


@pytest.mark.parametrize(
    "status, expected_title",
    [
        ("ACTIVE", "Membership approved"),
        ("REJECTED", "Membership rejected"),
        ("EXPIRED", "Membership expired"),
        ("CANCELLED", "Membership cancelled"),
    ],
)
def test_membership_status_history(
    db,
    member,
    membership,
    create_history,
    status,
    expected_title,
):
    membership.membership_status = status

    history = create_history(
        membership,
        new_status=status,
    )

    result = get_membership_activity(db, member)

    status_events = [
        event
        for event in result.events
        if event.event_type == "STATUS_CHANGED"
    ]

    assert len(status_events) == 1
    assert status_events[0].title == expected_title

    assert (
        status_events[0].occurred_at
        == history.changed_at
    )

    assert result.membership.membership_status == status


def test_no_invented_approval_event(
    db, member, membership
):
    membership.membership_status = "ACTIVE"
    db.flush()

    result = get_membership_activity(db, member)

    assert result.membership.membership_status == "ACTIVE"
    assert "STATUS_CHANGED" not in event_types(result)


def test_events_sorted_newest_first(
    db,
    member,
    membership,
    fee,
    create_payment,
    create_history,
):
    create_payment(fee, status="VERIFIED")

    membership.membership_status = "ACTIVE"
    create_history(membership, "ACTIVE")

    result = get_membership_activity(db, member)

    assert event_types(result) == [
        "STATUS_CHANGED",
        "PAYMENT_VERIFIED",
        "PAYMENT_RECORDED",
        "FEE_CREATED",
        "APPLICATION_SUBMITTED",
        "ACCOUNT_CREATED",
    ]

    timestamps = [
        event.occurred_at
        for event in result.events
    ]

    assert timestamps == sorted(
        timestamps,
        reverse=True,
    )


def test_event_ids_are_unique_and_stable(
    db, member, fee, create_payment
):
    create_payment(fee, status="VERIFIED")

    first = get_membership_activity(db, member)
    second = get_membership_activity(db, member)

    first_ids = [
        event.event_id
        for event in first.events
    ]

    second_ids = [
        event.event_id
        for event in second.events
    ]

    assert len(first_ids) == len(set(first_ids))
    assert first_ids == second_ids


def test_historical_memberships_are_included(
    db, member, create_membership
):
    historical = create_membership(
        member,
        status="REJECTED",
    )

    current = create_membership(
        member,
        status="PENDING",
    )

    result = get_membership_activity(db, member)

    application_ids = {
        event.membership_id
        for event in result.events
        if event.event_type == "APPLICATION_SUBMITTED"
    }

    assert application_ids == {
        historical.membership_id,
        current.membership_id,
    }

    assert (
        result.membership.membership_id
        == current.membership_id
    )


def test_private_information_is_excluded(
    db,
    member,
    membership,
    fee,
    create_payment,
    create_history,
):
    payment = create_payment(fee)
    create_history(membership, "REJECTED")

    result = get_membership_activity(db, member)

    serialized = result.model_dump_json()

    assert payment.payment_reference not in serialized
    assert payment.receipt_object_key not in serialized
    assert "Private administrative note" not in serialized
    assert member.password_hash not in serialized
    assert member.email not in serialized


# ============================================================
# API AND SECURITY TESTS
# ============================================================


def test_activity_requires_authentication(client):
    response = client.get(ACTIVITY_URL)

    assert response.status_code == 401


def test_activity_rejects_invalid_token(client):
    response = client.get(
        ACTIVITY_URL,
        headers={
            "Authorization": "Bearer invalid-token"
        },
    )

    assert response.status_code == 401


def test_activity_rejects_expired_token(client, member):
    response = client.get(
        ACTIVITY_URL,
        headers=auth_headers(member, expired=True),
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "account_status",
    ["SUSPENDED", "INACTIVE"],
)
def test_activity_rejects_blocked_accounts(
    client, create_user, account_status
):
    user = create_user(account_status)

    response = client.get(
        ACTIVITY_URL,
        headers=auth_headers(user),
    )

    assert response.status_code == 403


def test_activity_returns_authenticated_user(
    client, member, membership, fee
):
    response = client.get(
        ACTIVITY_URL,
        headers=auth_headers(member),
    )

    assert response.status_code == 200

    result = response.json()

    assert (
        result["membership"]["membership_id"]
        == membership.membership_id
    )

    assert len(result["events"]) == 3


def test_activity_isolates_other_members(
    client,
    member,
    membership,
    fee,
    create_user,
    create_membership,
    create_fee,
    create_payment,
    create_history,
):
    other_user = create_user()

    other_membership = create_membership(
        other_user
    )

    other_fee = create_fee(other_membership)

    create_payment(
        other_fee,
        status="VERIFIED",
    )

    create_history(
        other_membership,
        "REJECTED",
    )

    response = client.get(
        ACTIVITY_URL,
        headers=auth_headers(member),
        params={
            "user_id": other_user.user_id
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert len(result["events"]) == 3

    assert (
        result["membership"]["membership_id"]
        == membership.membership_id
    )

    assert all(
        event["membership_id"]
        in (None, membership.membership_id)
        for event in result["events"]
    )

    assert all(
        event["event_type"]
        not in (
            "PAYMENT_RECORDED",
            "PAYMENT_VERIFIED",
            "STATUS_CHANGED",
        )
        for event in result["events"]
    )


def test_activity_endpoint_does_not_write(
    db, client, member, membership, fee
):
    with (
        patch.object(
            db, "commit", wraps=db.commit
        ) as commit_mock,
        patch.object(
            db, "add", wraps=db.add
        ) as add_mock,
        patch.object(
            db, "delete", wraps=db.delete
        ) as delete_mock,
    ):
        response = client.get(
            ACTIVITY_URL,
            headers=auth_headers(member),
        )

        assert response.status_code == 200

        commit_mock.assert_not_called()
        add_mock.assert_not_called()
        delete_mock.assert_not_called()