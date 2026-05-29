"""Custom exceptions for Strava import."""


class ImportErrorWithHint(Exception):
    """Raised when the Strava export cannot be imported cleanly."""
