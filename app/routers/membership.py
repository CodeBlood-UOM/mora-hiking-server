from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.membership import MembershipCategoryResponse
from app.services.membership import get_membership_categories

router = APIRouter(tags=["membership"])


@router.get(
    "/membership/categories",
    response_model=list[MembershipCategoryResponse],
)
def list_membership_categories(
    db: Session = Depends(get_db),
):
    return get_membership_categories(db)