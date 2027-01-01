
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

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

    member_name: str | None = None
    certificate_url: str | None = None
    review_notes: str | None = None
    points_awarded: int = 0


class AchievementReviewRequest(BaseModel):
    """Validate an administrator's achievement review request."""

    model_config = ConfigDict(str_strip_whitespace=True)

    decision: Literal["APPROVED", "REJECTED"]
    review_notes: str | None = Field(
        default=None,
        max_length=1000,
    )
    rule_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_point_rule(self):
        if self.decision == "APPROVED" and self.rule_id is None:
            raise ValueError(
                "A point rule is required when approving an achievement."
            )

        if self.decision == "REJECTED" and self.rule_id is not None:
            raise ValueError(
                "A rejected achievement cannot receive points."
            )

        return self


class PointRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rule_id: int
    rule_code: str
    rule_name: str
    points_value: int
    is_active: bool

class LeaderboardResponse(BaseModel):
    user_id: int
    full_name: str
    total_points: int
    rank: int