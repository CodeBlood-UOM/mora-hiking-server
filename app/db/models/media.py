from datetime import datetime

from sqlalchemy import (
    BigInteger,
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


class GalleryAlbum(ClubBase):
    __tablename__ = "gallery_albums"
    __table_args__ = (
        UniqueConstraint("album_id", "event_id", name="uq_gallery_albums_album_event"),
        CheckConstraint(
            "visibility IN ('PUBLIC', 'MEMBERS_ONLY', 'PRIVATE')",
            name="visibility_valid",
        ),
    )

    album_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.event_id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, server_default="PRIVATE")
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MediaItem(ClubBase):
    __tablename__ = "media_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["album_id", "event_id"],
            ["gallery_albums.album_id", "gallery_albums.event_id"],
            name="fk_media_items_album_event_match",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "media_type IN ('IMAGE', 'VIDEO')",
            name="media_type_valid",
        ),
        CheckConstraint(
            "publication_status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')",
            name="publication_status_valid",
        ),
    )

    media_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    album_id: Mapped[int | None] = mapped_column(
        ForeignKey("gallery_albums.album_id", ondelete="SET NULL"), index=True
    )
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.event_id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    caption: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    media_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="IMAGE")
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    publication_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="DRAFT"
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uploaded_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Competition(ClubBase):
    __tablename__ = "competitions"
    __table_args__ = (
        CheckConstraint(
            "competition_status IN ('DRAFT', 'OPEN', 'VOTING', 'CLOSED', 'PUBLISHED', 'CANCELLED')",
            name="competition_status_valid",
        ),
        CheckConstraint(
            "submission_end_at >= submission_start_at",
            name="submission_end_after_start",
        ),
        CheckConstraint(
            "voting_end_at IS NULL OR voting_start_at IS NULL OR voting_end_at >= voting_start_at",
            name="voting_end_after_start",
        ),
    )

    competition_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    submission_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submission_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    voting_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voting_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    competition_status: Mapped[str] = mapped_column(
        String(25), nullable=False, server_default="DRAFT"
    )
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CompetitionEntry(ClubBase):
    __tablename__ = "competition_entries"
    __table_args__ = (
        UniqueConstraint("competition_id", "entry_id", name="uq_competition_entries_comp_entry"),
        CheckConstraint(
            "entry_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="entry_status_valid",
        ),
    )

    entry_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    competition_id: Mapped[int] = mapped_column(
        ForeignKey("competitions.competition_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)
    entry_status: Mapped[str] = mapped_column(
        String(25), nullable=False, server_default="PENDING"
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Vote(ClubBase):
    __tablename__ = "votes"
    __table_args__ = (
        UniqueConstraint("competition_id", "voter_id", name="uq_votes_one_per_voter_per_comp"),
        ForeignKeyConstraint(
            ["competition_id", "entry_id"],
            ["competition_entries.competition_id", "competition_entries.entry_id"],
            name="fk_votes_comp_entry_match",
            ondelete="CASCADE",
        ),
    )

    vote_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    competition_id: Mapped[int] = mapped_column(
        ForeignKey("competitions.competition_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    entry_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    voter_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    voted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CompetitionResult(ClubBase):
    __tablename__ = "competition_results"
    __table_args__ = (
        CheckConstraint("placement_rank > 0", name="placement_rank_positive"),
        CheckConstraint("total_votes >= 0", name="total_votes_non_negative"),
        CheckConstraint(
            "approval_status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'PUBLISHED', 'COMPLETED', 'CANCELLED')",
            name="approval_status_valid",
        ),
    )

    result_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("competition_entries.entry_id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    placement_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    total_votes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    approval_status: Mapped[str] = mapped_column(
        String(25), nullable=False, server_default="PENDING_APPROVAL"
    )
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WinnerAnnouncement(ClubBase):
    __tablename__ = "winner_announcements"
    __table_args__ = (
        CheckConstraint(
            "(winner_id IS NOT NULL AND competition_result_id IS NULL) OR "
            "(winner_id IS NULL AND competition_result_id IS NOT NULL)",
            name="exactly_one_source",
        ),
        CheckConstraint(
            "publication_status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')",
            name="publication_status_valid",
        ),
    )

    announcement_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    winner_id: Mapped[int | None] = mapped_column(
        ForeignKey("award_winners.winner_id", ondelete="RESTRICT"), index=True
    )
    competition_result_id: Mapped[int | None] = mapped_column(
        ForeignKey("competition_results.result_id", ondelete="RESTRICT"), index=True
    )
    author_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    publication_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="DRAFT"
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MediaShareActivity(ClubBase):
    __tablename__ = "media_share_activities"
    __table_args__ = (
        CheckConstraint(
            "(media_id IS NOT NULL AND announcement_id IS NULL) OR "
            "(media_id IS NULL AND announcement_id IS NOT NULL)",
            name="exactly_one_source",
        ),
        CheckConstraint(
            "share_status IN ('ATTEMPTED', 'SUCCEEDED', 'FAILED')",
            name="share_status_valid",
        ),
    )

    share_activity_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_items.media_id", ondelete="RESTRICT"), index=True
    )
    announcement_id: Mapped[int | None] = mapped_column(
        ForeignKey("winner_announcements.announcement_id", ondelete="RESTRICT"), index=True
    )
    shared_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(50), nullable=False)
    share_url: Mapped[str | None] = mapped_column(String(500))
    share_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="ATTEMPTED"
    )
    shared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
