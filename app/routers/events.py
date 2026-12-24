from datetime import datetime, timezone
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models import Event, EventApplication, User
from app.schemas.events import ApplicationOut, EventCreate, EventOut

router = APIRouter(tags=["events"])
Database = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)


def active_user(
    db: Database,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    # Match the auth branch's access tokens until app.deps is available on main.
    unauthorized = HTTPException(
        status_code=401, detail="Please sign in again.", headers={"WWW-Authenticate": "Bearer"}
    )
    if not credentials:
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials, settings.secret_key, algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized from None
    if not 0 < user_id <= 2_147_483_647:
        raise unauthorized
    user = db.get(User, user_id)
    if not user:
        raise unauthorized
    if user.status != "active":
        raise HTTPException(status_code=403, detail="An active club account is required.")
    return user


CurrentUser = Annotated[User, Depends(active_user)]


@router.get("", response_model=list[EventOut])
def list_events(db: Database):
    return db.scalars(select(Event).order_by(Event.event_date, Event.id)).all()


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(data: EventCreate, db: Database, user: CurrentUser):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Only admins can create events.")
    event = Event(**data.model_dump(), created_by=user.id)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def application_out(application: EventApplication, event: Event) -> ApplicationOut:
    return ApplicationOut(
        id=application.id, status=application.status, created_at=application.created_at,
        event=EventOut.model_validate(event),
    )


@router.get("/applications/me", response_model=list[ApplicationOut])
def my_applications(db: Database, user: CurrentUser):
    rows = db.execute(
        select(EventApplication, Event)
        .join(Event, Event.id == EventApplication.event_id)
        .where(EventApplication.user_id == user.id)
        .order_by(EventApplication.created_at.desc(), EventApplication.id.desc())
    )
    return [application_out(application, event) for application, event in rows]


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: int, db: Database) -> Event:
    event = db.get(Event, event_id) if 0 < event_id <= 2_147_483_647 else None
    if not event:
        raise HTTPException(status_code=404, detail="Event not found.")
    return event


@router.post("/{event_id}/apply", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def apply_for_event(event_id: int, db: Database, user: CurrentUser):
    if user.role != "member":
        raise HTTPException(status_code=403, detail="Use a member account to apply.")
    event = get_event(event_id, db)
    if EventOut.model_validate(event).event_date <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="Applications have closed for this event.")

    application = EventApplication(user_id=user.id, event_id=event.id)
    db.add(application)
    try:
        # The database's unique constraint also protects simultaneous submissions.
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(EventApplication.id).filter_by(user_id=user.id, event_id=event_id)):
            raise HTTPException(status_code=409, detail="You already applied for this event.") from None
        raise
    db.refresh(application)
    return application_out(application, event)
