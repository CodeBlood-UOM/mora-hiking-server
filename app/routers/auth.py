from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models.registration import Role, User, UserRole
from app.deps import BLOCKED_ACCOUNT_STATUSES, get_current_user
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut

router = APIRouter(tags=["auth"])

DEFAULT_MEMBER_ROLE = "MEMBER"


def _get_or_create_role(db: Session, role_name: str, description: str) -> Role:
    role = db.scalar(select(Role).where(Role.role_name == role_name))
    if role is None:
        role = Role(role_name=role_name, description=description)
        db.add(role)
        db.flush()
    return role


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    email = data.email.lower().strip()

    # Duplicate check: one account per email.
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user = User(
        full_name=data.full_name.strip(),
        email=email,
        password_hash=hash_password(data.password),
        phone=data.phone.strip() if data.phone else None,
        account_status="PENDING",
        is_confirmed=False,
    )
    db.add(user)
    db.flush()

    member_role = _get_or_create_role(
        db,
        DEFAULT_MEMBER_ROLE,
        "Default role assigned to registered club members",
    )
    db.add(UserRole(user_id=user.user_id, role_id=member_role.role_id))
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower().strip()))

    # Same message for "no such email" and "wrong password", so attackers can't tell which.
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.account_status in BLOCKED_ACCOUNT_STATUSES:
        raise HTTPException(status_code=403, detail="Account is not active")

    return TokenResponse(access_token=create_access_token(user.user_id))


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user