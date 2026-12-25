from enum import StrEnum


class RoleName(StrEnum):
    """Standard role names stored in the roles table."""

    ADMIN = "ADMIN"
    SUBADMIN = "SUBADMIN"
    MEMBER = "MEMBER"


class AccountStatus(StrEnum):
    """Allowed values for users.account_status."""

    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    INACTIVE = "INACTIVE"


# Accounts with these statuses cannot log in or use protected endpoints.
BLOCKED_ACCOUNT_STATUSES = {AccountStatus.SUSPENDED, AccountStatus.INACTIVE}
