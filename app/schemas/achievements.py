from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class AchievementCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    achievement_type: str = Field(min_length=1, max_length=50)
    description: str | None = None
    event_id: int | None = Field(default=None, gt=0)
    achieved_at: datetime | None = None
    certificate_url: HttpUrl = Field(max_length=500)


class AchievementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    achievement_id: int
    user_id: int
    event_id: int | None
    title: str
    achievement_type: str
    description: str | None
    achievement_status: str
    achieved_at: datetime | None
    created_at: datetime


class AchievementReviewRequest(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    review_notes: str | None = None
    rule_id: int | None = Field(default=None, gt=0)


class LeaderboardResponse(BaseModel):
    user_id: int
    full_name: str
    total_points: int
    rank: int
