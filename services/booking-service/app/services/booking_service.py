from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.booking import Booking
from app.schemas.booking import BookingCreate


def create_booking(db: Session, payload: BookingCreate) -> Booking:
    booking = Booking(**payload.model_dump(mode="json"))
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


def list_bookings(db: Session) -> list[Booking]:
    statement = select(Booking).order_by(Booking.created_at.desc(), Booking.id.desc())
    return list(db.scalars(statement).all())

