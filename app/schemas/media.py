from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

SourceId = Annotated[int, Field(strict=True, gt=0, le=2147483647)]


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)

    @field_validator("*", mode="before")
    @classmethod
    def reject_null_bytes(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("Text cannot contain a null character.")
        return value


class PhotoCreate(Publication):
    image_url: HttpUrl
    caption: str | None = Field(default=None, max_length=2000)

    @field_validator("image_url")
    @classmethod
    def check_url(cls, url):
        if url.username or url.password or len(str(url)) > 500:
            raise ValueError("Use a public URL without credentials, up to 500 characters.")
        return url


class PhotoOut(BaseModel):
    media_id: int
    title: str
    image_url: str = Field(validation_alias="object_key")
    caption: str | None


class AnnouncementCreate(Publication):
    content: str = Field(min_length=1, max_length=5000)
    winner_id: SourceId | None = None
    competition_result_id: SourceId | None = None

    @model_validator(mode="after")
    def check_source(self):
        if (self.winner_id is None) == (self.competition_result_id is None):
            raise ValueError("Provide either winner_id or competition_result_id, exactly one.")
        return self


class AnnouncementOut(BaseModel):
    announcement_id: int
    title: str
    content: str
