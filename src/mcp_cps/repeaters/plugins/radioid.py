# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""RadioID (DMR, world-wide): the DMR ID registry's repeater list, every network (Brandmeister, DMR+, TGIF, ...),
with colour code and talkgroups per timeslot. It gives no coordinates: a RadioID repeater gets its location from
another source listing the same repeater (same DMR ID or callsign and frequency); without one it is skipped."""
from __future__ import annotations

from ..registry import Country, Query, Source, register
from ..sources import Repeater
from ._util import colour_code, hz_from_mhz, network, num, skip

URL = "https://radioid.net/static/rptrs.json"


def parse_radioid(doc: dict, country: Country) -> tuple[list[Repeater], list[dict]]:
    names = {n.lower() for n in country.all_names()}
    out, skipped = [], []
    for x in doc.get("rptrs", []):
        if str(x.get("country", "")).lower() not in names:
            continue
        call = str(x.get("callsign") or "").upper()
        if str(x.get("status", "ACTIVE")).upper() != "ACTIVE":
            skipped.append(skip(call, "radioid", f"status {x.get('status')}"))
            continue
        out_hz, off = hz_from_mhz(x.get("frequency")), num(x.get("offset"))
        cc = colour_code(x.get("color_code"))
        if not out_hz or not off:
            skipped.append(skip(call, "radioid", "no duplex frequencies"))
            continue
        if cc is None:
            skipped.append(skip(call, "radioid", "no colour code"))
            continue
        tgs: dict[int, list[int]] = {}
        for t in x.get("talkgroups") or []:
            try:
                tgs.setdefault(int(t["timeslot"]), []).append(int(t["talkgroup"]))
            except (KeyError, TypeError, ValueError):
                continue
        rid = x.get("id")
        out.append(Repeater(callsign=call, mode="DMR", output_hz=out_hz, input_hz=out_hz + int(round(off * 1e6)),
                            lat=None, lon=None, source="radioid", town=x.get("city") or None, colour_code=cc,
                            talkgroups=tgs, country_mcc=str(rid)[:3] if rid else None,
                            dmr_id=int(rid) if str(rid or "").isdigit() else None,
                            network=network(x.get("ipsc_network")), country=country.code))
    return out, skipped


def run(q: Query):
    if not q.wants("DMR"):
        return [], []
    return parse_radioid(q.fetch(URL, ttl_s=86400), q.country)


SOURCE = register(Source(
    name="radioid", modes=["DMR"], priority=40, run=run,
    credit="RadioID.net repeater list (radioid.net): DMR repeaters of every network, talkgroups per timeslot",
    terms="public file without a key; no coordinates (joined with another source)"))
