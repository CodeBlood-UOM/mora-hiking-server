from sqlalchemy import case, select
from sqlalchemy.orm import Session, raiseload
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.membership_constants import MembershipStatus
from app.db.models import (
    User,
    MemberProfile,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
    MembershipHistory,
)
from app.schemas.membership import (
    MemberProfileResponse,
    MemberProfileUpdate,
    MembershipResponse,
    MembershipCategoryResponse,
    MembershipFeeResponse,
    MembershipPaymentResponse,
    AdminMemberResponse,
    AdminMembershipStatusUpdate,
)

from app.services.membership_dates import (
    calculate_membership_end_date,
)
from app.services.membership_eligibility import (
    ensure_membership_payment_eligible,
)
from app.services.membership_errors import (
    MembershipNotFoundError,
    InvalidMembershipTransitionError,
    MembershipApprovalBlockedError,
)


def get_membership_categories(
    db: Session,
) -> list[MembershipCategory]:
    """Return all active membership categories."""

    statement = (
        select(MembershipCategory)
        .where(MembershipCategory.is_active.is_(True))
        .order_by(MembershipCategory.category_id)
    )

    return list(db.scalars(statement).all())


def get_current_membership(
    db: Session,
    user_id: int,
) -> MembershipResponse | None:
    """Return the open membership or latest historical membership."""

    membership_priority = case(
        (
            Membership.membership_status.in_(
                [
                    MembershipStatus.PENDING,
                    MembershipStatus.ACTIVE,
                ]
            ),
            0,
        ),
        else_=1,
    )

    statement = (
        select(Membership, MembershipCategory)
        .join(
            MembershipCategory,
            Membership.category_id
            == MembershipCategory.category_id,
        )
        .where(Membership.user_id == user_id)
        .order_by(
            membership_priority,
            Membership.created_at.desc(),
            Membership.membership_id.desc(),
        )
        .limit(1)
    )

    result = db.execute(statement).first()

    if result is None:
        return None

    membership, category = result

    return MembershipResponse(
        membership_id=membership.membership_id,
        membership_status=membership.membership_status,
        start_date=membership.start_date,
        end_date=membership.end_date,
        created_at=membership.created_at,
        category=MembershipCategoryResponse.model_validate(
            category
        ),
    )


def get_member_profile(
    db: Session,
    user_id: int,
) -> MemberProfileResponse | None:
    """Return combined user, profile and membership information."""

    statement = (
        select(User, MemberProfile)
        .join(
            MemberProfile,
            User.user_id == MemberProfile.user_id,
        )
        .where(User.user_id == user_id)
    )

    result = db.execute(statement).one_or_none()

    if result is None:
        return None

    user, profile = result

    return MemberProfileResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        university_id=profile.university_id,
        faculty=profile.faculty,
        department=profile.department,
        batch=profile.batch,
        date_of_birth=profile.date_of_birth,
        emergency_contact_name=profile.emergency_contact_name,
        emergency_contact_phone=profile.emergency_contact_phone,
        created_at=user.created_at,
        membership=get_current_membership(db, user_id),
    )

def update_member_profile(
    db: Session,
    user_id: int,
    data: MemberProfileUpdate,
) -> MemberProfileResponse | None:
    """Update permitted user and member profile fields."""

    user = db.get(User, user_id)
    profile = db.get(MemberProfile, user_id)

    if user is None or profile is None:
        return None

    user.full_name = data.full_name
    user.phone = data.phone

    profile.faculty = data.faculty
    profile.department = data.department
    profile.batch = data.batch
    profile.date_of_birth = data.date_of_birth
    profile.emergency_contact_name = (
        data.emergency_contact_name
    )
    profile.emergency_contact_phone = (
        data.emergency_contact_phone
    )

    db.flush()

    return get_member_profile(db, user_id)

def get_membership_fees_bulk(
    db: Session,
    membership_ids: list[int],
) -> dict[int, list[MembershipFeeResponse]]:
    """Retrieve fees and payments for multiple memberships."""

    if not membership_ids:
        return {}

    fee_statement = (
        select(MembershipFee)
        .where(
            MembershipFee.membership_id.in_(
                membership_ids
            )
        )
        .order_by(MembershipFee.fee_id)
    )

    fees = db.scalars(fee_statement).all()

    if not fees:
        return {}

    fee_ids = [fee.fee_id for fee in fees]

    payment_statement = (
        select(MembershipPayment)
        .where(MembershipPayment.fee_id.in_(fee_ids))
        .order_by(MembershipPayment.payment_id)
    )

    payments = db.scalars(payment_statement).all()

    payments_by_fee: dict[
        int, list[MembershipPaymentResponse]
    ] = {}

    for payment in payments:
        payments_by_fee.setdefault(
            payment.fee_id, []
        ).append(
            MembershipPaymentResponse.model_validate(
                payment
            )
        )

    fees_by_membership: dict[
        int, list[MembershipFeeResponse]
    ] = {}

    for fee in fees:
        fee_response = MembershipFeeResponse(
            fee_id=fee.fee_id,
            amount_due=fee.amount_due,
            due_date=fee.due_date,
            fee_status=fee.fee_status,
            payments=payments_by_fee.get(
                fee.fee_id, []
            ),
        )

        fees_by_membership.setdefault(
            fee.membership_id, []
        ).append(fee_response)

    return fees_by_membership


def get_membership_fees(
    db: Session,
    membership_id: int,
) -> list[MembershipFeeResponse]:
    """Return fees and payments for a single membership."""

    return get_membership_fees_bulk(
        db, [membership_id]
    ).get(membership_id, [])

def get_admin_members(
    db: Session,
    status: MembershipStatus | None = None,
) -> list[AdminMemberResponse]:
    """Return membership records for administrative review."""

    statement = (
        select(
            User,
            MemberProfile,
            Membership,
            MembershipCategory,
        )
        .options(raiseload(User.roles))
        .join(
            MemberProfile,
            User.user_id == MemberProfile.user_id,
        )
        .join(
            Membership,
            User.user_id == Membership.user_id,
        )
        .join(
            MembershipCategory,
            Membership.category_id
            == MembershipCategory.category_id,
        )
    )

    if status is not None:
        statement = statement.where(
            Membership.membership_status == status
        )

    statement = statement.order_by(
        Membership.created_at.desc(),
        Membership.membership_id.desc(),
    )

    records = db.execute(statement).all()

    membership_ids = [
        membership.membership_id
        for _, _, membership, _ in records
    ]

    fees_by_membership = get_membership_fees_bulk(
        db, membership_ids
    )

    return [
        AdminMemberResponse(
            user_id=user.user_id,
            full_name=user.full_name,
            email=user.email,
            university_id=profile.university_id,
            membership=MembershipResponse(
                membership_id=membership.membership_id,
                membership_status=membership.membership_status,
                start_date=membership.start_date,
                end_date=membership.end_date,
                created_at=membership.created_at,
                category=(
                    MembershipCategoryResponse.model_validate(
                        category
                    )
                ),
            ),
        fees=fees_by_membership.get(
            membership.membership_id, []
        ),
        )
        for user, profile, membership, category in records
    ]

def update_membership_status(
    db: Session,
    membership_id: int,
    admin_user_id: int,
    data: AdminMembershipStatusUpdate,
) -> MembershipResponse:
    """Review a pending membership and record its status change."""

    statement = (
        select(Membership, MembershipCategory)
        .join(
            MembershipCategory,
            Membership.category_id
            == MembershipCategory.category_id,
        )
        .where(
            Membership.membership_id == membership_id
        )
        .with_for_update(of=Membership)
        .execution_options(populate_existing=True)
    )

    result = db.execute(statement).one_or_none()

    if result is None:
        raise MembershipNotFoundError(
            "Membership not found"
        )

    membership, category = result

    previous_status = membership.membership_status
    new_status = data.membership_status

    if previous_status != MembershipStatus.PENDING:
        raise InvalidMembershipTransitionError(
            "Only pending memberships can be reviewed"
        )

    if new_status == MembershipStatus.ACTIVE:
        raise MembershipApprovalBlockedError(
            "Membership approval requirements "
            "have not been configured"
        )

    if new_status == MembershipStatus.REJECTED:
        membership.start_date = None
        membership.end_date = None
    else:
        raise InvalidMembershipTransitionError(
            "Unsupported membership status transition"
        )

    membership.membership_status = new_status

    history = MembershipHistory(
        membership_id=membership.membership_id,
        previous_status=previous_status,
        new_status=new_status,
        change_reason=data.change_reason,
        changed_by=admin_user_id,
    )

    db.add(history)
    db.flush()

    return MembershipResponse(
        membership_id=membership.membership_id,
        membership_status=membership.membership_status,
        start_date=membership.start_date,
        end_date=membership.end_date,
        created_at=membership.created_at,
        category=MembershipCategoryResponse.model_validate(
            category
        ),
    )

def calculate_membership_activation_dates(
    category: MembershipCategory,
) -> tuple[date, date | None]:
    """Calculate membership dates using Sri Lankan local time."""

    start_date = datetime.now(
        ZoneInfo("Asia/Colombo")
    ).date()

    end_date = calculate_membership_end_date(
        start_date,
        category.duration_months,
    )

    return start_date, end_date

def prepare_membership_activation(
    db: Session,
    membership: Membership,
    category: MembershipCategory,
) -> tuple[date, date | None]:
    """Validate provisional activation requirements and calculate dates."""

    if membership.membership_status != MembershipStatus.PENDING:
        raise InvalidMembershipTransitionError(
            "Only pending memberships can be activated"
        )

    if membership.category_id != category.category_id:
        raise MembershipApprovalBlockedError(
            "Membership category does not match"
        )

    ensure_membership_payment_eligible(
        db,
        membership.membership_id,
    )

    return calculate_membership_activation_dates(
        category
    )