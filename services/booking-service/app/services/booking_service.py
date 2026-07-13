from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.booking import Booking
from app.observability.metrics import DatabaseTimer, observe_database_error
from app.schemas.booking import BookingCreate


def create_booking(db: Session, payload: BookingCreate) -> Booking:
    timer = DatabaseTimer("create_booking")
    try:
        booking = Booking(**payload.model_dump(mode="json"))
        db.add(booking)
        db.commit()
        db.refresh(booking)
        return booking
    except Exception as exc:
        observe_database_error("create_booking", exc)
        raise
    finally:
        timer.observe()


def list_bookings(db: Session) -> list[Booking]:
    timer = DatabaseTimer("list_bookings")
    try:
        statement = select(Booking).order_by(Booking.created_at.desc(), Booking.id.desc())
        return list(db.scalars(statement).all())
    except Exception as exc:
        observe_database_error("list_bookings", exc)
        raise
    finally:
        timer.observe()
