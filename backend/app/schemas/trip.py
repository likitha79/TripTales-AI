"""Pydantic schemas for Travel Management (trip CRUD) endpoints."""

from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator, model_validator


def _clean_required_text(value: str, field_label: str) -> str:
    """Trim surrounding whitespace and reject blank required strings."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} cannot be blank.")
    return cleaned


class TripCreateRequest(BaseModel):
    """Request payload for creating a new trip."""

    title: str = Field(..., min_length=1, max_length=150)
    destination: str = Field(..., min_length=1, max_length=150)
    start_date: date
    end_date: date
    description: str = Field(default="", max_length=2000)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _clean_required_text(value, "Title")

    @field_validator("destination")
    @classmethod
    def validate_destination(cls, value: str) -> str:
        return _clean_required_text(value, "Destination")

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: str | None) -> str:
        if value is None:
            return ""
        return value.strip()

    @model_validator(mode="after")
    def validate_date_range(self) -> "TripCreateRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class TripUpdateRequest(BaseModel):
    """Request payload for updating an existing trip (supports full or partial fields)."""

    title: str | None = Field(default=None, min_length=1, max_length=150)
    destination: str | None = Field(default=None, min_length=1, max_length=150)
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_required_text(value, "Title")

    @field_validator("destination")
    @classmethod
    def validate_destination(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_required_text(value, "Destination")

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @model_validator(mode="after")
    def validate_update_payload(self) -> "TripUpdateRequest":
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        if self.start_date is not None and self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError("end_date cannot be earlier than start_date.")
        return self


class TripResponse(BaseModel):
    """Public trip representation returned by the API."""

    id: str
    user_id: str
    title: str
    destination: str
    start_date: date
    end_date: date
    description: str
    created_at: datetime
    updated_at: datetime
