
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.db.models.registration import User
from app.deps import get_current_user, require_admin
from app.schemas.achievements import (
    AchievementCreate,
    AchievementResponse,
    AchievementReviewRequest,
    LeaderboardResponse,
    PointRuleResponse,
)
from app.services.achievements import (
    create_achievement,
    get_user_achievements,
    get_all_achievements,
    get_achievement_details,
    review_achievement,
    get_active_point_rules,
    get_leaderboard,
)

router = APIRouter(tags=["Achievements"])


@router.post(
    "/achievements",
    response_model=AchievementResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_achievement(
    data: AchievementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Submit an achievement for administrative review."""
    achievement = create_achievement(
        db,
        user_id=current_user.user_id,
        data=data,
    )
    return get_achievement_details(db, achievement)


@router.get(
    "/achievements",
    response_model=list[AchievementResponse],
)
def list_my_achievements(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return achievements belonging to the logged-in user."""
    achievements = get_user_achievements(
        db,
        current_user.user_id,
    )
    return [
        get_achievement_details(db, achievement)
        for achievement in achievements
    ]


@router.get(
    "/admin/achievements",
    response_model=list[AchievementResponse],
)
def list_all_achievements(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Allow administrators to view submitted achievements."""
    achievements = get_all_achievements(db)

    return [
        get_achievement_details(db, achievement)
        for achievement in achievements
    ]


@router.patch(
    "/admin/achievements/{achievement_id}",
    response_model=AchievementResponse,
)
def update_achievement_status(
    achievement_id: int,
    data: AchievementReviewRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Approve or reject a pending achievement."""
    achievement = review_achievement(
        db,
        achievement_id=achievement_id,
        reviewer_id=admin.user_id,
        data=data,
    )
    return get_achievement_details(db, achievement)


@router.get(
    "/admin/point-rules",
    response_model=list[PointRuleResponse],
)
def list_point_rules(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Return active point rules for administrative approval."""
    return get_active_point_rules(db)


@router.get(
    "/leaderboard",
    response_model=list[LeaderboardResponse],
)
def leaderboard(
    db: Session = Depends(get_db),
):
    """Return the achievement leaderboard rankings."""
    return get_leaderboard(db)
