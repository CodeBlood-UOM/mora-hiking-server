from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.achievements import LeaderboardResponse
from app.services.achievements import get_leaderboard

router = APIRouter(tags=["Achievements"])


@router.get(
    "/leaderboard",
    response_model=list[LeaderboardResponse],
)
def leaderboard(db: Session = Depends(get_db)):
    return get_leaderboard(db)
