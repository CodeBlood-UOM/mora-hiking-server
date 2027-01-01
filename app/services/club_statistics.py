
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.achievements import Achievement, PointEntry
from app.db.models.events import Event
from app.db.models.membership import Membership


def get_club_statistics(db: Session) -> dict[str, int]:
    """Return aggregate club statistics for the public landing page."""

    active_members = db.scalar(
        select(func.count(func.distinct(Membership.user_id))).where(
            Membership.membership_status == "ACTIVE"
        )
    )

    completed_events = db.scalar(
        select(func.count()).select_from(Event).where(
            Event.event_status == "COMPLETED"
        )
    )

    approved_achievements = db.scalar(
        select(func.count()).select_from(Achievement).where(
            Achievement.achievement_status == "APPROVED"
        )
    )

    total_points = db.scalar(
        select(func.coalesce(func.sum(PointEntry.points_awarded), 0))
        .join(
            Achievement,
            Achievement.achievement_id == PointEntry.achievement_id,
        )
        .where(
            PointEntry.entry_status == "ACTIVE",
            Achievement.achievement_status == "APPROVED",
        )
    )

    return {
        "active_members": int(active_members or 0),
        "completed_events": int(completed_events or 0),
        "approved_achievements": int(approved_achievements or 0),
        "total_points": int(total_points or 0),
    }
