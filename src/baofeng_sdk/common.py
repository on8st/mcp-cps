# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""What both serial families share: the stored image (a small container of named parts), catalogue fields, the
semantic diff (same shape as hytera_sdk's, so the dashboard shows both alike) and the validation issue type."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

MAGIC = b"MCPS-BF1\n"


@dataclass(frozen=True)
class Issue:
    severity: str          # error | warning
    where: str
    message: str


@dataclass(frozen=True)
class Field:
    """One setting of a serial radio: one byte (enum: label -> byte value) or one bit of it (bit: on/off).

    level as in the Hytera catalogue: 2 layout from the firmware source, 3 layout checked against a real image
    (writable), 4 written and read back on a radio. Only level 3+ is written."""
    model: str
    page: str
    control: int
    label: str
    part: str
    offset: int
    encoding: str                          # enum | bit
    level: int
    table: dict = field(default_factory=dict, hash=False, compare=False)
    mask: int = 0x01
    inverted: bool = False
    source: str = ""

    @property
    def key(self) -> str:
        return f"{self.page}#{self.control}"

    @property
    def decoded(self) -> bool:
        return True

    @property
    def writable(self) -> bool:
        return self.level >= 3

    status = "clean"

    def read(self, img: "RadioImage"):
        part = img.parts.get(self.part) or b""
        if self.offset >= len(part):
            return None                    # another layout (validate() says so): nothing to show
        b = part[self.offset]
        if self.encoding == "bit":
            return bool(b & self.mask) != self.inverted
        inv = {v: k for k, v in self.table.items()}
        return inv.get(b, "0x%02X" % b)

    def write(self, parts: dict, value) -> None:
        buf = parts[self.part]
        if self.encoding == "bit":
            if not isinstance(value, bool):
                raise ValueError(f"{self.label}: a switch takes on or off")
            on = value != self.inverted
            buf[self.offset] = (buf[self.offset] | self.mask) if on else (buf[self.offset] & ~self.mask & 0xFF)
            return
        if value not in self.table:
            raise ValueError(f"{self.label}: {value!r} is not one of {', '.join(self.table)}")
        buf[self.offset] = self.table[value]


def enum(labels, start: int = 0) -> dict:
    return {str(x): i + start for i, x in enumerate(labels)}


class RadioImage:
    """A serial radio's stored image: the full model text the radio gave and its named parts (bytes)."""

    def __init__(self, family: str, model: str, parts: dict[str, bytes]):
        self.family, self._model, self.parts = family, model, {k: bytes(v) for k, v in parts.items()}

    @property
    def model(self) -> str:
        return self._model

    @property
    def codec(self):
        from .families import get
        return get(self.family)

    def to_bytes(self) -> bytes:
        head = {"family": self.family, "model": self._model, "parts": [[k, len(v)] for k, v in self.parts.items()]}
        return MAGIC + json.dumps(head).encode() + b"\n" + b"".join(self.parts.values())

    @classmethod
    def from_bytes(cls, raw: bytes) -> "RadioImage":
        if not raw.startswith(MAGIC):
            raise ValueError("not a serial radio image")
        nl = raw.index(b"\n", len(MAGIC))
        head = json.loads(raw[len(MAGIC):nl])
        parts, at = {}, nl + 1
        for k, n in head["parts"]:
            parts[k] = raw[at:at + n]
            at += n
        return cls(head["family"], head["model"], parts)

    def sha256(self) -> str:
        return hashlib.sha256(self.to_bytes()).hexdigest()

    def copy(self) -> "RadioImage":
        return RadioImage(self.family, self._model, dict(self.parts))

    def to_dict(self) -> dict:
        return self.codec.decode(self)

    def capabilities(self) -> dict:
        return dict(self.codec.CAPS, model=self.codec.MODEL)

    def validate(self) -> list[Issue]:
        return self.codec.validate(self)


SECTIONS = ("digital_channels", "analog_channels", "other_channels", "contacts", "zones")


def diff(a: RadioImage, b: RadioImage) -> list[dict]:
    """What would change on the radio from a to b: channels, zones and talk-group names by name, every catalogue
    setting by value, and the radio's own values (general)."""
    da, db = a.to_dict(), b.to_dict()
    out = []
    for sec in SECTIONS:
        ia = {e["name"]: e for e in da.get(sec, [])}
        ib = {e["name"]: e for e in db.get(sec, [])}
        for n in sorted(ia.keys() - ib.keys()):
            out.append({"section": sec, "name": n, "change": "removed"})
        for n in sorted(ib.keys() - ia.keys()):
            out.append({"section": sec, "name": n, "change": "added", "value": ib[n]})
        for n in sorted(ia.keys() & ib.keys()):
            fa, fb = ia[n], ib[n]
            for k in sorted(fa.keys() | fb.keys()):
                if fa.get(k) != fb.get(k):
                    out.append({"section": sec, "name": n, "change": "modified", "field": k, "old": fa.get(k),
                                "new": fb.get(k)})
        order_a = [e["name"] for e in da.get(sec, []) if e["name"] in ib]
        order_b = [e["name"] for e in db.get(sec, []) if e["name"] in ia]
        if order_a != order_b:
            out.append({"section": sec, "change": "reordered"})
    ga, gb = da.get("general") or {}, db.get("general") or {}
    for k in sorted(ga.keys() | gb.keys()):
        if ga.get(k) != gb.get(k):
            out.append({"section": "general", "name": k, "change": "modified", "field": k, "old": ga.get(k),
                        "new": gb.get(k)})
    for f in a.codec.FIELDS:
        va, vb = f.read(a), f.read(b)
        if va != vb:
            out.append({"section": "settings", "name": f.label, "key": f.key, "change": "modified", "field": "value",
                        "old": va, "new": vb})
    return sorted(out, key=lambda d: (d["section"], d.get("name", ""), d.get("field", "")))


def short_name(name: str, width: int, used: set) -> str:
    """A channel name the radio can show: 'ON0XA1 439.562' -> 'ON0XA1 9.562' (call and the frequency's tail),
    else without spaces, cut; a clash gets ~2, ~3."""
    import re
    m = re.match(r"(\S+) (\d{3}\.\d+)$", name)
    if len(name) > width and m:
        n = f"{m.group(1)} {m.group(2)[2:]}"
        n = (n if len(n) <= width else n.replace(" ", ""))[:width]
    else:
        n = name if len(name) <= width else name.replace(" ", "")[:width]
    k = 2
    while n in used:
        n = n[:width - 2] + f"~{k}"
        k += 1
    used.add(n)
    return n
