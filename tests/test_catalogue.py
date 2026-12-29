from __future__ import annotations

from fastapi.testclient import TestClient

from app.models import EventCatalogue
from tests.conftest import create_sample_trip


def test_list_catalogue_returns_seven_events_in_order(client: TestClient) -> None:
    resp = client.get("/catalogue")
    assert resp.status_code == 200
    events = resp.json()["events"]
    assert len(events) == 7
    assert [e["seq"] for e in events] == [1, 2, 3, 4, 5, 6, 7]
    assert events[0]["code"] == "demand_entry_recorded"
    assert events[-1]["code"] == "loading_completed"


def test_rename_catalogue_event_reflects_in_next_event(client: TestClient) -> None:
    rename_resp = client.put(
        "/catalogue/demand_entry_recorded",
        json={"name": "Initial Demand Logged"},
    )
    assert rename_resp.status_code == 200
    assert rename_resp.json()["name"] == "Initial Demand Logged"

    trip_id = create_sample_trip(client)
    nxt = client.get(f"/trips/{trip_id}/next-event")
    assert nxt.status_code == 200
    assert nxt.json() == {
        "next": {"code": "demand_entry_recorded", "name": "Initial Demand Logged"}
    }


def test_cannot_deactivate_fixed_sequence_event(client: TestClient) -> None:
    resp = client.put(
        "/catalogue/carrier_selected",
        json={"active": False},
    )
    assert resp.status_code == 409
    assert "fixed sequence" in resp.json()["error"].lower()


def test_catalogue_invalid_updates_and_not_found(client: TestClient) -> None:
    assert client.put("/catalogue/nonexistent", json={"name": "X"}).status_code == 404
    assert client.put("/catalogue/carrier_selected", json={}).status_code == 400
    assert client.put("/catalogue/carrier_selected", json={"active": "no"}).status_code == 400


def test_deactivated_event_cannot_be_recorded(client: TestClient, db_session_factory) -> None:
    db = db_session_factory()
    try:
        db.add(
            EventCatalogue(
                code="optional_inspection",
                name="Optional Inspection",
                sequence_order=8,
                active=False,
                in_fixed_sequence=False,
                notes="Non-sequence test event",
            )
        )
        db.commit()
    finally:
        db.close()

    trip_id = create_sample_trip(client)
    resp = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "optional_inspection",
            "occurred_at": "2026-12-21T10:00:00+05:30",
        },
    )
    assert resp.status_code == 409
    assert "deactivated" in resp.json()["error"].lower()
