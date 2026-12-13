# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Semantic view of an H-series codeplug, with lossless editing, validation and diff.

Codeplug.from_packed(blob) / Codeplug(plain). Reading never changes bytes; to_plain() of an
unedited codeplug is byte-identical to its input (tested). Edits go through set_*/add_*/remove_*
methods, which patch only the fields they own.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import asdict, dataclass

from . import entities as E
from . import image as I
from .records import Image


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    where: str
    message: str


class Codeplug:
    def __init__(self, plain: bytes):
        self.img = Image(plain)
        self.original_sha256 = hashlib.sha256(plain).hexdigest()

    @classmethod
    def from_packed(cls, blob: bytes) -> "Codeplug":
        return cls(I.unpack(blob))

    # ------------------------------------------------------------ identity
    @property
    def model(self) -> str:
        return I.model(self.img.buf)

    def to_plain(self) -> bytes:
        return self.img.bytes()

    def to_packed(self) -> bytes:
        return I.pack(self.to_plain())

    def sha256(self) -> str:
        return hashlib.sha256(self.img.buf).hexdigest()

    def capabilities(self) -> dict:
        def cap(t):
            r = self.img.records.get(t)
            return None if r is None else {"capacity": r.capacity, "in_use": r.in_use, "element_size": r.element_size}
        band = self.band_limits()
        return {"model": self.model, "band_mhz": [band[0] / 1e6, band[1] / 1e6] if band else None, "digital_channels": cap(E.DIGITAL_CHANNELS), "analog_channels": cap(E.ANALOG_CHANNELS),
                "zones": cap(E.ZONES), "scan_lists": cap(E.SCAN_LISTS), "contacts": cap(E.CONTACTS),
                "records": len(self.img.records)}

    # ------------------------------------------------------------ lists
    def _rec(self, t):
        return self.img.record(t)

    def _contact_slot_to_entry(self) -> dict[int, int]:
        r = self._rec(E.CONTACTS)
        return {r.mapping(i)[0]: i for i in range(r.in_use)}

    def digital_channels(self) -> list[E.DigitalChannel]:
        """tx_contact is returned as contact LIST POSITION (0-based); stored on the radio as slot."""
        s2e = self._contact_slot_to_entry()
        out = []
        for b in self._rec(E.DIGITAL_CHANNELS).entries():
            c = E.DigitalChannel.decode(b)
            if c.tx_contact is not None:
                c.tx_contact = s2e.get(c.tx_contact, -1 - c.tx_contact)  # negative = dangling slot
            out.append(c)
        return out

    def analog_channels(self) -> list[E.AnalogChannel]:
        return [E.AnalogChannel.decode(b) for b in self._rec(E.ANALOG_CHANNELS).entries()]

    def contacts(self) -> list[E.Contact]:
        return [E.Contact.decode(b) for b in self._rec(E.CONTACTS).entries()]

    def zones(self) -> list[tuple[E.Zone, E.ChannelList]]:
        z, zl = self._rec(E.ZONES), self._rec(E.ZONE_LISTS)
        return [(E.Zone.decode(z.entry(i)), E.ChannelList.decode(zl.entry(i))) for i in range(z.in_use)]

    def scan_lists(self) -> list[tuple[E.Zone, E.ChannelList]]:
        s, sl = self._rec(E.SCAN_LISTS), self._rec(E.SCAN_MEMBERS)
        return [(E.ScanList.decode(s.entry(i)), E.ChannelList.decode(sl.entry(i))) for i in range(s.in_use)]

    def radio_name(self) -> str | None:
        r = self.img.records.get(E.GENERAL)
        return E.get_name(r.entry(0)) if r is not None and r.in_use else None

    def set_radio_name(self, name: str) -> None:
        r = self._rec(E.GENERAL)
        b = bytearray(r.entry(0))
        E.put_name(b, name)
        r.write_entry(0, bytes(b))

    def band_limits(self) -> tuple[int, int] | None:
        """Frequency band of this radio variant: record 0x001 +44/+48 (u32 Hz). Verified against the
        CPS templates of 7 HP785 band variants (U1 400-470, Uv 350-470, V1 136-174 MHz, ...)."""
        r = self.img.records.get(0x001)
        if r is None or not r.in_use or r.element_size < 52:
            return None
        lo, hi = struct.unpack_from("<II", r.entry(0), 44)
        return (lo, hi) if 30_000_000 <= lo < hi <= 1_000_000_000 else None

    def radio_id(self) -> int | None:
        r = self.img.records.get(E.RADIO_ID)
        return struct.unpack_from("<I", r.entry(0), 0)[0] if r is not None and r.in_use else None

    def set_radio_id(self, rid: int) -> None:
        if not 1 <= rid <= 16_776_415:
            raise ValueError("DMR radio ID must be 1..16776415")
        r = self._rec(E.RADIO_ID)
        b = bytearray(r.entry(0))
        struct.pack_into("<I", b, 0, rid)
        r.write_entry(0, bytes(b))

    def adopt_radio_owned(self, other: "Codeplug") -> None:
        """Copy the regions the CPS never overwrites (radio-owned) from another image of the same radio."""
        for a, n in E.radio_owned_spans(other.img):
            self.img.buf[a:a + n] = other.img.buf[a:a + n]

    def rx_groups(self) -> list[dict]:
        """RX group lists: name and member contacts (as contact list positions)."""
        g, m = self.img.records.get(E.RX_GROUPS), self.img.records.get(E.RX_GROUP_MEMBERS)
        if g is None or m is None:
            return []
        s2e = self._contact_slot_to_entry()
        out = []
        for i in range(g.in_use):
            slots = E.contact_list_decode(m.entry(i)) if i < m.in_use else []
            out.append({"name": E.get_name(g.entry(i)), "members": [s2e.get(sl, -1 - sl) for sl in slots]})
        return out

    def set_rx_group_members(self, i: int, contact_positions: list[int]) -> None:
        r = self._rec(E.CONTACTS)
        slots = []
        for pos in contact_positions:
            if not 0 <= pos < r.in_use:
                raise ValueError(f"contact {pos + 1} does not exist")
            slots.append(r.mapping(pos)[0])
        m = self._rec(E.RX_GROUP_MEMBERS)
        new = E.contact_list_encode(m.entry(i), slots)
        if E.contact_list_decode(new) != E.contact_list_decode(m.entry(i)):
            m.write_entry(i, new)

    def channel(self, ref: E.ChannelRef):
        if ref.kind == "selected":
            return None
        lst = self.digital_channels() if ref.kind == "digital" else self.analog_channels()
        return lst[ref.index] if 0 <= ref.index < len(lst) else None

    # ------------------------------------------------------------ edits
    def _to_stored(self, ch: E.DigitalChannel) -> E.DigitalChannel:
        if ch.tx_contact is None:
            return ch
        if ch.tx_contact < 0:  # dangling slot from decode: keep as stored
            return E.with_changes(ch, tx_contact=-1 - ch.tx_contact)
        r = self._rec(E.CONTACTS)
        if not 0 <= ch.tx_contact < r.in_use:
            raise ValueError(f"contact {ch.tx_contact + 1} does not exist")
        return E.with_changes(ch, tx_contact=r.mapping(ch.tx_contact)[0])

    def set_digital_channel(self, i: int, ch: E.DigitalChannel) -> None:
        self._rec(E.DIGITAL_CHANNELS).write_entry(i, self._to_stored(ch).encode())

    def set_analog_channel(self, i: int, ch: E.AnalogChannel) -> None:
        self._rec(E.ANALOG_CHANNELS).write_entry(i, ch.encode())

    def set_contact(self, i: int, c: E.Contact) -> None:
        self._rec(E.CONTACTS).write_entry(i, c.encode())

    def set_zone(self, i: int, zone: E.Zone | None = None, members: list[E.ChannelRef] | None = None) -> None:
        if zone is not None:
            self._rec(E.ZONES).write_entry(i, zone.encode())
        if members is not None:
            zl = self._rec(E.ZONE_LISTS)
            cl = E.ChannelList.decode(zl.entry(i))
            if cl.members != members:
                cl.members = list(members)
                zl.write_entry(i, cl.encode())

    # ------------------------------------------------------------ companion records (H, see entities)
    def _companion_counts(self) -> list[str]:
        """Count rules the CPS keeps; returns a list of violations (empty = consistent)."""
        R, bad = self.img.records, []
        c = R.get(E.CHANNEL_COMPANION)
        if c is not None:
            n = self._rec(E.DIGITAL_CHANNELS).in_use + self._rec(E.ANALOG_CHANNELS).in_use + 1
            if c.in_use != n:
                bad.append(f"0x0AD has {c.in_use} entries, expected channels+1 = {n}")
        for t in E.ZONE_COMPANIONS:
            r = R.get(t)
            if r is not None and r.in_use != self._rec(E.ZONES).in_use:
                bad.append(f"0x{t:03X} has {r.in_use} entries, expected zones = {self._rec(E.ZONES).in_use}")
        return bad

    def _companion_add_channel(self) -> None:
        c = self.img.records.get(E.CHANNEL_COMPANION)
        if c is not None:
            c.append_entry(c.entry(c.in_use - 1))

    def _companion_remove_channel(self) -> None:
        c = self.img.records.get(E.CHANNEL_COMPANION)
        if c is not None:
            c.remove_entry(c.in_use - 1)  # entries are identical ("None")

    def _companion_add_zone(self, zone_slot: int) -> None:
        for t in E.ZONE_COMPANIONS:
            r = self.img.records.get(t)
            if r is None:
                continue
            b = bytearray(r.entry(r.in_use - 1))
            if t == 0x09E:
                struct.pack_into("<H", b, 0, zone_slot)  # own zone slot
                struct.pack_into("<H", b, 4, 0)  # empty list, as on the HP785
            r.append_entry(bytes(b))

    def _companion_remove_zone(self, i: int) -> None:
        for t in E.ZONE_COMPANIONS:
            r = self.img.records.get(t)
            if r is not None:
                r.remove_entry(i)

    def add_digital_channel(self, template_index: int = 0, **fields) -> int:
        """New digital channel = copy of an existing one (all unknown bytes from it) with `fields` set."""
        rec = self._rec(E.DIGITAL_CHANNELS)
        base = self.digital_channels()[template_index]
        n = rec.append_entry(self._to_stored(E.with_changes(base, **fields)).encode())
        self._companion_add_channel()
        return n

    def add_analog_channel(self, template_index: int = 0, **fields) -> int:
        rec = self._rec(E.ANALOG_CHANNELS)
        base = E.AnalogChannel.decode(rec.entry(template_index))
        n = rec.append_entry(E.with_changes(base, **fields).encode())
        self._companion_add_channel()
        return n

    def add_contact(self, template_index: int = 0, **fields) -> int:
        rec = self._rec(E.CONTACTS)
        base = E.Contact.decode(rec.entry(template_index))
        return rec.append_entry(E.with_changes(base, **fields).encode())

    def _rewrite_lists(self, fn) -> None:
        """Apply fn(list[ChannelRef]) -> list[ChannelRef] to every zone and scan member list."""
        for rec_t in (E.ZONE_LISTS, E.SCAN_MEMBERS):
            r = self._rec(rec_t)
            for i in range(r.in_use):
                cl = E.ChannelList.decode(r.entry(i))
                new = fn(list(cl.members))
                if new != cl.members:
                    cl.members = new
                    r.write_entry(i, cl.encode())

    def remove_channel(self, kind: str, i: int, force_from_lists: bool = False) -> None:
        """Remove channel entry i and re-index all zone/scan references to later channels.

        Refuses if the channel is still a member of a zone or scan list, unless force_from_lists.
        """
        rtype = E.DIGITAL_CHANNELS if kind == "digital" else E.ANALOG_CHANNELS
        users = [z.name for z, cl in self.zones() + self.scan_lists() if any(m.kind == kind and m.index == i for m in cl.members)]
        if users and not force_from_lists:
            raise ValueError(f"channel is a member of {users}; remove it there first or use force_from_lists")

        def fix(ms):
            out = []
            for m in ms:
                if m.kind == kind and m.index == i:
                    continue
                if m.kind == kind and m.index is not None and m.index > i:
                    m = E.ChannelRef(kind, m.index - 1)
                out.append(m)
            return out
        self._rewrite_lists(fix)
        self._rec(rtype).remove_entry(i)
        self._companion_remove_channel()

    def remove_contact(self, i: int) -> None:
        r = self._rec(E.CONTACTS)
        users = [c.name for c in self.digital_channels() if c.tx_contact == i]
        if users:
            raise ValueError(f"contact is the TX contact of {users}")
        r.remove_entry(i)  # channels reference slots, which do not move

    def add_zone(self, name: str, members: list[E.ChannelRef], template_index: int = 0) -> int:
        z, zl = self._rec(E.ZONES), self._rec(E.ZONE_LISTS)
        if z.in_use != zl.in_use:
            raise ValueError("zone and zone-list counts differ; refusing to edit")
        zone = E.with_changes(E.Zone.decode(z.entry(template_index)), name=name)
        cl = E.ChannelList.decode(zl.entry(template_index))
        cl.members = list(members)
        n = z.append_entry(zone.encode())
        m = zl.append_entry(cl.encode())
        if n != m:
            raise RuntimeError("zone and zone-list entries out of step")
        self._companion_add_zone(z.entry_slot(n))
        return n

    def remove_zone(self, i: int) -> None:
        self._rec(E.ZONES).remove_entry(i)
        self._rec(E.ZONE_LISTS).remove_entry(i)
        self._companion_remove_zone(i)

    # ------------------------------------------------------------ validation
    def validate(self) -> list[Issue]:
        out: list[Issue] = []
        for msg in self._companion_counts():
            out.append(Issue("error", "companion records", msg))
        dc = self.img.directory_check()
        if not dc["ok"]:
            out.append(Issue("error", "record directory", f"{dc['mismatches']} directory entries do not match records"))
        dig, ana, con = self.digital_channels(), self.analog_channels(), self.contacts()

        def check_ref(where, ref):
            if ref.kind == "selected":
                return
            n = len(dig) if ref.kind == "digital" else len(ana)
            if not 0 <= ref.index < n:
                out.append(Issue("error", where, f"refers to {ref.kind} channel {ref.index + 1}, only {n} exist"))

        for i, ch in enumerate(dig):
            w = f"digital channel {i + 1} ({ch.name})"
            if ch.tx_contact is not None and not 0 <= ch.tx_contact < len(con):  # negative = dangling
                out.append(Issue("error", w, f"TX contact {ch.tx_contact + 1} does not exist ({len(con)} contacts)"))
            if ch.scan_list is not None and ch.scan_list >= self._rec(E.SCAN_LISTS).in_use:  # list position (H)
                out.append(Issue("error", w, f"scan list {ch.scan_list + 1} does not exist"))
            if not isinstance(ch.timeslot, (int, str)) or ch.timeslot not in E.TIMESLOTS_INV:
                out.append(Issue("warning", w, f"unknown timeslot value {ch.timeslot}"))
        band = self.band_limits()
        for i, ch in enumerate([*dig, *ana]):
            for f in ("rx_hz", "tx_hz"):
                v = getattr(ch, f)
                if band is not None and not band[0] <= v <= band[1]:
                    out.append(Issue("error", f"channel {ch.name}",
                                     f"{f} {v / 1e6:.5f} MHz outside this radio's band {band[0] / 1e6:g}-{band[1] / 1e6:g} MHz"))
                elif band is None and not 136_000_000 <= v <= 941_000_000:
                    out.append(Issue("warning", f"channel {ch.name}", f"{f} {v} outside 136-941 MHz"))
        for g in self.rx_groups():
            if any(m < 0 for m in g["members"]):
                out.append(Issue("error", f"RX group {g['name']}", "refers to a contact slot that is not in use"))
        for zi, (z, cl) in enumerate(self.zones()):
            for m in cl.members:
                check_ref(f"zone {zi + 1} ({z.name})", m)
        for si, (s, cl) in enumerate(self.scan_lists()):
            for m in cl.members:
                check_ref(f"scan list {si + 1} ({s.name})", m)
        names = [c.name for c in dig + ana]
        for n in {n for n in names if names.count(n) > 1}:
            out.append(Issue("warning", "channels", f"duplicate channel name {n!r}"))
        return out

    # ------------------------------------------------------------ export / diff
    def to_dict(self) -> dict:
        con = self.contacts()
        rxg = self.rx_groups()

        def ch(c):
            d = asdict(c)
            raw = d.pop("raw")
            if isinstance(c, E.DigitalChannel):
                d["unverified"] = E.provisional_digital(raw)
            elif isinstance(c, E.AnalogChannel):
                d["unverified"] = E.provisional_analog(raw)
            return d
        return {
            "model": self.model,
            "digital_channels": [{**ch(c), "tx_contact": (con[c.tx_contact].name if c.tx_contact is not None and 0 <= c.tx_contact < len(con) else c.tx_contact),
                                  "rx_group": (rxg[c.rx_group - 1]["name"] if 0 < c.rx_group <= len(rxg) else None)} for c in self.digital_channels()],
            "analog_channels": [ch(c) for c in self.analog_channels()],
            "contacts": [ch(c) for c in self.contacts()],
            "zones": [{"name": z.name, "members": [self._ref_name(m) for m in cl.members]} for z, cl in self.zones()],
            "scan_lists": [{"name": s.name, "members": [self._ref_name(m) for m in cl.members]} for s, cl in self.scan_lists()],
            "rx_groups": [{"name": g["name"], "members": [con[m].name if 0 <= m < len(con) else f"#slot{-1 - m}?" for m in g["members"]]}
                          for g in self.rx_groups()],
            "general": {"radio_name": self.radio_name(), "radio_id": self.radio_id(),
                        "last_cps_programming": E.last_programmed(self.img.buf)},  # H: not updated by our writes
            "network": E.network_settings(self.img),
        }

    def _ref_name(self, ref: E.ChannelRef) -> str:
        if ref.kind == "selected":
            return "<selected>"
        c = self.channel(ref)
        return f"{ref.kind}:{c.name}" if c else f"{ref.kind}:#{ref.index + 1}?"


def diff(a: Codeplug | dict, b: Codeplug | dict) -> list[dict]:
    """Semantic diff of two codeplugs (or their to_dict()), by section and entry name."""
    da = a.to_dict() if isinstance(a, Codeplug) else a
    db = b.to_dict() if isinstance(b, Codeplug) else b
    out = []
    for sec in ("digital_channels", "analog_channels", "contacts", "zones", "scan_lists"):
        ia = {e["name"]: e for e in da.get(sec, [])}
        ib = {e["name"]: e for e in db.get(sec, [])}
        for n in ia.keys() - ib.keys():
            out.append({"section": sec, "name": n, "change": "removed"})
        for n in ib.keys() - ia.keys():
            out.append({"section": sec, "name": n, "change": "added", "value": ib[n]})
        for n in ia.keys() & ib.keys():
            fa, fb = ia[n], ib[n]
            for k in sorted(fa.keys() | fb.keys()):
                if fa.get(k) != fb.get(k):
                    out.append({"section": sec, "name": n, "change": "modified", "field": k,
                                "old": fa.get(k), "new": fb.get(k)})
        order_a = [e["name"] for e in da.get(sec, []) if e["name"] in ib]
        order_b = [e["name"] for e in db.get(sec, []) if e["name"] in ia]
        if order_a != order_b:
            out.append({"section": sec, "change": "reordered"})
    return sorted(out, key=lambda d: (d["section"], d.get("name", ""), d.get("field", "")))


def byte_diff(a: bytes, b: bytes, img: Image | None = None) -> dict:
    """Changed byte count, attributed to record types when an Image is given."""
    n = min(len(a), len(b))
    changed = [i for i in range(n) if a[i] != b[i]]
    per = {}
    if img is not None:
        spans = sorted((r.addr, r.end, r.type) for r in [*img.records.values(), *img.duplicates])
        j = 0
        for x in changed:
            while j < len(spans) and spans[j][1] <= x:
                j += 1
            key = f"0x{spans[j][2]:03X}" if j < len(spans) and spans[j][0] <= x else "outside"
            per[key] = per.get(key, 0) + 1
    return {"changed_bytes": len(changed) + abs(len(a) - len(b)), "per_record": per}
