from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import ClubBase


class Event(ClubBase):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            "event_status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'PUBLISHED', 'COMPLETED', 'CANCELLED')",
            name="event_status_valid",
        ),
        CheckConstraint(
            "end_datetime IS NULL OR end_datetime >= start_datetime",
            name="event_end_after_start",
        ),
    )

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(50))
    start_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_cutoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_participants: Mapped[int | None] = mapped_column(Integer)
    event_status: Mapped[str] = mapped_column(String(25), nullable=False, server_default="DRAFT")
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventRoute(ClubBase):
    __tablename__ = "event_routes"

    route_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    route_name: Mapped[str] = mapped_column(String(150), nullable=False)
    difficulty_level: Mapped[str | None] = mapped_column(String(30))
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    elevation_gain_m: Mapped[int | None] = mapped_column(Integer)
    route_notes: Mapped[str | None] = mapped_column(Text)
    is_selected: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    selected_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
    )
    selected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventParticipant(ClubBase):
    __tablename__ = "event_participants"
    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="uq_event_participants_event_user"),
        CheckConstraint(
            "participation_status IN ('REGISTERED', 'CONFIRMED', 'ATTENDED', 'CANCELLED', 'REJECTED')",
            name="participation_status_valid",
        ),
    )

    participation_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    participation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="REGISTERED"
    )
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventContact(ClubBase):
    __tablename__ = "event_contacts"

    event_contact_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    contact_role: Mapped[str] = mapped_column(String(60), nullable=False)
    contact_phone: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class HospitalContact(ClubBase):
    __tablename__ = "hospital_contacts"

    hospital_contact_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    hospital_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventPayment(ClubBase):
    __tablename__ = "event_payments"
    __table_args__ = (
        CheckConstraint("amount_paid >= 0", name="amount_paid_non_negative"),
        CheckConstraint(
            "payment_status IN ('SUBMITTED', 'VERIFIED', 'REJECTED')",
            name="payment_status_valid",
        ),
        Index(
            "uq_event_payments_method_ref",
            "payment_method",
            "payment_reference",
            unique=True,
            postgresql_where=text("payment_reference IS NOT NULL"),
        ),
    )

    event_payment_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    participation_id: Mapped[int] = mapped_column(
        ForeignKey("event_participants.participation_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False)
    payment_reference: Mapped[str | None] = mapped_column(String(120))
    receipt_object_key: Mapped[str | None] = mapped_column(String(500))
    payment_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="SUBMITTED"
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ParticipationConfirmationRequest(ClubBase):
    __tablename__ = "participation_confirmation_requests"
    __table_args__ = (
        CheckConstraint(
            "request_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="request_status_valid",
        ),
        CheckConstraint(
            "email_delivery_status IN ('PENDING', 'SENT', 'FAILED', 'READ')",
            name="email_delivery_status_valid",
        ),
        CheckConstraint(
            "subadmin_copy_status IN ('PENDING', 'SENT', 'FAILED', 'READ')",
            name="subadmin_copy_status_valid",
        ),
    )

    request_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("event_payments.event_payment_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    request_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    email_delivery_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    subadmin_copy_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handled_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
    )
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventSession(ClubBase):
    __tablename__ = "event_sessions"
    __table_args__ = (
        # Camps and regular sessions share one table so we can list them in time order.
        CheckConstraint("session_type IN ('SESSION', 'CAMPING')", name="session_type_valid"),
        CheckConstraint(
            "end_datetime IS NULL OR end_datetime >= start_datetime",
            name="session_end_after_start",
        ),
    )

    session_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_title: Mapped[str] = mapped_column(String(200), nullable=False)
    session_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="SESSION")
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(200))
    start_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventPost(ClubBase):
    __tablename__ = "event_posts"
    __table_args__ = (
        CheckConstraint(
            "publication_status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')",
            name="publication_status_valid",
        ),
    )

    post_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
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


class EventPostShare(ClubBase):
    __tablename__ = "event_post_shares"
    __table_args__ = (
        CheckConstraint(
            "share_status IN ('ATTEMPTED', 'SUCCEEDED', 'FAILED')",
            name="share_status_valid",
        ),
    )

    share_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(
        ForeignKey("event_posts.post_id", ondelete="CASCADE"), nullable=False, index=True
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
