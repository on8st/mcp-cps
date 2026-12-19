# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""RSGB ETCC (United Kingdom): the national repeater coordinator's list (beta API), with status, access tone,
locator, antenna height and the DMR colour code. Locations are locator centres (6 characters: about 5 km)."""
from __future__ import annotations

from .. import geo
from ..registry import Query, Source, register
from ..sources import Repeater
from ._util import skip, tone

URL = "https://api-beta.rsgb.online/all/systems"
ACTIVE = {"OPERATIONAL", "REDUCED OUTPUT"}


def parse_rsgb(doc: dict, q: Query) -> tuple[list[Repeater], list[dict]]:
    out, skipped = [], []
    for x in doc.get("data", []):
        call = str(x.get("repeater") or "").upper()
        codes = [str(c).upper() for c in x.get("modeCodes") or []]
        fm = "A" in codes and q.wants("FM")
        ysf = "F" in codes and q.wants("YSF")              # F: Fusion (C4FM)
        dstar = "D" in codes and q.wants("DSTAR")
        dmr = [c for c in codes if c == "M" or c.startswith("M:")]
        dmr = dmr if q.wants("DMR") else []
        if not fm and not dmr and not ysf and not dstar:
            continue
        if str(x.get("status", "")).upper() not in ACTIVE:
            skipped.append(skip(call, "rsgb", f"status {x.get('status') or 'unknown'}"))
            continue
        out_hz, in_hz = int(x.get("tx") or 0), int(x.get("rx") or 0)
        if not out_hz or not in_hz or out_hz == in_hz:
            skipped.append(skip(call, "rsgb", "no duplex frequencies"))
            continue
        try:
            lat, lon = geo.locator_to_latlon(str(x.get("locator") or ""))
        except ValueError:
            skipped.append(skip(call, "rsgb", "no locator"))
            continue
        agl = (x.get("extraDetails") or {}).get("antennaHeight") or None
        common = dict(callsign=call, output_hz=out_hz, input_hz=in_hz, lat=lat, lon=lon, source="rsgb",
                      antenna_agl_m=agl, town=(x.get("town") or "").strip().title() or None, country="GB")
        if fm:
            out.append(Repeater(mode="FM", ctcss_access=tone(x.get("ctcss")), **common))
        if ysf:
            out.append(Repeater(mode="YSF", **common))
        if dstar:
            out.append(Repeater(mode="DSTAR", **common))
        if dmr:
            cc = dmr[0].split(":", 1)[1] if ":" in dmr[0] else ""
            if not cc.isdigit():
                skipped.append(skip(call, "rsgb", "no colour code"))
            else:
                out.append(Repeater(mode="DMR", colour_code=int(cc), **common))
    return out, skipped


def run(q: Query):
    return parse_rsgb(q.fetch(URL, ttl_s=21600), q)


SOURCE = register(Source(
    name="rsgb", modes=["FM", "DMR", "YSF", "DSTAR"], coverage=["GB"], priority=80, run=run,
    credit="RSGB ETCC repeater list (ukrepeater.net, api-beta.rsgb.online): the UK coordinator's data",
    terms="public beta API without a key"))
