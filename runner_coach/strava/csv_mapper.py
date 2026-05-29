"""CSV loading, schema detection, diagnostics and CSV-only activity parsing."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from .models import CsvSchema
from .progress import progress
from .utils import normalize_filename, pace_to_string, parse_csv_date, safe_float


class CsvMapper:
    """Loads activities.csv and converts rows into normalized activity dictionaries."""

    def load_rows(self, path: Path) -> list[dict[str, str]]:
        if not path.exists():
            progress.show("Loading CSV", 1, 1)
            return []

        with open(path, newline="", encoding="utf-8", errors="ignore") as csv_file:
            rows = list(csv.DictReader(csv_file))

        progress.show("Loading CSV", 1, 1)
        return rows

    def detect_schema(self, rows: list[dict[str, str]]) -> CsvSchema:
        if not rows:
            return CsvSchema([], None, None, None, None, None, None, None, None, None)

        columns = list(rows[0].keys())
        return CsvSchema(
            columns=columns,
            activity_type_column=self._detect_column(columns, ["Activity Type", "Type", "Sport", "Workout Type"]),
            activity_date_column=self._detect_column(columns, ["Activity Date", "Date", "Start Date", "Begin Timestamp"]),
            activity_name_column=self._detect_column(columns, ["Activity Name", "Name", "Title"]),
            filename_column=self._detect_column(columns, ["Filename", "File Name", "Activity Filename"]),
            distance_column=self._detect_column(columns, ["Distance", "Distance.1", "Distance (m)", "Distance (meters)"]),
            elapsed_time_column=self._detect_column(columns, ["Elapsed Time", "Moving Time", "Time"]),
            elevation_column=self._detect_column(columns, ["Elevation Gain", "Elevation", "Total Elevation Gain"]),
            average_hr_column=self._detect_column(columns, ["Average Heart Rate", "Avg HR", "Average HR"]),
            max_hr_column=self._detect_column(columns, ["Max Heart Rate", "Maximum Heart Rate", "Max HR"]),
        )

    def build_diagnostics(self, rows: list[dict[str, str]], schema: CsvSchema) -> dict[str, Any]:
        type_counter: Counter[str] = Counter()
        filenames: list[str] = []

        for index, row in enumerate(rows, start=1):
            progress.show("Building CSV diagnostics", index, len(rows))

            if schema.activity_type_column:
                activity_type = row.get(schema.activity_type_column, "").strip()
                if activity_type:
                    type_counter[activity_type] += 1

            if schema.filename_column:
                filename = normalize_filename(row.get(schema.filename_column))
                if filename:
                    filenames.append(filename)

        return {
            "rows_count": len(rows),
            "columns": schema.columns,
            "detected_columns": schema.detected_columns(),
            "activity_types": dict(type_counter.most_common()),
            "csv_filenames_count": len(filenames),
            "csv_filenames_sample": filenames[:20],
        }

    def parse_activity(self, row: dict[str, str], schema: CsvSchema) -> dict[str, Any]:
        filename = normalize_filename(row.get(schema.filename_column)) if schema.filename_column else None
        activity_date = parse_csv_date(row.get(schema.activity_date_column)) if schema.activity_date_column else None

        distance_raw_m = safe_float(row.get(schema.distance_column)) if schema.distance_column else None
        elapsed_raw_s = safe_float(row.get(schema.elapsed_time_column)) if schema.elapsed_time_column else None
        elevation_raw_m = safe_float(row.get(schema.elevation_column)) if schema.elevation_column else None
        avg_hr_raw = safe_float(row.get(schema.average_hr_column)) if schema.average_hr_column else None
        max_hr_raw = safe_float(row.get(schema.max_hr_column)) if schema.max_hr_column else None

        # Strava activities.csv stores distance in meters in the official export.
        distance_km = distance_raw_m / 1000 if distance_raw_m is not None else 0
        duration_min = elapsed_raw_s / 60 if elapsed_raw_s is not None else 0
        pace_min_km = duration_min / distance_km if distance_km > 0 else None

        return {
            "file": filename,
            "date": activity_date,
            "activity_type": row.get(schema.activity_type_column) if schema.activity_type_column else None,
            "activity_name": row.get(schema.activity_name_column) if schema.activity_name_column else None,
            "distance_km": round(distance_km, 2),
            "distance_source_unit": "csv_meters",
            "duration_min": round(duration_min, 1),
            "duration_source_unit": "csv_seconds",
            "pace_min_km": round(pace_min_km, 2) if pace_min_km else None,
            "pace_text": pace_to_string(pace_min_km),
            "avg_hr": round(avg_hr_raw, 1) if avg_hr_raw is not None else None,
            "max_hr": round(max_hr_raw) if max_hr_raw is not None else None,
            "elevation_gain_m": round(elevation_raw_m, 0) if elevation_raw_m is not None else None,
            "trackpoints": 0,
            "source": "csv",
            "details_available": False,
            "csv_matched": True,
        }

    @staticmethod
    def _detect_column(columns: Iterable[str], candidates: list[str]) -> str | None:
        normalized = {column.lower().strip(): column for column in columns}

        for candidate in candidates:
            match = normalized.get(candidate.lower().strip())
            if match:
                return match

        for column in columns:
            column_lower = column.lower().strip()
            for candidate in candidates:
                if candidate.lower().strip() in column_lower:
                    return column

        return None
