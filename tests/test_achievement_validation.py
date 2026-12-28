
import pytest
from pydantic import ValidationError

from app.schemas.achievements import AchievementReviewRequest


def test_approval_with_point_rule():
    """An approval request must accept a valid point rule."""
    request = AchievementReviewRequest(
        decision="APPROVED",
        rule_id=1,
    )

    assert request.decision == "APPROVED"
    assert request.rule_id == 1


def test_approval_without_point_rule():
    """An approval request without a point rule must fail."""
    with pytest.raises(
        ValidationError,
        match="A point rule is required",
    ):
        AchievementReviewRequest(decision="APPROVED")


def test_rejection_with_point_rule():
    """A rejected achievement must not receive points."""
    with pytest.raises(
        ValidationError,
        match="A rejected achievement cannot receive points",
    ):
        AchievementReviewRequest(
            decision="REJECTED",
            rule_id=1,
        )


def test_rejection_without_point_rule():
    """A rejection request without a point rule must succeed."""
    request = AchievementReviewRequest(
        decision="REJECTED",
    )

    assert request.decision == "REJECTED"
    assert request.rule_id is None
