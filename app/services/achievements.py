from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models.achievements import (
    Achievement,
    AchievementEvidence,
    AchievementReview,
    PointRule,
    PointEntry,
)
from app.schemas.achievements import (
    AchievementCreate,
    AchievementReviewRequest,
)


# 1. Submit an achievement
def create_achievement(
    db: Session,
    user_id: int,
    data: AchievementCreate,
):
    try:
        achievement = Achievement(
            user_id=user_id,
            event_id=data.event_id,
            title=data.title,
            achievement_type=data.achievement_type,
            description=data.description,
            achieved_at=data.achieved_at,
            achievement_status="PENDING",
        )

        db.add(achievement)
        db.flush()

        evidence = AchievementEvidence(
            achievement_id=achievement.achievement_id,
            evidence_type="CERTIFICATE",
            object_key=str(data.certificate_url),
        )

        db.add(evidence)
        db.commit()
        db.refresh(achievement)

        return achievement

    except Exception:
        db.rollback()
        raise


# 2. Get achievements of a member
def get_user_achievements(db: Session, user_id: int):
    statement = (
        select(Achievement)
        .where(Achievement.user_id == user_id)
        .order_by(Achievement.created_at.desc())
    )

    return db.scalars(statement).all()


# 3. Get all achievements for admin
def get_all_achievements(db: Session):
    statement = (
        select(Achievement)
        .order_by(Achievement.created_at.desc())
    )

    return db.scalars(statement).all()


# 4. Approve or reject an achievement
def review_achievement(
    db: Session,
    achievement_id: int,
    reviewer_id: int,
    data: AchievementReviewRequest,
):
    try:
        statement = (
            select(Achievement)
            .where(
                Achievement.achievement_id == achievement_id
            )
            .with_for_update()
        )

        achievement = db.scalar(statement)

        if achievement is None:
            raise HTTPException(
                status_code=404,
                detail="Achievement not found",
            )

        if achievement.achievement_status != "PENDING":
            raise HTTPException(
                status_code=409,
                detail="Achievement already reviewed",
            )

        if data.decision == "APPROVED":

            if data.rule_id is None:
                raise HTTPException(
                    status_code=400,
                    detail="Point rule is required",
                )

            rule = db.get(PointRule, data.rule_id)

            if rule is None or not rule.is_active:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid or inactive point rule",
                )

            point_entry = PointEntry(
                achievement_id=achievement_id,
                rule_id=rule.rule_id,
                points_awarded=rule.points_value,
                entry_status="ACTIVE",
            )

            db.add(point_entry)

        review = AchievementReview(
            achievement_id=achievement_id,
            reviewer_id=reviewer_id,
            decision=data.decision,
            review_notes=data.review_notes,
        )

        achievement.achievement_status = data.decision

        db.add(review)
        db.commit()
        db.refresh(achievement)

        return achievement

    except Exception:
        db.rollback()
        raise


def get_leaderboard(db: Session):
    result = db.execute(
        text(
            "SELECT user_id, full_name, total_points, rank "
            "FROM leaderboard ORDER BY rank, user_id"
        )
    )

    return [dict(row) for row in result.mappings()]