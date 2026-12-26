from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.membership_constants import (
    MembershipFeeStatus,
    MembershipPaymentStatus,
)
from app.db.models import (
    MembershipFee,
    MembershipPayment,
)
from app.services.membership_errors import (
    MembershipApprovalBlockedError,
)


def ensure_membership_payment_eligible(
    db: Session,
    membership_id: int,
) -> None:
    """
    Validate payment requirements for membership approval.

    Lock fee and qualifying payment records until the calling
    transaction completes.

    This function does not modify payment records, commit,
    or roll back the transaction.
    """

    fee_statement = (
        select(MembershipFee)
        .where(
            MembershipFee.membership_id == membership_id
        )
        .order_by(MembershipFee.fee_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    fees = db.scalars(fee_statement).all()

    if not fees:
        raise MembershipApprovalBlockedError(
            "No membership fee records found"
        )

    for fee in fees:
        if fee.amount_due <= 0:
            raise MembershipApprovalBlockedError(
                "Zero-cost membership approval "
                "has not been configured"
            )

        if fee.fee_status == MembershipFeeStatus.WAIVED:
            raise MembershipApprovalBlockedError(
                "Waived membership fee approval "
                "has not been configured"
            )

        if fee.fee_status != MembershipFeeStatus.PAID:
            raise MembershipApprovalBlockedError(
                "All membership fees must be marked as paid"
            )

    fee_ids = [fee.fee_id for fee in fees]

    payment_statement = (
        select(MembershipPayment)
        .where(
            MembershipPayment.fee_id.in_(fee_ids),
            MembershipPayment.payment_status
            == MembershipPaymentStatus.VERIFIED,
            MembershipPayment.verified_at.is_not(None),
        )
        .order_by(MembershipPayment.payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    verified_payments = db.scalars(
        payment_statement
    ).all()

    payments_by_fee: dict[
        int, list[MembershipPayment]
    ] = {}

    for payment in verified_payments:
        payments_by_fee.setdefault(
            payment.fee_id, []
        ).append(payment)

    for fee in fees:
        payments = payments_by_fee.get(
            fee.fee_id, []
        )

        if not payments:
            raise MembershipApprovalBlockedError(
                "A membership fee has no verified payment"
            )

        has_sufficient_payment = any(
            payment.amount_paid >= fee.amount_due
            for payment in payments
        )

        if not has_sufficient_payment:
            raise MembershipApprovalBlockedError(
                "A membership fee has no sufficient "
                "verified individual payment"
            )