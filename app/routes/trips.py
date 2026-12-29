from __future__ import annotations

from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import AgreementCreate, TripCreate, TripCreatedResponse
from app.services import trip_service
from app.utils.time_utils import utc_now

router = APIRouter(prefix="/trips", tags=["Trips"])


def get_clock() -> Callable[[], datetime]:
    """Dependency returning the UTC clock callable (overridable in tests)."""
    return utc_now


@router.post("", status_code=201, response_model=TripCreatedResponse)
def create_trip(
    payload: TripCreate,
    db: Session = Depends(get_db),
    clock: Callable[[], datetime] = Depends(get_clock),
) -> dict:
    return trip_service.create_trip(db, payload, clock)


@router.post("/{trip_id}/agreement", status_code=200)
def record_agreement(
    trip_id: int,
    payload: AgreementCreate,
    db: Session = Depends(get_db),
    clock: Callable[[], datetime] = Depends(get_clock),
) -> dict:
    return trip_service.record_agreement(db, trip_id, payload, clock)


@router.post("/{trip_id}/close", status_code=200)
def close_trip(
    trip_id: int,
    db: Session = Depends(get_db),
    clock: Callable[[], datetime] = Depends(get_clock),
) -> dict:
    return trip_service.close_trip(db, trip_id, clock)
