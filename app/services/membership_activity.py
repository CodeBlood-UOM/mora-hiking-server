from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.membership_constants import (
    MembershipStatus,
    MembershipPaymentStatus,
)

from app.db.models import (
    User,
    Membership,
    MembershipCategory,
    MembershipFee,
    MembershipPayment,
    MembershipHistory,
)

from app.schemas.membership import (
    MembershipActivitySummary,
    MembershipActivityEvent,
    MembershipActivityResponse,
)

from app.services.membership import get_current_membership


# Used when multiple events have the same timestamp.
EVENT_PRIORITY = {
    "ACCOUNT_CREATED": 0,
    "APPLICATION_SUBMITTED": 1,
    "FEE_CREATED": 2,
    "PAYMENT_RECORDED": 3,
    "PAYMENT_VERIFIED": 4,
    "STATUS_CHANGED": 5,
}


STATUS_TITLES = {
    MembershipStatus.PENDING: "Membership pending",
    MembershipStatus.ACTIVE: "Membership approved",
    MembershipStatus.REJECTED: "Membership rejected",
    MembershipStatus.EXPIRED: "Membership expired",
    MembershipStatus.CANCELLED: "Membership cancelled",
}


def get_membership_activity(
    db: Session,
    user: User,
) -> MembershipActivityResponse:
    """
    Build a read-only activity timeline from the authenticated
    user's existing membership records.

    This service does not create, update or delete records.
    """

    events: list[MembershipActivityEvent] = []

    # --------------------------------------------------------
    # 1. Account registration
    # --------------------------------------------------------

    events.append(
        MembershipActivityEvent(
            event_id=f"account-{user.user_id}-created",
            event_type="ACCOUNT_CREATED",
            title="Account created",
            description="Your hiking club account was registered.",
            occurred_at=user.created_at,
        )
    )

    # --------------------------------------------------------
    # 2. Current membership summary
    # --------------------------------------------------------

    current_membership = get_current_membership(
        db,
        user.user_id,
    )

    summary = None

    if current_membership is not None:
        summary = MembershipActivitySummary(
            membership_id=current_membership.membership_id,
            membership_status=(
                current_membership.membership_status
            ),
            category_name=(
                current_membership.category.category_name
            ),
        )

    # --------------------------------------------------------
    # 3. Retrieve the user's membership records
    # --------------------------------------------------------

    membership_statement = (
        select(Membership, MembershipCategory)
        .join(
            MembershipCategory,
            Membership.category_id
            == MembershipCategory.category_id,
        )
        .where(Membership.user_id == user.user_id)
    )

    membership_records = db.execute(
        membership_statement
    ).all()

    membership_ids = []

    for membership, category in membership_records:
        membership_ids.append(membership.membership_id)

        events.append(
            MembershipActivityEvent(
                event_id=(
                    f"membership-{membership.membership_id}"
                    "-created"
                ),
                event_type="APPLICATION_SUBMITTED",
                title="Membership application submitted",
                description=category.category_name,
                occurred_at=membership.created_at,
                membership_id=membership.membership_id,
            )
        )

    # A registered user may not have applied for membership.
    if not membership_ids:
        return MembershipActivityResponse(
            membership=summary,
            events=events,
        )

    # --------------------------------------------------------
    # 4. Retrieve membership fees
    # --------------------------------------------------------

    fee_statement = (
        select(MembershipFee)
        .where(
            MembershipFee.membership_id.in_(
                membership_ids
            )
        )
    )

    fees = db.scalars(fee_statement).all()

    fee_to_membership = {}

    for fee in fees:
        fee_to_membership[fee.fee_id] = fee.membership_id

        events.append(
            MembershipActivityEvent(
                event_id=f"fee-{fee.fee_id}-created",
                event_type="FEE_CREATED",
                title="Membership fee created",
                description=(
                    f"A membership fee of "
                    f"LKR {fee.amount_due:,.2f} was recorded."
                ),
                occurred_at=fee.created_at,
                membership_id=fee.membership_id,
            )
        )

    # --------------------------------------------------------
    # 5. Retrieve payment activity
    # --------------------------------------------------------

    if fee_to_membership:
        payment_statement = (
            select(MembershipPayment)
            .where(
                MembershipPayment.fee_id.in_(
                    list(fee_to_membership)
                )
            )
        )

        payments = db.scalars(
            payment_statement
        ).all()

        for payment in payments:
            membership_id = fee_to_membership[
                payment.fee_id
            ]

            events.append(
                MembershipActivityEvent(
                    event_id=(
                        f"payment-{payment.payment_id}"
                        "-recorded"
                    ),
                    event_type="PAYMENT_RECORDED",
                    title="Payment recorded",
                    description=(
                        f"A payment record of "
                        f"LKR {payment.amount_paid:,.2f} "
                        "was created."
                    ),
                    occurred_at=payment.created_at,
                    membership_id=membership_id,
                )
            )

            if (
                payment.payment_status
                == MembershipPaymentStatus.VERIFIED
                and payment.verified_at is not None
            ):
                events.append(
                    MembershipActivityEvent(
                        event_id=(
                            f"payment-{payment.payment_id}"
                            "-verified"
                        ),
                        event_type="PAYMENT_VERIFIED",
                        title="Payment verified",
                        description=(
                            "Your recorded membership "
                            "payment was verified."
                        ),
                        occurred_at=payment.verified_at,
                        membership_id=membership_id,
                    )
                )

    # --------------------------------------------------------
    # 6. Retrieve membership status history
    # --------------------------------------------------------

    history_statement = (
        select(MembershipHistory)
        .where(
            MembershipHistory.membership_id.in_(
                membership_ids
            )
        )
    )

    history_records = db.scalars(
        history_statement
    ).all()

    for history in history_records:
        new_status = MembershipStatus(
            history.new_status
        )

        if history.previous_status is None:
            description = (
                f"Membership status was set to "
                f"{new_status.value.lower()}."
            )
        else:
            description = (
                "Membership status changed from "
                f"{history.previous_status.lower()} "
                f"to {new_status.value.lower()}."
            )

        events.append(
            MembershipActivityEvent(
                event_id=f"history-{history.history_id}",
                event_type="STATUS_CHANGED",
                title=STATUS_TITLES[new_status],
                description=description,
                occurred_at=history.changed_at,
                membership_id=history.membership_id,
            )
        )

    # --------------------------------------------------------
    # 7. Sort newest events first
    # --------------------------------------------------------

    events.sort(
        key=lambda event: (
            event.occurred_at,
            EVENT_PRIORITY[event.event_type],
            event.event_id,
        ),
        reverse=True,
    )

    # --------------------------------------------------------
    # 8. Return the structured response
    # --------------------------------------------------------

    return MembershipActivityResponse(
        membership=summary,
        events=events,
    )