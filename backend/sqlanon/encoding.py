"""Input decoding: BOM detection, then UTF-8, then cp1252."""

from __future__ import annotations

import codecs
from dataclasses import dataclass


@dataclass(frozen=True)
class DecodedText:
    text: str
    encoding: str  # human-readable, e.g. "UTF-16 LE (BOM)"
    codec: str  # Python codec name usable to re-encode


_BOMS = (
    (codecs.BOM_UTF8, "utf-8-sig", "UTF-8 (BOM)"),
    (codecs.BOM_UTF16_LE, "utf-16-le", "UTF-16 LE (BOM)"),
    (codecs.BOM_UTF16_BE, "utf-16-be", "UTF-16 BE (BOM)"),
)


class DecodeError(ValueError):
    pass


def decode_sql_bytes(data: bytes) -> DecodedText:
    """Decode an uploaded script. SSMS often saves UTF-16 LE with a BOM."""
    for bom, codec, label in _BOMS:
        if data.startswith(bom):
            try:
                return DecodedText(data[len(bom):].decode(codec.replace("-sig", "")), label, codec)
            except UnicodeDecodeError as exc:
                raise DecodeError(f"The file starts with a {label} marker but is not valid {label}.") from exc
    try:
        return DecodedText(data.decode("utf-8"), "UTF-8", "utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return DecodedText(data.decode("cp1252"), "Windows-1252", "cp1252")
    except UnicodeDecodeError:
        return DecodedText(data.decode("latin-1"), "ISO-8859-1", "latin-1")
