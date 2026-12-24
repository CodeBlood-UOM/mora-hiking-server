from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import ClubBase


class Achievement(ClubBase):
    __tablename__ = "achievements"
    __table_args__ = (
        UniqueConstraint("achievement_id", "user_id", name="uq_achievements_id_user"),
        CheckConstraint(
            "achievement_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="achievement_status_valid",
        ),
    )

    achievement_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.event_id", ondelete="SET NULL"), index=True
    )
    achievement_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    achievement_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    achieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PointRule(ClubBase):
    __tablename__ = "point_rules"
    __table_args__ = (
        CheckConstraint("points_value > 0", name="points_value_positive"),
    )

    rule_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    rule_name: Mapped[str] = mapped_column(String(120), nullable=False)
    points_value: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AchievementEvidence(ClubBase):
    __tablename__ = "achievement_evidence"

    evidence_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    achievement_id: Mapped[int] = mapped_column(
        ForeignKey("achievements.achievement_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    evidence_type: Mapped[str] = mapped_column(String(40), nullable=False)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AchievementReview(ClubBase):
    __tablename__ = "achievement_reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('APPROVED', 'REJECTED', 'CHANGES_REQUESTED')",
            name="decision_valid",
        ),
    )

    review_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    achievement_id: Mapped[int] = mapped_column(
        ForeignKey("achievements.achievement_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reviewer_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(25), nullable=False)
    review_notes: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PointEntry(ClubBase):
    __tablename__ = "point_entries"
    __table_args__ = (
        CheckConstraint("points_awarded >= 0", name="points_awarded_non_negative"),
        CheckConstraint(
            "entry_status IN ('ACTIVE', 'REVOKED')",
            name="entry_status_valid",
        ),
    )

    point_entry_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    achievement_id: Mapped[int] = mapped_column(
        ForeignKey("achievements.achievement_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rule_id: Mapped[int] = mapped_column(
        ForeignKey("point_rules.rule_id", ondelete="RESTRICT"), nullable=False
    )
    points_awarded: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ACTIVE")
    awarded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AwardCeremony(ClubBase):
    __tablename__ = "award_ceremonies"
    __table_args__ = (
        CheckConstraint(
            "ceremony_status IN ('DRAFT', 'PUBLISHED', 'COMPLETED', 'CANCELLED')",
            name="ceremony_status_valid",
        ),
    )

    ceremony_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    venue: Mapped[str | None] = mapped_column(String(200))
    ceremony_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ceremony_status: Mapped[str] = mapped_column(
        String(25), nullable=False, server_default="DRAFT"
    )
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AwardCategory(ClubBase):
    __tablename__ = "award_categories"
    __table_args__ = (
        UniqueConstraint("ceremony_id", "category_name", name="uq_award_categories_ceremony_name"),
        CheckConstraint(
            "max_winners IS NULL OR max_winners > 0",
            name="max_winners_positive",
        ),
    )

    award_category_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ceremony_id: Mapped[int] = mapped_column(
        ForeignKey("award_ceremonies.ceremony_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    max_winners: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AwardNomination(ClubBase):
    __tablename__ = "award_nominations"
    __table_args__ = (
        UniqueConstraint("award_category_id", "user_id", name="uq_award_nominations_cat_user"),
        CheckConstraint(
            "nomination_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="nomination_status_valid",
        ),
    )

    nomination_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    award_category_id: Mapped[int] = mapped_column(
        ForeignKey("award_categories.award_category_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    nominated_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    justification: Mapped[str | None] = mapped_column(Text)
    nomination_status: Mapped[str] = mapped_column(
        String(25), nullable=False, server_default="PENDING"
    )
    nominated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AwardWinner(ClubBase):
    __tablename__ = "award_winners"
    __table_args__ = (
        CheckConstraint(
            "approval_status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'PUBLISHED', 'COMPLETED', 'CANCELLED')",
            name="approval_status_valid",
        ),
    )

    winner_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nomination_id: Mapped[int] = mapped_column(
        ForeignKey("award_nominations.nomination_id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    approval_status: Mapped[str] = mapped_column(
        String(25), nullable=False, server_default="PENDING_APPROVAL"
    )
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    certificate_object_key: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AppreciationToken(ClubBase):
    __tablename__ = "appreciation_tokens"
    __table_args__ = (
        ForeignKeyConstraint(
            ["achievement_id", "user_id"],
            ["achievements.achievement_id", "achievements.user_id"],
            name="fk_appreciation_tokens_achievement_owner",
            ondelete="SET NULL",
        ),
    )

    token_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    achievement_id: Mapped[int | None] = mapped_column(Integer, index=True)
    winner_id: Mapped[int | None] = mapped_column(
        ForeignKey("award_winners.winner_id", ondelete="SET NULL"), index=True
    )
    issued_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    token_title: Mapped[str] = mapped_column(String(200), nullable=False)
    token_type: Mapped[str] = mapped_column(String(50), nullable=False)
    certificate_object_key: Mapped[str | None] = mapped_column(String(500))
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CeremonyScheduleItem(ClubBase):
    __tablename__ = "ceremony_schedule_items"
    __table_args__ = (
        CheckConstraint(
            "end_time IS NULL OR end_time >= start_time",
            name="schedule_end_after_start",
        ),
    )

    schedule_item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ceremony_id: Mapped[int] = mapped_column(
        ForeignKey("award_ceremonies.ceremony_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CeremonyInvitation(ClubBase):
    __tablename__ = "ceremony_invitations"
    __table_args__ = (
        UniqueConstraint("ceremony_id", "user_id", name="uq_ceremony_invitations_ceremony_user"),
        CheckConstraint(
            "response_status IN ('PENDING', 'ACCEPTED', 'DECLINED')",
            name="response_status_valid",
        ),
    )

    invitation_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ceremony_id: Mapped[int] = mapped_column(
        ForeignKey("award_ceremonies.ceremony_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    response_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
