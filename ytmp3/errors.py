"""Gemeinsame Ausnahmen mit verständlichen (deutschen) Meldungen."""
from __future__ import annotations


class AppError(Exception):
    """Fehler mit einer für Benutzer verständlichen Meldung."""

    def __init__(self, message: str, detail: str | None = None):
        super().__init__(message)
        self.message = message
        self.detail = detail or ""


class Cancelled(Exception):
    """Der Auftrag wurde vom Benutzer abgebrochen."""
