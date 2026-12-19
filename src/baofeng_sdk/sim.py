# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Simulated radios on a cable (tests and the demo): each is a Link that answers as the radio's firmware does.

Not the real firmware: just enough of the protocol (wavex.py, uv5rmini.py) to run reads, writes and failures."""
from __future__ import annotations

import struct
import zlib

from . import uv5rmini as M
from . import wavex as W


class _Sim:
    present = True

    def __init__(self):
        self.inbox, self.out = b"", b""
        self.writes = 0

    def read(self, n: int, timeout: float = 2.0) -> bytes:
        got, self.out = self.out[:n], self.out[n:]
        return got

    def flush_input(self) -> None:
        self.out = b""

    def close(self) -> None:
        self.inbox = b""

    def write(self, data: bytes) -> None:
        if not self.present:
            return
        self.inbox += data
        self._parse()


class MiniSim(_Sim):
    """A UV-5R Mini: image of 0x8240 bytes. fail_write_after: refuse (no ack) after that many blocks."""

    def __init__(self, image: bytes | None = None, fail_write_after: int | None = None):
        super().__init__()
        self.image = bytearray(image or blank_mini())
        self.session = False
        self.magic = 0
        self.fail_write_after = fail_write_after

    def close(self) -> None:
        self.inbox, self.session = b"", False

    def _off(self, addr: int) -> int:
        at = 0
        for start, size in zip(M.STARTS, M.SIZES):
            if start <= addr < start + size:
                return at + addr - start
            at += size
        raise ValueError(addr)

    def _parse(self):
        while self.inbox:
            if self.inbox.startswith(M.IDENT):
                self.inbox = self.inbox[len(M.IDENT):]
                self.session, self.magic = True, 0
                self.out += b"\x06"
                continue
            if not self.session:
                self.inbox = self.inbox[1:]
                continue
            if self.magic < len(M.MAGICS):
                m, n = M.MAGICS[self.magic]
                if not self.inbox.startswith(m):
                    if len(self.inbox) < len(m) and m.startswith(self.inbox):
                        return
                    self.inbox = self.inbox[1:]
                    continue
                self.inbox = self.inbox[len(m):]
                self.out += (b"5RMINI  +L00000" if self.magic == 1 else b"\x00" * n)[:n].ljust(n, b"\x00")
                self.magic += 1
                continue
            c = self.inbox[:1]
            if c == b"R" and len(self.inbox) >= 4:
                addr = int.from_bytes(self.inbox[1:3], "big")
                n = self.inbox[3]
                self.inbox = self.inbox[4:]
                o = self._off(addr)
                self.out += b"R" + addr.to_bytes(2, "big") + bytes([n]) + M.crypt(bytes(self.image[o:o + n]))
            elif c == b"W" and len(self.inbox) >= 4 + M.BLOCK:
                addr = int.from_bytes(self.inbox[1:3], "big")
                n = self.inbox[3]
                data = self.inbox[4:4 + n]
                self.inbox = self.inbox[4 + n:]
                if self.fail_write_after is not None and self.writes >= self.fail_write_after:
                    continue
                o = self._off(addr)
                self.image[o:o + n] = M.crypt(data)
                self.writes += 1
                self.out += b"\x06"
            elif c in (b"R", b"W"):
                return
            else:
                self.inbox = self.inbox[1:]


class WavexSim(_Sim):
    """A DM-32 running WaveX."""

    def __init__(self, settings: bytes | None = None, channels: bytes | None = None, name: str = "WAVEX DM-32 1.6",
                 refuse_sector: int | None = None):
        super().__init__()
        self.saved = bytearray(settings or blank_wavex_settings())
        self.channels = bytearray(channels or blank_wavex_area())
        self.copy = None
        self.name = name
        self.refuse_sector = refuse_sector

    def _answer(self, cmd: int, payload: bytes):
        self.out += W.frame(bytes([cmd | 0x80]), payload)

    def _parse(self):
        while True:
            i = self.inbox.find(b"\xab\xcd")
            if i < 0:
                self.inbox = self.inbox[-1:]
                return
            self.inbox = self.inbox[i:]
            if len(self.inbox) < 5:
                return
            n = self.inbox[3] | self.inbox[4] << 8
            if len(self.inbox) < 6 + n:
                return
            fr, self.inbox = self.inbox[:6 + n], self.inbox[6 + n:]
            if sum(fr[2:5 + n]) & 0xFF != fr[5 + n]:
                continue
            self._cmd(fr[2], fr[5:5 + n])

    def _cmd(self, cmd: int, p: bytes):
        c = chr(cmd)
        st = self.copy if self.copy is not None else self.saved
        if c == "I":
            body = self.name.encode().ljust(24, b"\0") + struct.pack("<H", len(self.saved)) + bytes([1]) + bytes(6)
            self._answer(cmd, body)
        elif c == "R":
            off, n = struct.unpack("<HH", p)
            self._answer(cmd, bytes(st[off:off + n]))
        elif c == "L":
            s, part = struct.unpack("<HB", p)
            o = s * W.SECT + part * W.PART
            self._answer(cmd, bytes(self.channels[o:o + W.PART]))
        elif c == "H":
            s, part = struct.unpack("<HB", p[:3])
            if s == self.refuse_sector:
                self._answer(cmd, b"\x00")
                return
            o = s * W.SECT + part * W.PART
            self.channels[o:o + W.PART] = p[3:3 + W.PART]
            self.writes += 1
            self._answer(cmd, b"\x01")
        elif c == "O":
            self.copy = bytearray(self.saved)
            self._answer(cmd, b"\x01")
        elif c == "W" and self.copy is not None:
            off = struct.unpack("<H", p[:2])[0]
            self.copy[off:off + len(p) - 2] = p[2:]
            self._answer(cmd, b"\x01")
        elif c == "C" and self.copy is not None:
            self.copy[-4:] = struct.pack("<I", zlib.crc32(bytes(self.copy[:-4])))
            self.saved, self.copy = self.copy, None
            self._answer(cmd, b"\x01")
        elif c == "h":
            crcs = [zlib.crc32(bytes(self.channels[s * W.SECT:(s + 1) * W.SECT])) for s in range(W.NSECT)]
            self._answer(cmd, b"\x00\x00" + struct.pack("<48I", *crcs))
        else:
            self._answer(cmd, b"\x00")


def blank_mini() -> bytes:
    img = bytearray(b"\xff" * M.SIZE)
    img[M.SETTINGS_AT:M.SETTINGS_AT + M.BLOCK] = bytes([3, 1, 0, 2, 0, 8, 1]) + bytes(M.BLOCK - 7)
    img[0x8080:] = bytes(range(256)) + bytes(M.SIZE - 0x8080 - 256)     # stands for the radio's own data
    return bytes(img)


def blank_wavex_settings() -> bytes:
    s = bytearray(W.SETTINGS_SIZE)
    s[0:4] = b"\x35\x03\x58\x57"
    s[W.slot("SQ")] = 8
    struct.pack_into("<I", s, W.DMR_ID_AT, 1234567)
    s[-4:] = struct.pack("<I", zlib.crc32(bytes(s[:-4])))
    return bytes(s)


def blank_wavex_area() -> bytes:
    a = bytearray(b"\xff" * W.AREA)
    a[0:4] = b"WXC1"
    struct.pack_into("<HH", a, 4, 0, 0)
    return bytes(a)
