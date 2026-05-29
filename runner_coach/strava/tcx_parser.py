"""TCX.GZ parsing for Strava exports."""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

from .constants import TCX_NS
from .utils import pace_to_string, safe_float, safe_int


class TcxParser:
    """Parses TCX.GZ activity files exported by Strava."""

    def parse(self, path: Path) -> dict[str, Any]:
        with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as gz_file:
            content = gz_file.read()

        xml_start = content.find("<?xml")
        if xml_start > 0:
            content = content[xml_start:]

        root = ET.fromstring(content)
        laps = root.findall(".//tcx:Lap", TCX_NS)
        trackpoints = root.findall(".//tcx:Trackpoint", TCX_NS)

        total_distance_m, total_time_s = self._read_lap_totals(laps)
        first_time, heart_rates, altitudes = self._read_trackpoints(trackpoints)

        elevation_gain_m = self._calculate_elevation_gain(altitudes)
        distance_km = total_distance_m / 1000 if total_distance_m else 0
        duration_min = total_time_s / 60 if total_time_s else 0
        pace_min_km = duration_min / distance_km if distance_km > 0 else None

        return {
            "file": path.name,
            "date": self._parse_tcx_date(first_time),
            "activity_type": None,
            "activity_name": None,
            "distance_km": round(distance_km, 2),
            "distance_source_unit": "tcx_distance_meters",
            "duration_min": round(duration_min, 1),
            "duration_source_unit": "tcx_seconds",
            "pace_min_km": round(pace_min_km, 2) if pace_min_km else None,
            "pace_text": pace_to_string(pace_min_km),
            "avg_hr": round(sum(heart_rates) / len(heart_rates), 1) if heart_rates else None,
            "max_hr": max(heart_rates) if heart_rates else None,
            "elevation_gain_m": round(elevation_gain_m, 0),
            "trackpoints": len(trackpoints),
            "source": "tcx",
            "details_available": True,
            "csv_matched": False,
        }

    @staticmethod
    def _read_lap_totals(laps: list[ET.Element]) -> tuple[float, float]:
        total_distance_m = 0.0
        total_time_s = 0.0

        for lap in laps:
            distance_node = lap.find("tcx:DistanceMeters", TCX_NS)
            time_node = lap.find("tcx:TotalTimeSeconds", TCX_NS)

            distance_value = safe_float(distance_node.text if distance_node is not None else None)
            time_value = safe_float(time_node.text if time_node is not None else None)

            if distance_value is not None:
                total_distance_m += distance_value
            if time_value is not None:
                total_time_s += time_value

        return total_distance_m, total_time_s

    @staticmethod
    def _read_trackpoints(trackpoints: list[ET.Element]) -> tuple[str | None, list[int], list[float]]:
        first_time: str | None = None
        heart_rates: list[int] = []
        altitudes: list[float] = []

        for trackpoint in trackpoints:
            time_node = trackpoint.find("tcx:Time", TCX_NS)
            hr_node = trackpoint.find(".//tcx:HeartRateBpm/tcx:Value", TCX_NS)
            altitude_node = trackpoint.find("tcx:AltitudeMeters", TCX_NS)

            if first_time is None and time_node is not None and time_node.text:
                first_time = time_node.text

            heart_rate = safe_int(hr_node.text if hr_node is not None else None)
            if heart_rate is not None:
                heart_rates.append(heart_rate)

            altitude = safe_float(altitude_node.text if altitude_node is not None else None)
            if altitude is not None:
                altitudes.append(altitude)

        return first_time, heart_rates, altitudes

    @staticmethod
    def _calculate_elevation_gain(altitudes: list[float]) -> float:
        elevation_gain = 0.0
        for previous, current in zip(altitudes, altitudes[1:]):
            diff = current - previous
            if diff > 0:
                elevation_gain += diff
        return elevation_gain

    @staticmethod
    def _parse_tcx_date(value: str | None) -> str | None:
        if not value:
            return None

        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            return None
