from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import EventCatalogue

INITIAL_CATALOGUE = [
    {
        "sequence_order": 1,
        "code": "demand_entry_recorded",
        "name": "Demand Entry Recorded",
        "notes": "",
    },
    {
        "sequence_order": 2,
        "code": "shipment_id_generated",
        "name": "Shipment ID Generated",
        "notes": "",
    },
    {
        "sequence_order": 3,
        "code": "carrier_selected",
        "name": "Carrier Selected",
        "notes": "",
    },
    {
        "sequence_order": 4,
        "code": "capacity_lock_confirmed",
        "name": "Capacity Lock Confirmed",
        "notes": "Needs the trip agreement first",
    },
    {
        "sequence_order": 5,
        "code": "vehicle_assigned",
        "name": "Vehicle Assigned",
        "notes": "Attribute vehicle_no required",
    },
    {
        "sequence_order": 6,
        "code": "gate_entry_recorded",
        "name": "Gate Entry Recorded",
        "notes": "Attribute gate_register_no required, unique across all trips",
    },
    {
        "sequence_order": 7,
        "code": "loading_completed",
        "name": "Loading Completed",
        "notes": "Attribute quantity greater than 0. May repeat: each time needs a new occurrence_id",
    },
]


def seed_catalogue(db: Session) -> None:
    """Populate the seven fixed-order freight events if not already present."""
    existing_codes = {
        row[0] for row in db.query(EventCatalogue.code).all()
    }
    added = False
    for entry in INITIAL_CATALOGUE:
        if entry["code"] not in existing_codes:
            db.add(
                EventCatalogue(
                    code=entry["code"],
                    name=entry["name"],
                    sequence_order=entry["sequence_order"],
                    active=True,
                    in_fixed_sequence=True,
                    notes=entry["notes"],
                )
            )
            added = True
    if added:
        db.commit()
