# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Configuration entities of the H-series RCDB image (HP785 verified; HM785 to verify).

Each entity keeps its raw element bytes. Only fields listed below are decoded; encode() writes
those fields back into a copy of the raw bytes, so every other byte is preserved.

Field evidence: research/experiments/2026-12-13-E3-*.md and E4 (this commit); the HYRPS legacy
layout (MIT, github.com/yl3im/hyrps) was the starting point, each field re-checked on HP785 data.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field, replace

# record types (H-series; same IDs as legacy HYRPS for 0x23/0x24/0x26/0x27/0x4D/0x6D)
DIGITAL_CHANNELS = 0x026
ANALOG_CHANNELS = 0x027
ZONES = 0x024
ZONE_LISTS = 0x023
SCAN_LISTS = 0x06D
SCAN_MEMBERS = 0x04D
CONTACTS = 0x2C0
# Companion records the CPS keeps in step (V: counts hold on all 20 CPS templates + the HP785; content H):
CHANNEL_COMPANION = 0x0AD  # in_use == digital + analog + 1; identical "None" entries
ZONE_COMPANIONS = (0x0AC, 0x09E)  # in_use == zones; 0x0AC "None" entries; 0x09E u16 zone slot + empty channel list
RX_GROUPS = 0x06C  # name +0 (32 B element)
RX_GROUP_MEMBERS = 0x02B  # list: u16 unk | u16 cap (64) | u16 n | u32 0x100 | u32 map_off | 4 B refs (u16 contact SLOT+1, u16 0) | mapping
GENERAL = 0x002  # +0 radio name (UTF-16[16]); CPS default "My Radio"
RADIO_ID = 0x028  # +0 u32 DMR radio ID (CPS clone list skips blk 40 bytes 0-3; HP785 value has the Belgian 206 prefix)

# From the CPS's own WriteAndCloneData_E.usr (config r206/r300, all HP78*/HM78* variants, identical):
# <Write>: regions the CPS never overwrites when writing (radio-owned)
RADIO_OWNED_ABS = [(15, 1), (66, 1), (148, 6), (268, 2)]  # absolute plain-image offsets; 148 = last-programmed timestamp
RADIO_OWNED_RECORDS = [0x082]  # whole record (blk 130)
# <Clone>: additionally per-device (kept when copying a codeplug to another radio)
DEVICE_SPECIFIC_FIELDS = [(0x002, 0, 32), (0x028, 0, 4), (0x054, 0, 13), (0x054, 17, 3)]  # (record, offset, size)

NAME_LEN = 16  # UTF-16 code units


def get_name(b: bytes, off: int = 0) -> str:
    units = struct.unpack_from("<16H", b, off)
    n = units.index(0) if 0 in units else 16
    return bytes(b[off:off + 2 * n]).decode("utf-16-le", "replace")


def put_name(b: bytearray, name: str, off: int = 0) -> None:
    enc = name.encode("utf-16-le")
    if len(enc) > 2 * NAME_LEN:
        raise ValueError(f"name {name!r} longer than {NAME_LEN} characters")
    if any(ord(c) > 0xFFFF for c in name):
        raise ValueError("name must be in the Basic Multilingual Plane")
    b[off:off + 32] = enc + bytes(32 - len(enc))


# ---------------------------------------------------------------- channels
POWER_HIGH, POWER_LOW = "high", "low"
TIMESLOTS = {0: 1, 1: 2, 2: "pseudo-trunk"}  # H-series: 2 = pseudo trunk (legacy HYRPS: 3)
TIMESLOTS_INV = {v: k for k, v in TIMESLOTS.items()}


@dataclass
class Channel:
    raw: bytes = field(repr=False)
    name: str
    kind: str  # "digital" | "analog"
    rx_hz: int
    tx_hz: int
    power: str
    rx_only: bool

    COMMON = {"name": "+0 UTF-16[16]", "kind": "+32 u8 0/1", "power": "+33 bit2 (1=low)",
              "rx_only": "+33 bit0", "rx_hz": "+36 u32 LE Hz", "tx_hz": "+40 u32 LE Hz"}

    @staticmethod
    def _common(b: bytes) -> dict:
        return dict(name=get_name(b), kind="digital" if b[32] == 0 else "analog",
                    rx_hz=struct.unpack_from("<I", b, 36)[0], tx_hz=struct.unpack_from("<I", b, 40)[0],
                    power=POWER_LOW if b[33] & 0x04 else POWER_HIGH, rx_only=bool(b[33] & 0x01))

    def _encode_common(self) -> bytearray:
        b = bytearray(self.raw)
        put_name(b, self.name)
        for f in ("rx_hz", "tx_hz"):
            v = getattr(self, f)
            if not 0 < v < 2**32:
                raise ValueError(f"{f} out of range: {v}")
        struct.pack_into("<II", b, 36, self.rx_hz, self.tx_hz)
        b[33] = (b[33] & ~0x05 & 0xFF) | (0x04 if self.power == POWER_LOW else 0) | (0x01 if self.rx_only else 0)
        return b


@dataclass
class DigitalChannel(Channel):
    colour_code: int = 0
    timeslot: object = 1
    tx_contact: int | None = None  # contact SLOT (0-based; raw-1) - Codeplug maps slot <-> entry
    rx_group: int = 0  # raw u16 at +52 (index semantics unverified)
    scan_list: int | None = None  # raw +56 minus 1 when +58 bits4-5 == 0x10 (H)
    repeater: bool = True

    FIELDS = {**Channel.COMMON, "colour_code": "+49 bits0-3", "tx_contact": "+50 u16 (contact slot+1, 0=none; slot, not list position: verified E4)",
              "rx_group": "+52 u16", "scan_list": "+56 u8 (+1), +58 bits4-5=0x10",
              "repeater": "+57 bit6 and +59", "timeslot": "+58 bits0-1 (0 TS1, 1 TS2, 2 pseudo-trunk)"}

    @classmethod
    def decode(cls, b: bytes) -> "DigitalChannel":
        c = cls._common(b)
        tc = struct.unpack_from("<H", b, 50)[0]
        slrl = b[56] - 1 if (b[58] & 0x30) == 0x10 and b[56] else None
        return cls(raw=bytes(b), **c, colour_code=b[49] & 0x0F, timeslot=TIMESLOTS.get(b[58] & 0x03, b[58] & 0x03),
                   tx_contact=tc - 1 if tc else None, rx_group=struct.unpack_from("<H", b, 52)[0],
                   scan_list=slrl, repeater=bool(b[59]))

    READ_ONLY = ("rx_group", "scan_list")  # decoded, not verified: changes are refused, not silently dropped

    def encode(self) -> bytes:
        stored = DigitalChannel.decode(self.raw)
        for f in self.READ_ONLY:
            if getattr(self, f) != getattr(stored, f):
                raise ValueError(f"digital channel field {f!r} is read-only (not verified yet)")
        b = self._encode_common()
        if not 0 <= self.colour_code <= 15:
            raise ValueError("colour code must be 0..15")
        b[49] = (b[49] & 0xF0) | self.colour_code
        ts = TIMESLOTS_INV.get(self.timeslot)
        if ts is None:
            raise ValueError(f"timeslot must be one of {list(TIMESLOTS_INV)}")
        b[58] = (b[58] & 0xFC) | ts
        struct.pack_into("<H", b, 50, 0 if self.tx_contact is None else self.tx_contact + 1)
        rep = self.rx_hz != self.tx_hz
        b[57] = (b[57] & ~0x40 & 0xFF) | (0x40 if rep else 0)
        b[59] = 1 if rep else 0
        return bytes(b)


def tone_decode(v: int) -> str | None:
    kind, val = v >> 14, v & 0x0FFF
    if kind == 0:
        return None
    if kind == 1:
        return f"{val / 10:.1f}"
    return f"D{val:03o}{'I' if kind == 3 else 'N'}"  # DCS encoding unverified (H)


def tone_encode(t: str | None, old: int) -> int:
    if t is None:
        return old & 0x3FFF  # keep the stored frequency, clear the kind (as the CPS does)
    if t.startswith("D"):
        raise ValueError("DCS encoding not verified yet")
    v = round(float(t) * 10)
    if not 600 <= v <= 2600:
        raise ValueError(f"CTCSS {t} outside 60.0..260.0 Hz")
    return (1 << 14) | v


@dataclass
class AnalogChannel(Channel):
    rx_tone: str | None = None
    tx_tone: str | None = None
    scan_list: int | None = None  # +65 u8, 1-based, 0 = none (H: list position)

    FIELDS = {**Channel.COMMON, "rx_tone": "+44 u16 (bits14-15 kind 1=CTCSS, bits0-11 0.1 Hz)",
              "tx_tone": "+46 u16 (same)", "scan_list": "+65 u8 (1-based, 0=none)"}

    @classmethod
    def decode(cls, b: bytes) -> "AnalogChannel":
        rx, tx = struct.unpack_from("<HH", b, 44)
        return cls(raw=bytes(b), **cls._common(b), rx_tone=tone_decode(rx), tx_tone=tone_decode(tx),
                   scan_list=b[65] - 1 if b[65] else None)

    READ_ONLY = ("scan_list",)  # H: list position; refused until verified

    def encode(self) -> bytes:
        stored = AnalogChannel.decode(self.raw)
        for f in self.READ_ONLY:
            if getattr(self, f) != getattr(stored, f):
                raise ValueError(f"analog channel field {f!r} is read-only (not verified yet)")
        b = self._encode_common()
        rx, tx = struct.unpack_from("<HH", b, 44)
        struct.pack_into("<HH", b, 44, tone_encode(self.rx_tone, rx), tone_encode(self.tx_tone, tx))
        return bytes(b)


# ---------------------------------------------------------------- contacts
CALL_TYPES = {0x00: "private", 0x01: "group", 0x11: "all-call"}
CALL_TYPES_INV = {v: k for k, v in CALL_TYPES.items()}


@dataclass
class Contact:
    raw: bytes = field(repr=False)
    name: str
    call_type: str
    dmr_id: int

    FIELDS = {"name": "+4 UTF-16[16]", "call_type": "+36 u8 (0 private, 1 group, 0x11 all-call)",
              "dmr_id": "+40 u32 LE"}

    @classmethod
    def decode(cls, b: bytes) -> "Contact":
        return cls(raw=bytes(b), name=get_name(b, 4), call_type=CALL_TYPES.get(b[36], f"0x{b[36]:02x}"),
                   dmr_id=struct.unpack_from("<I", b, 40)[0])

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        put_name(b, self.name, 4)
        if self.call_type not in CALL_TYPES_INV:
            raise ValueError(f"call type must be one of {list(CALL_TYPES_INV)}")
        b[36] = CALL_TYPES_INV[self.call_type]
        if not 0 < self.dmr_id < 2**24:
            raise ValueError("DMR ID must be 1..16777215")
        struct.pack_into("<I", b, 40, self.dmr_id)
        return bytes(b)


# ---------------------------------------------------------------- channel lists (zones, scan lists)
@dataclass(frozen=True)
class ChannelRef:
    kind: str  # "digital" | "analog" | "selected"
    index: int | None  # 0-based entry index in the channel record

    def pack(self) -> bytes:
        if self.kind == "selected":
            return struct.pack("<HBB", 0xFFFF, 0, 0)
        return struct.pack("<HBB", self.index + 1, 0 if self.kind == "digital" else 1, 0)

    @classmethod
    def unpack(cls, b: bytes) -> "ChannelRef":
        idx, target, _flags = struct.unpack("<HBB", b[:4])
        if idx == 0xFFFF:
            return cls("selected", None)
        return cls("digital" if target == 0 else "analog", idx - 1)


@dataclass
class ChannelList:
    """List element: u16 unk | u16 cap | u16 n | u32 data_sz | u32 map_off | data | cap x (u16, u32)."""
    raw: bytes = field(repr=False)
    members: list[ChannelRef]

    @classmethod
    def decode(cls, b: bytes) -> "ChannelList":
        _u, cap, n, dsz, _mo = struct.unpack_from("<HHHII", b, 0)
        out = []
        for i in range(n):
            _slot, off = struct.unpack_from("<HI", b, 14 + dsz + 6 * i)
            out.append(ChannelRef.unpack(b[14 + off:14 + off + 4]))
        return cls(raw=bytes(b), members=out)

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        _u, cap, n, dsz, _mo = struct.unpack_from("<HHHII", b, 0)
        if len(self.members) > cap:
            raise ValueError(f"list holds at most {cap} channels")
        # rewrite pointers contiguously (slot i at offset 4*i), keep unused bytes
        for i, ref in enumerate(self.members):
            b[14 + 4 * i:18 + 4 * i] = ref.pack()
            struct.pack_into("<HI", b, 14 + dsz + 6 * i, i, 4 * i)
        struct.pack_into("<H", b, 4, len(self.members))
        return bytes(b)

    def same_members(self) -> bool:
        return self.encode() == self.raw


@dataclass
class Zone:
    raw: bytes = field(repr=False)
    name: str

    @classmethod
    def decode(cls, b: bytes) -> "Zone":
        return cls(raw=bytes(b), name=get_name(b))

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        put_name(b, self.name)
        return bytes(b)


ScanList = Zone  # name at +0; other fields unverified


def with_changes(obj, **kw):
    return replace(obj, **kw)


# ---------------------------------------------------------------- network (B8; HYPOTHESES until HM785 backup)
RADIO_IP = 0x054  # +0 IPv4 (network order); CPS default 192.168.10.1 (H: "radio IP")
ETHERNET = 0x31F  # HM-series only: +4 IP, +8 gateway, +12 netmask (network order); default 192.168.1.100/.1/255.255.255.0 (H)


def ipv4(b: bytes, off: int) -> str:
    return ".".join(str(x) for x in b[off:off + 4])


def network_settings(img) -> dict:
    out = {"verified": False}
    r = img.records.get(RADIO_IP)
    if r is not None and r.in_use:
        e = r.entry(0)
        out["radio_ip"] = ipv4(e, 0)          # per-device in the CPS clone list (0x054 bytes 0-12)
        out["peer_ip"] = ipv4(e, 4)           # H: PC side of the USB network (default 192.168.10.2)
        out["netmask"] = ipv4(e, 8)
    r = img.records.get(ETHERNET)
    if r is not None and r.in_use:
        e = r.entry(0)
        out["ethernet"] = {"ip": ipv4(e, 4), "gateway": ipv4(e, 8), "netmask": ipv4(e, 12)}
    return out


def contact_list_decode(b: bytes) -> list[int]:
    """Contact-slot list (RX group members): returns 0-based contact SLOTS in list order (E8)."""
    _u, cap, n, dsz, _mo = struct.unpack_from("<HHHII", b, 0)
    out = []
    for i in range(n):
        _slot, off = struct.unpack_from("<HI", b, 14 + dsz + 6 * i)
        out.append(struct.unpack_from("<H", b, 14 + off)[0] - 1)
    return out


def contact_list_encode(raw: bytes, slots: list[int]) -> bytes:
    b = bytearray(raw)
    _u, cap, n, dsz, _mo = struct.unpack_from("<HHHII", b, 0)
    if len(slots) > min(cap, dsz // 4):
        raise ValueError(f"RX group holds at most {min(cap, dsz // 4)} contacts")
    for i, s in enumerate(slots):
        struct.pack_into("<HH", b, 14 + 4 * i, s + 1, 0)
        struct.pack_into("<HI", b, 14 + dsz + 6 * i, i, 4 * i)
    struct.pack_into("<H", b, 4, len(slots))
    return bytes(b)


def last_programmed(buf) -> str | None:
    """Timestamp the radio keeps at plain offset 148: u16 year, month, day, hour, minute (radio-owned)."""
    y = struct.unpack_from("<H", buf, 148)[0]
    mo, d, h, mi = buf[150], buf[151], buf[152], buf[153]
    if not (2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31 and h < 24 and mi < 60):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d} {h:02d}:{mi:02d}"


def radio_owned_spans(img) -> list[tuple[int, int]]:
    spans = list(RADIO_OWNED_ABS)
    for t in RADIO_OWNED_RECORDS:
        r = img.records.get(t)
        if r is not None:
            spans.append((r.data_addr, r.size))
    return spans


# ---------------------------------------------------------------- provisional fields (H)
# Offsets from the HYRPS legacy layout (MIT), consistent with every HP785 value seen so far and with
# the CPS help text (TOT: 15-495 s, step 5 s, 0 = infinite; pre-alert 0-10 s). READ-ONLY until a
# CPS round confirms them (CAMPAGNE.md fase 1).
ADMIT_D = {0: "Always", 1: "Channel Free", 2: "Color Code Free"}
ADMIT_A = {0: "Always", 1: "Channel Free", 2: "CTCSS/CDCSS Correct", 3: "CTCSS/CDCSS Incorrect"}
SQL_MODE = {0: "Carrier", 1: "CTCSS/CDCSS", 2: "Optional Signaling", 3: "CTCSS/CDCSS and Optional Signaling",
            4: "CTCSS/CDCSS or Optional Signaling"}
SQL_LEVEL = {0: "Open", 1: "Normal", 2: "Tight"}


def _tot(v: int):
    return "infinite" if v == 0 else v * 5


def provisional_digital(b: bytes) -> dict:
    return {"tx_admit": ADMIT_D.get(b[44] & 3, b[44] & 3), "tot_s": _tot(b[45]), "tot_pre_alert_s": b[46],
            "tot_rekey_s": b[47], "tot_reset_s": b[48], "priority_interrupt_encode": bool(b[49] & 0x20),
            "priority_interrupt_decode": bool(b[49] & 0x40), "emergency_system": struct.unpack_from("<H", b, 54)[0],
            "auto_start_scan": bool(b[57] & 0x01), "ip_multi_site_connect": bool(b[57] & 0x20),
            "auto_start_roam": bool(b[58] & 0x04), "vox": bool(b[58] & 0x40), "option_board": bool(b[58] & 0x80)}


def provisional_analog(b: bytes) -> dict:
    return {"rx_squelch_mode": SQL_MODE.get(b[48], b[48]), "monitor_squelch_mode": SQL_MODE.get(b[49], b[49]),
            "carrier_squelch_level": SQL_LEVEL.get(b[52], b[52]), "tx_admit": ADMIT_A.get(b[53], b[53]),
            "tot_s": _tot(b[54]), "tot_pre_alert_s": b[55], "tot_rekey_s": b[56], "tot_reset_s": b[57],
            "emergency_system": b[63], "auto_start_scan": bool(b[66] & 0x01), "emphasis": bool(b[66] & 0x10),
            "compander": bool(b[66] & 0x20), "scrambler": bool(b[66] & 0x40), "vox": bool(b[67] & 0x80)}
