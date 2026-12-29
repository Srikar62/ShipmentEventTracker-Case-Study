from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import advance_trip_to_stage, create_sample_trip


def test_full_event_sequence_and_next_event_progression(client: TestClient) -> None:
    trip_id = create_sample_trip(client)

    expected_next = [
        ("demand_entry_recorded", "Demand Entry Recorded"),
        ("shipment_id_generated", "Shipment ID Generated"),
        ("carrier_selected", "Carrier Selected"),
        ("capacity_lock_confirmed", "Capacity Lock Confirmed"),
        ("vehicle_assigned", "Vehicle Assigned"),
        ("gate_entry_recorded", "Gate Entry Recorded"),
        ("loading_completed", "Loading Completed"),
    ]

    for idx, (code, name) in enumerate(expected_next, start=1):
        nxt = client.get(f"/trips/{trip_id}/next-event")
        assert nxt.status_code == 200
        assert nxt.json() == {"next": {"code": code, "name": name}}
        advance_trip_to_stage(client, trip_id, up_to_step=idx) if idx == 1 else None
        if idx > 1:
            if idx == 4:
                client.post(
                    f"/trips/{trip_id}/agreement",
                    json={"delivery_date": "2026-12-25", "terms": "Standard"},
                )
            attrs = {}
            occ_id = None
            if code == "vehicle_assigned":
                attrs = {"vehicle_no": "KA01AB1234"}
            elif code == "gate_entry_recorded":
                attrs = {"gate_register_no": "GATE-SEQ-1"}
            elif code == "loading_completed":
                attrs = {"quantity": 12.5}
                occ_id = "load-1"
            body = {
                "event_code": code,
                "occurred_at": f"2026-12-21T10:{idx:02d}:00+05:30",
                "attributes": attrs,
            }
            if occ_id:
                body["occurrence_id"] = occ_id
            rec = client.post(f"/trips/{trip_id}/events", json=body)
            assert rec.status_code == 201

    final_next = client.get(f"/trips/{trip_id}/next-event")
    assert final_next.status_code == 200
    assert final_next.json() == {"next": None}


def test_skip_first_event_returns_409_exact_message(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    resp = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "shipment_id_generated",
            "occurred_at": "2026-12-21T10:30:00+05:30",
            "request_id": "r-1001",
        },
    )
    assert resp.status_code == 409
    assert resp.json() == {"error": "Demand Entry Recorded has to be recorded first."}


def test_skip_multiple_events_lists_missing(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    resp = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "carrier_selected", "occurred_at": "2026-12-21T10:00:00+05:30"},
    )
    assert resp.status_code == 409
    err = resp.json()["error"]
    assert "Demand Entry Recorded" in err
    assert "Shipment ID Generated" in err


def test_duplicate_non_repeatable_event_returns_409(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=1)

    dup = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "demand_entry_recorded", "occurred_at": "2026-12-21T10:01:00+05:30"},
    )
    assert dup.status_code == 409
    assert "already been recorded" in dup.json()["error"]


def test_missing_occurred_at_and_naive_timestamp_return_400(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    missing = client.post(f"/trips/{trip_id}/events", json={"event_code": "demand_entry_recorded"})
    assert missing.status_code == 400
    assert "occurred_at" in missing.json()["error"]

    naive = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "demand_entry_recorded", "occurred_at": "2026-12-21T10:00:00"},
    )
    assert naive.status_code == 400
    assert "timezone" in naive.json()["error"].lower()


def test_future_clock_skew_boundary(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    # Fake clock is 2026-12-21T05:01:12Z. +3 minutes is 05:04:12Z -> rejected with 400.
    too_future = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "demand_entry_recorded", "occurred_at": "2026-12-21T05:04:12Z"},
    )
    assert too_future.status_code == 400
    assert "2 minutes" in too_future.json()["error"]

    # Exactly +2 minutes (05:03:12Z) -> accepted with 201.
    exact_skew = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "demand_entry_recorded", "occurred_at": "2026-12-21T05:03:12Z"},
    )
    assert exact_skew.status_code == 201


def test_equal_timestamps_allowed_and_earlier_rejected(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    first = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "demand_entry_recorded", "occurred_at": "2026-12-21T10:00:00+05:30"},
    )
    assert first.status_code == 201

    # Equal timestamp -> allowed
    second = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "shipment_id_generated", "occurred_at": "2026-12-21T10:00:00+05:30"},
    )
    assert second.status_code == 201

    # Earlier timestamp -> 409
    third = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "carrier_selected", "occurred_at": "2026-12-21T09:59:59+05:30"},
    )
    assert third.status_code == 409
    assert "earlier" in third.json()["error"].lower()


def test_capacity_lock_requires_agreement(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=3)

    without_ag = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "capacity_lock_confirmed", "occurred_at": "2026-12-21T10:15:00+05:30"},
    )
    assert without_ag.status_code == 409
    assert "agreement" in without_ag.json()["error"].lower()

    client.post(
        f"/trips/{trip_id}/agreement",
        json={"delivery_date": "2026-12-25", "terms": "Confirmed"},
    )
    with_ag = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "capacity_lock_confirmed", "occurred_at": "2026-12-21T10:15:00+05:30"},
    )
    assert with_ag.status_code == 201


def test_vehicle_assigned_requires_vehicle_no(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=4)

    missing_attr = client.post(
        f"/trips/{trip_id}/events",
        json={"event_code": "vehicle_assigned", "occurred_at": "2026-12-21T10:20:00+05:30"},
    )
    assert missing_attr.status_code == 400
    assert "vehicle_no" in missing_attr.json()["error"]


def test_gate_register_no_must_be_unique_across_all_trips(client: TestClient) -> None:
    trip_1 = create_sample_trip(client)
    trip_2 = create_sample_trip(client)
    advance_trip_to_stage(client, trip_1, up_to_step=6, gate_register_no="GR-900")
    advance_trip_to_stage(client, trip_2, up_to_step=5)

    dup_gate = client.post(
        f"/trips/{trip_2}/events",
        json={
            "event_code": "gate_entry_recorded",
            "occurred_at": "2026-12-21T10:25:00+05:30",
            "attributes": {"gate_register_no": "GR-900"},
        },
    )
    assert dup_gate.status_code == 409
    assert "gate_register_no" in dup_gate.json()["error"]


def test_loading_completed_quantity_and_repeating_occurrence_ids(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=6)

    for bad_qty in (0, -3, True, "10"):
        bad_resp = client.post(
            f"/trips/{trip_id}/events",
            json={
                "event_code": "loading_completed",
                "occurred_at": "2026-12-21T10:30:00+05:30",
                "attributes": {"quantity": bad_qty},
                "occurrence_id": "occ-bad",
            },
        )
        assert bad_resp.status_code == 400

    missing_occ = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "loading_completed",
            "occurred_at": "2026-12-21T10:30:00+05:30",
            "attributes": {"quantity": 5},
        },
    )
    assert missing_occ.status_code == 400

    first_load = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "loading_completed",
            "occurred_at": "2026-12-21T10:30:00+05:30",
            "attributes": {"quantity": 5},
            "occurrence_id": "load-1",
        },
    )
    assert first_load.status_code == 201

    dup_occ = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "loading_completed",
            "occurred_at": "2026-12-21T10:31:00+05:30",
            "attributes": {"quantity": 7},
            "occurrence_id": "load-1",
        },
    )
    assert dup_occ.status_code == 409

    second_load = client.post(
        f"/trips/{trip_id}/events",
        json={
            "event_code": "loading_completed",
            "occurred_at": "2026-12-21T10:31:00+05:30",
            "attributes": {"quantity": 7.5},
            "occurrence_id": "load-2",
        },
    )
    assert second_load.status_code == 201


def test_list_events_returns_utc_timestamps(client: TestClient) -> None:
    trip_id = create_sample_trip(client)
    advance_trip_to_stage(client, trip_id, up_to_step=2)

    resp = client.get(f"/trips/{trip_id}/events")
    assert resp.status_code == 200
    events = resp.json()["events"]
    assert len(events) == 2
    assert events[0]["occurred_at"] == "2026-12-21T04:30:00Z"
    assert events[0]["recorded_at"] == "2026-12-21T05:01:12Z"
    assert events[1]["occurred_at"] == "2026-12-21T04:35:00Z"
