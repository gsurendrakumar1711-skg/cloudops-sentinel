import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.observability.metrics import BOOKING_OPERATIONS
from app.schemas.booking import BookingCreate, BookingResponse
from app.services.booking_service import create_booking, list_bookings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/bookings", tags=["bookings"])
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[BookingResponse])
def get_bookings(db: DatabaseSession) -> list[BookingResponse]:
    try:
        bookings = list_bookings(db)
        BOOKING_OPERATIONS.labels(operation="list", result="success").inc()
        return bookings
    except SQLAlchemyError as exc:
        BOOKING_OPERATIONS.labels(operation="list", result="database_error").inc()
        logger.exception("Failed to list bookings")
        raise HTTPException(status_code=503, detail="Database operation unavailable") from exc


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def post_booking(payload: BookingCreate, db: DatabaseSession) -> BookingResponse:
    try:
        booking = create_booking(db, payload)
        BOOKING_OPERATIONS.labels(operation="create", result="success").inc()
        logger.info("Booking created", extra={"booking_id": booking.id})
        return booking
    except SQLAlchemyError as exc:
        db.rollback()
        BOOKING_OPERATIONS.labels(operation="create", result="database_error").inc()
        logger.exception("Failed to create booking")
        raise HTTPException(status_code=503, detail="Database operation unavailable") from exc
