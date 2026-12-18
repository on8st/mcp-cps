# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""One repeater, several sources: keep the entry of the source with the highest priority and fill its gaps
(location, antenna height, tone, colour code, talkgroups, ...) from the others.

Two entries are the same repeater when mode, output and input agree within 1 kHz and either the callsign
(without a -1 suffix or /P), the DMR ID, or the location (within 10 km) agrees."""
from __future__ import annotations

import re

from . import geo
from .sources import Repeater

FILL = ("antenna_agl_m", "town", "ctcss_access", "colour_code", "last_seen", "bm_id", "dmr_id", "network",
        "national_tg", "country", "country_mcc")
SAME_PLACE_KM = 10.0


def base_call(c: str) -> str:
    return re.sub(r"-\d+$", "", (c or "").upper().split("/")[0].strip())


def same(a: Repeater, b: Repeater) -> bool:
    if a.mode != b.mode or abs(a.output_hz - b.output_hz) > 1000 or abs(a.input_hz - b.input_hz) > 1000:
        return False
    if base_call(a.callsign) == base_call(b.callsign) or (a.dmr_id and a.dmr_id == b.dmr_id):
        return True
    return a.has_location and b.has_location and geo.km(a.lat, a.lon, b.lat, b.lon) <= SAME_PLACE_KM


def _fill(keep: Repeater, other: Repeater) -> None:
    if not keep.has_location and other.has_location:
        keep.lat, keep.lon = other.lat, other.lon
    for f in FILL:
        if getattr(keep, f) in (None, "") and getattr(other, f) not in (None, ""):
            setattr(keep, f, getattr(other, f))
    if not keep.talkgroups and other.talkgroups:
        keep.talkgroups = other.talkgroups
    if other.source != keep.source and other.source not in keep.also_in:
        keep.also_in.append(other.source)


def merge(reps: list[Repeater], priority: dict[str, int]) -> list[Repeater]:
    """Deduplicate across sources (never within one: a source's own entries are kept as they are).
    The result keeps the input order of the entries that stay."""
    order = sorted(range(len(reps)), key=lambda i: -priority.get(reps[i].source, 0))
    kept: dict[int, Repeater] = {}
    buckets: dict[tuple[str, int], list[int]] = {}
    for i in order:
        r = reps[i]
        k = round(r.output_hz / 1000)
        hit = None
        for kk in (k - 1, k, k + 1):
            for j in buckets.get((r.mode, kk), []):
                if kept[j].source != r.source and same(kept[j], r):
                    hit = j
                    break
            if hit is not None:
                break
        if hit is None:
            kept[i] = r
            buckets.setdefault((r.mode, k), []).append(i)
        else:
            _fill(kept[hit], r)
    return [kept[i] for i in sorted(kept)]
