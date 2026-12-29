from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, build_engine, get_db
from app.main import create_app
from app.routes.trips import get_clock
from app.seed import seed_catalogue


class FakeClock:
    """Mutable deterministic UTC clock for testing clock skew and timestamps."""

    def __init__(self, initial: datetime) -> None:
        self.current = initial

    def __call__(self) -> datetime:
        return self.current


@pytest.fixture()
def fake_clock() -> FakeClock:
    # 2026-12-21T05:01:12Z == 2026-12-21 10:31:12 AM IST
    return FakeClock(datetime(2026, 12, 21, 5, 1, 12, tzinfo=timezone.utc))


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_tracker.db"
    engine = build_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    seed_db = TestingSessionLocal()
    try:
        seed_catalogue(seed_db)
    finally:
        seed_db.close()

    yield TestingSessionLocal
    engine.dispose()


@pytest.fixture()
def client(db_session_factory, fake_clock: FakeClock) -> Iterator[TestClient]:
    application = create_app()

    def override_get_db() -> Iterator[Session]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    application.dependency_overrides[get_db] = override_get_db
    application.dependency_overrides[get_clock] = lambda: fake_clock

    with TestClient(application, raise_server_exceptions=False) as test_client:
        yield test_client


def create_sample_trip(client: TestClient, origin: str = "Bengaluru", destination: str = "Hyderabad") -> int:
    resp = client.post("/trips", json={"origin": origin, "destination": destination})
    assert resp.status_code == 201
    return resp.json()["trip_id"]


def advance_trip_to_stage(
    client: TestClient,
    trip_id: int,
    up_to_step: int,
    gate_register_no: str = "GATE-001",
    with_agreement: bool = True,
) -> None:
    """Record sequential events up to step number (1..7) on a trip."""
    steps = [
        ("demand_entry_recorded", "2026-12-21T10:00:00+05:30", {}, None),
        ("shipment_id_generated", "2026-12-21T10:05:00+05:30", {}, None),
        ("carrier_selected", "2026-12-21T10:10:00+05:30", {}, None),
        ("capacity_lock_confirmed", "2026-12-21T10:15:00+05:30", {}, None),
        ("vehicle_assigned", "2026-12-21T10:20:00+05:30", {"vehicle_no": "KA01AB1234"}, None),
        ("gate_entry_recorded", "2026-12-21T10:25:00+05:30", {"gate_register_no": gate_register_no}, None),
        ("loading_completed", "2026-12-21T10:30:00+05:30", {"quantity": 25}, "load-1"),
    ]
    for idx, (code, occurred_at, attrs, occ_id) in enumerate(steps, start=1):
        if idx > up_to_step:
            break
        if idx == 4 and with_agreement:
            ag = client.post(
                f"/trips/{trip_id}/agreement",
                json={"delivery_date": "2026-12-25", "terms": "Standard freight terms"},
            )
            assert ag.status_code == 200
        body: dict = {"event_code": code, "occurred_at": occurred_at, "attributes": attrs}
        if occ_id is not None:
            body["occurrence_id"] = occ_id
        resp = client.post(f"/trips/{trip_id}/events", json=body)
        assert resp.status_code == 201, resp.text
