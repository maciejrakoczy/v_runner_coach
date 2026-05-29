"""Command-line interface for the Strava importer."""

from __future__ import annotations

import sys
from pathlib import Path

from .exceptions import ImportErrorWithHint
from .importer import StravaImporter
from .models import StravaSource
from .zip_extractor import StravaZipExtractor


def print_usage() -> None:
    print()
    print("ERROR: No Strava export ZIP file was provided.")
    print()
    print("Usage:")
    print("  python strava_import.py <strava_export.zip>")
    print()
    print("Example:")
    print("  python strava_import.py ~/Downloads/strava_export.zip")
    print()


def main() -> None:
    if len(sys.argv) < 2:
        print_usage()
        sys.exit(1)

    zip_path = Path(sys.argv[1]).expanduser()
    extractor = StravaZipExtractor()
    source: StravaSource | None = None

    try:
        source = extractor.resolve(zip_path)
        importer = StravaImporter()
        importer.import_export(source)
    except ImportErrorWithHint as error:
        print()
        print(f"ERROR: {error}")
        print()
        sys.exit(1)
    finally:
        if source is not None:
            source.temp_dir.cleanup()
