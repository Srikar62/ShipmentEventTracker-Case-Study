from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.utils.time_utils import parse_iso_timestamp, parse_optional_date_or_timestamp


def _require_non_empty(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _optional_non_empty(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string when provided.")
    return value.strip()


class TripCreate(BaseModel):
    origin: str
    destination: str
    planned_start: datetime | None = None
    planned_end: datetime | None = None

    @field_validator("origin", mode="before")
    @classmethod
    def validate_origin(cls, value: object) -> str:
        return _require_non_empty(value, "origin")

    @field_validator("destination", mode="before")
    @classmethod
    def validate_destination(cls, value: object) -> str:
        return _require_non_empty(value, "destination")

    @field_validator("planned_start", "planned_end", mode="before")
    @classmethod
    def validate_planned_times(cls, value: object, info) -> datetime | None:
        if value is None:
            return None
        return parse_optional_date_or_timestamp(value, info.field_name)

    @model_validator(mode="after")
    def validate_planned_range(self) -> TripCreate:
        if self.planned_start and self.planned_end and self.planned_end < self.planned_start:
            raise ValueError("planned_end cannot be earlier than planned_start.")
        return self


class TripCreatedResponse(BaseModel):
    trip_id: int
    status: str


class AgreementCreate(BaseModel):
    delivery_date: date
    terms: str

    @field_validator("delivery_date", mode="before")
    @classmethod
    def validate_delivery_date(cls, value: object) -> date:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if not isinstance(value, str) or not value.strip():
            raise ValueError("delivery_date must be a valid YYYY-MM-DD date.")
        raw = value.strip()
        try:
            return date.fromisoformat(raw)
        except ValueError:
            parsed = parse_iso_timestamp(raw, "delivery_date")
            return parsed.date()

    @field_validator("terms", mode="before")
    @classmethod
    def validate_terms(cls, value: object) -> str:
        return _require_non_empty(value, "terms")


class EventCreate(BaseModel):
    event_code: str
    occurred_at: datetime
    attributes: dict[str, Any] = Field(default_factory=dict)
    occurrence_id: str | None = None
    request_id: str | None = None
    recorded_by: str | None = None

    @field_validator("event_code", mode="before")
    @classmethod
    def validate_event_code(cls, value: object) -> str:
        return _require_non_empty(value, "event_code")

    @field_validator("occurred_at", mode="before")
    @classmethod
    def validate_occurred_at(cls, value: object) -> datetime:
        return parse_iso_timestamp(value, "occurred_at")

    @field_validator("attributes", mode="before")
    @classmethod
    def validate_attributes(cls, value: object) -> dict[str, Any]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("attributes must be a JSON object.")
        return value

    @field_validator("occurrence_id", "request_id", "recorded_by", mode="before")
    @classmethod
    def validate_optional_strings(cls, value: object, info) -> str | None:
        return _optional_non_empty(value, info.field_name)


class EventCreatedResponse(BaseModel):
    event_id: int
    recorded_at: str


class CatalogueUpdate(BaseModel):
    name: str | None = None
    active: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str | None:
        if value is None:
            return None
        return _require_non_empty(value, "name")

    @field_validator("active", mode="before")
    @classmethod
    def validate_active(cls, value: object) -> bool | None:
        if value is None:
            return None
        if not isinstance(value, bool):
            raise ValueError("active must be true or false.")
        return value

    @model_validator(mode="after")
    def ensure_any_field(self) -> CatalogueUpdate:
        if self.name is None and self.active is None:
            raise ValueError("Provide a name or active status to update.")
        return self
