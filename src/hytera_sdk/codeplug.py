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
from .records import HDR, Image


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

    def roam_lists(self) -> list[tuple[E.RoamList, E.RoamMembers]]:
        """Roam lists with their channels. Empty when the image has no roam records."""
        r, m = self.img.records.get(E.ROAM_LISTS), self.img.records.get(E.ROAM_MEMBERS)
        if r is None or m is None:
            return []
        return [(E.RoamList.decode(r.entry(i)), E.RoamMembers.decode(m.entry(i))) for i in range(min(r.in_use, m.in_use))]

    def set_roam_list(self, i: int, roam: E.RoamList | None = None, members: list | None = None) -> None:
        """Set an EXISTING roam list's settings (0x07A) and/or members (0x079: None = <Selected>, else a digital
        channel's 0-based position). No count change. (V: layout from the CPS-PC roam check 2026-12-18.)"""
        if roam is not None:
            self._rec(E.ROAM_LISTS).write_entry(i, roam.encode())
        if members is not None:
            r = self._rec(E.ROAM_MEMBERS)
            m = E.RoamMembers.decode(r.entry(i))
            m.members = list(members)
            b = m.encode()
            if b != r.entry(i):
                r.write_entry(i, b)

    def add_roam_list(self, roam: E.RoamList, members: list, template_index: int = 0) -> int:
        """A new roam list: copies of an existing 0x07A / 0x079 element with the new settings and members.
        V (CPS-PC roam check, CPS 'Add'): only the in_use of 0x07A and 0x079 changed among the watched records.
        H: no other record counts roam lists."""
        r, m = self._rec(E.ROAM_LISTS), self._rec(E.ROAM_MEMBERS)
        if r.in_use != m.in_use or not r.in_use:
            raise ValueError("roam list and member counts differ (or there is no list to copy); refusing to edit")
        base = E.RoamMembers.decode(m.entry(template_index))
        base.members = list(members)
        n = r.append_entry(E.with_changes(roam, raw=r.entry(template_index)).encode())
        k = m.append_entry(base.encode())
        if n != k:
            raise RuntimeError("roam list and member entries out of step")
        self._set_list_self_slot(m, k)
        return n

    def set_channel_roam(self, i: int, roam_list: int | None, auto_start: bool = True) -> None:
        """Digital channel i joins roam list `roam_list` (its scan list, if any, is replaced: a channel holds one)."""
        rec = self._rec(E.DIGITAL_CHANNELS)
        if roam_list is not None and not 0 <= roam_list < self._rec(E.ROAM_LISTS).in_use:
            raise ValueError(f"roam list {roam_list + 1} does not exist")
        b = E.set_channel_roam(rec.entry(i), roam_list, auto_start)
        if b != rec.entry(i):
            rec.write_entry(i, b)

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

    def quick_texts(self) -> list[str]:
        r = self.img.records.get(E.QUICK_TEXTS)
        return [E.quick_text_decode(r.entry(i)) for i in range(r.in_use)] if r is not None else []

    def set_quick_text(self, i: int, text: str) -> None:
        """Change the text of an EXISTING quick text (no count change; add/remove wait for a structural test)."""
        r = self._rec(E.QUICK_TEXTS)
        r.write_entry(i, E.quick_text_encode(text, r.element_size))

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

    def add_rx_group(self, name: str, contact_positions: list[int], template_index: int = 0) -> int:
        """New RX group = copy of an existing one with a new name and members. RX groups have no
        count-companion (V: oracle batch 7 structural add touched only 0x06C + 0x02B); the member
        list element gets its own slot at +0 like every list element."""
        g, m = self._rec(E.RX_GROUPS), self._rec(E.RX_GROUP_MEMBERS)
        if g.in_use != m.in_use:
            raise ValueError("RX group name and member-list counts differ; refusing to edit")
        name_el = bytearray(g.entry(template_index))
        E.put_name(name_el, name)
        n = g.append_entry(bytes(name_el))
        k = m.append_entry(m.entry(template_index))
        if n != k:
            raise RuntimeError("RX group name and member entries out of step")
        self._set_list_self_slot(m, k)
        self.set_rx_group_members(n, contact_positions)
        return n

    def remove_rx_group(self, i: int) -> None:
        """Remove RX group i. Channels refer to RX groups by list position (+52), a field the SDK does not
        write yet, so removal is refused while any channel uses group i or a later one."""
        users = [c.name for c in self.digital_channels() if c.rx_group and c.rx_group - 1 >= i]
        if users:
            raise ValueError(f"RX group {i + 1} or a later one is used by {users[:5]}; cannot re-index them yet")
        self._rec(E.RX_GROUPS).remove_entry(i)
        self._rec(E.RX_GROUP_MEMBERS).remove_entry(i)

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
                self._set_zone_count(i, len(members))

    def _set_zone_count(self, i: int, n: int) -> None:
        """0x024 +32 u16 = zone member count. V: equals the member count on all 4 zones of the E2
        radio, and the CPS updated it on a membership edit (CPS-PC, historic img02->03). CPS factory
        templates leave it 0 (also accepted), but after an edit the CPS writes the real count, so do
        the same rather than leave a stale non-zero value."""
        z = self._rec(E.ZONES)
        b = bytearray(z.entry(i))
        struct.pack_into("<H", b, 32, n)
        z.write_entry(i, bytes(b))

    @staticmethod
    def _scan_members(members: list[E.ChannelRef]) -> list[E.ChannelRef]:
        """Member 0 of a scan list is always 'Selected' (the currently selected channel): every CPS-made
        list has it, and the CPS replaces a real channel there with 'Selected' (V: semprobe on the
        accepted Belgian import, 11 lists lost their first channel). Prepend it when missing; it counts
        toward the list's capacity (32 entries = Selected + 31 channels)."""
        rest = [m for m in members if m.kind != "selected"]
        return [E.ChannelRef("selected", None)] + rest

    def scan_priority(self, i: int) -> list:
        """Priority channels 1 and 2 of scan list i: None, ChannelRef('selected') or a channel (entities)."""
        return E.scan_priority_decode(self._rec(E.SCAN_LISTS).entry(i))

    def set_scan_priority(self, i: int, prio: list) -> None:
        """Set priority channels 1 and 2 of scan list i. A channel must be a member of the list, and 2 not the
        same channel as 1 (the CPS offers neither)."""
        members = self.scan_lists()[i][1].members
        chans = [p for p in prio if p is not None and p.kind != "selected"]
        for p in chans:
            if p not in members:
                raise ValueError(f"priority channel {p.kind} {p.index} is not a member of the scan list")
        if len(chans) == 2 and chans[0] == chans[1]:
            raise ValueError("priority channel 2 cannot be the same channel as 1")
        r = self._rec(E.SCAN_LISTS)
        r.write_entry(i, E.scan_priority_encode(r.entry(i), prio))

    def set_scan_list(self, i: int, name: str | None = None, members: list[E.ChannelRef] | None = None) -> None:
        """Set an EXISTING scan list's name (0x06D) and/or members (0x04D). No count change,
        so no companion record is affected (same codec as zones; member list cap 32)."""
        if name is not None:
            s = E.with_changes(E.ScanList.decode(self._rec(E.SCAN_LISTS).entry(i)), name=name)
            self._rec(E.SCAN_LISTS).write_entry(i, s.encode())
        if members is not None:
            sm = self._rec(E.SCAN_MEMBERS)
            cl = E.ChannelList.decode(sm.entry(i))
            members = self._scan_members(members)
            if cl.members != members:
                cl.members = list(members)
                sm.write_entry(i, cl.encode())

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
        n = rec.append_entry(E.with_changes(base, **fields).encode())
        self._relink_contacts()
        return n

    def _relink_contacts(self) -> None:
        """Contacts form a circular doubly linked list in entry order: element +0 u16 = slot of the
        previous entry, +2 u16 = slot of the next one (V: every CPS-written radio image, 14/14 on E2;
        CPS factory templates leave them 0 and the CPS normalises on load). Rebuild after add/remove,
        as the CPS would, because a radio written directly gets no CPS normalisation."""
        r = self._rec(E.CONTACTS)
        n = r.in_use
        slots = [r.entry_slot(i) for i in range(n)]
        for i in range(n):
            b = bytearray(r.entry(i))
            struct.pack_into("<HH", b, 0, slots[(i - 1) % n], slots[(i + 1) % n])
            r.write_entry(i, bytes(b))

    def contact_links_ok(self) -> bool:
        """True if the contact list links follow the CPS rule, or are all zero (template convention)."""
        r = self.img.records.get(E.CONTACTS)
        if r is None or r.in_use == 0:
            return True
        n = r.in_use
        slots = [r.entry_slot(i) for i in range(n)]
        links = [struct.unpack_from("<HH", r.entry(i), 0) for i in range(n)]
        return all(lk == (0, 0) for lk in links) or \
            all(links[i] == (slots[(i - 1) % n], slots[(i + 1) % n]) for i in range(n))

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
        for j in range(self._rec(E.SCAN_LISTS).in_use):     # priority channels point at channels by index too
            old = self.scan_priority(j)
            new = [p if p is None or p.kind != kind or p.index < i else (None if p.index == i else E.ChannelRef(kind, p.index - 1))
                   for p in old]
            if new != old:
                r = self._rec(E.SCAN_LISTS)
                r.write_entry(j, E.scan_priority_encode(r.entry(j), new))
        self._rec(rtype).remove_entry(i)
        self._companion_remove_channel()

    def remove_contact(self, i: int) -> None:
        r = self._rec(E.CONTACTS)
        users = [c.name for c in self.digital_channels() if c.tx_contact == i]
        if users:
            raise ValueError(f"contact is the TX contact of {users}")
        r.remove_entry(i)  # channels reference slots, which do not move
        if r.in_use:
            self._relink_contacts()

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
        self._set_list_self_slot(zl, m)
        self._set_zone_count(n, len(members))
        self._companion_add_zone(z.entry_slot(n))
        return n

    def remove_zone(self, i: int) -> None:
        self._rec(E.ZONES).remove_entry(i)
        self._rec(E.ZONE_LISTS).remove_entry(i)
        self._companion_remove_zone(i)

    def add_scan_list(self, name: str, members: list[E.ChannelRef], template_index: int = 0) -> int:
        """New scan list = copy of an existing one (keeps its settings bytes) with name + members.
        Scan lists have NO count-companion (verified: template vs E2, 2026-12-14), so only the
        0x06D + 0x04D entries and the record directory change."""
        s, sm = self._rec(E.SCAN_LISTS), self._rec(E.SCAN_MEMBERS)
        if s.in_use != sm.in_use:
            raise ValueError("scan list and member-list counts differ; refusing to edit")
        sl = E.with_changes(E.ScanList.decode(s.entry(template_index)), name=name)
        cl = E.ChannelList.decode(sm.entry(template_index))
        cl.members = self._scan_members(members)
        n = s.append_entry(E.scan_priority_encode(sl.encode(), [None, None]))   # never the copied list's priorities
        m = sm.append_entry(cl.encode())
        if n != m:
            raise RuntimeError("scan list and member-list entries out of step")
        self._set_list_self_slot(sm, m)
        return n

    @staticmethod
    def _set_list_self_slot(rec, i: int) -> None:
        """A list element starts with a u16 that equals its own physical slot in every CPS-made image
        (V: 1,688/1,688 template and 88/88 backup list elements of 0x023/0x04D/0x02B). It looks like an
        id given at creation: the CPS does not correct a copied value on save (oracle batch 7 readadds:
        both elements kept 0 after a slot swap). The SDK gives a new element its own slot, as every
        CPS-made image has it."""
        b = bytearray(rec.entry(i))
        struct.pack_into("<H", b, 0, rec.entry_slot(i))
        rec.write_entry(i, bytes(b))

    def list_self_slots_ok(self) -> list[str]:
        bad = []
        for t in (E.ZONE_LISTS, E.SCAN_MEMBERS, E.RX_GROUP_MEMBERS):
            r = self.img.records.get(t)
            for i in range(r.in_use if r else 0):
                if struct.unpack_from("<H", r.entry(i), 0)[0] != r.entry_slot(i):
                    bad.append(f"0x{t:03X} entry {i + 1}")
        return bad

    def remove_scan_list(self, i: int) -> None:
        """Remove scan list i; re-point channels: own scan_list == i -> none, > i -> shifted down."""
        for kind, rtype, setter in (("digital", E.DIGITAL_CHANNELS, self.set_digital_channel),
                                    ("analog", E.ANALOG_CHANNELS, self.set_analog_channel)):
            chans = self.digital_channels() if kind == "digital" else self.analog_channels()
            for idx, ch in enumerate(chans):
                if ch.scan_list is None or ch.scan_list < i:
                    continue
                new = None if ch.scan_list == i else ch.scan_list - 1
                setter(idx, E.with_changes(ch, scan_list=new))
        self._rec(E.SCAN_LISTS).remove_entry(i)
        self._rec(E.SCAN_MEMBERS).remove_entry(i)

    # ------------------------------------------------------------ mode 2: only intended records change
    # Records the SDK is allowed to write (0004 'Missing - image-wide' #3). Any change elsewhere after an
    # edit means the SDK touched data it does not model: refuse the write.
    WRITABLE_RECORDS = frozenset({
        E.DIGITAL_CHANNELS, E.ANALOG_CHANNELS, E.CONTACTS, E.ZONES, E.ZONE_LISTS, E.SCAN_LISTS,
        E.SCAN_MEMBERS, E.RX_GROUPS, E.RX_GROUP_MEMBERS, E.CHANNEL_COMPANION, *E.ZONE_COMPANIONS,
        E.GENERAL, E.RADIO_ID, E.RADIO_IP, E.QUICK_TEXTS, E.ROAM_LISTS, E.ROAM_MEMBERS})

    def touched_records(self, base: "Codeplug") -> dict[str, int]:
        """Changed bytes per record type (hex) versus `base`; 'outside' = header/directory/gaps."""
        a, b = bytes(base.img.buf), bytes(self.img.buf)
        if len(a) != len(b):
            return {"length": abs(len(a) - len(b))}
        spans = sorted((r.addr, r.end, f"0x{r.type:03X}") for r in self.img.records.values())
        out: dict[str, int] = {}
        n, i = len(a), 0
        while i < n:
            if a[i:i + 4096] == b[i:i + 4096]:   # skip equal 4 KiB blocks
                i += 4096
                continue
            if a[i] != b[i]:
                owner = next((t for s0, e0, t in spans if s0 <= i < e0), "outside")
                out[owner] = out.get(owner, 0) + 1
            i += 1
        return out

    def untouchable_changes(self, base: "Codeplug") -> dict[str, int]:
        from . import settings                 # records with a writable catalogue field (CPS page sweeps)
        allowed = {f"0x{t:03X}" for t in self.WRITABLE_RECORDS}
        allowed |= {f"0x{f.record:03X}" for f in settings.fields(settings.model_of(self)) if f.writable}
        return {k: v for k, v in self.touched_records(base).items() if k not in allowed}

    # ------------------------------------------------------------ validation helpers
    def _record_integrity(self) -> list[Issue]:
        """Image-wide integrity (0004 'Missing — image-wide' #2): re-assert, over EVERY record
        (including duplicates), the structural invariants Image._scan() accepts on. Read the 22-byte
        header straight from image.buf with struct (not via the cached Record properties), so a buffer
        that was corrupted AFTER the scan still produces an error here (V: mechanical/structural)."""
        buf = self.img.buf
        out: list[Issue] = []
        for r in [*self.img.records.values(), *self.img.duplicates]:
            where = f"record 0x{r.type:03X}"
            if r.addr + HDR > len(buf):
                out.append(Issue("error", where, f"header at 0x{r.addr:X} runs past the image end"))
                continue
            _t, cf, use, const, _tag, size, size2 = struct.unpack_from("<HHHIIII", buf, r.addr)
            cap = cf & 0xFFF
            if const != 0x20:
                out.append(Issue("error", where, f"constant field is 0x{const:X}, expected 0x20"))
            if cap == 0:
                out.append(Issue("error", where, "capacity is 0"))
                continue
            if size2 != size + HDR:
                out.append(Issue("error", where, f"size mirror {size2} != size {size} + {HDR}"))
            if size % cap != 0:
                out.append(Issue("error", where, f"payload size {size} is not a multiple of capacity {cap}"))
            if use > cap:
                out.append(Issue("error", where, f"in_use {use} exceeds capacity {cap}"))
            if r.addr + HDR + size + 6 * cap > len(buf):
                out.append(Issue("error", where, f"record (payload {size} + {cap} map entries) runs past the image end"))
        return out

    def _list_capacity(self) -> list[Issue]:
        """Cross-field capacity (0004 'Missing — cross-field / capacity' #4): the member count of each
        zone / scan / RX-group list must not exceed that list element's own capacity (u16 at offset 2 of
        the raw list element). This is the cap encode() enforces at write time, surfaced as a check."""
        out: list[Issue] = []
        checks = (
            ("zone", E.ZONE_LISTS, lambda b: len(E.ChannelList.decode(b).members)),
            ("scan list", E.SCAN_MEMBERS, lambda b: len(E.ChannelList.decode(b).members)),
            ("RX group", E.RX_GROUP_MEMBERS, lambda b: len(E.contact_list_decode(b))),
        )
        for label, rtype, count in checks:
            r = self.img.records.get(rtype)
            if r is None:
                continue
            for i in range(r.in_use):
                raw = r.entry(i)
                cap = struct.unpack_from("<H", raw, 2)[0]
                n = count(raw)
                if n > cap:
                    out.append(Issue("error", f"{label} {i + 1}", f"has {n} members but its capacity is {cap}"))
        return out

    def _coverage(self) -> list[Issue]:
        """Image-wide (0004 #2, optional): the record spans + image header + record directory should
        account for the plain-image length. Only a warning — small padding/alignment gaps are normal
        (~2 KB outside records on the HP785, mostly the directory; 2026-12-14-hp785-record-map.tsv)."""
        recs = [*self.img.records.values(), *self.img.duplicates]
        if not recs:
            return []
        covered = sum(r.end - r.addr for r in recs)
        header = min(r.addr for r in recs)  # bytes before the first record = image header
        dc = self.img.directory_check()
        dir_bytes = dc.get("entries", 0) * 6 + 46 if dc.get("present") else 0  # table + its two framing blocks
        budget = header + dir_bytes + 4096  # generous slack for padding/alignment
        uncovered = len(self.img.buf) - covered
        if uncovered > budget:
            return [Issue("warning", "image coverage",
                          f"{uncovered} bytes are outside any record (header {header} + directory ~{dir_bytes} expected)")]
        return []

    @staticmethod
    def _field_ranges(dig, ana) -> list[Issue]:
        """Layer 1 (0004): stored values of oracle-verified fields must be in range / in the known table.
        Warnings, not errors: the radio may accept more than the CPS help documents."""
        out: list[Issue] = []

        def chk(where, cond, msg):
            if not cond:
                out.append(Issue("warning", where, msg))

        def tone_ok(t):
            return t is None or not str(t).startswith("D") or int(str(t)[1:4], 8) in E.DCS_CODES

        for kind, chans in (("digital", dig), ("analog", ana)):
            for i, ch in enumerate(chans):
                w = f"{kind} channel {i + 1} ({ch.name})"
                chk(w, ch.tot_s == 0 or (15 <= ch.tot_s <= 495 and ch.tot_s % 5 == 0),
                    f"TOT {ch.tot_s} s outside 0 / 15..495 s step 5")
                chk(w, 0 <= ch.tot_pre_alert_s <= 10, f"TOT pre-alert {ch.tot_pre_alert_s} s outside 0..10")
                chk(w, isinstance(ch.tx_admit, str), f"unknown TX admit value {ch.tx_admit}")
                chk(w, 0 <= ch.tot_rekey_s <= 60, f"TOT re-key {ch.tot_rekey_s} s outside 0..60")
                chk(w, (ch.raw[33] >> 1) & 3 != 3, "power bits (+33 bits 1-2) = 3: the CPS shows no power level (batch 8)")
                if ch.raw[32] not in (0, 1):
                    out.append(Issue("error", w, f"channel kind byte +32 = {ch.raw[32]:#04x}; only 0/1 seen, and the CPS crashed on 0xfe (batch 8a)"))
                if kind == "digital":
                    chk(w, -124 <= ch.rssi_threshold_dbm <= -80, f"RSSI threshold {ch.rssi_threshold_dbm} dBm outside -124..-80")
                if kind == "analog":
                    chk(w, -124 <= ch.rssi_threshold_dbm <= -80, f"RSSI threshold {ch.rssi_threshold_dbm} dBm outside -124..-80")
                    for f in ("channel_change_squelch_mode", "auto_reset_mode"):
                        chk(w, isinstance(getattr(ch, f), str), f"unknown {f.replace('_', ' ')} value {getattr(ch, f)}")
                    chk(w, not ch.channel_spacing_khz.startswith("?"), f"unknown channel spacing value {ch.channel_spacing_khz}")
                    chk(w, ch.raw[63] in (0, 1), f"byte +63 = {ch.raw[63]}; the CPS resets anything but 0/1 to 0 (batch 7)")
                    for f in ("auto_reset_time_s", "call_answer_time_s"):
                        chk(w, 1 <= getattr(ch, f) <= 255, f"{f.replace('_', ' ')} {getattr(ch, f)} outside 1..255")
                    for f in ("rx_squelch_mode", "monitor_squelch_mode", "carrier_squelch_level"):
                        chk(w, isinstance(getattr(ch, f), str), f"unknown {f.replace('_', ' ')} value {getattr(ch, f)}")
                    for f in ("rx_tone", "tx_tone"):
                        chk(w, tone_ok(getattr(ch, f)), f"{f.replace('_', ' ')} {getattr(ch, f)} is not a standard DCS code")
        return out

    # ------------------------------------------------------------ validation
    def validate(self) -> list[Issue]:
        out: list[Issue] = []
        for msg in self._companion_counts():
            out.append(Issue("error", "companion records", msg))
        out.extend(self._record_integrity())
        out.extend(self._list_capacity())
        out.extend(self._coverage())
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
            if ch.scan_list is not None and ch.scan_list >= self._rec(E.SCAN_LISTS).in_use:  # 0-based list index (V, digital)
                out.append(Issue("error", w, f"scan list {ch.scan_list + 1} does not exist"))
            if not isinstance(ch.timeslot, (int, str)) or ch.timeslot not in E.TIMESLOTS_INV:
                out.append(Issue("warning", w, f"unknown timeslot value {ch.timeslot}"))
        out.extend(self._field_ranges(dig, ana))
        sm = self.img.records.get(E.SCAN_MEMBERS)
        for k in range(sm.in_use if sm else 0):
            cl = E.ChannelList.decode(sm.entry(k))
            if cl.members and cl.members[0].kind != "selected":
                out.append(Issue("error", f"scan list {k + 1}", "member 0 is not 'Selected'; the CPS would replace "
                                 "that channel with 'Selected' (it drops out of the list)"))
        for where in self.list_self_slots_ok():
            out.append(Issue("warning", where, "list element does not start with its own slot number "
                             "(every CPS-made image does; the CPS itself does not enforce it)"))
        if not self.contact_links_ok():
            out.append(Issue("warning", "contacts", "contact list links (+0/+2: previous/next slot) are inconsistent"))
        for i, ch in enumerate(ana):
            want = E.analog_asymmetric(ch.rx_hz, ch.tx_hz, ch.rx_tone, ch.tx_tone)
            flags = (ch.raw[66] & 0x80, ch.raw[67] & 0x08)
            if flags != ((0x80, 0x08) if want else (0, 0)):   # the CPS recomputes these on load (V)
                out.append(Issue("warning", f"analog channel {i + 1} ({ch.name})",
                                 "asymmetry flags (+66 bit7, +67 bit3) do not match RX/TX frequency and tone"))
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
        zrec = self._rec(E.ZONES)
        for zi, (z, cl) in enumerate(self.zones()):
            for m in cl.members:
                check_ref(f"zone {zi + 1} ({z.name})", m)
            stored = struct.unpack_from("<H", zrec.entry(zi), 32)[0]
            if stored and stored != len(cl.members):  # 0 = factory template, accepted
                out.append(Issue("warning", f"zone {zi + 1} ({z.name})",
                                 f"stored member count {stored} differs from {len(cl.members)} members"))
        for si, (s, cl) in enumerate(self.scan_lists()):
            for m in cl.members:
                check_ref(f"scan list {si + 1} ({s.name})", m)
        names = [c.name for c in dig + ana]
        for n in {n for n in names if names.count(n) > 1}:
            out.append(Issue("warning", "channels", f"duplicate channel name {n!r}"))
        return out

    # ------------------------------------------------------------ export / diff
    def _roam_dict(self) -> list[dict]:
        names = [c.name for c in self.digital_channels()]
        out = []
        for r, m in self.roam_lists():
            d = asdict(r); d.pop("raw")
            d["members"] = ["<selected>" if x is None else (names[x] if 0 <= x < len(names) else f"#digital{x}?") for x in m.members]
            out.append(d)
        return out

    def to_dict(self) -> dict:
        con = self.contacts()
        rxg = self.rx_groups()
        rl = [r for r, _ in self.roam_lists()]
        dch, ach = self.digital_channels(), self.analog_channels()     # decoded once (was once per zone member)

        def ref(m):
            if m.kind == "selected":
                return "<selected>"
            lst = dch if m.kind == "digital" else ach
            c = lst[m.index] if 0 <= m.index < len(lst) else None
            return f"{m.kind}:{c.name}" if c else f"{m.kind}:#{m.index + 1}?"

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
                                  "rx_group": (rxg[c.rx_group - 1]["name"] if 0 < c.rx_group <= len(rxg) else None),
                                  "roam_list": (rl[c.roam_list].name if c.roam_list is not None and c.roam_list < len(rl) else c.roam_list)}
                                 for c in dch],
            "analog_channels": [ch(c) for c in ach],
            "contacts": [ch(c) for c in self.contacts()],
            "zones": [{"name": z.name, "members": [ref(m) for m in cl.members]} for z, cl in self.zones()],
            "scan_lists": [{"name": s.name, "members": [ref(m) for m in cl.members],
                            "priority": [None if p is None else ref(p) for p in self.scan_priority(i)]}
                           for i, (s, cl) in enumerate(self.scan_lists())],
            "roam_lists": self._roam_dict(),
            "rx_groups": [{"name": g["name"], "members": [con[m].name if 0 <= m < len(con) else f"#slot{-1 - m}?" for m in g["members"]]}
                          for g in self.rx_groups()],
            "quick_texts": self.quick_texts(),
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


def logical_diff(a: "Codeplug", b: "Codeplug") -> dict:
    """Compare two codeplugs element by element through the slot maps, not byte by byte.

    The CPS stores the same elements in other physical slots on every save (2026-12-16-save-noise-is-slot-placement):
    a CPS-saved file differs in bytes from what was written even when nothing changed. Per record: 'count' (in_use
    differs), 'entries' (logical positions whose bytes differ), 'order' (same elements, other logical order).
    References between records point at physical slots (e.g. the TX contact 0x026 +50); they follow a relocation, so
    a moved contact also shows up as a changed reference byte in the channel that points at it."""
    out: dict[str, dict] = {}
    for t, ra in a.img.records.items():
        rb = b.img.records.get(t)
        key = f"0x{t:03X}"
        if rb is None:
            out[key] = {"missing": True}
            continue
        ea = [ra.entry(i) for i in range(ra.in_use)]
        eb = [rb.entry(i) for i in range(rb.in_use)]
        if ea == eb:
            continue
        if len(ea) != len(eb):
            out[key] = {"count": [len(ea), len(eb)]}
        elif sorted(ea) == sorted(eb):
            out[key] = {"order": True}
        else:
            out[key] = {"entries": [i for i, (x, y) in enumerate(zip(ea, eb)) if x != y]}
    return out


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
