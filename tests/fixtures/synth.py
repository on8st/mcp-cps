# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Synthetic H-series RCDB images for tests (no real radio data, no vendor data).

Layouts follow the verified HP785 structure (E2/E3/E4). Unknown bytes are filled with a
deterministic pattern so that tests detect any byte the SDK touches without meaning to.
"""
from __future__ import annotations

import struct

from hytera_sdk import entities as E
from hytera_sdk import image as I


def _pattern(n: int, seed: int) -> bytearray:
    return bytearray(((i * 31 + seed * 7) & 0xFF) for i in range(n))


def _name(s: str) -> bytes:
    e = s.encode("utf-16-le")
    return e + bytes(32 - len(e))


def record(rtype: int, cap: int, elements: list[bytes], elem_size: int, slots: list[int] | None = None,
           tag: int = 0x43B9F2, seed: int = 1) -> bytes:
    data = _pattern(cap * elem_size, seed)
    slots = slots or list(range(len(elements)))
    for e, s in zip(elements, slots):
        assert len(e) == elem_size
        if rtype in (E.ZONE_LISTS, E.SCAN_MEMBERS, E.RX_GROUP_MEMBERS):   # list element +0 = own slot (CPS rule)
            e = struct.pack("<H", s) + e[2:]
        data[s * elem_size:(s + 1) * elem_size] = e
    order = slots + [s for s in range(cap) if s not in slots]
    maps = b"".join(struct.pack("<HI", s, s * elem_size) for s in order)
    hdr = struct.pack("<HHHIIII", rtype, cap, len(elements), 0x20, tag, len(data), len(data) + 22)
    return hdr + bytes(data) + maps


def digital(name, rx, tx, cc=1, ts=0, contact_slot=None, low=True, seed=3) -> bytes:
    b = _pattern(120, seed)
    b[0:32] = _name(name)
    b[32] = 0
    b[33] = (b[33] & ~0x05 & 0xFF) | (0x04 if low else 0)
    struct.pack_into("<II", b, 36, rx, tx)
    b[49] = (b[49] & 0xF0) | cc
    struct.pack_into("<H", b, 50, 0 if contact_slot is None else contact_slot + 1)
    b[56] = 0
    b[57] = (b[57] & ~0x40 & 0xFF) | (0x40 if rx != tx else 0)
    b[58] = (b[58] & 0xCC) | ts
    b[59] = 1 if rx != tx else 0
    b[44] = 0                            # TX admit Always Allow (whole byte, V batch 5); TOT 60 s, pre-alert 0
    b[45], b[46] = 0x0C, 0
    b[47], b[48], b[74] = 0, 0, 113          # re-key 0, reset 0, RSSI -113 dBm (CPS defaults)
    return bytes(b)


def analog(name, rx, tx, tone=None, seed=5) -> bytes:
    b = _pattern(100, seed)
    b[0:32] = _name(name)
    b[32] = 1
    b[33] &= ~0x05 & 0xFF
    struct.pack_into("<II", b, 36, rx, tx)
    t = (1 << 14) | round(float(tone) * 10) if tone else 0x029E
    struct.pack_into("<HH", b, 44, t, t)
    b[65] = 0
    b[48], b[49], b[52], b[53] = 1, 0, 1, 0   # squelch CTCSS/CDCSS, monitor Carrier, Normal, admit Always
    b[54], b[55] = 0x0C, 0                    # TOT 60 s, pre-alert 0 (CPS defaults)
    b[56], b[57], b[59], b[60] = 0, 0, 10, 10  # re-key, reset, auto reset 10 s, call answer 10 s
    b[50], b[58], b[74] = 0, 1, 124            # channel-change squelch RX, auto reset Carrier Override, RSSI -124
    dup = rx != tx                       # derived duplex flags, as the CPS writes them
    b[66] = (b[66] & 0x7F) | (0x80 if dup else 0)
    b[67] = (b[67] & 0xF7) | (0x08 if dup else 0)
    b[33] &= ~0x18 & 0xFF                # channel spacing 12.5 kHz (V batch 7)
    b[63] = 1                            # CPS keeps only 0/1 (batch 7)
    return bytes(b)


def contact(name, dmr_id, call=1, seed=7) -> bytes:
    b = _pattern(160, seed)
    b[0:4] = bytes(4)                    # list links 0 = CPS template convention (normalised on load)
    b[4:36] = _name(name)
    b[36] = call
    struct.pack_into("<I", b, 40, dmr_id)
    return bytes(b)


def chanlist(members: list[tuple[str, int]], cap=256, dsz=0x800, seed=9) -> bytes:
    b = bytearray(14 + dsz + 6 * cap)
    b[14:14 + dsz] = _pattern(dsz, seed)
    struct.pack_into("<HHHII", b, 0, 1, cap, len(members), dsz, dsz + 14)
    for i, (kind, idx) in enumerate(members):
        b[14 + 4 * i:18 + 4 * i] = E.ChannelRef(kind, idx).pack() if kind != "selected" else E.ChannelRef("selected", None).pack()
        struct.pack_into("<HI", b, 14 + dsz + 6 * i, i, 4 * i)
    return bytes(b)


def zone(name, seed=11, size=40) -> bytes:
    b = _pattern(size, seed)
    b[0:32] = _name(name)
    if size == 40:
        b[32:34] = bytes(2)  # 0x024 +32 member count: 0 = factory convention (as in CPS templates)
    return bytes(b)


def build(model: str = "HP785-000G0000-MB00DC-Uv-0-", n_extra: int = 3) -> bytes:
    head = bytearray(_pattern(0xDC, 13))
    head[0:6] = I.PLAIN_MAGIC
    head[I.MODEL_OFFSET:I.MODEL_OFFSET + 27] = model.encode().ljust(27, b"\0")
    contacts = [contact("TG 206", 206), contact("TG 2061", 2061), contact("Parrot", 9990, call=0)]
    cslots = [2, 0, 1]  # contacts stored out of order, as on the real radio
    dig = [digital("RPT A TS1", 439075000, 431475000, ts=0, contact_slot=2),
           digital("RPT A TS2", 439075000, 431475000, ts=1, contact_slot=0),
           digital("Simplex D", 433450000, 433450000, ts=0, contact_slot=1)]
    ana = [analog("RPT B", 438650000, 431050000, tone="131.8"), analog("Hotspot", 439675000, 439675000, tone="88.5")]
    recs = [
        record(0x001, 1, [bytes(_pattern(64, 21))], 64),
        record(E.DIGITAL_CHANNELS, 16, dig, 120, slots=[5, 2, 9]),
        record(E.ANALOG_CHANNELS, 16, ana, 100, slots=[1, 0]),
        record(E.CONTACTS, 32, contacts, 160, slots=cslots),
        record(E.ZONES, 8, [zone("Home"), zone("Car")], 40),
        record(E.ZONE_LISTS, 8, [chanlist([("analog", 1), ("digital", 0)]), chanlist([("digital", 2)])], 14 + 0x800 + 6 * 256),
        record(E.SCAN_LISTS, 4, [zone("Scan A", size=56)], 56),
        record(E.SCAN_MEMBERS, 4, [chanlist([("selected", 0), ("digital", 0), ("analog", 0)], cap=32, dsz=0x80)], 14 + 0x80 + 6 * 32),
        record(E.QUICK_TEXTS, 25, [E.quick_text_encode(t) for t in ("Hello!", "Welcome!")], 512),
    ]
    for k in range(n_extra):
        recs.append(record(0x300 + k, 4, [bytes(_pattern(24, 40 + k))], 24, seed=50 + k))
    return bytes(head) + b"".join(recs) + bytes(_pattern(37, 99))
