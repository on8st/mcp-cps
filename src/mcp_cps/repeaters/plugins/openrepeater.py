# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Open Repeater (world-wide, openrepeater.org): needs the user's own free API key (30 requests a day).
Its own data is CC0; partner data (Irish IRTS) is not in the API. A search near a place costs one request;
a whole country up to five (200 a page). Answers are cached a day to stay within the limit."""
from __future__ import annotations

import urllib.parse

from ..registry import Query, Source, register
from ..sources import Repeater
from ._util import colour_code, hz_from_mhz, mode_parts, num, skip, tone

BASE = "https://www.openrepeater.org/api/v1"
PAGE, MAX_PAGES = 200, 5


def rows_of(doc) -> list[dict]:
    if isinstance(doc, list):
        return doc
    for k in ("data", "results", "repeaters", "items"):
        if isinstance(doc.get(k), list):
            return doc[k]
    return []


def parse_openrepeater(rows: list[dict], q: Query) -> tuple[list[Repeater], list[dict]]:
    out, skipped = [], []
    for x in rows:
        lat, lon = num(x.get("lat")), num(x.get("lng") if x.get("lng") is not None else x.get("lon"))
        call = str(x.get("callsign") or "").upper()
        parts = mode_parts(x.get("mode"))
        want = [m for m in ("FM", "DMR") if m in parts and q.wants(m)]
        if not want:
            continue
        if lat is None or lon is None:
            skipped.append(skip(call, "openrepeater", "no location"))
            continue
        if str(x.get("status", "active")).lower() != "active":
            skipped.append(skip(call, "openrepeater", f"status {x.get('status')}"))
            continue
        out_hz, off = hz_from_mhz(x.get("frequency")), num(x.get("offset"))
        if not out_hz or not off:
            skipped.append(skip(call, "openrepeater", "no duplex frequencies"))
            continue
        for m in want:
            cc = None
            if m == "DMR":
                cc = colour_code(next((x[k] for k in ("color_code", "colour_code", "cc") if x.get(k) is not None), None))
                if cc is None:
                    skipped.append(skip(call, "openrepeater", "no colour code"))
                    continue
            out.append(Repeater(callsign=call, mode=m, output_hz=out_hz, input_hz=out_hz + int(round(off * 1e6)),
                                lat=lat, lon=lon, source="openrepeater", town=x.get("city") or None,
                                ctcss_access=tone(x.get("ctcss")) if m == "FM" else None, colour_code=cc,
                                country=q.country.code))
    return out, skipped


def run(q: Query):
    key = q.keys.get("openrepeater")
    if not key:
        return [], [{"source": "openrepeater", "reason": "needs your own API key (MCP_CPS_OPENREPEATER_KEY or keys.yaml)"}]
    hdr = {"X-API-Key": key}
    rows: list[dict] = []
    if q.near and q.radius_km is not None:
        qs = urllib.parse.urlencode({"lat": round(q.near[0], 3), "lng": round(q.near[1], 3),
                                     "radius": round(q.radius_km), "limit": PAGE})
        rows = rows_of(q.fetch(f"{BASE}/search?{qs}", ttl_s=86400, headers=hdr))
    else:
        for page in range(1, MAX_PAGES + 1):
            got = rows_of(q.fetch(f"{BASE}/country/{q.country.code}?limit={PAGE}&page={page}", ttl_s=86400, headers=hdr))
            rows += got
            if len(got) < PAGE:
                break
    return parse_openrepeater(rows, q)


SOURCE = register(Source(
    name="openrepeater", modes=["FM", "DMR"], priority=50, run=run, key="openrepeater",
    credit="Open Repeater (openrepeater.org): own data CC0",
    terms="your own free API key, 30 requests a day; partner data (IRTS) is not in the API"))
