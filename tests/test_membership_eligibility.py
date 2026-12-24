from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal

import pytest

from sqlalchemy import select

from app.core.membership_constants import (
    MembershipStatus,
    MembershipFeeStatus,
    MembershipPaymentStatus,
)
from app.db.models import (
    User,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
    MembershipHistory,
)
from app.services.membership_eligibility import (
    ensure_membership_payment_eligible,
)
from app.services.membership_errors import (
    MembershipApprovalBlockedError,
    InvalidMembershipTransitionError,
)
from app.services.membership import (
    prepare_membership_activation,
)
from app.services.membership_dates import (
    calculate_membership_end_date,
)


@pytest.fixture
def category(db):
    category = MembershipCategory(
        category_name="Test Payment Eligibility",
        membership_fee=Decimal("1500.00"),
        duration_months=12,
        is_active=True,
    )

    db.add(category)
    db.flush()

    return category


@pytest.fixture
def create_membership(db, category):
    """Create a temporary pending membership."""

    def factory(number: int = 1):
        user = User(
            full_name=f"Eligibility Test Member {number}",
            email=f"eligibility-{number}@example.com",
            password_hash="test-placeholder-hash",
        )

        db.add(user)
        db.flush()

        membership = Membership(
            user_id=user.user_id,
            category_id=category.category_id,
            membership_status=MembershipStatus.PENDING,
        )

        db.add(membership)
        db.flush()

        return membership

    return factory


@pytest.fixture
def create_fee(db):
    """Create a temporary membership fee."""

    def factory(
        membership_id: int,
        amount: str = "1500.00",
        status: MembershipFeeStatus = MembershipFeeStatus.PAID,
    ):
        fee = MembershipFee(
            membership_id=membership_id,
            amount_due=Decimal(amount),
            fee_status=status,
        )

        db.add(fee)
        db.flush()

        return fee

    return factory


@pytest.fixture
def create_payment(db):
    """Create a controlled payment record."""

    def factory(
        fee_id: int,
        amount: str = "1500.00",
        status: MembershipPaymentStatus = (
            MembershipPaymentStatus.VERIFIED
        ),
        has_verification_timestamp: bool = True,
    ):
        payment = MembershipPayment(
            fee_id=fee_id,
            amount_paid=Decimal(amount),
            payment_method="TEST",
            payment_status=status,
            paid_at=datetime.now(timezone.utc),
            verified_at=(
                datetime.now(timezone.utc)
                if has_verification_timestamp
                else None
            ),
        )

        db.add(payment)
        db.flush()

        return payment

    return factory


def test_membership_without_fees_is_blocked(
    db, create_membership
):
    membership = create_membership()

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="No membership fee records found",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


def test_zero_cost_membership_is_blocked(
    db, create_membership, create_fee
):
    membership = create_membership()

    create_fee(
        membership.membership_id,
        amount="0.00",
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="Zero-cost membership approval",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


@pytest.mark.parametrize(
    "fee_status",
    [
        MembershipFeeStatus.PENDING,
        MembershipFeeStatus.OVERDUE,
    ],
)
def test_unpaid_fee_is_blocked(
    db,
    create_membership,
    create_fee,
    create_payment,
    fee_status,
):
    membership = create_membership()

    fee = create_fee(
        membership.membership_id,
        status=fee_status,
    )

    create_payment(fee.fee_id)

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="All membership fees must be marked as paid",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


def test_waived_fee_is_blocked(
    db, create_membership, create_fee
):
    membership = create_membership()

    create_fee(
        membership.membership_id,
        status=MembershipFeeStatus.WAIVED,
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="Waived membership fee approval",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


def test_paid_fee_without_payment_is_blocked(
    db, create_membership, create_fee
):
    membership = create_membership()

    create_fee(membership.membership_id)

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="A membership fee has no verified payment",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


@pytest.mark.parametrize(
    "payment_status",
    [
        MembershipPaymentStatus.SUBMITTED,
        MembershipPaymentStatus.REJECTED,
    ],
)
def test_unverified_payment_is_blocked(
    db,
    create_membership,
    create_fee,
    create_payment,
    payment_status,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    create_payment(
        fee.fee_id,
        status=payment_status,
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="A membership fee has no verified payment",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


def test_missing_verification_timestamp_is_blocked(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    create_payment(
        fee.fee_id,
        has_verification_timestamp=False,
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="A membership fee has no verified payment",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


@pytest.mark.parametrize(
    "amount",
    ["0.00", "1000.00", "1499.99"],
)
def test_insufficient_payment_is_blocked(
    db,
    create_membership,
    create_fee,
    create_payment,
    amount,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    create_payment(
        fee.fee_id,
        amount=amount,
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="no sufficient verified individual payment",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


@pytest.mark.parametrize(
    "amount",
    ["1500.00", "1500.01", "2000.00"],
)
def test_sufficient_verified_payment_is_eligible(
    db,
    create_membership,
    create_fee,
    create_payment,
    amount,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    create_payment(
        fee.fee_id,
        amount=amount,
    )

    result = ensure_membership_payment_eligible(
        db, membership.membership_id
    )

    assert result is None


def test_partial_payments_are_not_combined(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    create_payment(fee.fee_id, amount="1000.00")
    create_payment(fee.fee_id, amount="500.00")

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="no sufficient verified individual payment",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


def test_payment_from_another_membership_is_ignored(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    first = create_membership(1)
    second = create_membership(2)

    create_fee(first.membership_id)

    second_fee = create_fee(second.membership_id)

    create_payment(second_fee.fee_id)

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="A membership fee has no verified payment",
    ):
        ensure_membership_payment_eligible(
            db, first.membership_id
        )


def test_multiple_fully_paid_fees_are_eligible(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    first_fee = create_fee(
        membership.membership_id,
        amount="1500.00",
    )

    second_fee = create_fee(
        membership.membership_id,
        amount="500.00",
    )

    create_payment(
        first_fee.fee_id,
        amount="1500.00",
    )

    create_payment(
        second_fee.fee_id,
        amount="500.00",
    )

    assert ensure_membership_payment_eligible(
        db, membership.membership_id
    ) is None


def test_one_unpaid_fee_blocks_membership(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    first_fee = create_fee(
        membership.membership_id
    )

    create_payment(first_fee.fee_id)

    create_fee(
        membership.membership_id,
        status=MembershipFeeStatus.PENDING,
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="All membership fees must be marked as paid",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


def test_overpayment_cannot_cover_another_fee(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    first_fee = create_fee(
        membership.membership_id,
        amount="1500.00",
    )

    create_fee(
        membership.membership_id,
        amount="500.00",
    )

    create_payment(
        first_fee.fee_id,
        amount="2000.00",
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="A membership fee has no verified payment",
    ):
        ensure_membership_payment_eligible(
            db, membership.membership_id
        )


def test_full_verified_payment_with_failed_attempts(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    create_payment(
        fee.fee_id,
        status=MembershipPaymentStatus.REJECTED,
    )

    create_payment(
        fee.fee_id,
        status=MembershipPaymentStatus.SUBMITTED,
    )

    create_payment(
        fee.fee_id,
        status=MembershipPaymentStatus.VERIFIED,
    )

    assert ensure_membership_payment_eligible(
        db, membership.membership_id
    ) is None


def test_eligibility_check_does_not_activate_membership(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    payment = create_payment(fee.fee_id)

    ensure_membership_payment_eligible(
        db, membership.membership_id
    )

    db.refresh(membership)
    db.refresh(fee)
    db.refresh(payment)

    assert (
        membership.membership_status
        == MembershipStatus.PENDING
    )

    assert membership.start_date is None
    assert membership.end_date is None

    assert fee.fee_status == MembershipFeeStatus.PAID

    assert (
        payment.payment_status
        == MembershipPaymentStatus.VERIFIED
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership.membership_id
        )
    ).all()

    assert history == []

def test_prepare_annual_membership_activation(
    db,
    category,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)
    create_payment(fee.fee_id)

    before = datetime.now(
        ZoneInfo("Asia/Colombo")
    ).date()

    start_date, end_date = prepare_membership_activation(
        db, membership, category
    )

    after = datetime.now(
        ZoneInfo("Asia/Colombo")
    ).date()

    assert isinstance(start_date, date)
    assert before <= start_date <= after

    assert end_date == calculate_membership_end_date(
        start_date, 12
    )


def test_prepare_lifetime_membership_activation(
    db,
    category,
    create_membership,
    create_fee,
    create_payment,
):
    category.duration_months = None
    db.flush()

    membership = create_membership()

    fee = create_fee(membership.membership_id)
    create_payment(fee.fee_id)

    before = datetime.now(
        ZoneInfo("Asia/Colombo")
    ).date()

    start_date, end_date = prepare_membership_activation(
        db, membership, category
    )

    after = datetime.now(
        ZoneInfo("Asia/Colombo")
    ).date()

    assert before <= start_date <= after
    assert end_date is None


@pytest.mark.parametrize(
    "membership_status",
    [
        MembershipStatus.ACTIVE,
        MembershipStatus.EXPIRED,
        MembershipStatus.REJECTED,
        MembershipStatus.CANCELLED,
    ],
)
def test_prepare_activation_rejects_non_pending_membership(
    db,
    category,
    create_membership,
    create_fee,
    create_payment,
    membership_status,
):
    membership = create_membership()

    membership.membership_status = membership_status
    db.flush()

    fee = create_fee(membership.membership_id)
    create_payment(fee.fee_id)

    with pytest.raises(
        InvalidMembershipTransitionError,
        match="Only pending memberships can be activated",
    ):
        prepare_membership_activation(
            db, membership, category
        )


def test_prepare_activation_rejects_wrong_category(
    db,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)
    create_payment(fee.fee_id)

    wrong_category = MembershipCategory(
        category_name="Incorrect Activation Category",
        membership_fee=Decimal("1500.00"),
        duration_months=None,
        is_active=True,
    )

    db.add(wrong_category)
    db.flush()

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="Membership category does not match",
    ):
        prepare_membership_activation(
            db, membership, wrong_category
        )


def test_prepare_activation_without_fees_is_blocked(
    db,
    category,
    create_membership,
):
    membership = create_membership()

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="No membership fee records found",
    ):
        prepare_membership_activation(
            db, membership, category
        )


def test_prepare_activation_without_payment_is_blocked(
    db,
    category,
    create_membership,
    create_fee,
):
    membership = create_membership()

    create_fee(membership.membership_id)

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="A membership fee has no verified payment",
    ):
        prepare_membership_activation(
            db, membership, category
        )


def test_prepare_activation_with_insufficient_payment_is_blocked(
    db,
    category,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)

    create_payment(
        fee.fee_id,
        amount="1499.99",
    )

    with pytest.raises(
        MembershipApprovalBlockedError,
        match="no sufficient verified individual payment",
    ):
        prepare_membership_activation(
            db, membership, category
        )


def test_prepare_activation_does_not_modify_membership(
    db,
    category,
    create_membership,
    create_fee,
    create_payment,
):
    membership = create_membership()

    fee = create_fee(membership.membership_id)
    payment = create_payment(fee.fee_id)

    original_updated_at = membership.updated_at

    start_date, end_date = prepare_membership_activation(
        db, membership, category
    )

    assert start_date is not None
    assert end_date is not None

    db.refresh(membership)
    db.refresh(fee)
    db.refresh(payment)

    assert (
        membership.membership_status
        == MembershipStatus.PENDING
    )

    assert membership.start_date is None
    assert membership.end_date is None
    assert membership.updated_at == original_updated_at

    assert fee.fee_status == MembershipFeeStatus.PAID

    assert (
        payment.payment_status
        == MembershipPaymentStatus.VERIFIED
    )

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == membership.membership_id
        )
    ).all()

    assert history == []