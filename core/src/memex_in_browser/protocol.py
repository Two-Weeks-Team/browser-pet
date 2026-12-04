"""Frames shared by the core socket and Chrome native messaging.

A frame is a 4-byte unsigned little-endian length followed by that many bytes of UTF-8 JSON.
The relay forwards native messaging bytes unchanged, so both sides use the same format.
"""

from __future__ import annotations

import asyncio
import json
import struct

PROTOCOL = 1
MAX_TO_EXTENSION = 1_000_000  # Chrome: host -> extension limit is 1 MB
MAX_FROM_EXTENSION = 64 * 1024 * 1024  # Chrome: extension -> host limit is 64 MiB
_HEADER = struct.Struct("<I")


class FrameTooLarge(ValueError):
    """A frame is longer than the limit for its direction."""


def encode(msg: dict, limit: int = MAX_TO_EXTENSION) -> bytes:
    body = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    if len(body) > limit:
        raise FrameTooLarge(f"frame of {len(body)} bytes exceeds {limit}")
    return _HEADER.pack(len(body)) + body


def decode_body(body: bytes) -> dict:
    try:
        msg = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"frame is not UTF-8 JSON: {e}") from e
    if not isinstance(msg, dict):
        raise ValueError("frame is not a JSON object")
    return msg


async def read_frame(reader: asyncio.StreamReader, limit: int = MAX_FROM_EXTENSION) -> dict | None:
    """Read one frame. Returns None on a clean EOF before a header."""
    try:
        header = await reader.readexactly(_HEADER.size)
    except asyncio.IncompleteReadError as e:
        if not e.partial:
            return None
        raise
    (length,) = _HEADER.unpack(header)
    if length > limit:
        raise FrameTooLarge(f"incoming frame of {length} bytes exceeds {limit}")
    return decode_body(await reader.readexactly(length))
