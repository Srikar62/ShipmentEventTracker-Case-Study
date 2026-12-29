from __future__ import annotations

from datetime import datetime
from typing import Callable

from sqlalchemy.orm import Session

from app.database import begin_write_transaction
from app.exceptions import AppError
from app.models import Agreement, EventCatalogue, Trip, TripEvent
from app.schemas import AgreementCreate, TripCreate
from app.utils.time_utils import format_utc


def get_trip_or_404(db: Session, trip_id: int) -> Trip:
    """Return a Trip by ID or raise a 404 AppError."""
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise AppError(404, "The requested trip was not found.")
    return trip


def create_trip(db: Session, payload: TripCreate, clock_fn: Callable[[], datetime]) -> dict:
    """Create a new freight trip in 'open' status."""
    begin_write_transaction(db)
    try:
        trip = Trip(
            origin=payload.origin,
            destination=payload.destination,
            planned_start=payload.planned_start,
            planned_end=payload.planned_end,
            status="open",
            created_at=clock_fn(),
        )
        db.add(trip)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {"trip_id": trip.trip_id, "status": trip.status}


def record_agreement(
    db: Session,
    trip_id: int,
    payload: AgreementCreate,
    clock_fn: Callable[[], datetime],
) -> dict:
    """Record or update the commercial agreement for an open trip."""
    begin_write_transaction(db)
    try:
        trip = get_trip_or_404(db, trip_id)
        if trip.status == "closed":
            raise AppError(409, "This trip is already closed and cannot be modified.")

        now_utc = clock_fn()
        existing = db.query(Agreement).filter(Agreement.trip_id == trip_id).one_or_none()
        if existing is None:
            agreement = Agreement(
                trip_id=trip_id,
                delivery_date=payload.delivery_date,
                terms=payload.terms,
                created_at=now_utc,
            )
            db.add(agreement)
        else:
            existing.delivery_date = payload.delivery_date
            existing.terms = payload.terms
            existing.created_at = now_utc

        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "trip_id": trip_id,
        "delivery_date": payload.delivery_date.isoformat(),
        "terms": payload.terms,
        "recorded_at": format_utc(now_utc),
    }


def close_trip(db: Session, trip_id: int, clock_fn: Callable[[], datetime]) -> dict:
    """Close a trip once all events 1-6 and at least one loading_completed exist."""
    begin_write_transaction(db)
    try:
        trip = get_trip_or_404(db, trip_id)
        if trip.status == "closed":
            raise AppError(409, "This trip is already closed.")

        recorded_codes = {
            row[0]
            for row in db.query(TripEvent.event_code)
            .filter(TripEvent.trip_id == trip_id)
            .distinct()
            .all()
        }

        required_items = (
            db.query(EventCatalogue)
            .filter(EventCatalogue.in_fixed_sequence.is_(True))
            .order_by(EventCatalogue.sequence_order.asc())
            .all()
        )
        missing_names = [
            item.name for item in required_items if item.code not in recorded_codes
        ]
        if missing_names:
            raise AppError(
                409,
                f"Cannot close the trip because these events are missing: {', '.join(missing_names)}.",
            )

        closed_at = clock_fn()
        trip.status = "closed"
        trip.closed_at = closed_at
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "trip_id": trip.trip_id,
        "status": trip.status,
        "closed_at": format_utc(closed_at),
    }
