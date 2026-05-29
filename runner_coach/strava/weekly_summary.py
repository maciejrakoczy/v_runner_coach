"""Weekly aggregation for activity lists."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from .progress import progress
from .utils import pace_to_string


class WeeklySummaryBuilder:
    """Creates weekly summaries for all activities or selected activity subsets."""

    def build(self, activities: list[dict[str, Any]], label: str) -> list[dict[str, Any]]:
        weekly: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "activities": 0,
                "distance_km": 0.0,
                "duration_min": 0.0,
                "elevation_gain_m": 0.0,
                "avg_hr_values": [],
                "longest_activity_km": 0.0,
            }
        )

        for index, activity in enumerate(activities, start=1):
            progress.show(label, index, len(activities))
            self._add_activity(weekly, activity)

        return self._to_rows(weekly, label)

    @staticmethod
    def _add_activity(weekly: dict[str, dict[str, Any]], activity: dict[str, Any]) -> None:
        activity_date = activity.get("date")
        if not activity_date:
            return

        try:
            date_value = datetime.fromisoformat(activity_date)
        except ValueError:
            return

        year, week, _ = date_value.isocalendar()
        week_key = f"{year}-W{week:02d}"

        distance = activity.get("distance_km") or 0
        duration = activity.get("duration_min") or 0
        elevation = activity.get("elevation_gain_m") or 0

        weekly[week_key]["activities"] += 1
        weekly[week_key]["distance_km"] += distance
        weekly[week_key]["duration_min"] += duration
        weekly[week_key]["elevation_gain_m"] += elevation
        weekly[week_key]["longest_activity_km"] = max(weekly[week_key]["longest_activity_km"], distance)

        if activity.get("avg_hr") is not None:
            weekly[week_key]["avg_hr_values"].append(activity["avg_hr"])

    @staticmethod
    def _to_rows(weekly: dict[str, dict[str, Any]], label: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        weeks = sorted(weekly.items())

        for index, (week, data) in enumerate(weeks, start=1):
            progress.show(f"Aggregating {label}", index, len(weeks))

            avg_hr = None
            if data["avg_hr_values"]:
                avg_hr = round(sum(data["avg_hr_values"]) / len(data["avg_hr_values"]), 1)

            avg_pace = data["duration_min"] / data["distance_km"] if data["distance_km"] > 0 else None

            rows.append(
                {
                    "week": week,
                    "activities": data["activities"],
                    "distance_km": round(data["distance_km"], 2),
                    "duration_h": round(data["duration_min"] / 60, 2),
                    "elevation_gain_m": round(data["elevation_gain_m"], 0),
                    "longest_activity_km": round(data["longest_activity_km"], 2),
                    "avg_pace_min_km": round(avg_pace, 2) if avg_pace else None,
                    "avg_pace_text": pace_to_string(avg_pace),
                    "avg_hr": avg_hr,
                }
            )

        return rows
