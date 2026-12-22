from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MembershipCategory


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