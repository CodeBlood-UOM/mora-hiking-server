from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core.membership_constants import MembershipStatus
from app.db.models import (
    User,
    MemberProfile,
    Membership,
    MembershipCategory,
)
from app.schemas.membership import (
    MemberProfileResponse,
    MemberProfileUpdate,
    MembershipResponse,
    MembershipCategoryResponse,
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