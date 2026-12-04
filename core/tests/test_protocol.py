import asyncio
import struct

import pytest

from memex_in_browser.protocol import MAX_TO_EXTENSION, PROTOCOL, FrameTooLarge, encode, read_frame


async def read_back(data: bytes, limit=None):
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    return await (read_frame(reader) if limit is None else read_frame(reader, limit))


def test_roundtrip_and_limit():
    assert asyncio.run(read_back(encode({"type": "x"}))) == {"type": "x"}
    with pytest.raises(FrameTooLarge):
        encode({"t": "a" * 1_000_001})


def test_header_is_little_endian_length_of_utf8_json():
    data = encode({"t": "보리"})
    (n,) = struct.unpack("<I", data[:4])
    assert n == len(data) - 4 and data[4:].decode("utf-8") == '{"t": "보리"}'
    assert PROTOCOL == 1 and MAX_TO_EXTENSION == 1_000_000


def test_eof_returns_none_and_truncated_raises():
    assert asyncio.run(read_back(b"")) is None
    with pytest.raises(asyncio.IncompleteReadError):
        asyncio.run(read_back(encode({"a": 1})[:-1]))


def test_oversized_incoming_frame_rejected():
    with pytest.raises(FrameTooLarge):
        asyncio.run(read_back(struct.pack("<I", 100) + b"x" * 100, limit=10))


def test_non_object_frame_rejected():
    body = b"[1,2]"
    with pytest.raises(ValueError):
        asyncio.run(read_back(struct.pack("<I", len(body)) + body))
    body = b"{bad json"
    with pytest.raises(ValueError):
        asyncio.run(read_back(struct.pack("<I", len(body)) + body))
