# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""In-process fake H-series radio speaking HRNP/RCP, for tests without hardware.

Behaviour follows the replies seen from the HP785 (E2) and the HP780 captures. It is a model,
not evidence: hardware behaviour must be confirmed on the radio.
"""
from __future__ import annotations

import hashlib
import struct

from hytera_sdk import image as I
from hytera_sdk import protocol as P


class FakeRadio:
    def __init__(self, packed: bytes, model: str = "HP785-000G0000-MB00DC-Uv-0-G", serial: bytes = b"FAKE-SN-0001"):
        self.packed = packed
        self.model = model
        self.serial = serial
        self.mode = None
        self.incoming = None
        self.incoming_size = None
        self.writes = 0
        self.closed = False

    # Transport protocol
    def describe(self):
        return "fake radio"

    def close(self):
        self.closed = True

    def xfer(self, frame: P.Frame, timeout: float = 4.0) -> P.Frame:
        raw = P.Frame.unpack(frame.pack())  # exercise checksums both ways
        if raw.rcp is None:
            return P.Frame(P.TYPE_RES, P.FLAG_ACCEPT, P.RADIO, P.HOST)
        op, p = raw.rcp.opcode, raw.rcp.payload
        out = self._handle(op, p)
        return P.Frame(P.TYPE_RES, P.FLAG_DATA, P.RADIO, P.HOST, 1, P.Rcp(op | P.REPLY, out))

    def _handle(self, op: int, p: bytes) -> bytes:
        if op == P.IDENTIFY:
            return b"\x00" + self.serial.ljust(39, b"\0")
        if op == P.QUERY_STRING:
            return bytes(8) + self.model.encode("utf-16-le") + b"\0\0"
        if op == P.ENTER_PROG:
            self.mode = p[0]
            head = self.model.encode()[:27].ljust(185, b"\0")
            return bytes([0, p[0]]) + struct.pack("<H", len(head)) + head
        if op == P.STATUS:
            return bytes(72)
        if op == P.IMAGE_INFO:
            if p[0] == 0x01:
                self.incoming = bytearray()
                self.incoming_size = struct.unpack_from("<II", p, 1)
                return bytes([0, 1]) + struct.pack("<II", *self.incoming_size)
            h = I.PackedHeader.parse(self.packed)
            return bytes([0, 0]) + struct.pack("<II", h.packed_size, h.plain_size)
        if op == P.READ:
            assert self.mode == P.MODE_READ_PACKED, "read outside read mode"
            a, n = struct.unpack_from("<IH", p, 6)
            return b"\x00" + P.RW_PREFIX + struct.pack("<IH", a, n) + self.packed[a:a + n]
        if op == P.WRITE:
            assert self.mode == P.MODE_WRITE_PACKED, "write outside write mode"
            a, n = struct.unpack_from("<IH", p, 6)
            assert a == len(self.incoming), "non-sequential write"
            self.incoming += p[12:12 + n]
            self.writes += 1
            return b"\x00" + P.RW_PREFIX + struct.pack("<IH", a, n)
        if op == P.LEAVE_PROG:
            if self.mode == P.MODE_WRITE_PACKED and self.incoming is not None:
                if len(self.incoming) == self.incoming_size[0]:
                    I.unpack(bytes(self.incoming))  # radio would reject undecodable data
                    self.packed = bytes(self.incoming)
                self.incoming = None
            self.mode = None
            return b"\x00"
        raise AssertionError(f"fake radio: unhandled opcode 0x{op:04X}")

    def sha256(self):
        return hashlib.sha256(self.packed).hexdigest()
