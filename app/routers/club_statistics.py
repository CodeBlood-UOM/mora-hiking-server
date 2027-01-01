
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.club_statistics import ClubStatisticsResponse
from app.services.club_statistics import get_club_statistics

router = APIRouter(tags=["Club Statistics"])


@router.get(
    "/club/statistics",
    response_model=ClubStatisticsResponse,
)
def read_club_statistics(db: Session = Depends(get_db)):
    """Return public aggregate statistics about the club."""
    return get_club_statistics(db)
