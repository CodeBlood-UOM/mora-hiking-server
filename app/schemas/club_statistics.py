
from pydantic import BaseModel, Field


class ClubStatisticsResponse(BaseModel):
    """Public club statistics response."""

    active_members: int = Field(ge=0)
    completed_events: int = Field(ge=0)
    approved_achievements: int = Field(ge=0)
    total_points: int = Field(ge=0)
