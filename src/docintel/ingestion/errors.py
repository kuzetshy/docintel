"""Ingestion errors."""


class DocumentLoadError(Exception):
    """A file could not be turned into a document."""


class OcrError(Exception):
    """Text recognition could not run or failed."""
