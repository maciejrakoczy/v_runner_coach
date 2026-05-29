"""Console progress reporting utilities."""

from __future__ import annotations


class ProgressReporter:
    """Small console progress helper used by long-running import steps."""

    def __init__(self, width: int = 40) -> None:
        self.width = width

    def show(self, label: str, current: int, total: int) -> None:
        percent = current / total if total else 1
        filled = int(self.width * percent)
        bar = "#" * filled + "-" * (self.width - filled)

        print(
            f"\r{label:<38} [{bar}] {current}/{total} ({percent * 100:5.1f}%)",
            end="",
            flush=True,
        )

        if current >= total:
            print()


progress = ProgressReporter()
