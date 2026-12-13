# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Programming sessions in the CPS order (HP780 captures; read path verified on HP785, E2).

Reads are always allowed. A write needs a WriteAuthorization bound to the exact image hash and
device serial; it is consumed on use. Without it, the guarded transport refuses WRITE and
ENTER_PROG(mode != read).
"""
from __future__ import annotations

import hashlib
import secrets
import struct
from dataclasses import dataclass, field
from typing import Callable

from . import image as I
from . import protocol as P
from .transport import Transport

Progress = Callable[[int, int], None]


class RadioError(RuntimeError):
    pass


class PartialWriteError(RadioError):
    """The radio stopped answering after write blocks were sent: its codeplug may be incomplete."""


class WriteUnconfirmedError(RadioError):
    """All blocks were accepted, but leaving programming mode got no reply. The HP785 resets right
    after "Programming complete" (E4), so this is the normal end of a write: never retry, read back."""


@dataclass
class RadioInfo:
    model: str
    identify: bytes
    head: bytes = b""

    @property
    def serial_hint(self) -> str:
        """Stable short ID for a radio: hash of the identify reply (raw serial never shown)."""
        return hashlib.sha256(self.identify).hexdigest()[:12]


@dataclass
class WriteAuthorization:
    device_id: str
    packed_sha256: str
    expected_current_sha256: str
    token: str = field(default_factory=lambda: secrets.token_hex(8))
    used: bool = False


class GuardedTransport:
    def __init__(self, inner: Transport, log: list | None = None):
        self.inner, self.log = inner, log
        self.allow_write: WriteAuthorization | None = None

    def xfer(self, frame: P.Frame, timeout: float = 4.0) -> P.Frame:
        if frame.rcp is not None:
            op = frame.rcp.opcode
            writing = op in P.WRITE_OPCODES or (op == P.ENTER_PROG and frame.rcp.payload[:1] not in (b"\x00", b"\x0c"))
            if writing and self.allow_write is None:
                raise RadioError(f"refused opcode 0x{op:04X}: no write authorization")
        if self.log is not None:
            self.log.append(("tx", frame.rcp.opcode if frame.rcp else None))
        r = self.inner.xfer(frame, timeout)
        if self.log is not None:
            self.log.append(("rx", r.rcp.opcode if r.rcp else None))
        return r

    def close(self):
        self.inner.close()

    def describe(self):
        return self.inner.describe()


class Session:
    def __init__(self, transport: Transport, log: list | None = None):
        self.t = GuardedTransport(transport, log)
        self.mode: int | None = None

    def _connect(self):
        r = self.t.xfer(P.connect())
        if r.type != P.TYPE_RES or r.flags != P.FLAG_ACCEPT:
            raise RadioError("connect refused")

    def _call(self, op: int, payload: bytes = b"", timeout: float = 4.0) -> bytes:
        r = self.t.xfer(P.request(op, payload), timeout)
        if r.rcp is None or r.rcp.opcode != (op | P.REPLY):
            raise RadioError(f"0x{op:04X}: unexpected reply {None if r.rcp is None else hex(r.rcp.opcode)}")
        return r.rcp.payload

    def identify(self) -> RadioInfo:
        self._connect()
        ident = self._call(P.IDENTIFY, b"\x00")
        self._connect()
        q = self._call(P.QUERY_STRING, b"\x00")
        return RadioInfo(P.utf16z(q[8:]), ident)

    def _enter(self, mode: int) -> bytes:
        p = self._call(P.ENTER_PROG, P.enter_prog(mode))
        status, m, n = struct.unpack_from("<BBH", p, 0)
        if status != 0 or m != mode:
            raise RadioError(f"radio refused programming mode 0x{mode:02X} (status {status})")
        self.mode = mode
        return p[4:4 + n]

    def _leave(self):
        if self.mode is not None:
            try:
                self._call(P.LEAVE_PROG, b"\x00")
            finally:
                self.mode = None

    def _image_info(self, payload: bytes) -> tuple[int, int, int]:
        p = self._call(P.IMAGE_INFO, payload)
        status, _dir, packed, plain = struct.unpack_from("<BBII", p, 0)
        return status, packed, plain

    def read_packed(self, progress: Progress | None = None) -> tuple[RadioInfo, bytes]:
        info = self.identify()
        try:
            info.head = self._enter(P.MODE_READ_PACKED)
            self._call(P.STATUS, b"\x12")
            status, size, plain = self._image_info(bytes(9))
            if status != 0 or size == 0:
                raise RadioError(f"image info refused (status {status})")
            blob = bytearray()
            while len(blob) < size:
                n = min(P.BLOCK, size - len(blob))
                p = self._call(P.READ, P.rw_request(len(blob), n))
                st, a, ln = p[0], *struct.unpack_from("<IH", p, 7)
                if st != 0 or p[1:7] != P.RW_PREFIX or a != len(blob) or ln != n or len(p) - 13 != n:
                    raise RadioError(f"bad read reply at 0x{len(blob):X}")
                blob += p[13:]
                if progress:
                    progress(len(blob), size)
        finally:
            self._leave()
        h = I.PackedHeader.parse(bytes(blob))
        if (h.packed_size, h.plain_size) != (size, plain):
            raise RadioError("packed header does not match the radio's image info")
        return info, bytes(blob)

    def write_packed(self, blob: bytes, auth: WriteAuthorization, device_id: str,
                     progress: Progress | None = None) -> None:
        """Write a packed image. Only with a matching, unused authorization (PLAN E3/E6)."""
        if auth.used:
            raise RadioError("write authorization already used")
        if auth.device_id != device_id:
            raise RadioError("write authorization is for another device")
        if hashlib.sha256(blob).hexdigest() != auth.packed_sha256:
            raise RadioError("image differs from the authorized one")
        I.unpack(blob)  # must decode
        h = I.PackedHeader.parse(blob)
        auth.used = True
        info = self.identify()
        if info.serial_hint != device_id:
            raise RadioError("connected radio is not the authorized device")
        self.t.allow_write = auth
        try:
            self._write_blocks(blob, h, progress)
        except BaseException:
            self.t.allow_write = None
            try:
                self._leave()
            except Exception:
                pass
            raise
        self.t.allow_write = None
        try:
            self._leave()
        except Exception as e:
            self.mode = None
            raise WriteUnconfirmedError(f"all {len(blob)} bytes written; no reply to leave-programming ({e})") from e

    def _write_blocks(self, blob: bytes, h, progress) -> None:
        self._enter(P.MODE_WRITE_PACKED)
        status, a, b = self._image_info(b"\x01" + struct.pack("<II", h.packed_size, h.plain_size))
        if status != 0 or (a, b) != (h.packed_size, h.plain_size):
            raise RadioError(f"radio refused image info (status {status})")
        for addr in range(0, len(blob), P.BLOCK):
            chunk = blob[addr:addr + P.BLOCK]
            try:
                p = self._call(P.WRITE, P.rw_request(addr, len(chunk), chunk), timeout=10.0)
            except Exception as e:
                raise PartialWriteError(f"write interrupted at 0x{addr:X} of 0x{len(blob):X}: {e}") from e
            st, wa, wl = p[0], *struct.unpack_from("<IH", p, 7)
            if st != 0 or wa != addr or wl != len(chunk):
                raise PartialWriteError(f"write refused at 0x{addr:X} (status {st})")
            if progress:
                progress(addr + len(chunk), len(blob))
