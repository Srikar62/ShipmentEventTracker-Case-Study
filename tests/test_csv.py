from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from tests.conftest import FakeClock, create_sample_trip


def test_timeline_csv_columns_and_ist_12h_formatting(
    client: TestClient, fake_clock: FakeClock
) -> None:
    # 2026-12-21T11:26:00Z == 21 Dec 2026, 04:56 PM IST
    fake_clock.current = datetime(2026, 12, 21, 11, 26, 0, tzinfo=timezone.utc)
    trip_id = create_sample_trip(client)

    r1 = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "demand_entry_recorded",
            "occurred_at": "2026-12-21T11:26:00Z",
            "recorded_by": "ops.alice",
        },
    )
    assert r1.status_code == 201

    r2 = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "shipment_id_generated",
            "occurred_at": "2026-12-21T16:56:00+05:30",
        },
        headers={"X-Recorded-By": "ops.bob"},
    )
    assert r2.status_code == 201

    r3 = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "carrier_selected",
            "occurred_at": "2026-12-21T16:56:00+05:30",
        },
    )
    assert r3.status_code == 201

    csv_resp = client.get(f"/trips/{trip_id}/timeline.csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]

    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert rows[0] == ["#", "Event", "Occurred At", "Recorded At", "Recorded By"]
    assert rows[1] == [
        "1",
        "Demand Entry Recorded",
        "21 Dec 2026, 04:56 PM IST",
        "21 Dec 2026, 04:56 PM IST",
        "ops.alice",
    ]
    assert rows[2] == [
        "2",
        "Shipment ID Generated",
        "21 Dec 2026, 04:56 PM IST",
        "21 Dec 2026, 04:56 PM IST",
        "ops.bob",
    ]
    assert rows[3] == [
        "3",
        "Carrier Selected",
        "21 Dec 2026, 04:56 PM IST",
        "21 Dec 2026, 04:56 PM IST",
        "system",
    ]


def test_timeline_csv_unknown_trip_returns_404_json(client: TestClient) -> None:
    resp = client.get("/trips/9999/timeline.csv")
    assert resp.status_code == 404
    assert "error" in resp.json()
