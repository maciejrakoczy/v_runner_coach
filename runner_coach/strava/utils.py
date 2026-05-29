"""General helper functions for parsing and formatting activity data."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from .constants import RUN_ACTIVITY_TYPES


def pace_to_string(pace_min_km: float | None) -> str | None:
    """Convert decimal min/km pace into a human-readable mm:ss string."""
    if pace_min_km is None:
        return None

    minutes = int(pace_min_km)
    seconds = round((pace_min_km - minutes) * 60)

    if seconds == 60:
        minutes += 1
        seconds = 0

    return f"{minutes}:{seconds:02d}"


def safe_float(value: Any) -> float | None:
    """Parse a float while tolerating empty values and decimal commas."""
    if value is None:
        return None

    text = str(value).strip().replace(",", ".")
    if not text:
        return None

    try:
        return float(text)
    except ValueError:
        return None


def safe_int(value: Any) -> int | None:
    number = safe_float(value)
    return round(number) if number is not None else None


def normalize_filename(value: Any) -> str | None:
    if value is None:
        return None

    text = str(value).strip()
    return Path(text).name if text else None


def parse_csv_date(value: Any) -> str | None:
    """Parse common Strava CSV date formats into ISO date strings."""
    if not value:
        return None

    text = str(value).strip()
    formats = [
        "%b %d, %Y, %I:%M:%S %p",
        "%b %d, %Y, %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y",
    ]

    for date_format in formats:
        try:
            return datetime.strptime(text, date_format).date().isoformat()
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def is_running_activity(activity: dict[str, Any]) -> bool:
    return activity.get("activity_type") in RUN_ACTIVITY_TYPES
