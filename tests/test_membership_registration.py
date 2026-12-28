from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.auth_constants import AccountStatus

from app.core.membership_constants import (
    MembershipStatus,
    MembershipFeeStatus,
)

from app.db.models import (
    User,
    MemberProfile,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
    MembershipHistory,
    Notification,
)

from app.services.membership_registration import (
    create_initial_membership,
    MembershipRegistrationResult,
)

from app.services.membership_errors import (
    RegistrationUserNotFoundError,
    MembershipCategoryNotFoundError,
    InactiveMembershipCategoryError,
    MemberProfileAlreadyExistsError,
    OpenMembershipAlreadyExistsError,
    MembershipRegistrationBlockedError,
)


# ============================================================
# FIXTURES
# ============================================================


@pytest.fixture
def create_user(db):
    """Create an account without membership-related records."""

    def factory(
        account_status=AccountStatus.PENDING,
    ):
        unique_id = uuid4().hex[:12]

        user = User(
            full_name=f"Registration Test {unique_id}",
            email=f"registration-{unique_id}@example.com",
            password_hash="test-placeholder-hash",
            phone="0771234567",
            account_status=account_status,
            is_confirmed=False,
        )

        db.add(user)
        db.flush()

        return user

    return factory


@pytest.fixture
def create_category(db):
    """Create configurable membership categories."""

    def factory(
        fee=Decimal("1500.00"),
        duration_months=12,
        is_active=True,
    ):
        category = MembershipCategory(
            category_name=f"Registration Test {uuid4().hex[:12]}",
            description="Temporary registration test category",
            membership_fee=fee,
            duration_months=duration_months,
            is_active=is_active,
        )

        db.add(category)
        db.flush()

        return category

    return factory


@pytest.fixture
def user(create_user):
    return create_user()


@pytest.fixture
def category(create_category):
    return create_category()


def assert_no_registration_records(
    db,
    user_id,
):
    """Verify that registration records were not created."""

    assert db.get(MemberProfile, user_id) is None

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user_id
        )
    ).all()

    assert memberships == []


# ============================================================
# SUCCESSFUL REGISTRATION TESTS
# ============================================================


def test_creates_initial_annual_membership(
    db, user, category
):
    result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    assert isinstance(
        result,
        MembershipRegistrationResult,
    )

    assert result.profile.user_id == user.user_id

    assert result.membership.membership_id is not None
    assert result.membership.user_id == user.user_id

    assert (
        result.membership.category_id
        == category.category_id
    )

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    assert result.membership.start_date is None
    assert result.membership.end_date is None

    assert result.fee.fee_id is not None

    assert (
        result.fee.membership_id
        == result.membership.membership_id
    )

    assert result.fee.amount_due == Decimal("1500.00")

    assert (
        result.fee.fee_status
        == MembershipFeeStatus.PENDING
    )

    assert result.fee.due_date is None


def test_creates_initial_lifetime_membership(
    db, user, create_category
):
    category = create_category(
        fee=Decimal("5000.00"),
        duration_months=None,
    )

    result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    assert category.duration_months is None

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    assert result.membership.start_date is None
    assert result.membership.end_date is None

    assert result.fee.amount_due == Decimal("5000.00")

    assert (
        result.fee.fee_status
        == MembershipFeeStatus.PENDING
    )


def test_initial_profile_contains_no_invented_information(
    db, user, category
):
    result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    profile = result.profile

    assert profile.user_id == user.user_id
    assert profile.university_id is None
    assert profile.faculty is None
    assert profile.department is None
    assert profile.batch is None
    assert profile.date_of_birth is None
    assert profile.emergency_contact_name is None
    assert profile.emergency_contact_phone is None
    assert profile.medical_notes is None
    assert profile.profile_photo_key is None


def test_active_account_can_register_initial_membership(
    db, create_user, category
):
    user = create_user(
        account_status=AccountStatus.ACTIVE
    )

    result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    assert user.account_status == AccountStatus.ACTIVE

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    assert result.profile.user_id == user.user_id


# ============================================================
# CATEGORY VALIDATION TESTS
# ============================================================


def test_rejects_nonexistent_category(
    db, user
):
    assert db.get(MembershipCategory, -1) is None

    with pytest.raises(
        MembershipCategoryNotFoundError,
        match="Membership category not found",
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=-1,
        )

    assert_no_registration_records(
        db, user.user_id
    )


def test_rejects_inactive_category(
    db, user, create_category
):
    category = create_category(
        is_active=False
    )

    with pytest.raises(
        InactiveMembershipCategoryError,
        match="Selected membership category is inactive",
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=category.category_id,
        )

    assert_no_registration_records(
        db, user.user_id
    )


def test_rejects_unconfigured_zero_cost_category(
    db, user, create_category
):
    category = create_category(
        fee=Decimal("0.00")
    )

    with pytest.raises(
        MembershipRegistrationBlockedError,
        match="fee has not been configured",
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=category.category_id,
        )

    assert_no_registration_records(
        db, user.user_id
    )


# ============================================================
# USER VALIDATION TESTS
# ============================================================


def test_rejects_nonexistent_user(
    db, category
):
    assert db.get(User, -1) is None

    with pytest.raises(
        RegistrationUserNotFoundError,
        match="Registration user not found",
    ):
        create_initial_membership(
            db,
            user_id=-1,
            category_id=category.category_id,
        )

    assert_no_registration_records(db, -1)


@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.SUSPENDED,
        AccountStatus.INACTIVE,
    ],
)
def test_rejects_blocked_accounts(
    db, create_user, category, account_status
):
    user = create_user(
        account_status=account_status
    )

    with pytest.raises(
        MembershipRegistrationBlockedError,
        match="Membership registration is not allowed",
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=category.category_id,
        )

    assert_no_registration_records(
        db, user.user_id
    )


# ============================================================
# DUPLICATE REGISTRATION TESTS
# ============================================================


def test_rejects_existing_member_profile(
    db, user, category
):
    profile = MemberProfile(
        user_id=user.user_id,
        faculty="Engineering",
    )

    db.add(profile)
    db.flush()

    with pytest.raises(
        MemberProfileAlreadyExistsError,
        match="Member profile already exists",
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=category.category_id,
        )

    saved_profile = db.get(
        MemberProfile, user.user_id
    )

    assert saved_profile.faculty == "Engineering"

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user.user_id
        )
    ).all()

    assert memberships == []


@pytest.mark.parametrize(
    "membership_status",
    [
        MembershipStatus.PENDING,
        MembershipStatus.ACTIVE,
    ],
)
def test_rejects_existing_open_membership(
    db, user, category, membership_status
):
    existing = Membership(
        user_id=user.user_id,
        category_id=category.category_id,
        membership_status=membership_status,
        start_date=(
            date(2026, 1, 1)
            if membership_status == MembershipStatus.ACTIVE
            else None
        ),
        end_date=(
            date(2027, 1, 1)
            if membership_status == MembershipStatus.ACTIVE
            else None
        ),
    )

    db.add(existing)
    db.flush()

    with pytest.raises(
        OpenMembershipAlreadyExistsError,
        match="pending or active membership",
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=category.category_id,
        )

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user.user_id
        )
    ).all()

    assert len(memberships) == 1

    assert (
        memberships[0].membership_id
        == existing.membership_id
    )

    assert (
        memberships[0].membership_status
        == membership_status
    )

    assert db.get(
        MemberProfile, user.user_id
    ) is None


@pytest.mark.parametrize(
    "membership_status",
    [
        MembershipStatus.EXPIRED,
        MembershipStatus.REJECTED,
        MembershipStatus.CANCELLED,
    ],
)
def test_initial_registration_rejects_historical_memberships(
    db, user, category, membership_status
):
    existing = Membership(
        user_id=user.user_id,
        category_id=category.category_id,
        membership_status=membership_status,
    )

    db.add(existing)
    db.flush()

    with pytest.raises(
        MembershipRegistrationBlockedError,
        match="existing membership history",
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=category.category_id,
        )

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user.user_id
        )
    ).all()

    assert len(memberships) == 1

    assert (
        memberships[0].membership_status
        == membership_status
    )

    assert db.get(
        MemberProfile, user.user_id
    ) is None


def test_repeated_registration_does_not_create_duplicates(
    db, user, category
):
    first_result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    with pytest.raises(
        OpenMembershipAlreadyExistsError
    ):
        create_initial_membership(
            db,
            user_id=user.user_id,
            category_id=category.category_id,
        )

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user.user_id
        )
    ).all()

    assert len(memberships) == 1

    fees = db.scalars(
        select(MembershipFee).where(
            MembershipFee.membership_id
            == first_result.membership.membership_id
        )
    ).all()

    assert len(fees) == 1

    assert fees[0].fee_id == first_result.fee.fee_id


# ============================================================
# FEE INTEGRITY TESTS
# ============================================================


def test_fee_uses_exact_database_category_amount(
    db, user, create_category
):
    category = create_category(
        fee=Decimal("1750.75")
    )

    result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    assert result.fee.amount_due == Decimal("1750.75")

    db.expire_all()

    saved_fee = db.get(
        MembershipFee, result.fee.fee_id
    )

    assert saved_fee.amount_due == Decimal("1750.75")

    assert isinstance(
        saved_fee.amount_due,
        Decimal,
    )


def test_existing_fee_is_not_changed_by_category_price_update(
    db, user, category
):
    result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    fee_id = result.fee.fee_id

    category.membership_fee = Decimal("2500.00")

    db.flush()
    db.expire_all()

    saved_fee = db.get(
        MembershipFee, fee_id
    )

    assert category.membership_fee == Decimal("2500.00")

    assert saved_fee.amount_due == Decimal("1500.00")


# ============================================================
# TRANSACTION SAFETY TESTS
# ============================================================


def test_service_does_not_commit_or_rollback(
    db, user, category
):
    with patch.object(
        db, "commit", wraps=db.commit
    ) as commit_mock:

        with patch.object(
            db, "rollback", wraps=db.rollback
        ) as rollback_mock:

            result = create_initial_membership(
                db,
                user_id=user.user_id,
                category_id=category.category_id,
            )

            commit_mock.assert_not_called()
            rollback_mock.assert_not_called()

    assert result.membership.membership_id is not None
    assert result.fee.fee_id is not None


def test_caller_can_commit_registration_records(
    db, user, category
):
    user_id = user.user_id

    result = create_initial_membership(
        db,
        user_id=user_id,
        category_id=category.category_id,
    )

    membership_id = result.membership.membership_id
    fee_id = result.fee.fee_id

    db.commit()
    db.expire_all()

    saved_profile = db.get(
        MemberProfile, user_id
    )

    saved_membership = db.get(
        Membership, membership_id
    )

    saved_fee = db.get(
        MembershipFee, fee_id
    )

    assert saved_profile is not None
    assert saved_membership is not None
    assert saved_fee is not None

    assert saved_membership.user_id == user_id
    assert saved_fee.membership_id == membership_id


def test_caller_can_rollback_all_membership_records(
    db, user, category
):
    user_id = user.user_id
    category_id = category.category_id

    # Preserve the original account and category.
    db.commit()

    result = create_initial_membership(
        db,
        user_id=user_id,
        category_id=category_id,
    )

    membership_id = result.membership.membership_id
    fee_id = result.fee.fee_id

    db.rollback()
    db.expire_all()

    assert db.get(User, user_id) is not None

    assert db.get(
        MembershipCategory, category_id
    ) is not None

    assert db.get(
        MemberProfile, user_id
    ) is None

    assert db.get(
        Membership, membership_id
    ) is None

    assert db.get(
        MembershipFee, fee_id
    ) is None


def test_caller_rollback_removes_account_and_membership_together(
    db, create_user, category
):
    category_id = category.category_id

    # Preserve only the category before registration begins.
    db.commit()

    user = create_user()
    user_id = user.user_id

    result = create_initial_membership(
        db,
        user_id=user_id,
        category_id=category_id,
    )

    membership_id = result.membership.membership_id
    fee_id = result.fee.fee_id

    # Simulate the caller aborting the entire registration.
    db.rollback()
    db.expire_all()

    assert db.get(User, user_id) is None

    assert db.get(
        MemberProfile, user_id
    ) is None

    assert db.get(
        Membership, membership_id
    ) is None

    assert db.get(
        MembershipFee, fee_id
    ) is None

    assert db.get(
        MembershipCategory, category_id
    ) is not None


# ============================================================
# ISOLATION AND SIDE EFFECT TESTS
# ============================================================


def test_registration_records_are_isolated_between_users(
    db, create_user, create_category
):
    first_user = create_user()
    second_user = create_user()

    first_category = create_category(
        fee=Decimal("1500.00"),
        duration_months=12,
    )

    second_category = create_category(
        fee=Decimal("5000.00"),
        duration_months=None,
    )

    first_result = create_initial_membership(
        db,
        user_id=first_user.user_id,
        category_id=first_category.category_id,
    )

    second_result = create_initial_membership(
        db,
        user_id=second_user.user_id,
        category_id=second_category.category_id,
    )

    assert (
        first_result.profile.user_id
        == first_user.user_id
    )

    assert (
        second_result.profile.user_id
        == second_user.user_id
    )

    assert (
        first_result.membership.membership_id
        != second_result.membership.membership_id
    )

    assert (
        first_result.membership.category_id
        == first_category.category_id
    )

    assert (
        second_result.membership.category_id
        == second_category.category_id
    )

    assert (
        first_result.fee.membership_id
        == first_result.membership.membership_id
    )

    assert (
        second_result.fee.membership_id
        == second_result.membership.membership_id
    )

    assert first_result.fee.amount_due == Decimal("1500.00")
    assert second_result.fee.amount_due == Decimal("5000.00")


def test_registration_does_not_create_unapproved_side_effects(
    db, user, category
):
    original_name = user.full_name
    original_email = user.email
    original_phone = user.phone
    original_password_hash = user.password_hash
    original_account_status = user.account_status
    original_confirmation = user.is_confirmed

    result = create_initial_membership(
        db,
        user_id=user.user_id,
        category_id=category.category_id,
    )

    payments = db.scalars(
        select(MembershipPayment).where(
            MembershipPayment.fee_id
            == result.fee.fee_id
        )
    ).all()

    history = db.scalars(
        select(MembershipHistory).where(
            MembershipHistory.membership_id
            == result.membership.membership_id
        )
    ).all()

    notifications = db.scalars(
        select(Notification).where(
            Notification.user_id == user.user_id
        )
    ).all()

    assert payments == []
    assert history == []
    assert notifications == []

    db.expire_all()

    assert user.full_name == original_name
    assert user.email == original_email
    assert user.phone == original_phone
    assert user.password_hash == original_password_hash

    assert (
        user.account_status
        == original_account_status
    )

    assert (
        user.is_confirmed
        == original_confirmation
    )

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    # ============================================================
# DATABASE FAILURE AND ATOMICITY TESTS
# ============================================================


@pytest.mark.parametrize(
    "failing_model",
    [
        MemberProfile,
        Membership,
        MembershipFee,
    ],
    ids=[
        "profile-creation-failure",
        "membership-creation-failure",
        "fee-creation-failure",
    ],
)
def test_caller_can_rollback_after_registration_write_failure(
    db, user, category, failing_model
):
    user_id = user.user_id
    category_id = category.category_id

    # Preserve the existing account and category.
    db.commit()

    original_flush = db.flush

    def failing_flush(*args, **kwargs):
        if any(
            isinstance(record, failing_model)
            for record in db.new
        ):
            raise SQLAlchemyError(
                "Simulated registration write failure"
            )

        return original_flush(*args, **kwargs)

    with patch.object(
        db,
        "flush",
        side_effect=failing_flush,
    ):
        with pytest.raises(
            SQLAlchemyError,
            match="Simulated registration write failure",
        ):
            create_initial_membership(
                db,
                user_id=user_id,
                category_id=category_id,
            )

    # The caller is responsible for rolling back.
    db.rollback()
    db.expire_all()

    assert db.get(User, user_id) is not None

    assert db.get(
        MembershipCategory, category_id
    ) is not None

    assert_no_registration_records(
        db, user_id
    )

    remaining_fees = db.scalars(
        select(MembershipFee)
        .join(
            Membership,
            Membership.membership_id
            == MembershipFee.membership_id,
        )
        .where(Membership.user_id == user_id)
    ).all()

    assert remaining_fees == []


def test_registration_failure_can_rollback_new_account(
    db, create_user, category
):
    category_id = category.category_id

    # Preserve the category, but not the new account.
    db.commit()

    user = create_user()
    user_id = user.user_id

    original_flush = db.flush

    def failing_flush(*args, **kwargs):
        if any(
            isinstance(record, MembershipFee)
            for record in db.new
        ):
            raise SQLAlchemyError(
                "Simulated fee creation failure"
            )

        return original_flush(*args, **kwargs)

    with patch.object(
        db,
        "flush",
        side_effect=failing_flush,
    ):
        with pytest.raises(
            SQLAlchemyError,
            match="Simulated fee creation failure",
        ):
            create_initial_membership(
                db,
                user_id=user_id,
                category_id=category_id,
            )

    db.rollback()
    db.expire_all()

    assert db.get(User, user_id) is None

    assert_no_registration_records(
        db, user_id
    )

    assert db.get(
        MembershipCategory, category_id
    ) is not None


def test_registration_can_retry_after_rollback(
    db, user, category
):
    user_id = user.user_id
    category_id = category.category_id

    db.commit()

    original_flush = db.flush

    def failing_flush(*args, **kwargs):
        if any(
            isinstance(record, MembershipFee)
            for record in db.new
        ):
            raise SQLAlchemyError(
                "Temporary fee creation failure"
            )

        return original_flush(*args, **kwargs)

    with patch.object(
        db,
        "flush",
        side_effect=failing_flush,
    ):
        with pytest.raises(
            SQLAlchemyError,
            match="Temporary fee creation failure",
        ):
            create_initial_membership(
                db,
                user_id=user_id,
                category_id=category_id,
            )

    db.rollback()

    assert_no_registration_records(
        db, user_id
    )

    # Retry after the simulated failure has been removed.
    result = create_initial_membership(
        db,
        user_id=user_id,
        category_id=category_id,
    )

    assert result.profile.user_id == user_id

    assert (
        result.membership.membership_status
        == MembershipStatus.PENDING
    )

    assert (
        result.fee.fee_status
        == MembershipFeeStatus.PENDING
    )

    memberships = db.scalars(
        select(Membership).where(
            Membership.user_id == user_id
        )
    ).all()

    assert len(memberships) == 1

    fees = db.scalars(
        select(MembershipFee).where(
            MembershipFee.membership_id
            == result.membership.membership_id
        )
    ).all()

    assert len(fees) == 1