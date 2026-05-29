"""Data models used by the Strava import pipeline."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class StravaSource:
    """Resolved source created from the supplied Strava export ZIP file."""

    zip_path: Path
    temp_dir: tempfile.TemporaryDirectory[str]
    extract_dir: Path
    activities_dir: Path


@dataclass
class CsvSchema:
    """Column mapping detected from activities.csv."""

    columns: list[str]
    activity_type_column: str | None
    activity_date_column: str | None
    activity_name_column: str | None
    filename_column: str | None
    distance_column: str | None
    elapsed_time_column: str | None
    elevation_column: str | None
    average_hr_column: str | None
    max_hr_column: str | None

    def detected_columns(self) -> dict[str, str | None]:
        return {
            "activity_type_column": self.activity_type_column,
            "activity_date_column": self.activity_date_column,
            "activity_name_column": self.activity_name_column,
            "filename_column": self.filename_column,
            "distance_column": self.distance_column,
            "elapsed_time_column": self.elapsed_time_column,
            "elevation_column": self.elevation_column,
            "average_hr_column": self.average_hr_column,
            "max_hr_column": self.max_hr_column,
        }