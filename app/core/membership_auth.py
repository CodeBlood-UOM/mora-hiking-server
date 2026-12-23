from fastapi import HTTPException, status

from app.db.models import User


def require_membership_user() -> User:
    """
    Temporary authentication integration boundary.

    Replace with the shared authentication dependency
    once it supports the new database models.
    """

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )