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
QUICK_TEXTS = 0x02C  # 25 x 512 B: UTF-16LE text, NUL-padded, up to 256 characters (CPS help; E2 + templates V)
QUICK_TEXT_CHARS = 256


def quick_text_decode(b: bytes) -> str:
    return b.decode("utf-16-le", "replace").split("\x00", 1)[0]


def quick_text_encode(text: str, size: int = 2 * QUICK_TEXT_CHARS) -> bytes:
    if len(text) > QUICK_TEXT_CHARS or any(ord(c) > 0xFFFF for c in text):
        raise ValueError(f"quick text must be at most {QUICK_TEXT_CHARS} BMP characters")
    if "\x00" in text:
        raise ValueError("quick text may not contain NUL")
    enc = text.encode("utf-16-le")
    return enc + bytes(size - len(enc))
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


# Enumerations verified by the oracle (2026-12-15, batch 2, CPS export labels). *_H = HYRPS/CPS-help
# values not yet seen in the export: decoded for display, refused for writing.
# batch 3 (2026-12-15) verified every remaining value through the export, so the *_H tables are empty.
ADMIT_D_V, ADMIT_D_H = {0: "Always Allow", 1: "Channel Free", 2: "Color Code Free"}, {}
ADMIT_A_V, ADMIT_A_H = {0: "Always Allow", 1: "Channel Free", 2: "CTCSS/CDCSS Correct", 3: "CTCSS/CDCSS Incorrect"}, {}
RXSQL_V, RXSQL_H = {0: "Carrier", 1: "CTCSS/CDCSS", 2: "Optional Signaling",
                    3: "CTCSS/CDCSS and Optional Signaling", 4: "CTCSS/CDCSS or Optional Signaling"}, {}
MONSQL_V, MONSQL_H = {0: "Carrier", 1: "CTCSS/CDCSS", 2: "Squelch Off"}, {}
CSQL_V, CSQL_H = {0: "Open", 1: "Normal", 2: "Tight"}, {}
CCSQL_V, CCSQL_H = {0: "RX Squelch Mode", 1: "Monitor Squelch Mode"}, {}          # batch 4 (the export says "Rx Sequelch")
ARMODE_V, ARMODE_H = {0: "Disable", 1: "Carrier Override", 2: "Carrier Independent", 3: "Manual Override"}, {}  # batch 4; 2 from pagesweep-all (the CPS wrote 02)
# Standard DCS codes (TIA-603, 104 codes, octal): the only codes the SDK writes.
DCS_CODES = frozenset(int(c, 8) for c in """023 025 026 031 032 036 043 047 051 053 054 065 071 072 073 074 114 115 116 122
125 131 132 134 143 145 152 155 156 162 165 172 174 205 212 223 225 226 243 244 245 246 251 252 255 261 263 265 266 271
274 306 311 315 325 331 332 343 346 351 356 364 365 371 411 412 413 423 431 432 445 446 452 454 455 462 464 465 466 503
506 516 523 526 532 546 565 606 612 624 627 631 632 654 662 664 703 712 723 731 732 734 743 754""".split())


def enum_decode(v: int, verified: dict, hypo: dict):
    return verified.get(v, hypo.get(v, v))


def enum_put(b: bytearray, off: int, mask: int, new, old, verified: dict, name: str) -> None:
    """Write an enum field only when it changes, and only with a verified value."""
    if new == old:
        return
    inv = {v: k for k, v in verified.items()}
    if new not in inv:
        raise ValueError(f"{name} {new!r} not verified for writing; allowed: {list(inv)}")
    b[off] = (b[off] & ~mask & 0xFF) | inv[new]


def u8_put(b: bytearray, off: int, new: int, old: int, lo: int, hi: int, name: str) -> None:
    """Write a u8 field only when it changes, within the range the CPS help documents (R)."""
    if new == old:
        return
    if not (isinstance(new, int) and lo <= new <= hi):
        raise ValueError(f"{name} must be {lo}..{hi}, got {new!r}")
    b[off] = new


def analog_asymmetric(rx_hz: int, tx_hz: int, rx_tone, tx_tone) -> bool:
    return rx_hz != tx_hz or rx_tone != tx_tone


def tot_decode(v: int) -> int:
    """TOT byte -> seconds; 0 = infinite (V: oracle v4, 0x0C -> 60 s, 0x0D -> 65 s in the CPS export)."""
    return v * 5


def tot_encode(s: int) -> int:
    # range from the CPS help text (R): 15..495 s in 5-s steps, 0 = infinite
    if s != 0 and not (15 <= s <= 495 and s % 5 == 0):
        raise ValueError(f"TOT must be 0 (infinite) or 15..495 s in steps of 5, got {s}")
    return s // 5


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


SPACING_V = {0: "12.5", 1: "20", 2: "25"}
REPMODE_V = {0: "Repeater Mode", 1: "Repeater Base Mode"}   # analog +68 (V: formsweep 8a)
INCALL_ADMIT_V = {0: "Always Allow", 1: "Follow TX Admit", 3: "Color Code Free"}   # digital +65 (V: pagesweep 1, the CPS wrote 00/01/03)
INCALL_ADMIT_H = {2: "Priority Interrupt"}   # combo item #2; the CPS refused it on the test channel (pagesweep 1), so read-only   # analog +33 bits3-4 (V: oracle batch 7)


@dataclass
class DigitalChannel(Channel):
    colour_code: int = 0
    timeslot: object = 1
    tx_contact: int | None = None  # contact SLOT (0-based; raw-1) - Codeplug maps slot <-> entry
    rx_group: int = 0  # raw u16 at +52 (index semantics unverified)
    scan_list: int | None = None  # 0-based list position; stored +56 = position+1, active iff +58 bit4 SET (V: 8d scanroam + 12-14 files re-read)
    roam_list: int | None = None  # 0-based roam list position; +56 = position+1 with +58 bit5 (V: CPS-PC roam check 2026-12-18); read only
    repeater: bool = True
    tot_s: int = 60               # +45 u8 x 5 s, 0 = infinite (V: oracle v4)
    tot_pre_alert_s: int = 0      # +46 u8 seconds (V: oracle v4)
    rssi_threshold_dbm: int = -113  # +74 u8, value = -byte (V: oracle v4); -124..-80 (CPS help)
    tx_admit: object = "Always Allow"  # +44 whole byte 0/1/2 (V: batch 2/3; batch 5: other values are invalid)
    talk_around: bool = False     # +57 bit1 (V: oracle batch 5, export Disable -> Enable)
    tot_rekey_s: int = 0          # +47 u8 s (V); 0..60 (CPS help)
    tot_reset_s: int = 0          # +48 u8 s (V); 0..255 (CPS help)
    # V: formsweep batch 8d (live CPS form, 2026-12-15); flags (byte, bit)
    priority_interrupt_encode: bool = False   # +49 bit5
    priority_interrupt_decode: bool = False   # +49 bit6
    emergency_alarm_indication: bool = False  # +55 bit0
    emergency_call_indication: bool = False   # +55 bit2
    auto_start_scan: bool = False             # +57 bit0
    vox: bool = False                         # +58 bit6
    in_call_tx_admit: object = "Follow TX Admit"   # +65 (0 Always Allow, 1 Follow TX Admit, 2 Priority Interrupt (H), 3 Color Code Free)
    emergency_system: int = 0                 # +54 u8 (read; 1 = first digital emergency system)

    DIGITAL_FLAGS = {"priority_interrupt_encode": (49, 0x20), "priority_interrupt_decode": (49, 0x40),
                     "emergency_alarm_indication": (55, 0x01), "emergency_call_indication": (55, 0x04),
                     "auto_start_scan": (57, 0x01), "vox": (58, 0x40)}

    FIELDS = {**Channel.COMMON, "colour_code": "+49 bits0-3", "tx_contact": "+50 u16 (contact slot+1, 0=none; slot, not list position: verified E4)",
              "rx_group": "+52 u16", "scan_list": "+56 u8 1-based list (0 = none); +58 bit4 = scan list, bit5 = roam list (exclusive; V roam check 2026-12-18)",
              "repeater": "+57 bit6 and +59", "timeslot": "+58 bits0-1 (0 TS1, 1 TS2, 2 pseudo-trunk)",
              "tot_s": "+45 u8 x 5 s (0 = infinite)", "tot_pre_alert_s": "+46 u8 s",
              "rssi_threshold_dbm": "+74 u8, -value dBm", "tx_admit": "+44 u8 (0 Always Allow, 1 Channel Free, 2 Color Code Free)", "talk_around": "+57 bit1",
              "tot_rekey_s": "+47 u8 s", "tot_reset_s": "+48 u8 s",
              **{f: f"+{o} bit{(m & -m).bit_length() - 1}" for f, (o, m) in
                 {"priority_interrupt_encode": (49, 0x20), "priority_interrupt_decode": (49, 0x40),
                  "emergency_alarm_indication": (55, 0x01), "emergency_call_indication": (55, 0x04),
                  "auto_start_scan": (57, 0x01), "vox": (58, 0x40)}.items()},
              "in_call_tx_admit": "+65 (0 Always Allow, 1 Follow TX Admit, 2 Priority Interrupt (H, read only), 3 Color Code Free)",
              "emergency_system": "+54 u8 (read only)"}

    @classmethod
    def decode(cls, b: bytes) -> "DigitalChannel":
        c = cls._common(b)
        tc = struct.unpack_from("<H", b, 50)[0]
        # V (2026-12-15, live form + re-read of the 12-14 CPS edits): the CPS shows the first list for
        # +56 = 1 with +58 bit4 set, and None for bit4 clear or +56 = 0. The 12-14 note had it inverted.
        slrl = b[56] - 1 if (b[58] & 0x10) and b[56] else None
        rl = b[56] - 1 if (b[58] & 0x20) and b[56] else None
        return cls(raw=bytes(b), **c, colour_code=b[49] & 0x0F, timeslot=TIMESLOTS.get(b[58] & 0x03, b[58] & 0x03),
                   tx_contact=tc - 1 if tc else None, rx_group=struct.unpack_from("<H", b, 52)[0],
                   scan_list=slrl, roam_list=rl, repeater=bool(b[59]), tot_s=tot_decode(b[45]), tot_pre_alert_s=b[46],
                   rssi_threshold_dbm=-b[74], tx_admit=enum_decode(b[44], ADMIT_D_V, ADMIT_D_H), talk_around=bool(b[57] & 0x02),
                   tot_rekey_s=b[47], tot_reset_s=b[48],
                   **{f: bool(b[o] & m) for f, (o, m) in cls.DIGITAL_FLAGS.items()},
                   in_call_tx_admit=enum_decode(b[65], INCALL_ADMIT_V, INCALL_ADMIT_H), emergency_system=b[54])

    READ_ONLY = ("rx_group", "emergency_system")  # rx_group index semantics not verified yet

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
        # scan list (V): +56 = position + 1 (0 = none), +58 bit4 = active; written only when it changes,
        # as the CPS does (None: +56 = 0, bit4 clear; the 12-14 CPS edit '003' saved exactly that)
        if self.roam_list != stored.roam_list:
            raise ValueError("roam lists are read only for now")
        if self.scan_list != stored.scan_list:
            if self.scan_list is not None and stored.roam_list is not None:
                raise ValueError("this channel has a roam list; a channel holds a scan list or a roam list, not both")
            if self.scan_list is None:
                if stored.roam_list is None:          # +56 also holds a roam list: leave it
                    b[56] = 0
                b[58] &= ~0x10 & 0xFF
            else:
                if not 0 <= self.scan_list <= 0xFE:
                    raise ValueError("scan_list index out of range")
                b[56] = self.scan_list + 1
                b[58] |= 0x10
        struct.pack_into("<H", b, 50, 0 if self.tx_contact is None else self.tx_contact + 1)
        # only touch (and validate) TOT bytes that actually change: an odd stored byte must survive
        # every other edit untouched (byte-identical preservation)
        if self.tot_s != stored.tot_s:
            b[45] = tot_encode(self.tot_s)
        if self.tot_pre_alert_s != stored.tot_pre_alert_s:
            if not 0 <= self.tot_pre_alert_s <= 10:   # CPS help range (R)
                raise ValueError("TOT pre-alert must be 0..10 s")
            b[46] = self.tot_pre_alert_s
        enum_put(b, 44, 0xFF, self.tx_admit, stored.tx_admit, ADMIT_D_V, "tx_admit")
        enum_put(b, 65, 0xFF, self.in_call_tx_admit, stored.in_call_tx_admit, INCALL_ADMIT_V, "in_call_tx_admit")
        for f, (o, m) in self.DIGITAL_FLAGS.items():
            if getattr(self, f) != getattr(stored, f):
                b[o] = (b[o] & ~m & 0xFF) | (m if getattr(self, f) else 0)
        if self.talk_around != stored.talk_around:
            b[57] = (b[57] & ~0x02 & 0xFF) | (0x02 if self.talk_around else 0)
        # ranges from the CPS help (R): re-key 0..60 s, reset 0..255 s, RSSI threshold -124..-80 dBm
        u8_put(b, 47, self.tot_rekey_s, stored.tot_rekey_s, 0, 60, "TOT re-key time")
        u8_put(b, 48, self.tot_reset_s, stored.tot_reset_s, 0, 255, "TOT reset time")
        if self.rssi_threshold_dbm != stored.rssi_threshold_dbm:
            u8_put(b, 74, -self.rssi_threshold_dbm, -stored.rssi_threshold_dbm, 80, 124, "RSSI threshold (dBm, negated)")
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
    return f"D{val:03o}{'I' if kind == 3 else 'N'}"  # V (oracle batch 2/3): kind 2 normal, 3 inverted, octal code


def tone_encode(t: str | None, old: int) -> int:
    if t is None:
        return old & 0x3FFF  # keep the stored frequency, clear the kind (as the CPS does)
    if t.startswith("D"):
        # V (oracle batch 2/3): bits14-15 = 2 normal / 3 inverted, low bits = the code value (written in octal)
        if len(t) != 5 or t[4] not in "NI" or not t[1:4].isdigit() or int(t[1:4], 8) not in DCS_CODES:
            raise ValueError(f"DCS must look like D023N or D023I with a standard code, got {t!r}")
        return ((3 if t[4] == "I" else 2) << 14) | int(t[1:4], 8)
    v = round(float(t) * 10)
    if not 600 <= v <= 2600:
        raise ValueError(f"CTCSS {t} outside 60.0..260.0 Hz")
    return (1 << 14) | v


@dataclass
class AnalogChannel(Channel):
    rx_tone: str | None = None
    tx_tone: str | None = None
    scan_list: int | None = None  # +65 u8, 1-based, 0 = none (V: CPS-PC edit + E2; single byte, no gate — unlike digital)
    tot_s: int = 60               # +54 u8 x 5 s, 0 = infinite (V: oracle v4)
    tot_pre_alert_s: int = 0      # +55 u8 s (V: oracle batch 2)
    tot_rekey_s: int = 0          # +56 u8 s (V); 0..60 (CPS help)
    tot_reset_s: int = 0          # +57 u8 s (V); 0..255 (CPS help)
    tx_admit: object = "Always Allow"         # +53 (V: 0/1)
    rx_squelch_mode: object = "CTCSS/CDCSS"   # +48 (V: 1/2)
    monitor_squelch_mode: object = "Carrier"  # +49 (V: 0/2)
    carrier_squelch_level: object = "Normal"  # +52 (V: 0/1/2)
    channel_change_squelch_mode: object = "RX Squelch Mode"  # +50 (V: oracle batch 4)
    auto_reset_mode: object = "Carrier Override"   # +58 (V: oracle batch 4)
    rssi_threshold_dbm: int = -124  # +74 u8, -value dBm (V: batch 4: 0x7C = -124; 0x7D left the export empty)
    auto_reset_time_s: int = 10   # +59 u8 s (V: oracle batch 3); 1..255 (CPS help)
    call_answer_time_s: int = 10  # +60 u8 s (V: oracle batch 3); 1..255 (CPS help)
    channel_spacing_khz: str = "12.5"   # +33 bits3-4: 0 12.5, 1 20, 2 25 (V: oracle batch 7)
    talk_around: bool = False     # +66 bit1 (V: batch 7)
    tail_revert: bool = True      # CTCSS Tail Revert, +69 bit3 (V: batch 7, 1 = Enable)
    tail_revert_option: str = "180"     # +67 bit1: 1 = 180, 0 = 120 (V: batch 7)
    # V: formsweep batch 8a (live CPS form, 2026-12-15); flags (byte, bit)
    emergency_alarm_indication: bool = False  # +64 bit0
    emergency_call_indication: bool = False   # +64 bit2
    auto_start_scan: bool = False             # +66 bit0
    whisper: bool = False                     # +66 bit2
    beat_shift: bool = False                  # +66 bit3
    voice_emphasis: bool = True               # +66 bit4 (Emp De-emp)
    compandor: bool = False                   # +66 bit5
    scrambler: bool = False                   # +66 bit6
    flat_audio: bool = False                  # +67 bit2
    vox: bool = False                         # +67 bit7
    repeater_mode: object = "Repeater Mode"   # +68 (0 Repeater Mode, 1 Repeater Base Mode)
    tx_to_rx_delay_s: float = 0.0             # +75 u8 x 0.1 s (0.0..25.5)

    ANALOG_FLAGS = {"emergency_alarm_indication": (64, 0x01), "emergency_call_indication": (64, 0x04),
                    "auto_start_scan": (66, 0x01), "whisper": (66, 0x04), "beat_shift": (66, 0x08), "voice_emphasis": (66, 0x10), "compandor": (66, 0x20),
                    "scrambler": (66, 0x40), "flat_audio": (67, 0x04), "vox": (67, 0x80)}

    FIELDS = {**Channel.COMMON, "rx_tone": "+44 u16 (bits14-15 kind 1=CTCSS, bits0-11 0.1 Hz)",
              "tx_tone": "+46 u16 (same)", "scan_list": "+65 u8 (1-based, 0=none; single byte, no gate)",
              "tot_s": "+54 u8 x 5 s (0 = infinite)", "tot_pre_alert_s": "+55 u8 s", "tot_rekey_s": "+56 u8 s",
              "tot_reset_s": "+57 u8 s", "tx_admit": "+53 (0 Always Allow, 1 Channel Free)",
              "rx_squelch_mode": "+48 (1 CTCSS/CDCSS, 2 Optional Signaling)",
              "monitor_squelch_mode": "+49 (0 Carrier, 1 CTCSS/CDCSS, 2 Squelch Off)",
              "carrier_squelch_level": "+52 (0 Open, 1 Normal, 2 Tight)",
              "auto_reset_time_s": "+59 u8 s", "call_answer_time_s": "+60 u8 s",
              "channel_change_squelch_mode": "+50 (0 RX Squelch Mode, 1 Monitor Squelch Mode)",
              "auto_reset_mode": "+58 (0 Disable, 1 Carrier Override, 3 Manual Override)",
              "rssi_threshold_dbm": "+74 u8, -value dBm",
              "channel_spacing_khz": "+33 bits3-4 (0 12.5, 1 20, 2 25)", "talk_around": "+66 bit1",
              "tail_revert": "+69 bit3", "tail_revert_option": "+67 bit1 (1 = 180, 0 = 120)",
              "emergency_alarm_indication": "+64 bit0", "emergency_call_indication": "+64 bit2",
              "auto_start_scan": "+66 bit0", "whisper": "+66 bit2", "beat_shift": "+66 bit3", "voice_emphasis": "+66 bit4", "compandor": "+66 bit5",
              "scrambler": "+66 bit6", "flat_audio": "+67 bit2", "vox": "+67 bit7",
              "repeater_mode": "+68 (0 Repeater Mode, 1 Repeater Base Mode)", "tx_to_rx_delay_s": "+75 u8 x 0.1 s"}

    @classmethod
    def decode(cls, b: bytes) -> "AnalogChannel":
        rx, tx = struct.unpack_from("<HH", b, 44)
        return cls(raw=bytes(b), **cls._common(b), rx_tone=tone_decode(rx), tx_tone=tone_decode(tx),
                   scan_list=b[65] - 1 if b[65] else None, tot_s=tot_decode(b[54]), tot_pre_alert_s=b[55],
                   tot_rekey_s=b[56], tot_reset_s=b[57], tx_admit=enum_decode(b[53], ADMIT_A_V, ADMIT_A_H),
                   rx_squelch_mode=enum_decode(b[48], RXSQL_V, RXSQL_H),
                   monitor_squelch_mode=enum_decode(b[49], MONSQL_V, MONSQL_H),
                   carrier_squelch_level=enum_decode(b[52], CSQL_V, CSQL_H),
                   auto_reset_time_s=b[59], call_answer_time_s=b[60],
                   channel_change_squelch_mode=enum_decode(b[50], CCSQL_V, CCSQL_H),
                   auto_reset_mode=enum_decode(b[58], ARMODE_V, ARMODE_H), rssi_threshold_dbm=-b[74],
                   channel_spacing_khz=SPACING_V.get((b[33] >> 3) & 3, f"? {(b[33] >> 3) & 3}"),
                   talk_around=bool(b[66] & 0x02), tail_revert=bool(b[69] & 0x08),
                   tail_revert_option="180" if b[67] & 0x02 else "120",
                   **{f: bool(b[o] & m) for f, (o, m) in cls.ANALOG_FLAGS.items()},
                   repeater_mode=enum_decode(b[68], REPMODE_V, {}), tx_to_rx_delay_s=b[75] / 10)

    READ_ONLY = ()

    def encode(self) -> bytes:
        stored = AnalogChannel.decode(self.raw)
        for f in self.READ_ONLY:
            if getattr(self, f) != getattr(stored, f):
                raise ValueError(f"analog channel field {f!r} is read-only (not verified yet)")
        b = self._encode_common()
        rx, tx = struct.unpack_from("<HH", b, 44)
        struct.pack_into("<HH", b, 44, tone_encode(self.rx_tone, rx), tone_encode(self.tx_tone, tx))
        # scan list (V): +65 u8, 1-based, 0 = none; no gate byte (unlike digital)
        if self.scan_list is None:
            b[65] = 0
        else:
            if not 0 <= self.scan_list <= 0xFE:
                raise ValueError("scan_list index out of range")
            b[65] = self.scan_list + 1
        if (self.rx_hz, self.tx_hz, self.rx_tone, self.tx_tone) != \
                (stored.rx_hz, stored.tx_hz, stored.rx_tone, stored.tx_tone):
            # derived "asymmetric channel" flags +66 bit7 / +67 bit3: set iff RX != TX frequency or
            # RX tone != TX tone. V: the CPS set them on load after every frequency or tone change in
            # oracle batches 2/3 and never after squelch/admit/timer changes; all 8 E2 channels fit.
            asym = analog_asymmetric(self.rx_hz, self.tx_hz, self.rx_tone, self.tx_tone)
            b[66] = (b[66] & 0x7F) | (0x80 if asym else 0)
            b[67] = (b[67] & 0xF7) | (0x08 if asym else 0)
        if self.tot_s != stored.tot_s:                   # only touch TOT when it changes
            b[54] = tot_encode(self.tot_s)
        if self.tot_pre_alert_s != stored.tot_pre_alert_s:
            if not 0 <= self.tot_pre_alert_s <= 10:      # CPS help range (R)
                raise ValueError("TOT pre-alert must be 0..10 s")
            b[55] = self.tot_pre_alert_s
        enum_put(b, 53, 0xFF, self.tx_admit, stored.tx_admit, ADMIT_A_V, "tx_admit")
        if self.channel_spacing_khz != stored.channel_spacing_khz:
            inv = {v: k for k, v in SPACING_V.items()}
            if self.channel_spacing_khz not in inv:
                raise ValueError(f"channel_spacing_khz must be one of {list(inv)}")
            b[33] = (b[33] & ~0x18 & 0xFF) | (inv[self.channel_spacing_khz] << 3)
        for name, off, bit in (("talk_around", 66, 0x02), ("tail_revert", 69, 0x08)):
            if getattr(self, name) != getattr(stored, name):
                b[off] = (b[off] & ~bit & 0xFF) | (bit if getattr(self, name) else 0)
        for f, (o, m) in self.ANALOG_FLAGS.items():
            if getattr(self, f) != getattr(stored, f):
                b[o] = (b[o] & ~m & 0xFF) | (m if getattr(self, f) else 0)
        enum_put(b, 68, 0xFF, self.repeater_mode, stored.repeater_mode, REPMODE_V, "repeater_mode")
        if self.tx_to_rx_delay_s != stored.tx_to_rx_delay_s:
            v = round(self.tx_to_rx_delay_s * 10)
            if not (0 <= v <= 255 and abs(v / 10 - self.tx_to_rx_delay_s) < 1e-9):
                raise ValueError("tx_to_rx_delay_s must be 0.0..25.5 in steps of 0.1")
            b[75] = v
        if self.tail_revert_option != stored.tail_revert_option:
            if self.tail_revert_option not in ("120", "180"):
                raise ValueError("tail_revert_option must be '120' or '180'")
            b[67] = (b[67] & ~0x02 & 0xFF) | (0x02 if self.tail_revert_option == "180" else 0)
        # ranges from the CPS help (R)
        u8_put(b, 56, self.tot_rekey_s, stored.tot_rekey_s, 0, 60, "TOT re-key time")
        u8_put(b, 57, self.tot_reset_s, stored.tot_reset_s, 0, 255, "TOT reset time")
        u8_put(b, 59, self.auto_reset_time_s, stored.auto_reset_time_s, 1, 255, "auto reset time")
        u8_put(b, 60, self.call_answer_time_s, stored.call_answer_time_s, 1, 255, "call answer time")
        enum_put(b, 50, 0xFF, self.channel_change_squelch_mode, stored.channel_change_squelch_mode, CCSQL_V,
                 "channel_change_squelch_mode")
        enum_put(b, 58, 0xFF, self.auto_reset_mode, stored.auto_reset_mode, ARMODE_V, "auto_reset_mode")
        if self.rssi_threshold_dbm != stored.rssi_threshold_dbm:
            u8_put(b, 74, -self.rssi_threshold_dbm, -stored.rssi_threshold_dbm, 80, 124, "RSSI threshold (dBm, negated)")
        enum_put(b, 48, 0xFF, self.rx_squelch_mode, stored.rx_squelch_mode, RXSQL_V, "rx_squelch_mode")
        enum_put(b, 49, 0xFF, self.monitor_squelch_mode, stored.monitor_squelch_mode, MONSQL_V, "monitor_squelch_mode")
        enum_put(b, 52, 0xFF, self.carrier_squelch_level, stored.carrier_squelch_level, CSQL_V, "carrier_squelch_level")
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

# Priority channels 1 and 2 of a scan list (record 0x06D, 4 bytes each at +37 and +41). V: CPS-PC CPS sweep
# 2026-12-20 (prio-hm785.tsv, 36 steps on HM785; HP785 None/Selected/D0 give the same bytes):
#   [type: 0 none, 1 selected, 2 a channel][u16 LE: channel index + 1, 0 otherwise][kind: 0 digital, 1 analog, 5 none]
# No other byte moves. Priority 2 may be set with priority 1 None; the CPS never offers priority 1's channel for 2.
SCAN_PRIORITY_AT = (37, 41)


def scan_priority_decode(b: bytes) -> list:
    out = []
    for at in SCAN_PRIORITY_AT:
        typ, idx, kind = b[at], struct.unpack_from("<H", b, at + 1)[0], b[at + 3]
        if typ == 1:
            out.append(ChannelRef("selected", None))
        elif typ == 2 and idx and kind in (0, 1):
            out.append(ChannelRef("digital" if kind == 0 else "analog", idx - 1))
        else:
            out.append(None)
    return out


def scan_priority_encode(b: bytes, prio: list) -> bytes:
    b = bytearray(b)
    for at, p in zip(SCAN_PRIORITY_AT, list(prio) + [None, None]):
        if p is None:
            b[at:at + 4] = bytes([0, 0, 0, 5])
        elif p.kind == "selected":
            b[at:at + 4] = bytes([1, 0, 0, 5])
        else:
            b[at] = 2
            struct.pack_into("<H", b, at + 1, p.index + 1)
            b[at + 3] = 0 if p.kind == "digital" else 1
    return bytes(b)

# Roaming (decoded, status 2: read only). Layout as in HYRPS codeplug/roam (mod.rs, list.rs) and seen in an HP785
# image made by the CPS: record 0x07A holds the lists (40 B), record 0x079 their channels.
ROAM_LISTS = 0x07A
ROAM_MEMBERS = 0x079


@dataclass
class RoamList:
    """0x07A element (40 B): name +0 (16 UTF-16 units) | RSSI threshold +32 (u8, -dBm) | +33..35 zero |
    flags +36 (bit0 Off Hook Suspends, hidden in the CPS and kept; bit1 Active Site Roam, bit2 Return To Selected CH, bit3 Follow All Master Site Config, bit4 Roaming stay) |
    RSSI offset +37 (dB) | interval +38 (s) | +39 zero."""
    raw: bytes = field(repr=False)
    name: str
    rssi_threshold_dbm: int
    rssi_offset_db: int
    interval_s: int
    active_site_roam: bool
    return_to_selected_ch: bool
    follow_all_master_site_config: bool
    roaming_stay: bool

    @classmethod
    def decode(cls, b: bytes) -> "RoamList":
        f = b[36]
        return cls(raw=bytes(b), name=get_name(b), rssi_threshold_dbm=-b[32], rssi_offset_db=b[37], interval_s=b[38],
                   active_site_roam=bool(f & 0x02), return_to_selected_ch=bool(f & 0x04),
                   follow_all_master_site_config=bool(f & 0x08), roaming_stay=bool(f & 0x10))

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        put_name(b, self.name)
        if not 0 <= -self.rssi_threshold_dbm <= 255:
            raise ValueError("rssi_threshold_dbm must be between -255 and 0")
        b[32] = -self.rssi_threshold_dbm
        f = b[36] & ~0x1E
        f |= (0x02 * self.active_site_roam) | (0x04 * self.return_to_selected_ch) | \
             (0x08 * self.follow_all_master_site_config) | (0x10 * self.roaming_stay)
        b[36], b[37], b[38] = f, self.rssi_offset_db, self.interval_s
        return bytes(b)


@dataclass
class RoamMembers:
    """0x079 element: u16 unk | u16 cap | u16 n | u32 data_sz (0x40) | u32 map_off | data: n x u16 | cap x (u16 slot, u32 off).
    A pointer is a digital channel's position + 1; 0xFFFF is <Selected> (always first). members: None = <Selected>,
    else the digital channel's 0-based position."""
    raw: bytes = field(repr=False)
    members: list

    @classmethod
    def decode(cls, b: bytes) -> "RoamMembers":
        _u, cap, n, dsz, _mo = struct.unpack_from("<HHHII", b, 0)
        out = []
        for i in range(n):
            _slot, off = struct.unpack_from("<HI", b, 14 + dsz + 6 * i)
            v = struct.unpack_from("<H", b, 14 + off)[0]
            out.append(None if v == 0xFFFF else v - 1)
        return cls(raw=bytes(b), members=out)

    def encode(self) -> bytes:
        """As the CPS saves it (V: CPS-PC roam check 2026-12-18): n pointers from +14, map entry i = (i, 2*i),
        count at +4; unused bytes kept. <Selected> must come first."""
        b = bytearray(self.raw)
        _u, cap, _n, dsz, _mo = struct.unpack_from("<HHHII", b, 0)
        if len(self.members) > cap:
            raise ValueError(f"a roam list holds at most {cap} entries (<Selected> + {cap - 1})")
        if not self.members or self.members[0] is not None or None in self.members[1:]:
            raise ValueError("a roam list starts with <Selected>, once")
        for i, m in enumerate(self.members):
            if m is not None and not 0 <= m < 0xFFFE:
                raise ValueError("roam member out of range")
            struct.pack_into("<H", b, 14 + 2 * i, 0xFFFF if m is None else m + 1)
            struct.pack_into("<HI", b, 14 + dsz + 6 * i, i, 2 * i)
        struct.pack_into("<H", b, 4, len(self.members))
        return bytes(b)


ROAM_FLAGS = {"ip_site_connect": (57, 0x20), "auto_start_roam": (58, 0x04)}   # V: CPS-PC roam check 2026-12-18


def set_channel_roam(raw: bytes, roam_list: int | None, auto_start: bool = True) -> bytes:
    """A digital channel's roam list (0-based position, None = none) as the CPS writes it: +56 = position + 1,
    +58 bit5 set and bit4 (scan) clear, +58 bit2 = Auto Start Roam, and +57 bit5 IP Site Connect on (the CPS offers a
    channel to a roam list only with it on). None clears +56 and bits 5 and 2 of +58; IP Site Connect is left as is."""
    b = bytearray(raw)
    if roam_list is None:
        if b[58] & 0x20:
            b[56] = 0
            b[58] &= ~0x24 & 0xFF
        return bytes(b)
    if not 0 <= roam_list <= 0xFE:
        raise ValueError("roam list index out of range")
    b[56] = roam_list + 1
    b[58] = (b[58] & ~0x34 & 0xFF) | 0x20 | (0x04 if auto_start else 0)
    b[57] |= 0x20
    return bytes(b)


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
# Offsets from the HYRPS legacy layout (MIT), consistent with every HP785 value seen so far.
# READ-ONLY until the oracle confirms them (TOT, pre-alert, re-key, reset, TX admit, squelch moved
# to the channel classes on 2026-12-15).
def provisional_digital(b: bytes) -> dict:
    return {"priority_interrupt_encode": bool(b[49] & 0x20),
            "priority_interrupt_decode": bool(b[49] & 0x40), "emergency_system": struct.unpack_from("<H", b, 54)[0],
            "auto_start_scan": bool(b[57] & 0x01), "ip_multi_site_connect": bool(b[57] & 0x20),
            "auto_start_roam": bool(b[58] & 0x04), "vox": bool(b[58] & 0x40), "option_board": bool(b[58] & 0x80)}


def provisional_analog(b: bytes) -> dict:
    return {"emergency_system": b[63], "auto_start_scan": bool(b[66] & 0x01), "emphasis": bool(b[66] & 0x10),
            "compander": bool(b[66] & 0x20), "scrambler": bool(b[66] & 0x40), "vox": bool(b[67] & 0x80)}
