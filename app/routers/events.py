from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.db.models import User
from app.schemas.events import (
    ApplicationOut, ContactCreate, ContactOut, EventAccess, EventCreate, EventOut, RecordId,
    SessionCreate, SessionOut,
)
from app.services import events

router = APIRouter(tags=["events"])
Database = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)


def signed_in(db: Database, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    user = events.member_for_token(db, credentials.credentials) if credentials else None
    if not user:
        raise HTTPException(401, "Please sign in again.", headers={"WWW-Authenticate": "Bearer"})
    return user


Member = Annotated[User, Depends(signed_in)]


def event_admin(db: Database, user: Member) -> User:
    if not events.can_manage(db, user):
        raise HTTPException(403, "Only active admins can manage events.")
    return user


Admin = Annotated[User, Depends(event_admin)]


@router.get("/events", response_model=list[EventOut])
def list_events(db: Database):
    return events.list_events(db)


@router.get("/events/access", response_model=EventAccess)
def access(db: Database, user: Member):
    return EventAccess(can_manage=events.can_manage(db, user))


@router.get("/events/{event_id}", response_model=EventOut)
def get_event(event_id: RecordId, db: Database):
    return events.get_event(db, event_id)


@router.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(data: EventCreate, db: Database, admin: Admin):
    return events.create_event(db, admin, data)


@router.post("/events/{event_id}/apply", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def apply(event_id: RecordId, db: Database, user: Member):
    return events.apply(db, event_id, user)


@router.get("/applications/me", response_model=list[ApplicationOut])
@router.get("/events/applications/me", response_model=list[ApplicationOut], include_in_schema=False)
def my_applications(db: Database, user: Member):
    return events.my_applications(db, user)


@router.get("/events/{event_id}/emergency-contacts", response_model=list[ContactOut])
def contacts(event_id: RecordId, db: Database, user: Member):
    return events.contacts(db, event_id)


@router.post("/events/{event_id}/emergency-contacts", response_model=ContactOut, status_code=201)
def add_contact(event_id: RecordId, data: ContactCreate, db: Database, admin: Admin):
    return events.add_contact(db, event_id, admin, data)


@router.get("/events/{event_id}/sessions", response_model=list[SessionOut])
def sessions(event_id: RecordId, db: Database):
    return events.sessions(db, event_id)


@router.post("/events/{event_id}/sessions", response_model=SessionOut, status_code=201)
def add_session(event_id: RecordId, data: SessionCreate, db: Database, admin: Admin):
    return events.add_session(db, event_id, data)
