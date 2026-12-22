class MembershipError(Exception):
    """Base exception for membership service errors."""


class MembershipNotFoundError(MembershipError):
    """Raised when a membership does not exist."""


class InvalidMembershipTransitionError(MembershipError):
    """Raised when a status transition is not allowed."""


class MembershipApprovalBlockedError(MembershipError):
    """Raised when approval requirements are not satisfied."""