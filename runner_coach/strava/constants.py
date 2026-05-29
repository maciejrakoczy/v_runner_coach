"""Constants used by the Strava importer."""

from pathlib import Path

TCX_NS = {"tcx": "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"}
RUN_ACTIVITY_TYPES = {"Run", "Trail Run", "Virtual Run", "Race"}
OUTPUT_DIR = Path("output")
