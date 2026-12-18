# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""HearHam (FM and DMR, world-wide, community-maintained): free to use in applications, by its own statement.
Filtered to the country (its name in the place text, else the country's rough box) or to the search circle."""
from __future__ import annotations

from ..registry import Query, Source, register
from ..sources import Repeater
from ._util import colour_code, mode_parts, skip, tone

URL = "https://hearham.com/api/repeaters/v1"


def parse_hearham(rows: list[dict], q: Query) -> tuple[list[Repeater], list[dict]]:
    out, skipped = [], []
    for x in rows:
        try:
            lat, lon = float(x.get("latitude")), float(x.get("longitude"))
        except (TypeError, ValueError):
            continue
        if not q.in_scope(lat, lon, x.get("city")):
            continue
        call = str(x.get("callsign") or "").upper()
        parts = mode_parts(x.get("mode"))
        want = [m for m in ("FM", "DMR") if m in parts and q.wants(m)]
        if not want:
            continue
        if str(x.get("operational", 1)) != "1":
            skipped.append(skip(call, "hearham", "not operational"))
            continue
        try:
            f, off = int(x.get("frequency") or 0), int(x.get("offset") or 0)
        except (TypeError, ValueError):
            f, off = 0, 0
        if not f or not off:
            skipped.append(skip(call, "hearham", "no duplex frequencies"))
            continue
        node = str(x.get("internet_node") or "")
        for m in want:
            cc = colour_code(x.get("encode") or x.get("decode")) if m == "DMR" else None
            if m == "DMR" and cc is None:
                skipped.append(skip(call, "hearham", "no colour code"))
                continue
            out.append(Repeater(callsign=call, mode=m, output_hz=f, input_hz=f + off, lat=lat, lon=lon,
                                source="hearham", town=x.get("city") or None,
                                ctcss_access=tone(x.get("encode")) if m == "FM" else None, colour_code=cc,
                                dmr_id=int(node) if m == "DMR" and node.isdigit() and len(node) == 6 else None,
                                country=q.country.code))
    return out, skipped


def run(q: Query):
    return parse_hearham(q.fetch(URL, ttl_s=86400), q)


SOURCE = register(Source(
    name="hearham", modes=["FM", "DMR"], priority=30, run=run,
    credit="HearHam live repeater listing (hearham.com): community-maintained, world-wide",
    terms="public JSON API; free to use in applications (hearham.com/repeaters)"))
