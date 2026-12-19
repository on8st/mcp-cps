# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Turn repeaters into a profile: channels, contacts and one zone per area (see areas.py: Belgian provinces by
default; regions, distance rings, locator squares or one zone for other countries).

Zone rule "coverage" (default): a repeater joins the zone of its own area and of every area its estimated range
reaches (radio horizon from its antenna height to a portable or mobile radio, plus an optional margin). Rule
"border": every repeater within `km` of the area's border. Existing channels are matched on frequency (and
timeslot), never duplicated. One scan list per zone.
"""
from __future__ import annotations

import datetime as dt

from . import areas as A
from . import geo
from .sources import SOURCES, Repeater

PROVINCE_ORDER = ["Antwerpen", "Limburg", "Oost-Vlaanderen", "West-Vlaanderen", "Vlaams-Brabant", "Brussel",
                  "Waals-Brabant", "Henegouwen", "Luik", "Namen", "Luxemburg"]
RANGE = {"portable": (1.5, 1.0), "mobile": (2.0, 1.25)}   # user antenna height (m), range factor (H)
DEFAULT_AGL_M, MAX_RANGE_KM = 20.0, 80.0
LOCAL_TG = 9
NAME_LEN = 16


def estimated_range_km(r: Repeater, radio: str = "portable") -> float:
    h_user, factor = RANGE[radio]
    agl = r.antenna_agl_m if r.antenna_agl_m and r.antenna_agl_m > 0 else DEFAULT_AGL_M
    return min(MAX_RANGE_KM, geo.radio_horizon_km(agl, h_user) * factor)


def _belgium():
    from .registry import load_countries
    return load_countries()[0]["BE"]


def home_province(r: Repeater) -> str | None:
    return geo.province_of_postcode(r.town) or geo.province_of(r.lat, r.lon)


def _unique(name: str, taken: set[str]) -> str:
    name = name[:NAME_LEN]
    if name not in taken:
        return name
    for i in range(2, 100):
        cand = f"{name[:NAME_LEN - len(str(i)) - 1]}~{i}"
        if cand not in taken:
            return cand
    raise ValueError(f"no free name for {name}")


def build_plan(repeaters: list[Repeater], existing: dict | None = None, band_hz: tuple[int, int] | None = None,
               rule: str = "coverage", radio: str = "portable", margin_km: float = 0.0, border_km: float = 25.0,
               zone_capacity: int = 256, scan_capacity: int = 31, zones_capacity: int = 64,
               scan_lists_capacity: int = 64, skipped: list[dict] | None = None, areas: A.AreaSet | None = None,
               sources_used: dict | None = None) -> dict:
    existing = existing or {}
    skipped = list(skipped or [])
    aset = areas or A.regions([_belgium()])

    # 1. band and province
    cands = []
    for r in repeaters:
        if r.mode not in ("FM", "DMR"):
            skipped.append({"callsign": r.callsign, "source": r.source,
                            "reason": f"{r.mode}: a DMR radio profile holds FM and DMR channels only"})
            continue
        if band_hz and not all(band_hz[0] <= f <= band_hz[1] for f in (r.output_hz, r.input_hz)):
            skipped.append({"callsign": r.callsign, "source": r.source, "reason": "outside the radio's band"})
            continue
        home = aset.home(r)
        if home is None:
            skipped.append({"callsign": r.callsign, "source": r.source, "reason": aset.outside})
            continue
        cands.append((r, home))

    # 2. channels (reuse on frequency), contacts
    dig = existing.get("digital_channels", [])
    ana = existing.get("analog_channels", [])
    taken = {c["name"] for c in dig + ana}
    contacts_by_tg = {c["dmr_id"]: c["name"] for c in existing.get("contacts", []) if c.get("call_type") == "group"}
    taken_contacts = {c["name"] for c in existing.get("contacts", [])}
    profile = {"contacts": [], "digital_channels": [], "analog_channels": [], "zones": [], "scan_lists": []}
    report = {"added": [], "updated": [], "reused": [], "skipped": skipped}
    members: list[tuple[Repeater, str, str]] = []   # (repeater, home, "kind:name")

    def contact_for(tg: int) -> str:
        if tg not in contacts_by_tg:
            n = _unique(f"TG {tg}", taken_contacts)
            taken_contacts.add(n)
            contacts_by_tg[tg] = n
            profile["contacts"].append({"name": n, "call_type": "group", "dmr_id": tg})
        return contacts_by_tg[tg]

    for r, home in sorted(cands, key=lambda x: (x[0].callsign, x[0].output_hz)):
        if r.mode == "FM":
            hit = next((c for c in ana if c["rx_hz"] == r.output_hz and c["tx_hz"] == r.input_hz), None)
            if hit:
                report["reused"].append({"repeater": r.callsign, "channel": hit["name"]})
                if r.ctcss_access and hit.get("tx_tone") != r.ctcss_access:
                    profile["analog_channels"].append({"name": hit["name"], "tx_tone": r.ctcss_access})
                    report["updated"].append({"channel": hit["name"], "tx_tone": [hit.get("tx_tone"), r.ctcss_access]})
                members.append((r, home, f"analog:{hit['name']}"))
                continue
            same_call = sum(1 for x, _h in cands if x.callsign == r.callsign and x.mode == "FM") > 1
            n = _unique(f"{r.callsign} {r.output_hz / 1e6:.3f}" if same_call else r.callsign, taken)
            taken.add(n)
            profile["analog_channels"].append({"name": n, "rx_hz": r.output_hz, "tx_hz": r.input_hz,
                                               "rx_tone": None, "tx_tone": r.ctcss_access, "rx_only": False})
            report["added"].append({"channel": n, "repeater": r.callsign, "mode": "FM"})
            members.append((r, home, f"analog:{n}"))
        else:
            national = r.national_tg or (int(r.country_mcc) if r.country_mcc else None)
            for slot in (1, 2):
                tgs = r.talkgroups.get(slot) or ([national] if slot == 1 and national else [LOCAL_TG])
                tg = tgs[0]
                hit = next((c for c in dig if c["rx_hz"] == r.output_hz and c["tx_hz"] == r.input_hz
                            and c.get("timeslot") == slot), None)
                if hit:
                    report["reused"].append({"repeater": f"{r.callsign} TS{slot}", "channel": hit["name"]})
                    if hit.get("colour_code") != r.colour_code:
                        profile["digital_channels"].append({"name": hit["name"], "colour_code": r.colour_code})
                        report["updated"].append({"channel": hit["name"], "colour_code": [hit.get("colour_code"), r.colour_code]})
                    members.append((r, home, f"digital:{hit['name']}"))
                    continue
                base = r.callsign[:-2] + r.callsign[-1] if r.callsign[-2:-1] == "-" else r.callsign   # ON0XA-1 -> ON0XA1
                n = _unique(f"{base}-{slot}", taken)                                                   # owner 2026-12-17: X-1 / X-2
                taken.add(n)
                profile["digital_channels"].append({"name": n, "rx_hz": r.output_hz, "tx_hz": r.input_hz,
                                                    "colour_code": r.colour_code, "timeslot": slot,
                                                    "tx_contact": contact_for(tg), "rx_only": False})
                report["added"].append({"channel": n, "repeater": r.callsign, "mode": "DMR", "tx_talkgroup": tg,
                                        "static_talkgroups": r.talkgroups.get(slot, [])})
                members.append((r, home, f"digital:{n}"))

    # 3. zones per area
    zone_names = {z["name"] for z in existing.get("zones", [])}
    zones_report, scan_plan = [], []
    for prov in aset.areas:
        pname = prov.name
        home_m, near_m = [], []
        for r, home, ref in members:
            if home == pname:
                home_m.append((0.0, r.output_hz, ref))
                continue
            d = prov.distance_km(r.lat, r.lon)
            reach = border_km if rule == "border" else estimated_range_km(r, radio) + margin_km
            if d <= reach:
                near_m.append((d, r.output_hz, ref))
        refs = [m[2] for m in sorted(home_m)] + [m[2] for m in sorted(near_m)]
        refs = list(dict.fromkeys(refs))
        if not refs:
            continue
        dropped = refs[zone_capacity:]
        refs = refs[:zone_capacity]
        zname = aset.zone_name(pname)[:NAME_LEN]
        zname = zname if zname not in zone_names else _unique(f"{zname} RPT", zone_names)
        profile["zones"].append({"name": zname, "members": refs})
        zones_report.append({"zone": zname, "own": len(home_m), "neighbours": len(near_m), "dropped": dropped})
        scan_plan.append({"province": pname, "scan_list": zname, "members": refs[:scan_capacity],
                          "dropped": refs[scan_capacity:]})
    free_scan = scan_lists_capacity - len(existing.get("scan_lists", []))
    scan_fit, scan_overflow = scan_plan[:max(free_scan, 0)], scan_plan[max(free_scan, 0):]
    for s in scan_fit:
        profile["scan_lists"].append({"name": s["scan_list"], "members": s["members"]})

    # each channel's OWN scan list = its home province's list (when that list was created)
    prov_scan = {s["province"]: s["scan_list"] for s in scan_fit}
    by_cname = {}  # (kind, name) -> profile channel dict, so we can add scan_list; create a stub if reused unchanged
    for sec in ("digital_channels", "analog_channels"):
        for e in profile[sec]:
            by_cname[(sec.split("_")[0], e["name"])] = e
    for r, home, ref in members:
        kind, _, nm = ref.partition(":")
        z = prov_scan.get(home)
        if not z:
            continue
        e = by_cname.get((kind, nm))
        if e is None:
            e = {"name": nm}
            profile["digital_channels" if kind == "digital" else "analog_channels"].append(e)
            by_cname[(kind, nm)] = e
        e["scan_list"] = z  # resolved to an index by name at apply time
    free = zones_capacity - len(existing.get("zones", []))
    if len(profile["zones"]) > free:
        report["errors"] = [f"{len(profile['zones'])} zones needed, only {free} free on the radio"]

    report["zones"] = zones_report
    report["scan_lists"] = {
        "applied": [{"scan_list": s["scan_list"], "members": len(s["members"]), "dropped": len(s["dropped"])} for s in scan_fit],
        "not_applied_capacity": [s["scan_list"] for s in scan_overflow],
        "rule": "one scan list per zone (own area first, then reachable neighbours; 31 channels: entry 0 of a scan list is always 'Selected')",
        "channel_own_scan_list": "each channel's OWN scan list is set to its home area's list "
                                 "(resolved by name at apply time); channels whose home area "
                                 "has no list keep their current own scan list"}
    report["settings"] = {"rule": rule, "radio": radio, "margin_km": margin_km, "border_km": border_km,
                          "zones": aset.mode}
    report["counts"] = {k: len(v) for k, v in report.items() if k in ("added", "updated", "reused", "skipped")}
    meta = {"generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "sources": sources_used or {k: v["credit"] for k, v in SOURCES.items()},
            "areas": aset.meta, "provinces": aset.meta}
    return {"profile": {k: v for k, v in profile.items() if v}, "report": report, "meta": meta}
