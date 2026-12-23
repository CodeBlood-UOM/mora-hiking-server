from app.db.models import MembershipHistory
from app.schemas.membership import AdminMembershipStatusUpdate
from app.services.membership import (
    update_membership_status,
    calculate_membership_activation_dates,
)
from app.services.membership_errors import (
    MembershipNotFoundError,
    InvalidMembershipTransitionError,
    MembershipApprovalBlockedError,
)
from sqlalchemy import select, event
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_db
from app.core.membership_auth import (
    require_membership_user,
    require_membership_admin,
)
from app.routers.membership import router

from app.core.membership_constants import (
    MembershipStatus,
    MembershipFeeStatus,
    MembershipPaymentStatus,
)
from app.db.models import (
    User,
    MemberProfile,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
)
from app.services.membership import (
    get_admin_members,
    get_membership_fees,
    get_membership_fees_bulk,
)


@pytest.fixture
def category(db):
    category = MembershipCategory(
        category_name="Test Admin Annual Membership",
        description="Temporary admin test category",
        membership_fee=Decimal("1500.00"),
        duration_months=12,
        is_active=True,
    )

    db.add(category)
    db.flush()

    return category


@pytest.fixture
def create_member(db, category):
    """Create temporary members with different statuses."""

    def factory(
        number: int,
        status: MembershipStatus = MembershipStatus.PENDING,
    ):
        user = User(
            full_name=f"Test Admin Member {number}",
            email=f"admin-member-{number}@example.com",
            password_hash="test-placeholder-hash",
        )

        db.add(user)
        db.flush()

        profile = MemberProfile(
            user_id=user.user_id,
            university_id=f"ADMINTEST{number}",
            faculty="Engineering",
        )

        membership = Membership(
            user_id=user.user_id,
            category_id=category.category_id,
            membership_status=status,
            start_date=(
                date(2026, 1, 1)
                if status == MembershipStatus.ACTIVE
                else None
            ),
            end_date=(
                date(2027, 1, 1)
                if status == MembershipStatus.ACTIVE
                else None
            ),
        )

        db.add_all([profile, membership])
        db.flush()

        return user, membership

    return factory


@pytest.fixture
def create_fee(db):
    """Create a temporary membership fee."""

    def factory(membership_id: int):
        fee = MembershipFee(
            membership_id=membership_id,
            amount_due=Decimal("1500.00"),
            due_date=date(2027, 1, 1),
            fee_status=MembershipFeeStatus.PENDING,
        )

        db.add(fee)
        db.flush()

        return fee

    return factory


@pytest.fixture
def create_payment(db):
    """Create a temporary submitted payment."""

    def factory(fee_id: int, reference: str):
        payment = MembershipPayment(
            fee_id=fee_id,
            amount_paid=Decimal("1500.00"),
            payment_method="TEST",
            payment_reference=reference,
            payment_status=MembershipPaymentStatus.SUBMITTED,
            paid_at=datetime.now(timezone.utc),
        )

        db.add(payment)
        db.flush()

        return payment

    return factory


def test_admin_list_returns_membership_records(
    db, create_member
):
    user, membership = create_member(1)

    results = get_admin_members(db)

    result = next(
        item
        for item in results
        if item.membership.membership_id
        == membership.membership_id
    )

    assert result.user_id == user.user_id
    assert result.full_name == "Test Admin Member 1"
    assert result.email == user.email
    assert result.university_id == "ADMINTEST1"

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    assert (
        result.membership.category.category_name
        == "Test Admin Annual Membership"
    )


def test_admin_list_filters_pending_memberships(
    db, create_member
):
    _, pending = create_member(
        1, MembershipStatus.PENDING
    )

    _, active = create_member(
        2, MembershipStatus.ACTIVE
    )

    results = get_admin_members(
        db, MembershipStatus.PENDING
    )

    membership_ids = [
        item.membership.membership_id
        for item in results
    ]

    assert pending.membership_id in membership_ids
    assert active.membership_id not in membership_ids

    assert all(
        item.membership.membership_status
        == MembershipStatus.PENDING
        for item in results
    )


def test_admin_list_filters_active_memberships(
    db, create_member
):
    _, pending = create_member(
        1, MembershipStatus.PENDING
    )

    _, active = create_member(
        2, MembershipStatus.ACTIVE
    )

    results = get_admin_members(
        db, MembershipStatus.ACTIVE
    )

    membership_ids = [
        item.membership.membership_id
        for item in results
    ]

    assert active.membership_id in membership_ids
    assert pending.membership_id not in membership_ids


def test_membership_without_fees(
    db, create_member
):
    _, membership = create_member(1)

    results = get_membership_fees(
        db, membership.membership_id
    )

    assert results == []


def test_fee_without_payments(
    db, create_member, create_fee
):
    _, membership = create_member(1)

    fee = create_fee(membership.membership_id)

    results = get_membership_fees(
        db, membership.membership_id
    )

    assert len(results) == 1
    assert results[0].fee_id == fee.fee_id
    assert results[0].amount_due == Decimal("1500.00")
    assert results[0].fee_status == MembershipFeeStatus.PENDING
    assert results[0].payments == []


def test_fee_includes_payment_information(
    db, create_member, create_fee, create_payment
):
    _, membership = create_member(1)

    fee = create_fee(membership.membership_id)

    payment = create_payment(
        fee.fee_id, "TEST-PAYMENT-001"
    )

    results = get_membership_fees(
        db, membership.membership_id
    )

    assert len(results) == 1
    assert len(results[0].payments) == 1

    result = results[0].payments[0]

    assert result.payment_id == payment.payment_id
    assert result.amount_paid == Decimal("1500.00")
    assert result.payment_reference == "TEST-PAYMENT-001"

    assert (
        result.payment_status
        == MembershipPaymentStatus.SUBMITTED
    )


def test_payments_are_grouped_under_correct_fee(
    db, create_member, create_fee, create_payment
):
    _, membership = create_member(1)

    first_fee = create_fee(membership.membership_id)
    second_fee = create_fee(membership.membership_id)

    first_payment = create_payment(
        first_fee.fee_id, "TEST-PAYMENT-001"
    )

    second_payment = create_payment(
        second_fee.fee_id, "TEST-PAYMENT-002"
    )

    results = get_membership_fees(
        db, membership.membership_id
    )

    fees = {
        item.fee_id: item
        for item in results
    }

    assert len(fees) == 2

    assert [
        item.payment_id
        for item in fees[first_fee.fee_id].payments
    ] == [first_payment.payment_id]

    assert [
        item.payment_id
        for item in fees[second_fee.fee_id].payments
    ] == [second_payment.payment_id]


def test_fees_are_isolated_between_memberships(
    db, create_member, create_fee
):
    _, first = create_member(1)
    _, second = create_member(2)

    first_fee = create_fee(first.membership_id)
    second_fee = create_fee(second.membership_id)

    results = get_membership_fees(
        db, first.membership_id
    )

    fee_ids = [item.fee_id for item in results]

    assert first_fee.fee_id in fee_ids
    assert second_fee.fee_id not in fee_ids


def test_admin_list_includes_fees_and_payments(
    db, create_member, create_fee, create_payment
):
    _, membership = create_member(1)

    fee = create_fee(membership.membership_id)

    payment = create_payment(
        fee.fee_id, "TEST-PAYMENT-001"
    )

    results = get_admin_members(db)

    result = next(
        item
        for item in results
        if item.membership.membership_id
        == membership.membership_id
    )

    assert len(result.fees) == 1
    assert result.fees[0].fee_id == fee.fee_id

    assert len(result.fees[0].payments) == 1

    assert (
        result.fees[0].payments[0].payment_id
        == payment.payment_id
    )


def test_admin_list_excludes_sensitive_fields(
    db, create_member
):
    _, membership = create_member(1)

    results = get_admin_members(db)

    result = next(
        item
        for item in results
        if item.membership.membership_id
        == membership.membership_id
    )

    data = result.model_dump()

    assert "password_hash" not in data
    assert "medical_notes" not in data
    assert "emergency_contact_name" not in data
    assert "emergency_contact_phone" not in data

def test_bulk_fee_retrieval(
    db, create_member, create_fee, create_payment
):
    _, first = create_member(1)
    _, second = create_member(2)

    first_fee = create_fee(first.membership_id)
    second_fee = create_fee(second.membership_id)

    first_payment = create_payment(
        first_fee.fee_id, "BULK-PAYMENT-001"
    )

    second_payment = create_payment(
        second_fee.fee_id, "BULK-PAYMENT-002"
    )

    results = get_membership_fees_bulk(
        db,
        [
            first.membership_id,
            second.membership_id,
        ],
    )

    assert len(results) == 2

    assert (
        results[first.membership_id][0].fee_id
        == first_fee.fee_id
    )

    assert (
        results[second.membership_id][0].fee_id
        == second_fee.fee_id
    )

    assert (
        results[first.membership_id][0]
        .payments[0].payment_id
        == first_payment.payment_id
    )

    assert (
        results[second.membership_id][0]
        .payments[0].payment_id
        == second_payment.payment_id
    )

def test_bulk_fee_retrieval_with_empty_ids(db):
    assert get_membership_fees_bulk(db, []) == {}

def test_admin_listing_uses_three_queries(
    db, create_member, create_fee, create_payment
):
    for number in range(1, 6):
        _, membership = create_member(number)

        fee = create_fee(membership.membership_id)

        create_payment(
            fee.fee_id,
            f"QUERY-TEST-{number}",
        )

    statements = []
    connection = db.connection()

    def count_queries(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        statements.append(statement)

    event.listen(
        connection,
        "before_cursor_execute",
        count_queries,
    )

    try:
        results = get_admin_members(db)
    finally:
        event.remove(
            connection,
            "before_cursor_execute",
            count_queries,
        )

    assert len(results) >= 5
    assert len(statements) == 3

def test_rejects_pending_membership(db, create_member):
    admin, _ = create_member(1)
    _, membership = create_member(2)

    data = AdminMembershipStatusUpdate(
        membership_status=MembershipStatus.REJECTED,
        change_reason="Application details incomplete",
    )

    result = update_membership_status(
        db,
        membership.membership_id,
        admin.user_id,
        data,
    )

    assert result.membership_status == MembershipStatus.REJECTED
    assert result.start_date is None
    assert result.end_date is None

    db.expire_all()

    assert (
        membership.membership_status
        == MembershipStatus.REJECTED
    )

def test_rejection_creates_history(db, create_member):
    admin, _ = create_member(1)
    _, membership = create_member(2)

    data = AdminMembershipStatusUpdate(
        membership_status=MembershipStatus.REJECTED,
        change_reason="Invalid application details",
    )

    update_membership_status(
        db,
        membership.membership_id,
        admin.user_id,
        data,
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership.membership_id
        )
    ).one()

    assert history.previous_status == MembershipStatus.PENDING
    assert history.new_status == MembershipStatus.REJECTED
    assert history.changed_by == admin.user_id
    assert history.change_reason == "Invalid application details"

@pytest.mark.parametrize(
    "status",
    [
        MembershipStatus.ACTIVE,
        MembershipStatus.REJECTED,
        MembershipStatus.EXPIRED,
        MembershipStatus.CANCELLED,
    ],
)
def test_prevents_invalid_status_transitions(
    db, create_member, status
):
    admin, _ = create_member(1)
    _, membership = create_member(2, status)

    data = AdminMembershipStatusUpdate(
        membership_status=MembershipStatus.REJECTED,
    )

    with pytest.raises(InvalidMembershipTransitionError):
        update_membership_status(
            db,
            membership.membership_id,
            admin.user_id,
            data,
        )

    assert membership.membership_status == status

def test_status_update_membership_not_found(
    db, create_member
):
    admin, _ = create_member(1)

    data = AdminMembershipStatusUpdate(
        membership_status=MembershipStatus.REJECTED,
    )

    with pytest.raises(MembershipNotFoundError):
        update_membership_status(
            db, -1, admin.user_id, data
        )

def test_approval_blocked_until_requirements_configured(
    db, create_member
):
    admin, _ = create_member(1)
    _, membership = create_member(2)

    data = AdminMembershipStatusUpdate(
        membership_status=MembershipStatus.ACTIVE,
    )

    with pytest.raises(MembershipApprovalBlockedError):
        update_membership_status(
            db,
            membership.membership_id,
            admin.user_id,
            data,
        )

    assert (
        membership.membership_status
        == MembershipStatus.PENDING
    )

    assert membership.start_date is None
    assert membership.end_date is None

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership.membership_id
        )
    ).all()

    assert history == []

def test_annual_membership_activation_dates(category):
    start_date, end_date = (
        calculate_membership_activation_dates(category)
    )

    assert end_date is not None

    assert end_date == start_date.replace(
        year=start_date.year + 1,
        day=(
            28
            if start_date.month == 2
            and start_date.day == 29
            else start_date.day
        ),
    )

def test_lifetime_membership_activation_dates(category):
    category.duration_months = None

    start_date, end_date = (
        calculate_membership_activation_dates(category)
    )

    assert start_date is not None
    assert end_date is None

@pytest.fixture
def admin_user(db):
    """Create a temporary administrator identity."""

    user = User(
        full_name="Test Administrator",
        email="membership-admin@example.com",
        password_hash="test-placeholder-hash",
    )

    db.add(user)
    db.flush()

    return user


@pytest.fixture
def test_app(db):
    """Create an isolated application for admin API tests."""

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
    """Unauthenticated API client."""

    with TestClient(test_app) as test_client:
        yield test_client


@pytest.fixture
def member_client(test_app, create_member):
    """Authenticated ordinary member without admin access."""

    user, _ = create_member(100)

    test_app.dependency_overrides[
        require_membership_user
    ] = lambda: user

    with TestClient(test_app) as test_client:
        yield test_client


@pytest.fixture
def admin_client(test_app, admin_user):
    """Client with a test-only administrator identity."""

    test_app.dependency_overrides[
        require_membership_user
    ] = lambda: admin_user

    test_app.dependency_overrides[
        require_membership_admin
    ] = lambda: admin_user

    with TestClient(test_app) as test_client:
        yield test_client

def test_admin_list_requires_authentication(client):
    response = client.get("/api/v1/admin/members")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_admin_list_rejects_ordinary_member(member_client):
    response = member_client.get("/api/v1/admin/members")

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin access required"


def test_membership_review_requires_authentication(client):
    response = client.patch(
        "/api/v1/admin/members/1/status",
        json={"membership_status": "REJECTED"},
    )

    assert response.status_code == 401


def test_membership_review_rejects_ordinary_member(
    member_client, create_member
):
    _, membership = create_member(1)

    response = member_client.patch(
        f"/api/v1/admin/members/{membership.membership_id}/status",
        json={"membership_status": "REJECTED"},
    )

    assert response.status_code == 403

    assert (
        membership.membership_status
        == MembershipStatus.PENDING
    )

def test_admin_endpoint_returns_membership_records(
    admin_client, create_member
):
    user, membership = create_member(1)

    response = admin_client.get(
        "/api/v1/admin/members"
    )

    assert response.status_code == 200

    result = next(
        item
        for item in response.json()
        if item["membership"]["membership_id"]
        == membership.membership_id
    )

    assert result["user_id"] == user.user_id
    assert result["full_name"] == user.full_name
    assert result["email"] == user.email
    assert result["university_id"] == "ADMINTEST1"

    assert (
        result["membership"]["membership_status"]
        == "PENDING"
    )

    assert result["fees"] == []


@pytest.mark.parametrize(
    "requested_status",
    list(MembershipStatus),
)
def test_admin_endpoint_filters_by_status(
    admin_client, create_member, requested_status
):
    matching_ids = []
    other_ids = []

    for number, membership_status in enumerate(
        MembershipStatus, start=1
    ):
        _, membership = create_member(
            number,
            membership_status,
        )

        if membership_status == requested_status:
            matching_ids.append(membership.membership_id)
        else:
            other_ids.append(membership.membership_id)

    response = admin_client.get(
        "/api/v1/admin/members",
        params={"status": requested_status.value},
    )

    assert response.status_code == 200

    results = response.json()

    returned_ids = {
        item["membership"]["membership_id"]
        for item in results
    }

    assert set(matching_ids).issubset(returned_ids)
    assert returned_ids.isdisjoint(other_ids)

    assert all(
        item["membership"]["membership_status"]
        == requested_status.value
        for item in results
    )


def test_admin_endpoint_rejects_invalid_status(admin_client):
    response = admin_client.get(
        "/api/v1/admin/members",
        params={"status": "INVALID"},
    )

    assert response.status_code == 422


def test_admin_endpoint_includes_fees_and_payments(
    admin_client,
    create_member,
    create_fee,
    create_payment,
):
    _, membership = create_member(1)

    fee = create_fee(membership.membership_id)

    payment = create_payment(
        fee.fee_id,
        "ADMIN-API-PAYMENT-001",
    )

    response = admin_client.get(
        "/api/v1/admin/members"
    )

    assert response.status_code == 200

    result = next(
        item
        for item in response.json()
        if item["membership"]["membership_id"]
        == membership.membership_id
    )

    assert len(result["fees"]) == 1

    fee_data = result["fees"][0]

    assert fee_data["fee_id"] == fee.fee_id
    assert fee_data["amount_due"] == "1500.00"
    assert fee_data["fee_status"] == "PENDING"

    assert len(fee_data["payments"]) == 1

    payment_data = fee_data["payments"][0]

    assert payment_data["payment_id"] == payment.payment_id
    assert payment_data["amount_paid"] == "1500.00"
    assert payment_data["payment_status"] == "SUBMITTED"


def test_admin_endpoint_excludes_sensitive_fields(
    admin_client, create_member
):
    _, membership = create_member(1)

    response = admin_client.get(
        "/api/v1/admin/members"
    )

    assert response.status_code == 200

    result = next(
        item
        for item in response.json()
        if item["membership"]["membership_id"]
        == membership.membership_id
    )

    assert "password_hash" not in result
    assert "medical_notes" not in result
    assert "emergency_contact_name" not in result
    assert "emergency_contact_phone" not in result

def test_admin_endpoint_rejects_pending_membership(
    db, admin_client, admin_user, create_member
):
    _, membership = create_member(1)

    membership_id = membership.membership_id
    admin_id = admin_user.user_id

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={
            "membership_status": "REJECTED",
            "change_reason": "Application details incomplete",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["membership_id"] == membership_id
    assert result["membership_status"] == "REJECTED"
    assert result["start_date"] is None
    assert result["end_date"] is None

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.REJECTED
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).one()

    assert history.previous_status == MembershipStatus.PENDING
    assert history.new_status == MembershipStatus.REJECTED
    assert history.changed_by == admin_id
    assert history.change_reason == "Application details incomplete"

def test_admin_review_returns_404_for_missing_membership(
    admin_client
):
    response = admin_client.patch(
        "/api/v1/admin/members/-1/status",
        json={"membership_status": "REJECTED"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Membership not found"


@pytest.mark.parametrize(
    "existing_status",
    [
        MembershipStatus.ACTIVE,
        MembershipStatus.REJECTED,
        MembershipStatus.EXPIRED,
        MembershipStatus.CANCELLED,
    ],
)
def test_admin_review_rejects_invalid_transitions(
    db, admin_client, create_member, existing_status
):
    _, membership = create_member(
        1, existing_status
    )

    membership_id = membership.membership_id

    # Preserve setup before testing endpoint rollback.
    db.commit()

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={"membership_status": "REJECTED"},
    )

    assert response.status_code == 409

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert saved_membership.membership_status == existing_status

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []

def test_admin_endpoint_prevents_duplicate_review(
    db, admin_client, create_member
):
    _, membership = create_member(1)

    membership_id = membership.membership_id

    url = (
        f"/api/v1/admin/members/{membership_id}/status"
    )

    payload = {
        "membership_status": "REJECTED",
        "change_reason": "First review",
    }

    first_response = admin_client.patch(
        url,
        json=payload,
    )

    second_response = admin_client.patch(
        url,
        json=payload,
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 409

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert len(history) == 1

def test_admin_endpoint_blocks_unconfigured_approval(
    db, admin_client, create_member
):
    _, membership = create_member(1)

    membership_id = membership.membership_id

    db.commit()

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={"membership_status": "ACTIVE"},
    )

    assert response.status_code == 409

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.PENDING
    )

    assert saved_membership.start_date is None
    assert saved_membership.end_date is None

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []

@pytest.mark.parametrize(
    "payload",
    [
        {"membership_status": "PENDING"},
        {"membership_status": "EXPIRED"},
        {"membership_status": "CANCELLED"},
        {"membership_status": "INVALID"},
        {},
        {
            "membership_status": "REJECTED",
            "changed_by": 999,
        },
        {
            "membership_status": "REJECTED",
            "start_date": "2026-01-01",
        },
        {
            "membership_status": "REJECTED",
            "change_reason": "x" * 501,
        },
    ],
)
def test_admin_review_rejects_invalid_payload(
    admin_client, create_member, payload
):
    _, membership = create_member(1)

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership.membership_id}/status",
        json=payload,
    )

    assert response.status_code == 422

    assert (
        membership.membership_status
        == MembershipStatus.PENDING
    )

def test_admin_review_commits_successful_update(
    db, admin_client, create_member
):
    _, membership = create_member(1)

    with patch.object(
        db, "commit", wraps=db.commit
    ) as commit_mock:

        response = admin_client.patch(
            f"/api/v1/admin/members/{membership.membership_id}/status",
            json={"membership_status": "REJECTED"},
        )

        assert response.status_code == 200
        commit_mock.assert_called_once()

def test_admin_review_rolls_back_status_and_history(
    db, test_app, admin_user, create_member
):
    _, membership = create_member(1)

    membership_id = membership.membership_id

    # Preserve fixtures inside the outer test transaction.
    db.commit()

    test_app.dependency_overrides[
        require_membership_user
    ] = lambda: admin_user

    test_app.dependency_overrides[
        require_membership_admin
    ] = lambda: admin_user

    with TestClient(
        test_app,
        raise_server_exceptions=False,
    ) as test_client:

        with patch.object(
            db,
            "commit",
            side_effect=SQLAlchemyError(
                "Simulated membership commit failure"
            ),
        ):
            with patch.object(
                db,
                "rollback",
                wraps=db.rollback,
            ) as rollback_mock:

                response = test_client.patch(
                    f"/api/v1/admin/members/{membership_id}/status",
                    json={
                        "membership_status": "REJECTED",
                        "change_reason": "Failed review",
                    },
                )

                assert response.status_code == 500
                rollback_mock.assert_called_once()

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.PENDING
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []