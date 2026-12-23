from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.membership_auth import require_membership_user
from app.db.models import User

from app.schemas.membership import (
    MembershipCategoryResponse,
    MemberProfileResponse,
    MemberProfileUpdate,
)

from app.services.membership import (
    get_membership_categories,
    get_member_profile,
    update_member_profile,
)


router = APIRouter(tags=["membership"])


@router.get(
    "/membership/categories",
    response_model=list[MembershipCategoryResponse],
)
def list_membership_categories(
    db: Session = Depends(get_db),
):
    return get_membership_categories(db)


@router.get(
    "/members/me",
    response_model=MemberProfileResponse,
)
def read_my_profile(
    current_user: User = Depends(require_membership_user),
    db: Session = Depends(get_db),
):
    profile = get_member_profile(
        db,
        current_user.user_id,
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Member profile not found",
        )

    return profile


@router.put(
    "/members/me",
    response_model=MemberProfileResponse,
)
def edit_my_profile(
    data: MemberProfileUpdate,
    current_user: User = Depends(require_membership_user),
    db: Session = Depends(get_db),
):
    try:
        profile = update_member_profile(
            db,
            current_user.user_id,
            data,
        )

        if profile is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Member profile not found",
            )

        db.commit()

        return profile

    except Exception:
        db.rollback()
        raise