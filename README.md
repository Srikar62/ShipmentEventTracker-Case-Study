# Shipment Event Tracker

A small FastAPI + SQLite HTTP service (JSON + CSV) that tracks freight trip events in a fixed seven-step order and enforces business, timing, attribute, agreement, and idempotency rules.

## Run Locally in Under 5 Minutes

### Prerequisites
- Python 3.11+ (tested on Python 3.15.2)

### 1. Create & Activate Virtual Environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Start the Service
```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On startup, the service automatically creates `shipment_tracker.db` (override via `DATABASE_URL`) and seeds the 7-event catalogue.
Interactive Swagger UI is available at `http://127.0.0.1:8000/docs`.

## Event Catalogue (Fixed Order)

| # | Code | Name | Notes |
|---|---|---|---|
| 1 | `demand_entry_recorded` | Demand Entry Recorded | — |
| 2 | `shipment_id_generated` | Shipment ID Generated | — |
| 3 | `carrier_selected` | Carrier Selected | — |
| 4 | `capacity_lock_confirmed` | Capacity Lock Confirmed | Needs the trip agreement first |
| 5 | `vehicle_assigned` | Vehicle Assigned | Attribute `vehicle_no` required |
| 6 | `gate_entry_recorded` | Gate Entry Recorded | Attribute `gate_register_no` required, unique across all trips |
| 7 | `loading_completed` | Loading Completed | Attribute `quantity > 0`; may repeat with a new `occurrence_id` each time |

## API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/trips` | Create a trip (`{origin, destination, planned_start?, planned_end?}`) -> `201 {trip_id, status: "open"}` |
| `POST` | `/trips/{id}/agreement` | Record/update trip agreement (`{delivery_date, terms}`) -> `200` |
| `POST` | `/trips/{id}/events` | Record an event (`{event_code, occurred_at, attributes?, occurrence_id?, request_id?}`) -> `201 {event_id, recorded_at}` |
| `GET` | `/trips/{id}/events` | List recorded events with UTC `occurred_at` and `recorded_at` |
| `GET` | `/trips/{id}/next-event` | Return `{next: {code, name}}` or `{next: null}` |
| `GET` | `/trips/{id}/timeline.csv` | Download CSV (`#, Event, Occurred At, Recorded At, Recorded By`) in 12-hour IST |
| `POST` | `/trips/{id}/close` | Close trip (`200`), or `409` listing missing events |
| `GET` | `/catalogue` | List all catalogue events |
| `PUT` | `/catalogue/{code}` | Edit `{name?, active?}` (fixed-sequence deactivation returns `409`) |

### Quick `curl` Walkthrough

```bash
# 1. Create a trip
curl -s -X POST http://127.0.0.1:8000/trips \
  -H "Content-Type: application/json" \
  -d '{"origin":"Bengaluru","destination":"Hyderabad"}'

# 2. Record the first event
curl -s -X POST http://127.0.0.1:8000/trips/1/events \
  -H "Content-Type: application/json" \
  -H "X-Recorded-By: dispatcher.a" \
  -d '{"event_code":"demand_entry_recorded","occurred_at":"2026-12-21T10:00:00+05:30","request_id":"r-1001"}'

# 3. Check next expected event
curl -s http://127.0.0.1:8000/trips/1/next-event

# 4. Download IST CSV timeline
curl -s http://127.0.0.1:8000/trips/1/timeline.csv
```

## Running Tests

```bash
pytest -v
```

### What the Tests Cover (33 Tests)
- **`tests/test_trips.py`**: Trip creation, planned window validation, malformed JSON `400` handling, agreement creation/update, incomplete trip closure listing missing events (`409`), completed trip closure (`200`), and post-close write locks.
- **`tests/test_events.py`**: Full 7-step progression and `next-event` tracking, single/multi-step order skips (`409`), duplicate non-repeatable events (`409`), missing/naive timestamps (`400`), exact 2-minute future clock skew boundary (`201` at +2m, `400` at +3m), monotonic `occurred_at` (equal allowed, earlier `409`), agreement prerequisite for `capacity_lock_confirmed`, required `vehicle_no` / globally unique `gate_register_no` / positive `quantity`, repeating `loading_completed` with unique `occurrence_id`, and UTC `Z` response formatting.
- **`tests/test_idempotency.py`**: Repeated `request_id` returning original `{event_id, recorded_at}` without duplicating rows (including on unique-constrained events), mismatched payload rejection (`409`), trip-scoped `request_id` isolation, and 5-thread concurrent duplicate submission test.
- **`tests/test_catalogue.py`**: Catalogue listing, renaming reflected in `next-event`, blocking deactivation of fixed-sequence events (`409`), invalid payloads (`400`/`404`), and blocking recording of deactivated events (`409`).
- **`tests/test_csv.py`**: CSV header/columns (`#, Event, Occurred At, Recorded At, Recorded By`), UTC-to-IST 12-hour `AM/PM` formatting (`21 Dec 2026, 04:56 PM IST`), and `Recorded By` precedence (`recorded_by` body -> `X-Recorded-By` header -> `system`).
