# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Typed records ("sections") of a plain RCDB image.

Layout (verified on HP785, E2; same as HYRPS section.rs):
    header 22 B: u16 type | u16 capacity:12,unk1:4 | u16 in_use | u32 0x20 | u32 tag | u32 size | u32 size+0x16
    payload: `size` bytes = capacity x element
    mapping table: capacity x (u16 slot, u32 byte offset); entry i (< in_use) -> element in slot `slot`.
Records are found by header structure, not by the tag value (the tag differs per model).
The image is kept as one bytearray; records are views onto it, so untouched bytes survive.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

HDR = 22
CONST = 0x20


@dataclass
class Record:
    image: "Image"
    addr: int
    type: int
    capacity: int
    unk1: int
    in_use: int
    tag: int
    size: int

    @property
    def element_size(self) -> int:
        return self.size // self.capacity

    @property
    def data_addr(self) -> int:
        return self.addr + HDR

    @property
    def map_addr(self) -> int:
        return self.data_addr + self.size

    @property
    def end(self) -> int:
        return self.map_addr + self.capacity * 6

    def mapping(self, i: int) -> tuple[int, int]:
        a = self.map_addr + 6 * i
        return struct.unpack("<HI", self.image.buf[a:a + 6])

    def slot_addr(self, slot: int) -> int:
        return self.data_addr + slot * self.element_size

    def entry_slot(self, i: int) -> int:
        if not 0 <= i < self.in_use:
            raise IndexError(f"entry {i} not in use (record 0x{self.type:03X} has {self.in_use})")
        return self.mapping(i)[0]

    def entry(self, i: int) -> bytes:
        a = self.slot_addr(self.entry_slot(i))
        return bytes(self.image.buf[a:a + self.element_size])

    def entries(self) -> list[bytes]:
        return [self.entry(i) for i in range(self.in_use)]

    def write_entry(self, i: int, data: bytes) -> None:
        if len(data) != self.element_size:
            raise ValueError(f"element must be {self.element_size} bytes, got {len(data)}")
        a = self.slot_addr(self.entry_slot(i))
        self.image.buf[a:a + self.element_size] = data

    def free_slots(self) -> list[int]:
        used = {self.mapping(i)[0] for i in range(self.in_use)}
        return [s for s in range(self.capacity) if s not in used]

    def append_entry(self, data: bytes) -> int:
        """Put `data` in a free slot and add it as entry in_use. Returns the entry index.

        The mapping entry at position in_use is rewritten to point at the chosen slot; the
        displaced mapping (a free slot) is swapped into the chosen slot's old position so the
        mapping table stays a permutation (as observed in CPS images).
        """
        if self.in_use >= self.capacity:
            raise ValueError(f"record 0x{self.type:03X} is full ({self.capacity})")
        free = self.free_slots()
        slot = self.mapping(self.in_use)[0] if self.mapping(self.in_use)[0] in free else free[0]
        # find where `slot` currently sits in the table (beyond in_use) and swap
        pos = next(k for k in range(self.in_use, self.capacity) if self.mapping(k)[0] == slot)
        self._swap_mappings(self.in_use, pos)
        n = self.in_use
        self._set_in_use(n + 1)
        self.write_entry(n, data)
        return n

    def remove_entry(self, i: int) -> None:
        """Remove entry i: later entries shift up, the freed slot moves to the end of the in-use list."""
        if not 0 <= i < self.in_use:
            raise IndexError(i)
        for k in range(i, self.in_use - 1):
            self._swap_mappings(k, k + 1)
        self._set_in_use(self.in_use - 1)

    def move_entry(self, src: int, dst: int) -> None:
        step = 1 if dst > src else -1
        for k in range(src, dst, step):
            self._swap_mappings(k, k + step)

    def _swap_mappings(self, a: int, b: int) -> None:
        if a == b:
            return
        pa, pb = self.map_addr + 6 * a, self.map_addr + 6 * b
        ba = bytes(self.image.buf[pa:pa + 6])
        self.image.buf[pa:pa + 6] = self.image.buf[pb:pb + 6]
        self.image.buf[pb:pb + 6] = ba

    def _set_in_use(self, n: int) -> None:
        struct.pack_into("<H", self.image.buf, self.addr + 4, n)
        self.in_use = n


class Image:
    """A plain RCDB image with its records."""

    def __init__(self, plain: bytes):
        self.buf = bytearray(plain)
        self.records: dict[int, Record] = {}
        self.duplicates: list[Record] = []
        for r in self._scan():
            if r.type in self.records:
                self.duplicates.append(r)
            else:
                self.records[r.type] = r

    def _scan(self) -> list[Record]:
        b = self.buf
        out = []
        needle = struct.pack("<I", CONST)
        i = b.find(needle, 6)
        while i != -1:
            a = i - 6
            if a >= 0 and a + HDR <= len(b):
                t, cf, use, c, tag, size, size2 = struct.unpack_from("<HHHIIII", b, a)
                cap = cf & 0xFFF
                if c == CONST and size2 == size + HDR and size > 0 and cap > 0 and size % cap == 0 \
                        and use <= cap and a + HDR + size + 6 * cap <= len(b):
                    out.append(Record(self, a, t, cap, cf >> 12, use, tag, size))
            i = b.find(needle, i + 1)
        kept, end = [], 0
        for r in sorted(out, key=lambda r: r.addr):
            if r.addr >= end:  # drop header look-alikes inside an accepted record
                kept.append(r)
                end = r.end
        return kept

    def record(self, rtype: int) -> Record:
        try:
            return self.records[rtype]
        except KeyError:
            raise KeyError(f"no record 0x{rtype:03X} in this image") from None

    def directory_check(self) -> dict:
        """Check the record directory (B9): a table of (u16 type, u32 offset from record 0x002)
        whose entry count (u16) sits at +8 in the 26 bytes after record 0x001. The SDK never moves
        records, so every listed entry must still point at its record. Returns counts; 'ok' False
        means the image must not be written."""
        r1, r2 = self.records.get(0x001), self.records.get(0x002)
        if r1 is None or r2 is None:
            return {"present": False, "ok": True}
        count = struct.unpack_from("<H", self.buf, r1.end + 8)[0]
        needle = struct.pack("<HI", 0x002, 0)
        real = {r.type: r.addr for r in self.records.values()}

        def plausible(at):
            return all(real.get(t) == r2.addr + o for t, o in
                       (struct.unpack_from("<HI", self.buf, at + 6 * k) for k in range(1, min(4, count))))
        start = self.buf.find(needle, r2.end)
        while start >= 0 and not plausible(start):
            start = self.buf.find(needle, start + 1)
        if start < 0:
            return {"present": False, "ok": False, "detail": "directory not found"}
        bad = []
        for k in range(count):
            t, off = struct.unpack_from("<HI", self.buf, start + 6 * k)
            if real.get(t) != r2.addr + off:
                bad.append((t, off))
        return {"present": True, "entries": count, "mismatches": len(bad), "ok": not bad}

    def bytes(self) -> bytes:
        return bytes(self.buf)
