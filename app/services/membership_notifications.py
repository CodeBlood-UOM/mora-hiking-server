from sqlalchemy.orm import Session

from app.core.membership_constants import MembershipStatus
from app.db.models.membership import Notification


def create_membership_decision_notification(
    db: Session,
    user_id: int,
    membership_id: int,
    membership_status: MembershipStatus,
) -> Notification:
    """
    Queue a notification for a membership review decision.

    The calling service owns the transaction.
    This function does not commit or roll back.
    """

    if membership_status == MembershipStatus.ACTIVE:
        notification_type = "MEMBERSHIP_APPROVED"

        title = "Membership Approved"

        message = (
            "Your membership application has been approved. "
            "Welcome to Mora Hiking Club!"
        )

    elif membership_status == MembershipStatus.REJECTED:
        notification_type = "MEMBERSHIP_REJECTED"

        title = "Membership Application Rejected"

        message = (
            "Your membership application was not approved. "
            "Please contact the club for further assistance."
        )

    else:
        raise ValueError(
            "Unsupported membership notification status"
        )

    notification = Notification(
        user_id=user_id,
        membership_id=membership_id,
        fee_id=None,
        notification_type=notification_type,
        title=title,
        message=message,
        delivery_status="PENDING",
    )

    db.add(notification)

    return notification