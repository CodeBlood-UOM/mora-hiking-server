from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    User,
    MemberProfile,
    MembershipCategory,
)

from app.schemas.membership import (
    MembershipApplicationCreate,
    MembershipApplicationResponse,
    MembershipCategoryResponse,
    MembershipResponse,
    MembershipFeeResponse,
)

from app.services.membership_errors import (
    DuplicateUniversityIdError,
    RegistrationUserNotFoundError,
)

from app.services.membership_registration import (
    create_initial_membership,
)


UNIVERSITY_ID_UNIQUE_CONSTRAINT = (
    "uq_member_profiles_university_id"
)


def ensure_university_id_available(
    db: Session,
    university_id: str | None,
    user_id: int,
) -> None:
    """Check whether another member already uses the university ID."""

    if university_id is None:
        return

    existing_user_id = db.scalar(
        select(MemberProfile.user_id)
        .where(
            MemberProfile.university_id == university_id,
            MemberProfile.user_id != user_id,
        )
        .limit(1)
    )

    if existing_user_id is not None:
        raise DuplicateUniversityIdError(
            "This university ID is already registered"
        )


def is_duplicate_university_id_error(
    error: IntegrityError,
) -> bool:
    """Identify the specific PostgreSQL university ID violation."""

    original_error = error.orig

    sqlstate = (
        getattr(original_error, "sqlstate", None)
        or getattr(original_error, "pgcode", None)
    )

    diagnostic = getattr(original_error, "diag", None)

    constraint_name = getattr(
        diagnostic,
        "constraint_name",
        None,
    )

    return (
        sqlstate == "23505"
        and constraint_name == UNIVERSITY_ID_UNIQUE_CONSTRAINT
    )


def submit_membership_application(
    db: Session,
    *,
    user_id: int,
    data: MembershipApplicationCreate,
) -> MembershipApplicationResponse:
    """
    Submit an initial membership application.

    Creates a pending membership and fee, and saves the
    applicant's personal, university and emergency information.

    The caller owns the transaction. This service does not
    commit or roll back database changes.
    """

    # --------------------------------------------------------
    # 1. Reuse the existing registration workflow
    # --------------------------------------------------------

    result = create_initial_membership(
        db,
        user_id=user_id,
        category_id=data.category_id,
    )

    # --------------------------------------------------------
    # 2. Validate university ID availability
    # --------------------------------------------------------

    ensure_university_id_available(
        db,
        university_id=data.university_id,
        user_id=user_id,
    )

    # --------------------------------------------------------
    # 3. Retrieve the locked registration user
    # --------------------------------------------------------

    user = db.get(User, user_id)

    if user is None:
        raise RegistrationUserNotFoundError(
            "Registration user not found"
        )

    # --------------------------------------------------------
    # 4. Save personal information
    # --------------------------------------------------------

    user.full_name = data.full_name

    # Preserve the registered phone number when the field
    # is omitted from the application request.
    if "phone" in data.model_fields_set:
        user.phone = data.phone

    # --------------------------------------------------------
    # 5. Save university and emergency information
    # --------------------------------------------------------

    profile = result.profile

    profile.university_id = data.university_id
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

    # --------------------------------------------------------
    # 6. Flush application information
    # --------------------------------------------------------

    try:
        db.flush()

    except IntegrityError as error:
        if is_duplicate_university_id_error(error):
            raise DuplicateUniversityIdError(
                "This university ID is already registered"
            ) from error

        raise

    # --------------------------------------------------------
    # 7. Retrieve the selected membership category
    # --------------------------------------------------------

    category = db.get(
        MembershipCategory,
        result.membership.category_id,
    )

    if category is None:
        raise RuntimeError(
            "Registered membership category could not be retrieved"
        )

    # --------------------------------------------------------
    # 8. Build the application response
    # --------------------------------------------------------

    membership_response = MembershipResponse(
        membership_id=result.membership.membership_id,
        membership_status=result.membership.membership_status,
        start_date=result.membership.start_date,
        end_date=result.membership.end_date,
        created_at=result.membership.created_at,
        category=MembershipCategoryResponse(
            category_id=category.category_id,
            category_name=category.category_name,
            description=category.description,
            membership_fee=category.membership_fee,
            duration_months=category.duration_months,
            is_active=category.is_active,
        ),
    )

    fee_response = MembershipFeeResponse(
        fee_id=result.fee.fee_id,
        amount_due=result.fee.amount_due,
        due_date=result.fee.due_date,
        fee_status=result.fee.fee_status,
        payments=[],
    )

    return MembershipApplicationResponse(
        membership=membership_response,
        fee=fee_response,
    )