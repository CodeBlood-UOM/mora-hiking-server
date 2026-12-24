"""Create or update the initial club admin account using credentials from .env.

Usage:
    python -m scripts.create_admin
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth_constants import AccountStatus, RoleName
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.db.models.registration import User, UserRole
from app.services.auth import get_or_create_role


def create_or_update_admin(
    db: Session,
    email: str | None = None,
    password: str | None = None,
    full_name: str | None = None,
    phone: str | None = None,
) -> User:
    """Create the admin user with the ADMIN role, or update it if it already exists."""
    raw_email = (email if email is not None else settings.admin_email) or ""
    raw_password = (password if password is not None else settings.admin_password) or ""
    clean_name = ((full_name if full_name is not None else settings.admin_full_name) or "").strip()
    clean_phone = (phone if phone is not None else settings.admin_phone)

    clean_email = raw_email.lower().strip()
    if not clean_email or "@" not in clean_email:
        raise ValueError("Set a valid ADMIN_EMAIL in .env before running create_admin")
    if len(raw_password) < 8:
        raise ValueError("Set ADMIN_PASSWORD (at least 8 characters) in .env before running create_admin")
    if len(clean_name) < 2:
        raise ValueError("ADMIN_FULL_NAME must be at least 2 characters")

    now = datetime.now(timezone.utc)
    user = db.scalar(select(User).where(User.email == clean_email))

    if user is None:
        # Insert first to obtain user_id, then self-confirm to satisfy the DB check constraint.
        user = User(
            full_name=clean_name,
            email=clean_email,
            password_hash=hash_password(raw_password),
            phone=clean_phone.strip() if clean_phone and clean_phone.strip() else None,
            account_status=AccountStatus.ACTIVE,
            is_confirmed=False,
        )
        db.add(user)
        db.flush()
        user.is_confirmed = True
        user.confirmed_by = user.user_id
        user.confirmed_at = now
    else:
        user.full_name = clean_name
        user.password_hash = hash_password(raw_password)
        user.account_status = AccountStatus.ACTIVE
        if not user.is_confirmed:
            user.is_confirmed = True
            user.confirmed_by = user.user_id
            user.confirmed_at = now

    admin_role = get_or_create_role(db, RoleName.ADMIN, "Club administrator")

    # Add the ADMIN role link only if the user does not already hold it.
    existing_link = db.scalar(
        select(UserRole).where(
            UserRole.user_id == user.user_id,
            UserRole.role_id == admin_role.role_id,
        )
    )
    if existing_link is None:
        db.add(UserRole(user_id=user.user_id, role_id=admin_role.role_id))

    db.commit()
    db.refresh(user)
    return user


def main() -> None:
    db = SessionLocal()
    try:
        admin = create_or_update_admin(db)
        print(f"Admin account ready: {admin.email} (user_id={admin.user_id}, roles={admin.role_names})")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
