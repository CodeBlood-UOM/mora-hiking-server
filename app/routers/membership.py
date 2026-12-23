from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.membership_auth import (
    require_membership_user,
    require_membership_admin,
)
from app.core.membership_constants import MembershipStatus
from app.db.models import User

from app.schemas.membership import (
    MembershipCategoryResponse,
    MemberProfileResponse,
    MemberProfileUpdate,
    AdminMemberResponse,
    AdminMembershipStatusUpdate,
    MembershipResponse,
)

from app.services.membership import (
    get_membership_categories,
    get_member_profile,
    update_member_profile,
    get_admin_members,
    update_membership_status,
)

from app.services.membership_errors import (
    MembershipNotFoundError,
    InvalidMembershipTransitionError,
    MembershipApprovalBlockedError,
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


@router.get(
    "/admin/members",
    response_model=list[AdminMemberResponse],
)
def list_admin_members(
    status: MembershipStatus | None = None,
    current_admin: User = Depends(require_membership_admin),
    db: Session = Depends(get_db),
):
    return get_admin_members(
        db,
        status=status,
    )


@router.patch(
    "/admin/members/{membership_id}/status",
    response_model=MembershipResponse,
)
def review_membership(
    membership_id: int,
    data: AdminMembershipStatusUpdate,
    current_admin: User = Depends(require_membership_admin),
    db: Session = Depends(get_db),
):
    try:
        membership = update_membership_status(
            db=db,
            membership_id=membership_id,
            admin_user_id=current_admin.user_id,
            data=data,
        )

        db.commit()

        return membership

    except MembershipNotFoundError as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except (
        InvalidMembershipTransitionError,
        MembershipApprovalBlockedError,
    ) as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except Exception:
        db.rollback()
        raise