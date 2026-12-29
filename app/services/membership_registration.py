from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth_constants import BLOCKED_ACCOUNT_STATUSES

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
)

from app.services.membership_errors import (
    RegistrationUserNotFoundError,
    MembershipCategoryNotFoundError,
    InactiveMembershipCategoryError,
    MemberProfileAlreadyExistsError,
    OpenMembershipAlreadyExistsError,
    MembershipRegistrationBlockedError,
    MembershipRegistrationAccountBlockedError,
)


@dataclass(frozen=True)
class MembershipRegistrationResult:
    """Records created during initial membership registration."""

    profile: MemberProfile
    membership: Membership
    fee: MembershipFee


def get_registration_user(
    db: Session,
    user_id: int,
) -> User:
    """
    Retrieve and lock the user for membership registration.

    Locking the user helps serialize concurrent membership
    registration attempts for the same account.
    """

    user = db.scalar(
        select(User)
        .where(User.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if user is None:
        raise RegistrationUserNotFoundError(
            "Registration user not found"
        )

    if user.account_status in BLOCKED_ACCOUNT_STATUSES:
        raise MembershipRegistrationAccountBlockedError(
            "Membership registration is not allowed "
            "for this account"
        )

    return user


def get_registration_category(
    db: Session,
    category_id: int,
) -> MembershipCategory:
    """
    Retrieve and validate the selected membership category.

    The category fee is obtained directly from the database.
    """

    category = db.scalar(
        select(MembershipCategory)
        .where(
            MembershipCategory.category_id == category_id
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )

    if category is None:
        raise MembershipCategoryNotFoundError(
            "Membership category not found"
        )

    if not category.is_active:
        raise InactiveMembershipCategoryError(
            "Selected membership category is inactive"
        )

    if category.membership_fee <= 0:
        raise MembershipRegistrationBlockedError(
            "Membership category fee has not been configured "
            "for paid registration"
        )

    return category


def ensure_initial_registration_available(
    db: Session,
    user_id: int,
) -> None:
    """
    Prevent duplicate initial membership registration.

    Renewals and reapplications are separate workflows.
    """

    existing_membership_id = db.scalar(
        select(Membership.membership_id)
        .where(
            Membership.user_id == user_id,
            Membership.membership_status.in_(
                [
                    MembershipStatus.PENDING,
                    MembershipStatus.ACTIVE,
                ]
            ),
        )
        .limit(1)
    )

    if existing_membership_id is not None:
        raise OpenMembershipAlreadyExistsError(
            "User already has a pending or active membership"
        )

    existing_profile = db.get(
        MemberProfile,
        user_id,
    )

    if existing_profile is not None:
        raise MemberProfileAlreadyExistsError(
            "Member profile already exists"
        )

    historical_membership_id = db.scalar(
        select(Membership.membership_id)
        .where(Membership.user_id == user_id)
        .limit(1)
    )

    if historical_membership_id is not None:
        raise MembershipRegistrationBlockedError(
            "Initial registration is not available "
            "for users with existing membership history"
        )


def create_initial_membership(
    db: Session,
    *,
    user_id: int,
    category_id: int,
) -> MembershipRegistrationResult:
    """
    Create the records required for initial membership registration.

    This service creates:
        1. MemberProfile
        2. PENDING Membership
        3. PENDING MembershipFee

    The membership fee is copied from the selected database
    category, never from a client-supplied amount.

    This function does not commit or roll back the transaction.
    The calling registration service owns the transaction.
    """

    # --------------------------------------------------------
    # 1. Validate the registration user
    # --------------------------------------------------------

    user = get_registration_user(
        db,
        user_id,
    )

    # --------------------------------------------------------
    # 2. Prevent duplicate initial registration
    # --------------------------------------------------------

    ensure_initial_registration_available(
        db,
        user.user_id,
    )

    # --------------------------------------------------------
    # 3. Validate the selected membership category
    # --------------------------------------------------------

    category = get_registration_category(
        db,
        category_id,
    )

    # --------------------------------------------------------
    # 4. Create the member profile
    # --------------------------------------------------------

    profile = MemberProfile(
        user_id=user.user_id,
    )

    db.add(profile)
    db.flush()

    # --------------------------------------------------------
    # 5. Create the pending membership
    # --------------------------------------------------------

    membership = Membership(
        user_id=user.user_id,
        category_id=category.category_id,
        membership_status=MembershipStatus.PENDING,
        start_date=None,
        end_date=None,
    )

    db.add(membership)
    db.flush()

    # --------------------------------------------------------
    # 6. Create the initial membership fee
    # --------------------------------------------------------

    fee = MembershipFee(
        membership_id=membership.membership_id,
        amount_due=category.membership_fee,
        due_date=None,
        fee_status=MembershipFeeStatus.PENDING,
    )

    db.add(fee)
    db.flush()

    # --------------------------------------------------------
    # 7. Return the created records
    # --------------------------------------------------------

    return MembershipRegistrationResult(
        profile=profile,
        membership=membership,
        fee=fee,
    )