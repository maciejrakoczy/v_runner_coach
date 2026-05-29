"""Safe extraction and layout detection for Strava ZIP exports."""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path

from .exceptions import ImportErrorWithHint
from .models import StravaSource
from .progress import progress


class StravaZipExtractor:
    """Validates and extracts a Strava ZIP export into a temporary directory."""

    def resolve(self, zip_path: Path) -> StravaSource:
        self._validate_zip_path(zip_path)

        temp_dir = tempfile.TemporaryDirectory(prefix="strava_export_")
        extract_dir = Path(temp_dir.name)

        try:
            self._safe_extract(zip_path, extract_dir)
            activities_dir = self._find_strava_root(extract_dir)
            if activities_dir is None:
                raise ImportErrorWithHint(
                    "No activities.csv file with a matching activities directory was found in the ZIP export."
                )

            return StravaSource(
                zip_path=zip_path,
                temp_dir=temp_dir,
                extract_dir=extract_dir,
                activities_dir=activities_dir,
            )
        except Exception:
            temp_dir.cleanup()
            raise

    @staticmethod
    def _validate_zip_path(zip_path: Path) -> None:
        if not zip_path.exists():
            raise ImportErrorWithHint(f"File not found: {zip_path}")
        if not zip_path.is_file():
            raise ImportErrorWithHint(f"The specified path is not a file: {zip_path}")
        if zip_path.suffix.lower() != ".zip":
            raise ImportErrorWithHint(
                f"Expected a Strava export ZIP file, but received: {zip_path.name}"
            )

    @staticmethod
    def _safe_extract(zip_path: Path, extract_dir: Path) -> None:
        """Extract ZIP files while preventing path traversal attacks."""
        extract_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(zip_path, "r") as archive:
            members = archive.infolist()
            base_path = extract_dir.resolve()

            for index, member in enumerate(members, start=1):
                progress.show("Extracting ZIP", index, len(members))

                destination = (extract_dir / member.filename).resolve()
                if not str(destination).startswith(str(base_path)):
                    raise ImportErrorWithHint(f"Unsafe path inside ZIP: {member.filename}")

                if member.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue

                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member, "r") as source, open(destination, "wb") as target:
                    shutil.copyfileobj(source, target)

    @staticmethod
    def _find_strava_root(base_dir: Path) -> Path | None:
        """Find the directory containing activities.csv and the activities folder."""
        for csv_path in base_dir.rglob("activities.csv"):
            candidate = csv_path.parent
            if (candidate / "activities").exists():
                return candidate

        if (base_dir / "activities.csv").exists():
            return base_dir

        return None
