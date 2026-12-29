from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
CLOCK_SKEW_SECONDS = 120


def utc_now() -> datetime:
    """Return the current UTC time rounded to whole seconds."""
    return datetime.now(timezone.utc).replace(microsecond=0)


def format_utc(dt: datetime) -> str:
    """Format a datetime in UTC ISO-8601 format with a trailing Z."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if utc_dt.microsecond:
        return utc_dt.isoformat().replace("+00:00", "Z")
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_timestamp(value: object, field_name: str = "occurred_at") -> datetime:
    """Parse an ISO-8601 timestamp with an explicit timezone offset or Z."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a valid ISO-8601 timestamp.")

    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    if "T" not in raw and "t" not in raw and " " not in raw:
        raise ValueError(
            f"{field_name} must include a time and timezone, for example 2026-12-21T10:30:00+05:30."
        )

    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(
            f"{field_name} must be a valid ISO-8601 timestamp, for example 2026-12-21T10:30:00+05:30."
        ) from exc

    if parsed.tzinfo is None:
        raise ValueError(
            f"{field_name} must include a timezone offset or Z, for example 2026-12-21T10:30:00+05:30."
        )

    return parsed.astimezone(timezone.utc)


def parse_optional_date_or_timestamp(value: object, field_name: str) -> datetime:
    """Parse either a YYYY-MM-DD date or a timezone-aware ISO timestamp into UTC."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a valid date or ISO-8601 timestamp.")

    raw = value.strip()
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        try:
            parsed_date = datetime.strptime(raw, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError(f"{field_name} must be a valid YYYY-MM-DD date.") from exc
        return parsed_date.replace(tzinfo=timezone.utc)

    return parse_iso_timestamp(raw, field_name)


def format_ist_csv(dt: datetime) -> str:
    """Format a UTC datetime in 12-hour IST format (e.g. 21 Dec 2026, 04:56 PM IST)."""
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    ist_dt = utc_dt.astimezone(IST)
    return ist_dt.strftime("%d %b %Y, %I:%M %p IST")


def is_within_future_skew(occurred_at: datetime, now_utc: datetime) -> bool:
    """Return True if occurred_at does not exceed now_utc by more than 2 minutes."""
    occ_utc = (
        occurred_at.replace(tzinfo=timezone.utc)
        if occurred_at.tzinfo is None
        else occurred_at.astimezone(timezone.utc)
    )
    ref_utc = (
        now_utc.replace(tzinfo=timezone.utc)
        if now_utc.tzinfo is None
        else now_utc.astimezone(timezone.utc)
    )
    return occ_utc <= ref_utc + timedelta(seconds=CLOCK_SKEW_SECONDS)
