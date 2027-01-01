class MembershipError(Exception):
    """Base exception for membership service errors."""


class MembershipNotFoundError(MembershipError):
    """Raised when a membership does not exist."""


class InvalidMembershipTransitionError(MembershipError):
    """Raised when a status transition is not allowed."""


class MembershipApprovalBlockedError(MembershipError):
    """Raised when approval requirements are not satisfied."""


class MembershipRegistrationError(MembershipError):
    """Base exception for membership registration errors."""


class RegistrationUserNotFoundError(MembershipRegistrationError):
    """Raised when the registration user does not exist."""


class MembershipCategoryNotFoundError(MembershipRegistrationError):
    """Raised when the selected membership category does not exist."""


class InactiveMembershipCategoryError(MembershipRegistrationError):
    """Raised when the selected membership category is inactive."""


class MemberProfileAlreadyExistsError(MembershipRegistrationError):
    """Raised when a user already has a member profile."""


class OpenMembershipAlreadyExistsError(MembershipRegistrationError):
    """Raised when a user already has a pending or active membership."""


class MembershipRegistrationBlockedError(MembershipRegistrationError):
    """Raised when membership registration requirements are not satisfied."""

class MembershipRegistrationAccountBlockedError(
    MembershipRegistrationBlockedError
):
    """Raised when an account cannot register for membership."""

class DuplicateUniversityIdError(MembershipRegistrationError):
    """Raised when a university ID belongs to another member."""