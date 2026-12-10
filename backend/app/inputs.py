"""Reading SQL and mapping inputs from an upload or a text field (ported from the Flask app)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import UploadFile

from sqlanon import DecodeError, Mapping, MappingError, decode_sql_bytes

from .errors import ApiError

ALLOWED_EXTENSIONS = (".sql", ".txt")
MAPPING_EXTENSIONS = (".json",)


@dataclass
class SqlInput:
    text: str
    encoding: str  # human-readable, shown in the UI
    codec: str | None  # Python codec of an uploaded file; None for pasted text


def _has_file(upload: UploadFile | None) -> bool:
    return upload is not None and bool(upload.filename)


def read_sql(text: str | None, upload: UploadFile | None, empty_message: str) -> SqlInput:
    if _has_file(upload):
        assert upload is not None and upload.filename
        if not upload.filename.lower().endswith(ALLOWED_EXTENSIONS):
            raise ApiError(400, "bad_file_type", "Please upload a .sql or .txt file.")
        try:
            decoded = decode_sql_bytes(upload.file.read())
        except DecodeError as exc:
            raise ApiError(400, "bad_encoding", str(exc)) from None
        src = SqlInput(decoded.text, decoded.encoding, decoded.codec)
    else:
        # Browsers submit textarea content with CRLF line breaks: normalize them.
        src = SqlInput((text or "").replace("\r\n", "\n"), "pasted text", None)
    if not src.text.strip():
        raise ApiError(400, "empty_input", empty_message)
    return src


def read_mapping(
    job_id: str | None,
    upload: UploadFile | None,
    *,
    from_job: Callable[[str], Mapping],
    required: bool,
) -> Mapping | None:
    """The mapping from an uploaded JSON file, else from one of the user's jobs."""
    if _has_file(upload):
        assert upload is not None and upload.filename
        if not upload.filename.lower().endswith(MAPPING_EXTENSIONS):
            raise ApiError(400, "bad_file_type", "The mapping must be a .json file produced by this tool.")
        try:
            return Mapping.from_json(upload.file.read())
        except MappingError as exc:
            raise ApiError(400, "invalid_mapping", f"Invalid mapping file: {exc}") from None
    if job_id:
        return from_job(job_id)
    if required:
        raise ApiError(400, "mapping_required", "Choose one of your jobs or upload a mapping JSON file.")
    return None
