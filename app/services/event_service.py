from __future__ import annotations

import math
from datetime import datetime
from typing import Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import begin_write_transaction
from app.exceptions import AppError
from app.models import Agreement, EventCatalogue, TripEvent
from app.schemas import EventCreate
from app.services.trip_service import get_trip_or_404
from app.utils.csv_export import generate_timeline_csv
from app.utils.time_utils import format_utc, is_within_future_skew


def _format_missing_order_error(missing_names: list[str]) -> str:
    if len(missing_names) == 1:
        return f"{missing_names[0]} has to be recorded first."
    return f"{', '.join(missing_names[:-1])} and {missing_names[-1]} have to be recorded first."


def _normalize_comparable_attributes(event_code: str, attributes: dict) -> dict:
    normalized = dict(attributes)
    if event_code == "vehicle_assigned" and isinstance(normalized.get("vehicle_no"), str):
        normalized["vehicle_no"] = normalized["vehicle_no"].strip()
    elif event_code == "gate_entry_recorded" and isinstance(
        normalized.get("gate_register_no"), str
    ):
        normalized["gate_register_no"] = normalized["gate_register_no"].strip()
    return normalized


def _validate_and_normalize_attributes(
    db: Session, event_code: str, attributes: dict
) -> tuple[dict, str | None]:
    clean_attrs = dict(attributes)
    gate_register_no: str | None = None

    if event_code == "vehicle_assigned":
        vehicle_no = clean_attrs.get("vehicle_no")
        if not isinstance(vehicle_no, str) or not vehicle_no.strip():
            raise AppError(400, "Vehicle Assigned requires a non-empty vehicle_no attribute.")
        clean_attrs["vehicle_no"] = vehicle_no.strip()

    elif event_code == "gate_entry_recorded":
        raw_gate_no = clean_attrs.get("gate_register_no")
        if not isinstance(raw_gate_no, str) or not raw_gate_no.strip():
            raise AppError(
                400, "Gate Entry Recorded requires a non-empty gate_register_no attribute."
            )
        gate_register_no = raw_gate_no.strip()
        clean_attrs["gate_register_no"] = gate_register_no
        existing = (
            db.query(TripEvent.event_id)
            .filter(TripEvent.gate_register_no == gate_register_no)
            .first()
        )
        if existing is not None:
            raise AppError(
                409,
                "This gate_register_no has already been used. Provide a unique gate_register_no.",
            )

    elif event_code == "loading_completed":
        quantity = clean_attrs.get("quantity")
        if (
            isinstance(quantity, bool)
            or not isinstance(quantity, (int, float))
            or not math.isfinite(quantity)
            or quantity <= 0
        ):
            raise AppError(
                400, "Loading Completed requires a numeric quantity attribute greater than 0."
            )

    return clean_attrs, gate_register_no


def record_event(
    db: Session,
    trip_id: int,
    payload: EventCreate,
    recorded_by_header: str | None,
    clock_fn: Callable[[], datetime],
) -> dict:
    """Validate and record a freight trip event, enforcing all business rules."""
    recorded_by = (
        payload.recorded_by
        or (recorded_by_header.strip() if recorded_by_header and recorded_by_header.strip() else None)
        or "system"
    )

    begin_write_transaction(db)
    try:
        trip = get_trip_or_404(db, trip_id)

        # Rule 6: Idempotent retry handling runs before duplicate or state checks.
        if payload.request_id is not None:
            prior = (
                db.query(TripEvent)
                .filter(
                    TripEvent.trip_id == trip_id,
                    TripEvent.request_id == payload.request_id,
                )
                .one_or_none()
            )
            if prior is not None:
                comparable_attrs = _normalize_comparable_attributes(
                    payload.event_code, payload.attributes
                )
                if (
                    prior.event_code != payload.event_code
                    or prior.occurrence_id != payload.occurrence_id
                    or prior.occurred_at != payload.occurred_at
                    or prior.attributes != comparable_attrs
                ):
                    raise AppError(
                        409,
                        "This request_id was already used with different event data.",
                    )
                db.rollback()
                return {
                    "event_id": prior.event_id,
                    "recorded_at": format_utc(prior.recorded_at),
                }

        if trip.status == "closed":
            raise AppError(409, "This trip is already closed and cannot accept new events.")

        catalogue_item = db.get(EventCatalogue, payload.event_code)
        if catalogue_item is None:
            raise AppError(
                400, "Unknown event_code. Check the event catalogue for valid event codes."
            )

        # Rule 7: Deactivated events cannot be recorded.
        if not catalogue_item.active:
            raise AppError(409, f"{catalogue_item.name} is deactivated and cannot be recorded.")

        # Rule 1: Every earlier active event in the fixed sequence must already be recorded.
        recorded_codes = {
            row[0]
            for row in db.query(TripEvent.event_code)
            .filter(TripEvent.trip_id == trip_id)
            .distinct()
            .all()
        }
        earlier_items = (
            db.query(EventCatalogue)
            .filter(
                EventCatalogue.sequence_order < catalogue_item.sequence_order,
                EventCatalogue.active.is_(True),
            )
            .order_by(EventCatalogue.sequence_order.asc())
            .all()
        )
        missing_earlier = [item.name for item in earlier_items if item.code not in recorded_codes]
        if missing_earlier:
            raise AppError(409, _format_missing_order_error(missing_earlier))

        # Rule 2: Once only per trip, except loading_completed with a new occurrence_id.
        if payload.event_code != "loading_completed":
            if payload.event_code in recorded_codes:
                raise AppError(
                    409, f"{catalogue_item.name} has already been recorded for this trip."
                )
        else:
            if payload.occurrence_id is None:
                raise AppError(400, "Loading Completed requires a non-empty occurrence_id.")
            duplicate_occ = (
                db.query(TripEvent.event_id)
                .filter(
                    TripEvent.trip_id == trip_id,
                    TripEvent.event_code == "loading_completed",
                    TripEvent.occurrence_id == payload.occurrence_id,
                )
                .first()
            )
            if duplicate_occ is not None:
                raise AppError(
                    409,
                    "This occurrence_id has already been used for Loading Completed on this trip.",
                )

        # Rule 5: Agreement required before capacity_lock_confirmed.
        if payload.event_code == "capacity_lock_confirmed":
            agreement = (
                db.query(Agreement.agreement_id)
                .filter(Agreement.trip_id == trip_id)
                .first()
            )
            if agreement is None:
                raise AppError(
                    409,
                    "A trip agreement has to be recorded before Capacity Lock Confirmed.",
                )

        # Rule 4: Required attributes & unique gate_register_no across all trips.
        clean_attrs, gate_register_no = _validate_and_normalize_attributes(
            db, payload.event_code, payload.attributes
        )

        # Rule 3: Future clock skew (2 min) & monotonic occurred_at.
        now_utc = clock_fn()
        if not is_within_future_skew(payload.occurred_at, now_utc):
            raise AppError(400, "occurred_at cannot be more than 2 minutes in the future.")

        prev_event = (
            db.query(TripEvent)
            .filter(TripEvent.trip_id == trip_id)
            .order_by(TripEvent.event_id.desc())
            .first()
        )
        if prev_event is not None and payload.occurred_at < prev_event.occurred_at:
            raise AppError(
                409, "occurred_at cannot be earlier than the previous event's occurred_at."
            )

        event = TripEvent(
            trip_id=trip_id,
            event_code=payload.event_code,
            occurred_at=payload.occurred_at,
            recorded_at=now_utc,
            attributes=clean_attrs,
            occurrence_id=payload.occurrence_id,
            request_id=payload.request_id,
            recorded_by=recorded_by,
            gate_register_no=gate_register_no,
        )
        db.add(event)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "This event conflicts with an already recorded event or unique value.") from exc
    except Exception:
        db.rollback()
        raise

    return {
        "event_id": event.event_id,
        "recorded_at": format_utc(event.recorded_at),
    }


def list_trip_events(db: Session, trip_id: int) -> dict:
    """Return all recorded events for a trip in recording order with UTC timestamps."""
    get_trip_or_404(db, trip_id)
    events = (
        db.query(TripEvent)
        .options(joinedload(TripEvent.catalogue_item))
        .filter(TripEvent.trip_id == trip_id)
        .order_by(TripEvent.event_id.asc())
        .all()
    )

    return {
        "trip_id": trip_id,
        "events": [
            {
                "event_id": ev.event_id,
                "event_code": ev.event_code,
                "event_name": ev.catalogue_item.name if ev.catalogue_item else ev.event_code,
                "occurred_at": format_utc(ev.occurred_at),
                "recorded_at": format_utc(ev.recorded_at),
                "recorded_by": ev.recorded_by,
                "attributes": ev.attributes,
                "occurrence_id": ev.occurrence_id,
                "request_id": ev.request_id,
            }
            for ev in events
        ],
    }


def get_next_event(db: Session, trip_id: int) -> dict:
    """Return the single next unrecorded event in the fixed sequence, or null."""
    trip = get_trip_or_404(db, trip_id)
    if trip.status == "closed":
        return {"next": None}

    recorded_codes = {
        row[0]
        for row in db.query(TripEvent.event_code)
        .filter(TripEvent.trip_id == trip_id)
        .distinct()
        .all()
    }
    catalogue_items = (
        db.query(EventCatalogue)
        .filter(EventCatalogue.active.is_(True))
        .order_by(EventCatalogue.sequence_order.asc())
        .all()
    )

    for item in catalogue_items:
        if item.code not in recorded_codes:
            return {"next": {"code": item.code, "name": item.name}}

    return {"next": None}


def export_trip_timeline_csv(db: Session, trip_id: int) -> str:
    """Generate the IST-formatted timeline CSV for a trip."""
    get_trip_or_404(db, trip_id)
    events = (
        db.query(TripEvent)
        .options(joinedload(TripEvent.catalogue_item))
        .filter(TripEvent.trip_id == trip_id)
        .order_by(TripEvent.event_id.asc())
        .all()
    )
    return generate_timeline_csv(events)
