from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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


class MemberProfile(ClubBase):
    __tablename__ = "member_profiles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    university_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    faculty: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))
    batch: Mapped[str | None] = mapped_column(String(20))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(30))
    medical_notes: Mapped[str | None] = mapped_column(Text)
    profile_photo_key: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MembershipCategory(ClubBase):
    __tablename__ = "membership_categories"
    __table_args__ = (
        CheckConstraint("membership_fee >= 0", name="membership_fee_non_negative"),
        CheckConstraint(
            "duration_months IS NULL OR duration_months > 0",
            name="duration_months_positive",
        ),
    )

    category_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    membership_fee: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, server_default="0.00"
    )
    duration_months: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Membership(ClubBase):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint(
            "membership_status IN ('PENDING', 'ACTIVE', 'EXPIRED', 'REJECTED', 'CANCELLED')",
            name="membership_status_valid",
        ),
        Index(
            "uq_memberships_one_open_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("membership_status IN ('PENDING', 'ACTIVE')"),
        ),
    )

    membership_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("membership_categories.category_id", ondelete="RESTRICT"),
        nullable=False,
    )
    membership_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MembershipFee(ClubBase):
    __tablename__ = "membership_fees"
    __table_args__ = (
        CheckConstraint("amount_due >= 0", name="amount_due_non_negative"),
        CheckConstraint(
            "fee_status IN ('PENDING', 'PAID', 'OVERDUE', 'WAIVED')",
            name="fee_status_valid",
        ),
    )

    fee_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("memberships.membership_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount_due: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    fee_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="PENDING")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MembershipPayment(ClubBase):
    __tablename__ = "membership_payments"
    __table_args__ = (
        CheckConstraint("amount_paid >= 0", name="amount_paid_non_negative"),
        CheckConstraint(
            "payment_status IN ('SUBMITTED', 'VERIFIED', 'REJECTED')",
            name="payment_status_valid",
        ),
        Index(
            "uq_membership_payments_method_ref",
            "payment_method",
            "payment_reference",
            unique=True,
            postgresql_where=text("payment_reference IS NOT NULL"),
        ),
    )

    payment_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fee_id: Mapped[int] = mapped_column(
        ForeignKey("membership_fees.fee_id", ondelete="CASCADE"),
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


class Notification(ClubBase):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "delivery_status IN ('PENDING', 'SENT', 'FAILED', 'READ')",
            name="delivery_status_valid",
        ),
    )

    notification_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    membership_id: Mapped[int | None] = mapped_column(
        ForeignKey("memberships.membership_id", ondelete="SET NULL"),
    )
    fee_id: Mapped[int | None] = mapped_column(
        ForeignKey("membership_fees.fee_id", ondelete="SET NULL"),
    )
    notification_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING"
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MembershipHistory(ClubBase):
    __tablename__ = "membership_history"
    __table_args__ = (
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('PENDING', 'ACTIVE', 'EXPIRED', 'REJECTED', 'CANCELLED')",
            name="previous_status_valid",
        ),
        CheckConstraint(
            "new_status IN ('PENDING', 'ACTIVE', 'EXPIRED', 'REJECTED', 'CANCELLED')",
            name="new_status_valid",
        ),
    )

    history_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("memberships.membership_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    change_reason: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.user_id", ondelete="RESTRICT"),
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MembershipNotificationRule(ClubBase):
    __tablename__ = "membership_notification_rules"
    __table_args__ = (
        UniqueConstraint(
            "category_id",
            "notification_type",
            "days_before_expiry",
            name="uq_membership_notif_rules_cat_type_days",
        ),
        CheckConstraint("days_before_expiry >= 0", name="days_before_expiry_non_negative"),
    )

    rule_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("membership_categories.category_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    notification_type: Mapped[str] = mapped_column(String(50), nullable=False)
    days_before_expiry: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
