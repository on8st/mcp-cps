# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Privacy-safe structural fingerprint of a codeplug, for "is my radio supported?" issues.

Contains ONLY structure: model string, version string, image size, band limits and, per record,
type / capacity / element size / entry count, plus how well the known entity layouts match.
It never contains names, frequencies, IDs, serial numbers, keys or any record payload. A self-check
refuses to return a fingerprint if any text found in the image's records appears in the output.
"""
from __future__ import annotations

import hashlib
import json
import re

from . import entities as E
from .codeplug import Codeplug
from .image import MODEL_OFFSET

SCHEMA = "mcp-dmr/fingerprint/2"  # /2 adds driver, vendor, family

# Element sizes the SDK's entity codecs expect (H-series; verified on HP785 and all CPS templates)
KNOWN = {
    E.DIGITAL_CHANNELS: ("digital channels", 120), E.ANALOG_CHANNELS: ("analog channels", 100),
    E.CONTACTS: ("contacts", 160), E.ZONES: ("zones", 40), E.ZONE_LISTS: ("zone members", 3598),
    E.SCAN_LISTS: ("scan lists", 56), E.SCAN_MEMBERS: ("scan members", 334),
    E.RX_GROUPS: ("rx groups", 32), E.RX_GROUP_MEMBERS: ("rx group members", 654),
}

_VERSION_RX = re.compile(rb"[A-Z]\d{1,2}\.\d{1,2}\.\d{2}\.\d{3}")


class FingerprintLeak(RuntimeError):
    pass


def _version(buf: bytes) -> str | None:
    m = _VERSION_RX.search(bytes(buf[:0xDC]))
    return m.group().decode() if m else None


def fingerprint(cp: Codeplug, full_model: str | None = None, usb: dict | None = None) -> dict:
    img = cp.img
    records = [{"type": f"0x{r.type:03X}", "capacity": r.capacity, "element_size": r.element_size,
                "in_use": r.in_use} for r in sorted(img.records.values(), key=lambda r: r.type)]
    shape = json.dumps([(r["type"], r["capacity"], r["element_size"]) for r in records]).encode()
    coverage = {}
    for t, (label, size) in KNOWN.items():
        r = img.records.get(t)
        coverage[label] = ("missing" if r is None else "match" if r.element_size == size
                           else f"different size ({r.element_size}, SDK expects {size})")
    band = cp.band_limits()
    out = {
        "schema": SCHEMA,
        "driver": "hytera-h",
        "vendor": "Hytera",
        "family": "H-series",
        "model": cp.model,
        "full_model": full_model,
        "version": _version(img.buf),
        "usb": {k: usb[k] for k in ("vid", "pid") if k in usb} if usb else None,
        "plain_size": len(img.buf),
        "first_record_offset": f"0x{min(r.addr for r in img.records.values()):X}" if img.records else None,
        "band_mhz": [band[0] / 1e6, band[1] / 1e6] if band else None,
        "record_directory": {k: v for k, v in img.directory_check().items() if k in ("present", "entries", "ok")},
        "companions_consistent": cp._companion_counts() == [] if E.DIGITAL_CHANNELS in img.records else None,
        "known_entities": coverage,
        "structure_id": hashlib.sha256(shape).hexdigest()[:16],
        "records": records,
    }
    _self_check(cp, out)
    return out


def _self_check(cp: Codeplug, out: dict) -> None:
    """Refuse if any UTF-16/ASCII text from record payloads (names etc.) leaks into the output."""
    text = json.dumps(out)
    allowed = {cp.model, out.get("full_model") or "", out.get("version") or "",
               out["driver"], out["vendor"], out["family"]}  # fixed driver constants, not user data
    model_area = bytes(cp.img.buf[MODEL_OFFSET:MODEL_OFFSET + 27])
    for r in cp.img.records.values():
        data = bytes(cp.img.buf[r.data_addr:r.data_addr + r.size])
        for m in re.finditer(rb"(?:[\x20-\x7e]\x00){4,}", data):
            s = m.group().decode("utf-16-le")
            if not any(s in a for a in allowed) and s in text:
                raise FingerprintLeak(f"record 0x{r.type:03X} text would leak")
        for m in re.finditer(rb"[\x20-\x7e]{6,}", data):
            s = m.group().decode()
            if not any(s in a for a in allowed) and s not in model_area.decode("ascii", "replace") and s in text:
                raise FingerprintLeak(f"record 0x{r.type:03X} text would leak")
