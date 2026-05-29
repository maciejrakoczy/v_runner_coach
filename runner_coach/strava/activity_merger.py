"""Merge detailed TCX activities with metadata from Strava activities.csv."""

from __future__ import annotations

from typing import Any

from .csv_mapper import CsvMapper
from .models import CsvSchema
from .progress import progress
from .utils import normalize_filename, parse_csv_date


class ActivityMerger:
    """Combines detailed TCX activities with metadata from activities.csv."""

    def __init__(self, csv_mapper: CsvMapper) -> None:
        self.csv_mapper = csv_mapper

    def enrich_tcx_with_csv(
        self,
        activities: list[dict[str, Any]],
        rows: list[dict[str, str]],
        schema: CsvSchema,
    ) -> list[dict[str, Any]]:
        if not schema.filename_column:
            return activities

        rows_by_filename = self._index_rows_by_filename(rows, schema.filename_column)
        enriched: list[dict[str, Any]] = []

        for index, activity in enumerate(activities, start=1):
            progress.show("Merging TCX with CSV", index, len(activities))

            item = dict(activity)
            csv_row = rows_by_filename.get(item.get("file"))
            if csv_row:
                item["csv_matched"] = True
                item["activity_type"] = csv_row.get(schema.activity_type_column) if schema.activity_type_column else None
                item["activity_name"] = csv_row.get(schema.activity_name_column) if schema.activity_name_column else None

                csv_date = parse_csv_date(csv_row.get(schema.activity_date_column)) if schema.activity_date_column else None
                if csv_date and not item.get("date"):
                    item["date"] = csv_date

            enriched.append(item)

        return enriched

    def add_csv_only_activities(
        self,
        activities: list[dict[str, Any]],
        rows: list[dict[str, str]],
        schema: CsvSchema,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if not schema.filename_column:
            return activities, []

        parsed_filenames = {activity.get("file") for activity in activities if activity.get("file")}
        csv_only: list[dict[str, Any]] = []

        for index, row in enumerate(rows, start=1):
            progress.show("Adding CSV-only activities", index, len(rows))

            filename = normalize_filename(row.get(schema.filename_column))
            if filename and filename not in parsed_filenames:
                csv_only.append(self.csv_mapper.parse_activity(row, schema))

        return activities + csv_only, csv_only

    @staticmethod
    def _index_rows_by_filename(rows: list[dict[str, str]], filename_column: str) -> dict[str, dict[str, str]]:
        indexed: dict[str, dict[str, str]] = {}

        for index, row in enumerate(rows, start=1):
            progress.show("Indexing CSV by file", index, len(rows))
            filename = normalize_filename(row.get(filename_column))
            if filename:
                indexed[filename] = row

        return indexed
