# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""RepeaterBook (world-wide): only with a token RepeaterBook issued to you, and only for the use its terms allow.

RepeaterBook's export API is restricted to applications it approved; a user token (rbuapp_...) is bound to one
approved application. mcp-cps is not such an application: use this only if RepeaterBook authorised your use.
What this plugin does to respect their published rules: the token goes in the X-RB-App-Token header, never in a
URL or a log; redirects are refused; nothing is written to disk (no cache); a 429 stops at once without retry;
the user-agent can be set to the one RepeaterBook approved (repeaterbook_user_agent). Data courtesy of
RepeaterBook.com. Field names follow RepeaterBook's export format (not verified against a live answer)."""
from __future__ import annotations

import urllib.error
import urllib.parse

from ..registry import Query, Source, register
from ..sources import Repeater
from ._util import colour_code, hz_from_mhz, num, skip, tone

BASE = "https://www.repeaterbook.com/api"


def url_for(q: Query) -> str:
    ep = "export.php" if q.country.repeaterbook == "north_america" else "exportROW.php"
    return f"{BASE}/{ep}?{urllib.parse.urlencode({'country': q.country.name})}"


def _yes(v) -> bool:
    return str(v or "").strip().lower() in ("yes", "y", "1", "true")


def parse_repeaterbook(doc, q: Query) -> tuple[list[Repeater], list[dict]]:
    rows = doc.get("results", []) if isinstance(doc, dict) else (doc or [])
    out, skipped = [], []
    for x in rows:
        call = str(x.get("Callsign") or "").upper()
        lat, lon = num(x.get("Lat")), num(x.get("Long"))
        if lat is None or lon is None or not q.in_scope(lat, lon, x.get("Nearest City")) and q.near:
            continue
        want = [m for m, k in (("FM", "FM Analog"), ("DMR", "DMR"), ("YSF", "System Fusion"), ("DSTAR", "D-Star"))
                if _yes(x.get(k)) and q.wants(m)]
        if not want:
            continue
        if str(x.get("Operational Status", "On-air")).lower() not in ("on-air", "on air"):
            skipped.append(skip(call, "repeaterbook", f"status {x.get('Operational Status')}"))
            continue
        out_hz, in_hz = hz_from_mhz(x.get("Frequency")), hz_from_mhz(x.get("Input Freq"))
        if not out_hz or not in_hz or out_hz == in_hz:
            skipped.append(skip(call, "repeaterbook", "no duplex frequencies"))
            continue
        for m in want:
            cc = colour_code(x.get("DMR Color Code")) if m == "DMR" else None
            if m == "DMR" and cc is None:
                skipped.append(skip(call, "repeaterbook", "no colour code"))
                continue
            did = str(x.get("DMR ID") or "")
            out.append(Repeater(callsign=call, mode=m, output_hz=out_hz, input_hz=in_hz, lat=lat, lon=lon,
                                source="repeaterbook", town=x.get("Nearest City") or None,
                                ctcss_access=tone(x.get("PL")) if m == "FM" else None, colour_code=cc,
                                dmr_id=int(did) if m == "DMR" and did.isdigit() else None, country=q.country.code))
    return out, skipped


def run(q: Query):
    token = q.keys.get("repeaterbook")
    if not token:
        return [], [{"source": "repeaterbook", "reason": "needs a token RepeaterBook issued to you "
                     "(MCP_CPS_REPEATERBOOK_TOKEN or keys.yaml); see docs/repeaters.md"}]
    hdr = {"X-RB-App-Token": token}
    if q.keys.get("repeaterbook_user_agent"):
        hdr["User-Agent"] = q.keys["repeaterbook_user_agent"]
    try:
        doc = q.fetch(url_for(q), ttl_s=0, headers=hdr, redirects=False)
    except urllib.error.HTTPError as e:
        why = {401: "token refused", 403: "not authorised for this use or scope", 429: "rate limited: stopped, try later"}
        return [], [{"source": "repeaterbook", "reason": why.get(e.code, f"HTTP {e.code}")}]
    return parse_repeaterbook(doc, q)


SOURCE = register(Source(
    name="repeaterbook", modes=["FM", "DMR", "YSF", "DSTAR"], priority=60, run=run, key="repeaterbook",
    credit="Data courtesy of RepeaterBook.com",
    terms="only with a token RepeaterBook issued to you, for the use it approved; personal use; not cached"))
