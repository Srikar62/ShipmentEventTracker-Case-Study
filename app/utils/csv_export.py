from __future__ import annotations

import csv
import io
from typing import Iterable

from app.models import TripEvent
from app.utils.time_utils import format_ist_csv


def generate_timeline_csv(events: Iterable[TripEvent]) -> str:
    """Render trip events to CSV with IST 12-hour timestamps."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["#", "Event", "Occurred At", "Recorded At", "Recorded By"])

    for idx, event in enumerate(events, start=1):
        event_name = (
            event.catalogue_item.name
            if event.catalogue_item is not None
            else event.event_code
        )
        writer.writerow(
            [
                idx,
                event_name,
                format_ist_csv(event.occurred_at),
                format_ist_csv(event.recorded_at),
                event.recorded_by,
            ]
        )

    return buffer.getvalue()
