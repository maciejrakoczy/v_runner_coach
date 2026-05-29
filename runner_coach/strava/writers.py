"""Output file writers for Strava import artifacts."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .progress import progress


class OutputWriter:
    """Writes JSON and CSV output files produced by the importer."""

    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.output_dir.mkdir(exist_ok=True)

    def write_json(self, filename: str, data: dict[str, Any], label: str) -> None:
        path = self.output_dir / filename
        progress.show(label, 0, 1)

        with open(path, "w", encoding="utf-8") as json_file:
            json.dump(data, json_file, ensure_ascii=False, indent=2)

        progress.show(label, 1, 1)

    def write_weekly_csv(self, filename: str, rows: list[dict[str, Any]]) -> None:
        path = self.output_dir / filename
        fieldnames = [
            "week",
            "activities",
            "distance_km",
            "duration_h",
            "elevation_gain_m",
            "longest_activity_km",
            "avg_pace_min_km",
            "avg_pace_text",
            "avg_hr",
        ]

        progress.show(f"Writing {filename}", 0, 1)

        with open(path, "w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        progress.show(f"Writing {filename}", 1, 1)
