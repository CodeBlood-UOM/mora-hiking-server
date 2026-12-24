from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AliasChoices, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints,
    field_validator, model_validator,
)

RecordId = Annotated[int, Field(gt=0, le=2_147_483_647)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Notes = Annotated[str, StringConstraints(max_length=5000)]


class SessionType(StrEnum):
    SESSION = "SESSION"
    CAMPING = "CAMPING"


class Request(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    @field_validator("*")
    @classmethod
    def valid_text(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("Remove null characters from the text")
        return value


class TimeRange(Request):
    start_datetime: AwareDatetime
    end_datetime: AwareDatetime | None = None

    @field_validator("start_datetime", "end_datetime")
    @classmethod
    def utc_time(cls, value: datetime | None):
        return value.astimezone(timezone.utc) if value else None

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if self.end_datetime and self.end_datetime <= self.start_datetime:
            raise ValueError("End time must be after the start time")
        if self.start_datetime <= datetime.now(timezone.utc):
            raise ValueError("Choose a future start time")
        return self


class EventCreate(TimeRange):
    start_datetime: AwareDatetime = Field(validation_alias=AliasChoices("start_datetime", "event_date"))
    title: Name
    location: Name
    category: str = Field(min_length=1, max_length=50)
    description: Notes | None = None
    max_participants: RecordId | None = None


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
    id: int
    status: str
    created_at: datetime
    event: EventOut


class ContactBase(Request):
    phone: str = Field(min_length=7, max_length=30, pattern=r"^\+?[0-9][0-9 ()-]*$")

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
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
