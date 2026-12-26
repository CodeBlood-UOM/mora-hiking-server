from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from unittest.mock import patch

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, event
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_db
from app.core.auth_constants import AccountStatus
from app.services.membership_dates import calculate_membership_end_date
from app.deps import get_current_user, require_admin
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
    MembershipHistory,
)

from app.schemas.membership import AdminMembershipStatusUpdate

from app.services.membership import (
    get_admin_members,
    get_membership_fees,
    get_membership_fees_bulk,
    update_membership_status,
    calculate_membership_activation_dates,
)

from app.services.membership_errors import (
    MembershipNotFoundError,
    InvalidMembershipTransitionError,
    MembershipApprovalBlockedError,
)
from app.db.models.membership import Notification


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

@pytest.fixture
def create_verified_payment(
    db,
    create_fee,
    create_payment,
):
    """Create controlled paid membership records for testing."""

    def factory(
        membership_id: int,
        reference: str = "VERIFIED-TEST-001",
        amount: str = "1500.00",
    ):
        fee = create_fee(membership_id)

        payment = create_payment(
            fee.fee_id,
            reference,
        )

        fee.fee_status = MembershipFeeStatus.PAID

        payment.amount_paid = Decimal(amount)
        payment.payment_status = (
            MembershipPaymentStatus.VERIFIED
        )
        payment.verified_at = datetime.now(timezone.utc)

        db.flush()

        return fee, payment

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


def test_approval_blocked_without_membership_fees(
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
        get_current_user
    ] = lambda: user

    with TestClient(test_app) as test_client:
        yield test_client


@pytest.fixture
def admin_client(test_app, admin_user):
    """Authenticated administrator for membership endpoint tests."""

    test_app.dependency_overrides[
        get_current_user
    ] = lambda: admin_user

    test_app.dependency_overrides[
        require_admin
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


def test_admin_endpoint_blocks_approval_without_fees(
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
        get_current_user
    ] = lambda: admin_user

    test_app.dependency_overrides[
        require_admin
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

@pytest.mark.parametrize(
    "duration_months",
    [12, None],
    ids=["annual", "lifetime"],
)
def test_admin_activates_paid_membership(
    db,
    admin_client,
    admin_user,
    category,
    create_member,
    create_verified_payment,
    duration_months,
):
    category.duration_months = duration_months
    db.flush()

    user, membership = create_member(1)

    fee, payment = create_verified_payment(
        membership.membership_id
    )

    membership_id = membership.membership_id
    user_id = user.user_id
    admin_id = admin_user.user_id
    fee_id = fee.fee_id
    payment_id = payment.payment_id

    original_account_status = user.account_status
    original_confirmation = user.is_confirmed
    original_verified_at = payment.verified_at
    original_reference = payment.payment_reference

    db.commit()

    before = datetime.now(
        ZoneInfo("Asia/Colombo")
    ).date()

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={
            "membership_status": "ACTIVE",
            "change_reason": "Payment and application verified",
        },
    )

    after = datetime.now(
        ZoneInfo("Asia/Colombo")
    ).date()

    assert response.status_code == 200, response.text

    result = response.json()

    assert result["membership_id"] == membership_id
    assert result["membership_status"] == "ACTIVE"

    start_date = date.fromisoformat(
        result["start_date"]
    )

    assert before <= start_date <= after

    expected_end_date = calculate_membership_end_date(
        start_date,
        duration_months,
    )

    assert result["end_date"] == (
        expected_end_date.isoformat()
        if expected_end_date is not None
        else None
    )

    assert (
        result["category"]["duration_months"]
        == duration_months
    )

    # Verify persisted database records.

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.ACTIVE
    )

    assert saved_membership.start_date == start_date
    assert saved_membership.end_date == expected_end_date

    # Verify the administrative audit history.

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).one()

    assert history.previous_status == MembershipStatus.PENDING
    assert history.new_status == MembershipStatus.ACTIVE
    assert history.changed_by == admin_id

    assert (
        history.change_reason
        == "Payment and application verified"
    )

    # Approval must preserve the payment records.

    saved_fee = db.get(MembershipFee, fee_id)

    saved_payment = db.get(
        MembershipPayment, payment_id
    )

    assert saved_fee.fee_status == MembershipFeeStatus.PAID
    assert saved_fee.amount_due == Decimal("1500.00")

    assert (
        saved_payment.payment_status
        == MembershipPaymentStatus.VERIFIED
    )

    assert saved_payment.amount_paid == Decimal("1500.00")
    assert saved_payment.verified_at == original_verified_at
    assert saved_payment.payment_reference == original_reference

    # Membership approval must not silently modify
    # the separate authentication account.

    saved_user = db.get(User, user_id)

    assert saved_user.account_status == original_account_status
    assert saved_user.is_confirmed == original_confirmation

    assert_membership_decision_notification(
        db,
        membership_id,
        saved_membership.user_id,
        MembershipStatus.ACTIVE,
    )

@pytest.mark.parametrize(
    "fee_status,payment_status,amount,has_timestamp,expected_detail",
    [
        (
            MembershipFeeStatus.PENDING,
            MembershipPaymentStatus.VERIFIED,
            "1500.00",
            True,
            "All membership fees must be marked as paid",
        ),
        (
            MembershipFeeStatus.PAID,
            MembershipPaymentStatus.SUBMITTED,
            "1500.00",
            False,
            "A membership fee has no verified payment",
        ),
        (
            MembershipFeeStatus.PAID,
            MembershipPaymentStatus.REJECTED,
            "1500.00",
            True,
            "A membership fee has no verified payment",
        ),
        (
            MembershipFeeStatus.PAID,
            MembershipPaymentStatus.VERIFIED,
            "1500.00",
            False,
            "A membership fee has no verified payment",
        ),
        (
            MembershipFeeStatus.PAID,
            MembershipPaymentStatus.VERIFIED,
            "1499.99",
            True,
            "A membership fee has no sufficient verified individual payment",
        ),
    ],
    ids=[
        "unpaid-fee",
        "submitted-payment",
        "rejected-payment",
        "missing-verification-timestamp",
        "insufficient-payment",
    ],
)
def test_admin_activation_requires_eligible_payment(
    db,
    admin_client,
    create_member,
    create_fee,
    create_payment,
    fee_status,
    payment_status,
    amount,
    has_timestamp,
    expected_detail,
):
    _, membership = create_member(1)

    fee = create_fee(membership.membership_id)

    payment = create_payment(
        fee.fee_id,
        "INELIGIBLE-PAYMENT-001",
    )

    fee.fee_status = fee_status
    payment.payment_status = payment_status
    payment.amount_paid = Decimal(amount)

    payment.verified_at = (
        datetime.now(timezone.utc)
        if has_timestamp
        else None
    )

    membership_id = membership.membership_id
    fee_id = fee.fee_id
    payment_id = payment.payment_id

    db.commit()

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={"membership_status": "ACTIVE"},
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == expected_detail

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

    saved_fee = db.get(MembershipFee, fee_id)

    saved_payment = db.get(
        MembershipPayment, payment_id
    )

    assert saved_fee.fee_status == fee_status
    assert saved_payment.payment_status == payment_status
    assert saved_payment.amount_paid == Decimal(amount)

    assert_no_membership_decision_notification(
        db,
        membership_id,
    )

@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.SUSPENDED,
        AccountStatus.INACTIVE,
    ],
)
def test_admin_cannot_activate_blocked_account(
    db,
    admin_client,
    create_member,
    create_verified_payment,
    account_status,
):
    user, membership = create_member(1)

    user.account_status = account_status

    create_verified_payment(
        membership.membership_id
    )

    membership_id = membership.membership_id
    user_id = user.user_id

    db.commit()

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={"membership_status": "ACTIVE"},
    )

    assert response.status_code == 409, response.text

    assert (
        response.json()["detail"]
        == "Membership approval is not allowed for this account"
    )

    db.expire_all()

    saved_user = db.get(User, user_id)

    saved_membership = db.get(
        Membership, membership_id
    )

    assert saved_user.account_status == account_status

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

    assert_no_membership_decision_notification(
        db,
        membership_id,
    )

def test_admin_cannot_activate_membership_twice(
    db,
    admin_client,
    create_member,
    create_verified_payment,
):
    _, membership = create_member(1)

    create_verified_payment(
        membership.membership_id
    )

    membership_id = membership.membership_id

    db.commit()

    url = (
        f"/api/v1/admin/members/{membership_id}/status"
    )

    first_response = admin_client.patch(
        url,
        json={
            "membership_status": "ACTIVE",
            "change_reason": "First approval",
        },
    )

    assert first_response.status_code == 200

    first_result = first_response.json()

    second_response = admin_client.patch(
        url,
        json={
            "membership_status": "ACTIVE",
            "change_reason": "Duplicate approval",
        },
    )

    assert second_response.status_code == 409

    assert (
        second_response.json()["detail"]
        == "Only pending memberships can be reviewed"
    )

    db.expire_all()

    saved_membership = db.get(
        Membership, membership_id
    )

    assert (
        saved_membership.membership_status
        == MembershipStatus.ACTIVE
    )

    assert (
        saved_membership.start_date.isoformat()
        == first_result["start_date"]
    )

    assert (
        saved_membership.end_date.isoformat()
        == first_result["end_date"]
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert len(history) == 1
    assert history[0].change_reason == "First approval"

    assert_membership_decision_notification(
        db,
        membership_id,
        saved_membership.user_id,
        MembershipStatus.ACTIVE,
    )

def test_rejection_preserves_verified_payment(
    db,
    admin_client,
    admin_user,
    create_member,
    create_verified_payment,
):
    user, membership = create_member(1)

    fee, payment = create_verified_payment(
        membership.membership_id
    )

    membership_id = membership.membership_id
    user_id = user.user_id
    admin_id = admin_user.user_id
    fee_id = fee.fee_id
    payment_id = payment.payment_id

    original_reference = payment.payment_reference
    original_verified_at = payment.verified_at
    original_account_status = user.account_status

    db.commit()

    response = admin_client.patch(
        f"/api/v1/admin/members/{membership_id}/status",
        json={
            "membership_status": "REJECTED",
            "change_reason": "Applicant details could not be verified",
        },
    )

    assert response.status_code == 200, response.text

    result = response.json()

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

    assert saved_membership.start_date is None
    assert saved_membership.end_date is None

    saved_fee = db.get(MembershipFee, fee_id)

    saved_payment = db.get(
        MembershipPayment, payment_id
    )

    assert saved_fee is not None
    assert saved_payment is not None

    assert saved_fee.fee_status == MembershipFeeStatus.PAID
    assert saved_fee.amount_due == Decimal("1500.00")

    assert (
        saved_payment.payment_status
        == MembershipPaymentStatus.VERIFIED
    )

    assert saved_payment.amount_paid == Decimal("1500.00")
    assert saved_payment.payment_reference == original_reference
    assert saved_payment.verified_at == original_verified_at

    saved_user = db.get(User, user_id)

    assert saved_user.account_status == original_account_status

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).one()

    assert history.previous_status == MembershipStatus.PENDING
    assert history.new_status == MembershipStatus.REJECTED
    assert history.changed_by == admin_id

    assert (
        history.change_reason
        == "Applicant details could not be verified"
    )

    assert_membership_decision_notification(
        db,
        membership_id,
        saved_membership.user_id,
        MembershipStatus.REJECTED,
    )

def test_activation_rolls_back_on_commit_failure(
    db,
    admin_user,
    create_member,
    create_verified_payment,
):
    user, membership = create_member(1)

    fee, payment = create_verified_payment(
        membership.membership_id
    )

    membership_id = membership.membership_id
    user_id = user.user_id
    fee_id = fee.fee_id
    payment_id = payment.payment_id

    original_account_status = user.account_status
    original_confirmation = user.is_confirmed
    original_verified_at = payment.verified_at
    original_reference = payment.payment_reference

    # Preserve the initial test records before simulating
    # a failure in the approval transaction.

    db.commit()

    app = FastAPI()

    app.include_router(
        router,
        prefix="/api/v1",
    )

    app.dependency_overrides[get_db] = lambda: db

    app.dependency_overrides[require_admin] = (
        lambda: admin_user
    )

    app.dependency_overrides[get_current_user] = (
        lambda: admin_user
    )

    def fail_commit():
        # Confirm that the activation service reached
        # the commit stage before simulating failure.

        assert (
            membership.membership_status
            == MembershipStatus.ACTIVE
        )

        assert membership.start_date is not None
        assert membership.end_date is not None

        pending_history = db.scalars(
            select(MembershipHistory).where(
                MembershipHistory.membership_id
                == membership_id
            )
        ).one()

        assert (
            pending_history.new_status
            == MembershipStatus.ACTIVE
        )

        assert_membership_decision_notification(
            db,
            membership_id,
            membership.user_id,
            MembershipStatus.ACTIVE,
        )

        raise SQLAlchemyError(
            "Simulated activation commit failure"
        )

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:

        with patch.object(
            db,
            "commit",
            side_effect=fail_commit,
        ) as mock_commit:

            with patch.object(
                db,
                "rollback",
                wraps=db.rollback,
            ) as mock_rollback:

                response = client.patch(
                    f"/api/v1/admin/members/{membership_id}/status",
                    json={
                        "membership_status": "ACTIVE",
                        "change_reason": "Rollback test approval",
                    },
                )

                assert response.status_code == 500

                mock_commit.assert_called_once()
                mock_rollback.assert_called_once()

    # Reload the database records after rollback.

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

    # No approval history should survive the rollback.

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership_id
        )
    ).all()

    assert history == []

    # The original payment records must remain intact.

    saved_fee = db.get(
        MembershipFee, fee_id
    )

    saved_payment = db.get(
        MembershipPayment, payment_id
    )

    assert (
        saved_fee.fee_status
        == MembershipFeeStatus.PAID
    )

    assert saved_fee.amount_due == Decimal("1500.00")

    assert (
        saved_payment.payment_status
        == MembershipPaymentStatus.VERIFIED
    )

    assert saved_payment.amount_paid == Decimal("1500.00")

    assert (
        saved_payment.verified_at
        == original_verified_at
    )

    assert (
        saved_payment.payment_reference
        == original_reference
    )

    # The applicant's authentication account must
    # also remain unchanged.

    saved_user = db.get(User, user_id)

    assert (
        saved_user.account_status
        == original_account_status
    )

    assert (
        saved_user.is_confirmed
        == original_confirmation
    )

    # Verify that the notification was rolled back.

    assert_no_membership_decision_notification(
        db,
        membership_id,
    )


def assert_membership_decision_notification(
    db,
    membership_id,
    user_id,
    expected_status,
):
    """Verify exactly one correct decision notification."""

    notifications = db.scalars(
        select(Notification).where(
            Notification.membership_id == membership_id
        )
    ).all()

    assert len(notifications) == 1

    notification = notifications[0]

    assert notification.user_id == user_id
    assert notification.membership_id == membership_id
    assert notification.fee_id is None

    assert notification.delivery_status == "PENDING"
    assert notification.sent_at is None
    assert notification.read_at is None
    assert notification.created_at is not None

    if expected_status == MembershipStatus.ACTIVE:

        assert (
            notification.notification_type
            == "MEMBERSHIP_APPROVED"
        )

        assert notification.title == "Membership Approved"

        assert notification.message == (
            "Your membership application has been approved. "
            "Welcome to Mora Hiking Club!"
        )

    elif expected_status == MembershipStatus.REJECTED:

        assert (
            notification.notification_type
            == "MEMBERSHIP_REJECTED"
        )

        assert (
            notification.title
            == "Membership Application Rejected"
        )

        assert notification.message == (
            "Your membership application was not approved. "
            "Please contact the club for further assistance."
        )

    else:
        pytest.fail("Unexpected membership decision status")

def assert_no_membership_decision_notification(
    db,
    membership_id,
):
    """Verify that no notification exists for a failed decision."""

    notifications = db.scalars(
        select(Notification).where(
            Notification.membership_id == membership_id
        )
    ).all()

    assert notifications == []

def test_membership_approval_rolls_back_on_notification_insert_failure(
    db,
    admin_user,
    create_member,
    create_verified_payment,
):
    """A failed notification insert must roll back approval."""

    user, membership = create_member(99)

    fee, payment = create_verified_payment(
        membership.membership_id,
        reference="NOTIFICATION-FAILURE-001",
    )

    membership_id = membership.membership_id
    fee_id = fee.fee_id
    payment_id = payment.payment_id

    db.commit()

    test_app = FastAPI()

    test_app.include_router(
        router,
        prefix="/api/v1",
    )

    test_app.dependency_overrides[get_db] = lambda: db

    test_app.dependency_overrides[
        require_admin
    ] = lambda: admin_user

    test_app.dependency_overrides[
        get_current_user
    ] = lambda: admin_user

    def fail_notification_insert(
        mapper,
        connection,
        target,
    ):
        raise SQLAlchemyError(
            "Simulated notification insert failure"
        )

    event.listen(
        Notification,
        "before_insert",
        fail_notification_insert,
    )

    try:
        with TestClient(
            test_app,
            raise_server_exceptions=False,
        ) as client:

            response = client.patch(
                f"/api/v1/admin/members/{membership_id}/status",
                json={
                    "membership_status": "ACTIVE",
                    "change_reason": "Notification failure test",
                },
            )

        assert response.status_code == 500

    finally:

        event.remove(
            Notification,
            "before_insert",
            fail_notification_insert,
        )

        db.rollback()

    db.expire_all()

    saved_membership = db.get(
        Membership,
        membership_id,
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

    assert_no_membership_decision_notification(
        db,
        membership_id,
    )

    saved_fee = db.get(
        MembershipFee,
        fee_id,
    )

    saved_payment = db.get(
        MembershipPayment,
        payment_id,
    )

    assert saved_fee.fee_status == MembershipFeeStatus.PAID

    assert (
        saved_payment.payment_status
        == MembershipPaymentStatus.VERIFIED
    )

    assert saved_fee.amount_due == Decimal("1500.00")
    assert saved_payment.amount_paid == Decimal("1500.00")