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