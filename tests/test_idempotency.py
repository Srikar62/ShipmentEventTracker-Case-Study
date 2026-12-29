from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from tests.conftest import advance_trip_to_stage, create_sample_trip


def test_same_request_id_returns_original_response_without_duplicating(
    client: TestClient,
) -> None:
    trip_id = create_sample_trip(client)
    payload = {
        "event_code": "demand_entry_recorded",
        "occurred_at": "2026-12-21T10:00:00+05:30",
        "request_id": "req-abc-1",
    }

    first = client.post(f"/trips/{trip_id}/events", json=payload)
    assert first.status_code == 201

    second = client.post(f"/trips/{trip_id}/events", json=payload)
    assert second.status_code == 201
    assert second.json() == first.json()

    events = client.get(f"/trips/{trip_id}/events").json()["events"]
    assert len(events) == 1


def test_idempotency_works_for_unique_gate_register_and_loading(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=5)

    gate_payload = {
        "event_code": "gate_entry_recorded",
        "occurred_at": "2026-12-21T10:25:00+05:30",
        "attributes": {"gate_register_no": "GR-IDEM-1"},
        "request_id": "req-gate-1",
    }
    first = client.post(f"/trips/{trip_id}/events", json=gate_payload)
    assert first.status_code == 201
    for _ in range(4):
        retry = client.post(f"/trips/{trip_id}/events", json=gate_payload)
        assert retry.status_code == 201
        assert retry.json() == first.json()


def test_reusing_request_id_with_different_payload_returns_409(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    first = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "demand_entry_recorded",
            "occurred_at": "2026-12-21T10:00:00+05:30",
            "request_id": "shared-req",
        },
    )
    assert first.status_code == 201

    conflict = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "shipment_id_generated",
            "occurred_at": "2026-12-21T10:05:00+05:30",
            "request_id": "shared-req",
        },
    )
    assert conflict.status_code == 409


def test_same_request_id_on_different_trips_succeeds_independently(client: TestClient) -> None:
    trip_1 = create_sample_trip(client)
    trip_2 = create_sample_trip(client)
    payload = {
        "event_code": "demand_entry_recorded",
        "occurred_at": "2026-12-21T10:00:00+05:30",
        "request_id": "req-1",
    }

    r1 = client.post(f"/trips/{trip_1}/events", json=payload)
    r2 = client.post(f"/trips/{trip_2}/events", json=payload)
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["event_id"] != r2.json()["event_id"]


def test_concurrent_duplicate_requests_record_only_once(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    payload = {
        "event_code": "demand_entry_recorded",
        "occurred_at": "2026-12-21T10:00:00+05:30",
        "request_id": "concurrent-req-1",
    }

    def send_once():
        return client.post(f"/trips/{trip_id}/events", json=payload)

    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = list(pool.map(lambda _: send_once(), range(5)))

    assert all(r.status_code == 201 for r in responses)
    event_ids = {r.json()["event_id"] for r in responses}
    assert len(event_ids) == 1
    assert len(client.get(f"/trips/{trip_id}/events").json()["events"]) == 1
