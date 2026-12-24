from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.auth_constants import BLOCKED_ACCOUNT_STATUSES, RoleName
from app.core.database import get_db
from app.core.security import decode_access_token
from app.db.models.registration import User

# Reads the "Authorization: Bearer <token>" header when present.
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency that returns the logged-in User from the Bearer token."""
    unauthorized = HTTPException(
        status_code=401,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise unauthorized

    user = db.get(User, user_id)
    if user is None:
        raise unauthorized

    if user.account_status in BLOCKED_ACCOUNT_STATUSES:
        raise HTTPException(status_code=403, detail="Account is not active")

    return user


def require_roles(*allowed_roles: str):
    """Dependency factory requiring the logged-in user to hold at least one allowed role."""
    required = {role.upper() for role in allowed_roles}

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        user_roles = {role.upper() for role in current_user.role_names}
        if not (user_roles & required):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return current_user

    return dependency


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency for admin-only endpoints (returns 403 for non-admin users)."""
    if RoleName.ADMIN not in {role.upper() for role in current_user.role_names}:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user
