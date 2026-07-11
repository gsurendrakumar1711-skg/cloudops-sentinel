from datetime import datetime
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class BookingStatus(StrEnum):
    pending = "pending"
    confirmed = "confirmed"
    cancelled = "cancelled"


class BookingCreate(BaseModel):
    passenger_name: str = Field(min_length=2, max_length=100)
    flight_number: str = Field(min_length=2, max_length=10, pattern=r"^[A-Z0-9]+$")
    origin: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    destination: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    booking_status: BookingStatus = BookingStatus.confirmed

    @field_validator("passenger_name")
    @classmethod
    def normalize_passenger_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 2:
            raise ValueError("passenger_name must contain at least two characters")
        return normalized

    @field_validator("flight_number", "origin", "destination", mode="before")
    @classmethod
    def normalize_codes(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def airports_must_differ(self) -> Self:
        if self.origin == self.destination:
            raise ValueError("origin and destination must be different")
        return self


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    passenger_name: str
    flight_number: str
    origin: str
    destination: str
    booking_status: BookingStatus
    created_at: datetime

