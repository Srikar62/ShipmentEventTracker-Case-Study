# Design Notes, Assumptions, and AI Log

## Assumptions & Design Decisions

1. **Trip Immutability After Close (`POST /trips/{id}/close`)**
   - Once a trip is closed, `POST /trips/{id}/events`, `POST /trips/{id}/agreement`, and repeated `POST /trips/{id}/close` calls return `409`.
   - *Why:* Closing represents operational completion; accepting late loading events or changing commercial terms after close would invalidate the finalized audit timeline.

2. **`next-event` After First `loading_completed`**
   - When events 1–6 and at least one `loading_completed` have been recorded (while the trip is still open), `GET /trips/{id}/next-event` returns `{"next": null}`, while `POST /trips/{id}/events` continues to accept additional `loading_completed` events (with new `occurrence_id`s) until the trip is closed.
   - *Why:* All seven stages of the fixed sequence are satisfied and the trip is ready to close; returning `null` avoids trapping sequential clients in an infinite `loading_completed` loop.

3. **`occurrence_id` Required on Every `loading_completed`**
   - Every `loading_completed` event (including the first one) requires a non-empty `occurrence_id`.
   - *Why:* The catalogue specifies *"May repeat: each time needs a new occurrence_id"*, and enforcing it uniformly prevents an untagged first record from colliding ambiguously with retries or repeats.

4. **`request_id` Scope and Payload Consistency**
   - `request_id` is scoped per `(trip_id, request_id)` with a database `UNIQUE` constraint.
   - If the same `request_id` is retried on the same trip with identical event data (`event_code`, `occurred_at`, `occurrence_id`, normalized `attributes`), the original `201 {event_id, recorded_at}` is returned. If sent with different event data, the API returns `409`.
   - *Why:* Trip-scoping prevents unrelated trips from colliding on simple client keys like `"req-1"`, while payload verification catches accidental key reuse.

5. **`Recorded By` Source for CSV Export**
   - Because `POST /trips/{id}/events` does not specify an auth layer or a required `recorded_by` field, the service accepts an optional `recorded_by` JSON field, falls back to the `X-Recorded-By` HTTP header, and defaults to `"system"`.
   - *Why:* Callers following the exact endpoint contract succeed without extra fields, while callers or gateways supplying user identity see it reflected in `timeline.csv`.

6. **Timestamps, Timezones, and 400 vs. 409 Status Codes**
   - All timestamps require explicit timezone information (`Z` or `±HH:MM`); naive timestamps are rejected with `400`. Internally all datetimes are normalized to UTC via a custom SQLAlchemy `UTCDateTime` type.
   - Validation/schema errors (including FastAPI/Pydantic validation errors overridden from default `422`, malformed JSON, missing required fields/attributes, and timestamps >2 minutes in the future) return `400`. Business-state conflicts (out-of-order events, duplicates, missing agreement, duplicate `gate_register_no`, timestamps earlier than the previous event, incomplete close, and fixed-sequence deactivation) return `409`.
   - All errors strictly return `{"error": "..."}` in plain English sentences with no internal codes or stack traces.

7. **Concurrency & Database Consistency**
   - SQLite runs with `PRAGMA foreign_keys = ON`, `WAL` mode, and `BEGIN IMMEDIATE` on write transactions so concurrent requests cannot race past sequence, `gate_register_no`, or `request_id` checks.

---

## Questions for the Product Owner

1. **Post-close edits:** Should `loading_completed` or `agreement` updates always be blocked once a trip is closed, or should an admin/reopen flow exist for late corrections?
2. **`request_id` scope:** Should `request_id` be unique only within a single trip `(trip_id, request_id)` or globally across all trips?
3. **`request_id` payload mismatch:** When a client reuses an existing `request_id` with different event fields, should the service return `409` (strict conflict) or blindly return the first stored response?
4. **Authentication and `Recorded By`:** Where should `Recorded By` in `timeline.csv` come from in production (JWT/API key identity, a required `recorded_by` field on `POST /events`, or a header)?
5. **`next-event` while open after step 7:** After the first `loading_completed` is recorded on an open trip, should `GET /trips/{id}/next-event` return `null` (sequence complete) or keep returning `loading_completed` until the trip is closed?
6. **Agreement mutability:** Should `POST /trips/{id}/agreement` overwrite an existing agreement while the trip is open, or lock once `capacity_lock_confirmed` has been recorded?

---

## What I Would Build Next

- **Authentication & Audit Trail:** Add API key / JWT auth so `Recorded By` is bound to an authenticated actor rather than client-supplied headers/fields.
- **PostgreSQL + Alembic Migrations:** Swap `DATABASE_URL` to PostgreSQL for multi-instance deployment and manage schema changes via Alembic.
- **Trip Listing & Filtering:** Add `GET /trips` with pagination and status/origin/destination filters, plus `GET /trips/{id}` summary endpoint showing agreement + current stage.
- **Docker & CI Pipeline:** Add a `Dockerfile` and GitHub Actions workflow running `pytest` and linting on every push.

---

## AI Usage Note

- **Tools used:** Antigravity coding assistant (Gemini) for architecture design, FastAPI/SQLAlchemy/Pydantic implementation, test authoring, and verification.
- **Two cases where an initial prompt/assumption produced a weak or wrong answer, and how they were caught and fixed:**
  1. **Initial runtime/framework assumption on Python 3.15 & FastAPI 422 validation:**
     - *What happened:* An initial scaffold assumed compiled packages like `pydantic-core` might lack Windows Python 3.15 wheels and started with Flask + raw `sqlite3`; additionally, FastAPI's out-of-the-box Pydantic validation returns HTTP `422` with structured `detail` arrays instead of Rule 10's required `400 {"error": "..."}` plain sentences.
     - *How noticed & fixed:* Verified actual PyPI wheel resolution in `.venv` (`pydantic-core-2.50.5-cp315-win_amd64.whl` and `sqlalchemy-2.1.10-cp315-win_amd64.whl` installed cleanly), refactored to a modular FastAPI + SQLAlchemy + Pydantic layout, and implemented custom `RequestValidationError` and `HTTPException` handlers in `app/exceptions.py` tested against malformed JSON and missing fields.
  2. **Idempotent retry attribute comparison & SQLite concurrent lock upgrades:**
     - *What happened:* The initial `record_event` draft compared raw `payload.attributes` against stored trimmed `attributes` (so retrying `"vehicle_no": " KA01AB1234 "` would falsely report a payload mismatch) and relied on SQLAlchemy's default `DEFERRED` transaction before reading, which risks SQLite lock-upgrade contention under concurrent threads.
     - *How noticed & fixed:* Caught both during review of Rule 6 and concurrency edge cases; added `_normalize_comparable_attributes` before comparison and `begin_write_transaction` (`BEGIN IMMEDIATE` on SQLite), then verified with a 5-thread `ThreadPoolExecutor` test in `tests/test_idempotency.py`.
