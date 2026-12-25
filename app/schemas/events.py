from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AliasChoices, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints,
    field_validator, model_validator,
)

# Keep IDs within the range of positive integers the database can store.
RecordId = Annotated[int, Field(gt=0, le=2_147_483_647)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Notes = Annotated[str, StringConstraints(max_length=5000)]


class SessionType(StrEnum):
    SESSION = "SESSION"
    CAMPING = "CAMPING"


class Request(BaseModel):
    # Trim text and reject extra fields, such as a creator ID sent by the browser.
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    @field_validator("*")
    @classmethod
    def valid_text(cls, value):
        # PostgreSQL cannot store this character in a text field.
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("Remove null characters from the text")
        return value


# Events and sessions share the same date checks.
class TimeRange(Request):
    start_datetime: AwareDatetime
    end_datetime: AwareDatetime | None = None

    @field_validator("start_datetime", "end_datetime")
    @classmethod
    def utc_time(cls, value: datetime | None):
        # Convert every time to UTC so we can compare dates from different time zones.
        return value.astimezone(timezone.utc) if value else None

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if self.end_datetime and self.end_datetime <= self.start_datetime:
            raise ValueError("End time must be after the start time")
        if self.start_datetime <= datetime.now(timezone.utc):
            raise ValueError("Choose a future start time")
        return self


class EventCreate(TimeRange):
    # Older forms send event_date. Both names refer to the start of the event.
    start_datetime: AwareDatetime = Field(validation_alias=AliasChoices("start_datetime", "event_date"))
    title: Name
    location: Name
    category: str = Field(min_length=1, max_length=50)
    description: Notes | None = None
    max_participants: RecordId | None = None


# Read event_id and start_datetime from the database and send id and event_date to the page.
class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int = Field(validation_alias=AliasChoices("event_id", "id"))
    title: str
    location: str | None
    category: str | None
    description: str | None
    event_date: datetime = Field(validation_alias=AliasChoices("start_datetime", "event_date"))
    end_datetime: datetime | None
    max_participants: int | None
    event_status: str


class ApplicationOut(BaseModel):
    # Use id to identify the application and event.id to open the trip.
    id: int
    status: str
    created_at: datetime
    event: EventOut


class ContactBase(Request):
    phone: str = Field(min_length=7, max_length=30, pattern=r"^\+?[0-9][0-9 ()-]*$")

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        # Remove spaces and brackets so two formats of the same number match.
        digits = "".join(c for c in value if c.isdigit())
        if not 7 <= len(digits) <= 15:
            raise ValueError("Enter a phone number with 7 to 15 digits")
        return ("+" if value.startswith("+") else "") + digits


class HospitalCreate(ContactBase):
    kind: Literal["hospital"]
    name: Name
    address: str | None = Field(default=None, max_length=500)


class TeamContactCreate(ContactBase):
    kind: Literal["team"]
    role: str = Field(min_length=1, max_length=60)
    user_id: RecordId | None = None


# The kind field tells us which details to check for a hospital or a team member.
ContactCreate = Annotated[HospitalCreate | TeamContactCreate, Field(discriminator="kind")]


class ContactOut(BaseModel):
    id: int
    kind: Literal["hospital", "team"]
    name: str
    phone: str | None
    role: str | None = None
    address: str | None = None


class SessionCreate(TimeRange):
    session_title: Name
    session_type: SessionType = SessionType.SESSION
    location: Name
    description: Notes | None = None

    @model_validator(mode="after")
    def camping_end(self) -> Self:
        # A camp needs a departure time. A regular session can have just a start time.
        if self.session_type == SessionType.CAMPING and self.end_datetime is None:
            raise ValueError("Include the campsite departure time")
        return self


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    session_id: int
    session_title: str
    session_type: SessionType
    location: str | None
    description: str | None
    start_datetime: datetime
    end_datetime: datetime | None


class EventAccess(BaseModel):
    can_manage: bool
