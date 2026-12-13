# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Packed (wire) and plain codeplug images of Hytera H-series radios.

Packed = 13-byte header + raw LZMA stream:
    u8 props (0x5D) | u32 dict size (0x1000) | u32 plain size | u32 packed size (incl. header)
Plain  = RCDB image ("16 01 'RCDB'"), model string at 0x3C.
Evidence: research/experiments/2026-12-13-E2-hp785-readonly-backup.md
"""
from __future__ import annotations

import lzma
import struct
from dataclasses import dataclass

HEADER_LEN = 13
PLAIN_MAGIC = b"\x16\x01RCDB"
MODEL_OFFSET, MODEL_LEN = 0x3C, 27


class ImageError(ValueError):
    pass


@dataclass(frozen=True)
class PackedHeader:
    props: int
    dict_size: int
    plain_size: int
    packed_size: int

    @classmethod
    def parse(cls, blob: bytes) -> "PackedHeader":
        if len(blob) < HEADER_LEN:
            raise ImageError("packed image shorter than its header")
        props = blob[0]
        dict_size, plain_size, packed_size = struct.unpack("<III", blob[1:13])
        return cls(props, dict_size, plain_size, packed_size)

    def pack(self) -> bytes:
        return bytes([self.props]) + struct.pack("<III", self.dict_size, self.plain_size, self.packed_size)


def unpack(blob: bytes) -> bytes:
    """Packed -> plain. Checks both sizes in the header."""
    h = PackedHeader.parse(blob)
    if h.packed_size != len(blob):
        raise ImageError(f"header says {h.packed_size} packed bytes, got {len(blob)}")
    alone = blob[:5] + struct.pack("<Q", h.plain_size) + blob[HEADER_LEN:]
    plain = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(alone)
    if len(plain) != h.plain_size:
        raise ImageError(f"decoded {len(plain)} bytes, header says {h.plain_size}")
    if not plain.startswith(PLAIN_MAGIC):
        raise ImageError("plain image does not start with 16 01 'RCDB'")
    return plain


def pack(plain: bytes, dict_size: int = 0x1000) -> bytes:
    """Plain -> packed with our own LZMA encoder (lc=3 lp=0 pb=2, as the CPS).

    The stream differs from the CPS's byte for byte; whether a radio accepts it is UNTESTED
    (PLAN.md E4). unpack(pack(x)) == x is guaranteed.
    """
    filt = {"id": lzma.FILTER_LZMA1, "dict_size": dict_size, "lc": 3, "lp": 0, "pb": 2}
    alone = lzma.compress(plain, format=lzma.FORMAT_ALONE, filters=[filt])
    # FORMAT_ALONE header: props(1) dict(4) size(8; 0xFF.. = unknown) then stream
    stream = alone[13:]
    body = bytes([alone[0]]) + struct.pack("<I", dict_size)
    packed_size = HEADER_LEN + len(stream)
    return body + struct.pack("<II", len(plain), packed_size) + stream


def model(plain: bytes) -> str:
    return plain[MODEL_OFFSET:MODEL_OFFSET + MODEL_LEN].split(b"\0", 1)[0].decode("ascii", "replace")
