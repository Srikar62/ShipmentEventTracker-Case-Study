from __future__ import annotations

from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.trips import get_clock
from app.schemas import EventCreate, EventCreatedResponse
from app.services import event_service

router = APIRouter(prefix="/trips", tags=["Events"])


@router.post("/{trip_id}/events", status_code=201, response_model=EventCreatedResponse)
def record_event(
    trip_id: int,
    payload: EventCreate,
    x_recorded_by: str | None = Header(default=None, alias="X-Recorded-By"),
    db: Session = Depends(get_db),
    clock: Callable[[], datetime] = Depends(get_clock),
) -> dict:
    return event_service.record_event(db, trip_id, payload, x_recorded_by, clock)


@router.get("/{trip_id}/events", status_code=200)
def list_trip_events(trip_id: int, db: Session = Depends(get_db)) -> dict:
    return event_service.list_trip_events(db, trip_id)


@router.get("/{trip_id}/next-event", status_code=200)
def get_next_event(trip_id: int, db: Session = Depends(get_db)) -> dict:
    return event_service.get_next_event(db, trip_id)


@router.get("/{trip_id}/timeline.csv", status_code=200)
def get_timeline_csv(trip_id: int, db: Session = Depends(get_db)) -> Response:
    csv_content = event_service.export_trip_timeline_csv(db, trip_id)
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="trip_{trip_id}_timeline.csv"'
        },
    )
