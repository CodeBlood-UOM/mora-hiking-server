"""Event scheduling, registration, contacts and itineraries."""

from datetime import datetime, timezone

import jwt
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import (
    Event, EventContact, EventParticipant, EventSession, HospitalContact, Role, User, UserRole,
)
from app.schemas.events import (
    ApplicationOut, ContactCreate, ContactOut, EventCreate, EventOut, HospitalCreate, SessionCreate,
)

ADMIN = "ADMIN"
ACTIVE = "ACTIVE"
ALLOWED_ACCOUNTS = (ACTIVE, "PENDING")
PUBLISHED = "PUBLISHED"
VISIBLE = (PUBLISHED, "COMPLETED")
REGISTERED = "REGISTERED"
COUNTED = (REGISTERED, "CONFIRMED", "ATTENDED")
MAX_HOSPITALS = 2


def utc_time(value: datetime) -> datetime:
    # The in-memory test database drops offsets from timestamps stored in UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def member_for_token(db: Session, token: str) -> User | None:
    """Read the existing club JWT contract. Roles always come from the database."""
    try:
        claims = jwt.decode(
            token, settings.secret_key, algorithms=["HS256"], options={"require": ["sub", "exp"]}
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        return None
    if not 0 < user_id <= 2_147_483_647:
        return None
    user = db.get(User, user_id)
    return user if user and user.account_status in ALLOWED_ACCOUNTS else None


def can_manage(db: Session, user: User) -> bool:
    if user.account_status != ACTIVE:
        return False
    role = db.scalar(
        select(Role.role_id).join(UserRole)
        .where(UserRole.user_id == user.user_id, func.upper(Role.role_name) == ADMIN)
    )
    return role is not None


def list_events(db: Session):
    return db.scalars(
        select(Event).where(Event.event_status.in_(VISIBLE)).order_by(Event.start_datetime, Event.event_id)
    ).all()


def get_event(db: Session, event_id: int, *, lock: bool = False) -> Event:
    query = select(Event).where(Event.event_id == event_id, Event.event_status.in_(VISIBLE))
    event = db.scalar(query.with_for_update() if lock else query)
    if not event:
        raise NotFound("Event not found.")
    return event


def save(db: Session, record) -> None:
    db.add(record)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("The record conflicts with existing data. Refresh and try again.") from exc


def create_event(db: Session, admin: User, data: EventCreate) -> Event:
    now = datetime.now(timezone.utc)
    event = Event(
        **data.model_dump(), created_by=admin.user_id, approved_by=admin.user_id,
        approved_at=now, published_at=now, event_status=PUBLISHED,
    )
    save(db, event)
    return event


def application(row: EventParticipant, event: Event) -> ApplicationOut:
    return ApplicationOut(
        id=row.participation_id, status=row.participation_status, created_at=row.registered_at,
        event=EventOut.model_validate(event),
    )


def my_applications(db: Session, user: User) -> list[ApplicationOut]:
    records = db.execute(
        select(EventParticipant, Event).join(Event)
        .where(EventParticipant.user_id == user.user_id)
        .order_by(EventParticipant.registered_at.desc(), EventParticipant.participation_id.desc())
    )
    return [application(row, event) for row, event in records]


def apply(db: Session, event_id: int, user: User) -> ApplicationOut:
    # Serialize applications per event before counting the remaining places.
    event = get_event(db, event_id, lock=True)
    if event.event_status != PUBLISHED or utc_time(event.start_datetime) <= datetime.now(timezone.utc):
        raise Conflict("Applications have closed for this event.")
    participant = EventParticipant
    existing = db.scalar(select(participant.participation_id).filter_by(
        event_id=event_id, user_id=user.user_id
    ))
    if existing is not None:
        raise Conflict("You already applied for this event.")
    if event.max_participants is not None:
        count = db.scalar(select(func.count()).select_from(participant).where(
            participant.event_id == event_id, participant.participation_status.in_(COUNTED)
        ))
        if count >= event.max_participants:
            raise Conflict("This event is full.")
    row = EventParticipant(event_id=event_id, user_id=user.user_id, participation_status=REGISTERED)
    save(db, row)
    return application(row, event)


def hospital_out(row: HospitalContact) -> ContactOut:
    return ContactOut(id=row.hospital_contact_id, kind="hospital", name=row.hospital_name,
                      phone=row.phone, address=row.address)


def team_out(row: EventContact, name: str) -> ContactOut:
    return ContactOut(id=row.event_contact_id, kind="team", name=name,
                      phone=row.contact_phone, role=row.contact_role)


def contacts(db: Session, event_id: int) -> list[ContactOut]:
    get_event(db, event_id)
    staff = db.execute(
        select(EventContact, User.full_name).join(User)
        .where(EventContact.event_id == event_id).order_by(EventContact.event_contact_id)
    )
    hospitals = db.scalars(
        select(HospitalContact).filter_by(event_id=event_id).order_by(HospitalContact.hospital_contact_id)
    )
    return [team_out(row, name) for row, name in staff] + [hospital_out(row) for row in hospitals]


def add_contact(db: Session, event_id: int, admin: User, data: ContactCreate) -> ContactOut:
    get_event(db, event_id, lock=True)
    if isinstance(data, HospitalCreate):
        existing = db.scalars(select(HospitalContact).filter_by(event_id=event_id)).all()
        if len(existing) >= MAX_HOSPITALS:
            raise Conflict("This event already has two hospital contacts.")
        if any(row.hospital_name.casefold() == data.name.casefold() or row.phone == data.phone
               for row in existing):
            raise Conflict("This hospital is already listed.")
        hospital = HospitalContact(
            event_id=event_id, hospital_name=data.name, phone=data.phone, address=data.address
        )
        save(db, hospital)
        return hospital_out(hospital)

    member = db.get(User, data.user_id or admin.user_id)
    if not member or member.account_status != ACTIVE:
        raise NotFound("Choose an active club user for this contact.")
    if db.scalar(select(EventContact.event_contact_id).filter_by(
        event_id=event_id, user_id=member.user_id
    )):
        raise Conflict("This team contact is already listed.")
    contact = EventContact(
        event_id=event_id, user_id=member.user_id, contact_role=data.role, contact_phone=data.phone
    )
    save(db, contact)
    return team_out(contact, member.full_name)


def sessions(db: Session, event_id: int):
    get_event(db, event_id)
    return db.scalars(
        select(EventSession).filter_by(event_id=event_id)
        .order_by(EventSession.start_datetime, EventSession.session_id)
    ).all()


def add_session(db: Session, event_id: int, data: SessionCreate) -> EventSession:
    event = get_event(db, event_id, lock=True)
    if event.event_status != PUBLISHED or data.start_datetime < utc_time(event.start_datetime):
        raise Conflict("Schedule the session on or after the event start.")
    if event.end_datetime and (
        data.start_datetime >= utc_time(event.end_datetime)
        or (data.end_datetime and data.end_datetime > utc_time(event.end_datetime))
    ):
        raise Conflict("The session must fit within the event dates.")
    duplicate = db.scalar(select(EventSession.session_id).where(
        EventSession.event_id == event_id, EventSession.start_datetime == data.start_datetime,
        func.lower(EventSession.session_title) == data.session_title.lower(),
    ))
    if duplicate:
        raise Conflict("This session is already on the itinerary.")
    item = EventSession(event_id=event_id, **data.model_dump())
    save(db, item)
    return item
