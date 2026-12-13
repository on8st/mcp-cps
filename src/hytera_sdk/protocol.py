# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""HRNP + RCP framing of the CPS programming link (H-series), and the RCP opcodes.

HRNP (12 B header): 7E | type (00 ctrl, 01 req, 04 res) | 00 | flags (FE connect, FD accept, 00)
    | src | dst (20 host, 10 radio) | u16 BE seq | u16 BE length | u16 LE checksum
    checksum = ones' complement of the folded sum of 16-bit LE words (field zeroed, odd byte padded)
RCP: 02 | u16 LE opcode | u16 LE length | payload | csum | 03, csum = (~sum(opcode..payload) + 0x33) & 0xFF
Sources: HYRPS (MIT) layer1/2; HP780 captures; verified live on HP785 (E2).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

TYPE_CTRL, TYPE_REQ, TYPE_RES = 0x00, 0x01, 0x04
FLAG_CONNECT, FLAG_ACCEPT, FLAG_DATA = 0xFE, 0xFD, 0x00
HOST, RADIO = 0x20, 0x10
HDR = 12

# opcodes; reply = opcode | 0x8000
IDENTIFY, QUERY_STRING, STATUS = 0x0205, 0x0203, 0x0201
ENTER_PROG, LEAVE_PROG, READ, WRITE, IMAGE_INFO = 0x01C5, 0x01C6, 0x01C7, 0x01C8, 0x01D3
MODE_READ_PACKED, MODE_WRITE_PACKED, MODE_READ_PLAIN = 0x00, 0x02, 0x0C
BLOCK = 1500
RW_PREFIX = bytes.fromhex("000000010000")
REPLY = 0x8000

WRITE_OPCODES = {WRITE}  # opcodes that change radio memory


class FrameError(ValueError):
    pass


def hrnp_checksum(frame: bytes) -> int:
    f = bytearray(frame)
    f[10:12] = b"\0\0"
    if len(f) % 2:
        f.append(0)
    s = sum(struct.unpack(f"<{len(f) // 2}H", f))
    while s > 0xFFFF:
        s = (s >> 16) + (s & 0xFFFF)
    return s ^ 0xFFFF


def rcp_checksum(body: bytes) -> int:
    return ((~sum(body)) + 0x33) & 0xFF


@dataclass
class Rcp:
    opcode: int
    payload: bytes = b""

    def pack(self) -> bytes:
        body = struct.pack("<HH", self.opcode, len(self.payload)) + self.payload
        return b"\x02" + body + bytes([rcp_checksum(body), 0x03])

    @classmethod
    def unpack(cls, b: bytes) -> "Rcp":
        if len(b) < 7 or b[0] != 0x02 or b[-1] != 0x03:
            raise FrameError(f"not an RCP message: {b[:8].hex()}")
        op, n = struct.unpack_from("<HH", b, 1)
        if len(b) != 7 + n:
            raise FrameError(f"RCP length {n} does not match {len(b)} bytes")
        if rcp_checksum(b[1:-2]) != b[-2]:
            raise FrameError("RCP checksum mismatch")
        return cls(op, bytes(b[5:5 + n]))


@dataclass
class Frame:
    type: int
    flags: int
    src: int = HOST
    dst: int = RADIO
    seq: int = 0
    rcp: Rcp | None = None

    def pack(self) -> bytes:
        body = self.rcp.pack() if self.rcp else b""
        raw = struct.pack(">BBBBBBHH", 0x7E, self.type, 0, self.flags, self.src, self.dst, self.seq, HDR + len(body)) + b"\0\0" + body
        return raw[:10] + struct.pack("<H", hrnp_checksum(raw)) + raw[12:]

    @classmethod
    def unpack(cls, b: bytes) -> "Frame":
        if len(b) < HDR or b[0] != 0x7E:
            raise FrameError(f"not an HRNP frame: {b[:12].hex()}")
        _, t, _, fl, src, dst, seq, n = struct.unpack_from(">BBBBBBHH", b, 0)
        if n != len(b):
            raise FrameError(f"HRNP length {n} != {len(b)}")
        if struct.unpack_from("<H", b, 10)[0] != hrnp_checksum(b):
            raise FrameError("HRNP checksum mismatch")
        return cls(t, fl, src, dst, seq, Rcp.unpack(b[HDR:]) if n > HDR else None)


def frame_length(buf: bytes) -> int | None:
    return struct.unpack_from(">H", buf, 8)[0] if len(buf) >= 10 else None


def connect() -> Frame:
    return Frame(TYPE_CTRL, FLAG_CONNECT)


def request(op: int, payload: bytes = b"") -> Frame:
    return Frame(TYPE_REQ, FLAG_DATA, rcp=Rcp(op, payload))


def enter_prog(mode: int) -> bytes:
    return bytes([mode]) + bytes(16)


def rw_request(addr: int, length: int, data: bytes = b"") -> bytes:
    return RW_PREFIX + struct.pack("<IH", addr, length) + data


def utf16z(b: bytes) -> str:
    return b.decode("utf-16-le", "replace").split("\0", 1)[0]
