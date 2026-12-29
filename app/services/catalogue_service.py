from __future__ import annotations

from sqlalchemy.orm import Session

from app.database import begin_write_transaction
from app.exceptions import AppError
from app.models import EventCatalogue
from app.schemas import CatalogueUpdate


def _serialize_catalogue_item(item: EventCatalogue) -> dict:
    return {
        "seq": item.sequence_order,
        "code": item.code,
        "name": item.name,
        "active": item.active,
        "notes": item.notes,
    }


def list_catalogue(db: Session) -> dict:
    """Return all catalogue events in fixed sequence order."""
    items = (
        db.query(EventCatalogue)
        .order_by(EventCatalogue.sequence_order.asc())
        .all()
    )
    return {"events": [_serialize_catalogue_item(item) for item in items]}


def update_catalogue_item(db: Session, code: str, payload: CatalogueUpdate) -> dict:
    """Update a catalogue event's name or active status while guarding fixed-sequence events."""
    begin_write_transaction(db)
    try:
        item = db.get(EventCatalogue, code)
        if item is None:
            raise AppError(404, "The requested catalogue event was not found.")

        if payload.active is False and item.in_fixed_sequence:
            raise AppError(
                409,
                f"{item.name} cannot be deactivated while it is part of the fixed sequence.",
            )

        if payload.name is not None:
            item.name = payload.name
        if payload.active is not None:
            item.active = payload.active

        db.commit()
    except Exception:
        db.rollback()
        raise

    return _serialize_catalogue_item(item)
