from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import advance_trip_to_stage, create_sample_trip


def test_create_valid_trip(client: TestClient) -> None:
    resp = client.post("/trips", json={"origin": "Bengaluru", "destination": "Hyderabad"})
    assert resp.status_code == 201
    assert resp.json() == {"trip_id": 1, "status": "open"}


def test_create_trip_with_planned_window(client: TestClient) -> None:
    resp = client.post(
        "/trips",
        json={
            "origin": "Bengaluru",
            "destination": "Hyderabad",
            "planned_start": "2026-12-21T09:00:00+05:30",
            "planned_end": "2026-12-22T18:00:00+05:30",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["status"] == "open"


def test_create_trip_missing_origin_returns_400(client: TestClient) -> None:
    resp = client.post("/trips", json={"destination": "Hyderabad"})
    assert resp.status_code == 400
    assert "error" in resp.json()
    assert "origin" in resp.json()["error"].lower()


def test_create_trip_blank_destination_returns_400(client: TestClient) -> None:
    resp = client.post("/trips", json={"origin": "Bengaluru", "destination": "   "})
    assert resp.status_code == 400
    assert "destination" in resp.json()["error"].lower()


def test_create_trip_invalid_planned_range_returns_400(client: TestClient) -> None:
    resp = client.post(
        "/trips",
        json={
            "origin": "Bengaluru",
            "destination": "Hyderabad",
            "planned_start": "2026-12-22T10:00:00Z",
            "planned_end": "2026-12-21T10:00:00Z",
        },
    )
    assert resp.status_code == 400
    assert "planned_end" in resp.json()["error"]


def test_malformed_json_returns_400_plain_error(client: TestClient) -> None:
    resp = client.post(
        "/trips",
        content="{not-valid-json",
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 400
    assert list(resp.json().keys()) == ["error"]


def test_record_and_update_agreement(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    resp = client.post(
        f"/trips/{trip_id}/agreement",
        json={"delivery_date": "2026-12-25", "terms": "Net 30 freight contract"},
    )
    assert resp.status_code == 200
    assert resp.json()["terms"] == "Net 30 freight contract"

    updated = client.post(
        f"/trips/{trip_id}/agreement",
        json={"delivery_date": "2026-12-26", "terms": "Updated terms"},
    )
    assert updated.status_code == 200
    assert updated.json()["delivery_date"] == "2026-12-26"


def test_close_incomplete_trip_lists_missing_events(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=4)

    resp = client.post(f"/trips/{trip_id}/close")
    assert resp.status_code == 409
    err = resp.json()["error"]
    assert "Vehicle Assigned" in err
    assert "Gate Entry Recorded" in err
    assert "Loading Completed" in err


def test_close_completed_trip_and_block_further_writes(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=7)

    close_resp = client.post(f"/trips/{trip_id}/close")
    assert close_resp.status_code == 200
    assert close_resp.json()["status"] == "closed"

    # Closing again is rejected
    assert client.post(f"/trips/{trip_id}/close").status_code == 409

    # Agreement modification after close is rejected
    ag_resp = client.post(
        f"/trips/{trip_id}/agreement",
        json={"delivery_date": "2026-12-26", "terms": "Late edit"},
    )
    assert ag_resp.status_code == 409

    # Recording another loading event after close is rejected
    ev_resp = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "loading_completed",
            "occurred_at": "2026-12-21T10:31:00+05:30",
            "attributes": {"quantity": 10},
            "occurrence_id": "load-2",
        },
    )
    assert ev_resp.status_code == 409
