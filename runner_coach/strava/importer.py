"""Main workflow orchestration for Strava export imports."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from .activity_merger import ActivityMerger
from .constants import OUTPUT_DIR
from .csv_mapper import CsvMapper
from .exceptions import ImportErrorWithHint
from .models import CsvSchema, StravaSource
from .progress import progress
from .tcx_parser import TcxParser
from .utils import is_running_activity, normalize_filename, pace_to_string, parse_csv_date
from .weekly_summary import WeeklySummaryBuilder
from .writers import OutputWriter


class StravaImporter:
    """Coordinates the complete Strava import workflow."""

    def __init__(self, output_dir: Path = OUTPUT_DIR) -> None:
        self.csv_mapper = CsvMapper()
        self.tcx_parser = TcxParser()
        self.merger = ActivityMerger(self.csv_mapper)
        self.weekly_builder = WeeklySummaryBuilder()
        self.output_writer = OutputWriter(output_dir)

    def import_export(self, source: StravaSource) -> None:
        activities_dir = source.activities_dir
        activities_csv_path = activities_dir / "activities.csv"
        activities_files_dir = activities_dir / "activities"

        self._validate_export_layout(activities_dir, activities_files_dir)
        self._print_header(source, activities_dir, activities_files_dir, activities_csv_path)

        all_gz_files = sorted(activities_files_dir.glob("*.gz"))
        tcx_files = sorted(activities_files_dir.glob("*.tcx.gz"))
        fit_files = sorted(activities_files_dir.glob("*.fit.gz"))

        self._print_file_counts(all_gz_files, tcx_files, fit_files)

        rows = self.csv_mapper.load_rows(activities_csv_path)
        schema = self.csv_mapper.detect_schema(rows)
        csv_diagnostics = self.csv_mapper.build_diagnostics(rows, schema)

        tcx_activities, errors = self._parse_tcx_files(tcx_files)
        enriched_activities = self.merger.enrich_tcx_with_csv(tcx_activities, rows, schema)
        all_activities, csv_only = self.merger.add_csv_only_activities(enriched_activities, rows, schema)

        running_activities = [activity for activity in all_activities if is_running_activity(activity)]
        weekly_running = self.weekly_builder.build(running_activities, "Building running weeks")
        weekly_all = self.weekly_builder.build(all_activities, "Building all weeks")

        source_counts = self._count_by_source(all_activities)
        missing_files_report = self._create_missing_files_report(rows, schema, all_gz_files)

        diagnostics = self._build_diagnostics(
            source=source,
            csv_diagnostics=csv_diagnostics,
            all_gz_files=all_gz_files,
            tcx_files=tcx_files,
            fit_files=fit_files,
            source_counts=source_counts,
            csv_only=csv_only,
            all_activities=all_activities,
            running_activities=running_activities,
            errors=errors,
            missing_files_report=missing_files_report,
        )

        result = self._build_runner_summary(
            source=source,
            rows=rows,
            all_gz_files=all_gz_files,
            tcx_files=tcx_files,
            fit_files=fit_files,
            source_counts=source_counts,
            csv_only=csv_only,
            all_activities=all_activities,
            running_activities=running_activities,
            weekly_running=weekly_running,
            weekly_all=weekly_all,
            errors=errors,
        )

        self.output_writer.write_json("runner_summary.json", result, "Writing runner_summary.json")
        self.output_writer.write_weekly_csv("weekly_running_summary.csv", weekly_running)
        self.output_writer.write_weekly_csv("weekly_all_activities_summary.csv", weekly_all)
        self.output_writer.write_json("strava_diagnostics.json", diagnostics, "Writing diagnostics")

        self._print_summary(source_counts, csv_only, all_activities, running_activities, errors)

    @staticmethod
    def _validate_export_layout(activities_dir: Path, activities_files_dir: Path) -> None:
        if not activities_dir.exists():
            raise ImportErrorWithHint(f"Data directory not found: {activities_dir}")
        if not activities_files_dir.exists():
            raise ImportErrorWithHint(f"Activities directory not found: {activities_files_dir}")

    @staticmethod
    def _print_header(source: StravaSource, activities_dir: Path, activities_files_dir: Path, csv_path: Path) -> None:
        print("Strava data import")
        print("==================")
        print(f"Input ZIP:           {source.zip_path}")
        print(f"Resolved data dir:   {activities_dir}")
        print(f"Activities dir:      {activities_files_dir}")
        print(f"Activities CSV:      {csv_path}")
        print(f"Output directory:    {OUTPUT_DIR}")
        print()

    @staticmethod
    def _print_file_counts(all_gz_files: list[Path], tcx_files: list[Path], fit_files: list[Path]) -> None:
        print(f"Found .gz files:     {len(all_gz_files)}")
        print(f"Found TCX.GZ files:  {len(tcx_files)}")
        print(f"Found FIT.GZ files:  {len(fit_files)}")
        print()
        print("Processing steps")
        print("================")

    def _parse_tcx_files(self, tcx_files: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        activities: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []

        for index, file_path in enumerate(tcx_files, start=1):
            progress.show("Parsing TCX", index, len(tcx_files))
            try:
                activities.append(self.tcx_parser.parse(file_path))
            except Exception as error:  # Keep import resilient: one bad file should not stop the export.
                errors.append({"file": file_path.name, "error": str(error)})

        return activities, errors

    @staticmethod
    def _count_by_source(activities: list[dict[str, Any]]) -> dict[str, int]:
        counter: Counter[str] = Counter()
        for index, activity in enumerate(activities, start=1):
            progress.show("Counting data sources", index, len(activities))
            counter[activity.get("source") or "unknown"] += 1
        return dict(counter)

    @staticmethod
    def _create_missing_files_report(
        rows: list[dict[str, str]],
        schema: CsvSchema,
        available_files: list[Path],
    ) -> dict[str, Any]:
        if not schema.filename_column:
            return {
                "enabled": False,
                "reason": "No filename column was detected in activities.csv.",
                "missing_count": None,
                "missing_sample": [],
            }

        existing_names = {file.name for file in available_files}
        missing: list[dict[str, Any]] = []

        for index, row in enumerate(rows, start=1):
            progress.show("Building missing file report", index, len(rows))

            filename = normalize_filename(row.get(schema.filename_column))
            if filename and filename not in existing_names:
                missing.append(
                    {
                        "filename": filename,
                        "activity_type": row.get(schema.activity_type_column) if schema.activity_type_column else None,
                        "activity_name": row.get(schema.activity_name_column) if schema.activity_name_column else None,
                        "date": parse_csv_date(row.get(schema.activity_date_column)) if schema.activity_date_column else None,
                    }
                )

        return {"enabled": True, "missing_count": len(missing), "missing_sample": missing[:50]}

    @staticmethod
    def _activity_totals(activities: list[dict[str, Any]]) -> dict[str, Any]:
        total_distance_km = 0.0
        total_duration_min = 0.0

        for index, activity in enumerate(activities, start=1):
            progress.show("Calculating totals", index, len(activities))
            total_distance_km += activity.get("distance_km") or 0
            total_duration_min += activity.get("duration_min") or 0

        avg_pace = total_duration_min / total_distance_km if total_distance_km > 0 else None

        return {
            "total_distance_km": round(total_distance_km, 2),
            "total_duration_h": round(total_duration_min / 60, 2),
            "avg_distance_per_activity_km": round(total_distance_km / len(activities), 2) if activities else 0,
            "avg_duration_per_activity_min": round(total_duration_min / len(activities), 1) if activities else 0,
            "avg_pace_min_km": round(avg_pace, 2) if avg_pace else None,
            "avg_pace_text": pace_to_string(avg_pace),
        }

    def _build_diagnostics(
        self,
        source: StravaSource,
        csv_diagnostics: dict[str, Any],
        all_gz_files: list[Path],
        tcx_files: list[Path],
        fit_files: list[Path],
        source_counts: dict[str, int],
        csv_only: list[dict[str, Any]],
        all_activities: list[dict[str, Any]],
        running_activities: list[dict[str, Any]],
        errors: list[dict[str, str]],
        missing_files_report: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "source": str(source.zip_path),
            "resolved_activities_dir": str(source.activities_dir),
            "input_mode": "zip",
            "activities_csv_found": (source.activities_dir / "activities.csv").exists(),
            "activities_csv": csv_diagnostics,
            "all_gz_files_count": len(all_gz_files),
            "tcx_files_count": len(tcx_files),
            "fit_files_count": len(fit_files),
            "parsed_tcx_files_count": source_counts.get("tcx", 0),
            "csv_only_activities_count": len(csv_only),
            "parsed_activities_total": len(all_activities),
            "running_activities_count": len(running_activities),
            "errors_count": len(errors),
            "errors_sample": errors[:20],
            "missing_files_report": missing_files_report,
            "csv_only_sample": csv_only[:20],
            "distance_policy": {
                "csv_distance": "always_treated_as_meters_and_converted_to_km",
                "tcx_distance": "DistanceMeters_converted_to_km",
            },
        }

    def _build_runner_summary(
        self,
        source: StravaSource,
        rows: list[dict[str, str]],
        all_gz_files: list[Path],
        tcx_files: list[Path],
        fit_files: list[Path],
        source_counts: dict[str, int],
        csv_only: list[dict[str, Any]],
        all_activities: list[dict[str, Any]],
        running_activities: list[dict[str, Any]],
        weekly_running: list[dict[str, Any]],
        weekly_all: list[dict[str, Any]],
        errors: list[dict[str, str]],
    ) -> dict[str, Any]:
        return {
            "source": str(source.zip_path),
            "resolved_activities_dir": str(source.activities_dir),
            "input_mode": "zip",
            "activities_csv_found": (source.activities_dir / "activities.csv").exists(),
            "activities_csv_rows": len(rows),
            "all_gz_files_count": len(all_gz_files),
            "tcx_files_count": len(tcx_files),
            "fit_files_count": len(fit_files),
            "parsed_files_count": len(all_activities),
            "parsed_tcx_files_count": source_counts.get("tcx", 0),
            "csv_only_activities_count": len(csv_only),
            "running_activities_count": len(running_activities),
            "errors_count": len(errors),
            "distance_policy": {
                "csv_distance": "meters_converted_to_kilometers",
                "tcx_distance": "meters_converted_to_kilometers",
            },
            "summary": {
                "all_activities": self._activity_totals(all_activities),
                "running_only": self._activity_totals(running_activities),
            },
            "weekly_summary": weekly_running,
            "weekly_running_summary": weekly_running,
            "weekly_all_activities_summary": weekly_all,
            "activities": all_activities,
            "errors": errors,
        }

    @staticmethod
    def _print_summary(
        source_counts: dict[str, int],
        csv_only: list[dict[str, Any]],
        all_activities: list[dict[str, Any]],
        running_activities: list[dict[str, Any]],
        errors: list[dict[str, str]],
    ) -> None:
        running_totals = StravaImporter._activity_totals(running_activities)
        all_totals = StravaImporter._activity_totals(all_activities)

        print()
        print("Done.")
        print(f"Activities from TCX:           {source_counts.get('tcx', 0)}")
        print(f"Activities added from CSV:     {len(csv_only)}")
        print(f"Total activities:              {len(all_activities)}")
        print(f"Running activities:            {len(running_activities)}")
        print(f"TCX errors:                    {len(errors)}")
        print(f"Total distance, all:           {all_totals['total_distance_km']} km")
        print(f"Total distance, running:       {running_totals['total_distance_km']} km")
        print(f"Average running pace:          {running_totals['avg_pace_text']}/km")
        print()
        print("Written files:")
        print("- output/runner_summary.json")
        print("- output/weekly_running_summary.csv")
        print("- output/weekly_all_activities_summary.csv")
        print("- output/strava_diagnostics.json")

        if errors:
            print()
            print("First TCX errors:")
            for error in errors[:10]:
                print(f"- {error['file']}: {error['error']}")
