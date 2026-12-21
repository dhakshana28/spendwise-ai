"""Date and time parsing/normalization utilities for SpendWise AI."""

from __future__ import annotations

from datetime import UTC, date, datetime

COMMON_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d %b %y",
    "%Y/%m/%d",
    "%m/%d/%Y",
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def today_iso() -> str:
    """Return today's date in YYYY-MM-DD."""
    return date.today().isoformat()


def parse_date_flexible(raw: str | date | datetime) -> date:
    """Parse common Indian and ISO date strings into a date object."""
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    if not text:
        raise ValueError("Empty date string")
    # Handle ISO strings with time suffix
    if "T" in text:
        text_date = text.split("T", 1)[0]
        try:
            return date.fromisoformat(text_date)
        except ValueError:
            pass
    cleaned = " ".join(text.replace(",", " ").split())
    for fmt in COMMON_DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {raw!r}")


def add_months(start: date, months: int) -> date:
    """Add calendar months safely, clamping day to month end."""
    import calendar

    total_months = (start.year * 12 + (start.month - 1)) + months
    year = total_months // 12
    month = total_months % 12 + 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, max_day))


def month_key(dt: date | str) -> str:
    """Return YYYY-MM bucket key."""
    d = parse_date_flexible(dt) if isinstance(dt, str) else dt
    return f"{d.year:04d}-{d.month:02d}"
