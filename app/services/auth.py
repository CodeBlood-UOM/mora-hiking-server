from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth_constants import AccountStatus, BLOCKED_ACCOUNT_STATUSES, RoleName
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models.registration import Role, User, UserRole
from app.schemas.auth import LoginRequest, RegisterRequest


def get_or_create_role(db: Session, role_name: str, description: str) -> Role:
    """Find a role by name, or create it if it has not been seeded yet."""
    role = db.scalar(select(Role).where(Role.role_name == role_name))
    if role is None:
        role = Role(role_name=role_name, description=description)
        db.add(role)
        db.flush()
    return role


def register_user(db: Session, data: RegisterRequest) -> User:
    """Create a new user account and assign the default MEMBER role."""
    email = data.email.lower().strip()

    # Reject duplicate registrations with 409 Conflict.
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists",
        )

    # New accounts start as PENDING and unconfirmed until an admin approves them.
    user = User(
        full_name=data.full_name.strip(),
        email=email,
        password_hash=hash_password(data.password),
        phone=data.phone.strip() if data.phone and data.phone.strip() else None,
        account_status=AccountStatus.PENDING,
        is_confirmed=False,
    )
    db.add(user)
    db.flush()  # Populate user.user_id before creating the user_roles link.

    member_role = get_or_create_role(
        db,
        RoleName.MEMBER,
        "Default role assigned to registered club members",
    )
    db.add(UserRole(user_id=user.user_id, role_id=member_role.role_id))
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, data: LoginRequest) -> str:
    """Validate email and password, check account status, and return a JWT."""
    email = data.email.lower().strip()
    user = db.scalar(select(User).where(User.email == email))

    # Return the same 401 message for unknown email or wrong password.
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Block suspended or inactive accounts from logging in.
    if user.account_status in BLOCKED_ACCOUNT_STATUSES:
        raise HTTPException(status_code=403, detail="Account is not active")

    return create_access_token(user.user_id)
