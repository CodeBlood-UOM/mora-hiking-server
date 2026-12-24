from datetime import datetime, timezone

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class EventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    location: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=5000)
    event_date: AwareDatetime

    @field_validator("event_date")
    @classmethod
    def future_date(cls, value: datetime) -> datetime:
        if value <= datetime.now(timezone.utc):
            raise ValueError("Choose a future date and time")
        return value.astimezone(timezone.utc)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    location: str | None
    category: str | None
    description: str | None
    event_date: datetime

    @field_validator("event_date")
    @classmethod
    def utc_date(cls, value: datetime) -> datetime:
        # SQLite drops offsets when reading back UTC timestamps.
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class ApplicationOut(BaseModel):
    id: int
    status: str
    created_at: datetime
    event: EventOut
