# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The user's own sources, without code.

<repeaters dir>/sources/<name>.yaml describes a CSV or JSON list (a URL or a file) and maps its columns:

    name: nl-fm                     # optional, default the file name
    url: https://example.org/list.csv   # or file: lists/nl.csv (relative to the repeaters dir)
    format: csv                     # csv or json; json: records: data.items (dotted path to the list)
    delimiter: ","
    country: NL                     # or coverage: [NL, BE] / world
    modes: [FM]
    default_mode: FM                # when there is no mode column
    priority: 90                    # higher wins over other sources for the same repeater
    credit: "Example list (example.org)"
    ttl_s: 86400                    # cache time for a URL (0: never stored)
    fields:                         # target: the column's name in the list
      callsign: CALL
      output_mhz: TX                # or output_hz
      input_mhz: RX                 # or input_hz, offset_mhz, offset_hz
      ctcss: TONE
      lat: LAT
      lon: LON                      # or locator: QTH
      mode: MODE
      colour_code: CC
      antenna_m: AGL
      town: PLACE
      status: STATUS
    mode_map: {ANALOG: FM, DIGITAL: DMR}
    active_values: [ACTIVE, OPERATIONAL, "Y"]   # when status is mapped

<repeaters dir>/own.yaml lists repeaters by hand (priority 100: they win over every source):

    repeaters:
      - {callsign: ON0XX, mode: FM, output_mhz: 145.6, offset_mhz: -0.6, ctcss: 79.7, locator: JO20ex}
      - {callsign: ON0XY, mode: DMR, output_mhz: 439.1, input_mhz: 431.5, colour_code: 1, lat: 50.9, lon: 4.4,
         talkgroups: {1: [206], 2: [2061]}}
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

import yaml

from .. import geo
from ..registry import Query, Source
from ..sources import Repeater, fetch_text
from ._util import colour_code, hz_from_mhz, mode_parts, num, skip, tone

OWN_FIELDS = {k: k for k in ("callsign", "output_mhz", "output_hz", "input_mhz", "input_hz", "offset_mhz",
                             "offset_hz", "ctcss", "lat", "lon", "locator", "mode", "colour_code", "antenna_m",
                             "town", "status", "talkgroups", "country")}


def _dig(doc, path: str | None):
    for k in (path or "").split("."):
        if k:
            doc = doc[k]
    return doc


def records(spec: dict, base: Path, fetch=None) -> list[dict]:
    fmt = spec.get("format", "csv").lower()
    if spec.get("file"):
        p = Path(spec["file"]).expanduser()
        text = (p if p.is_absolute() else base / p).read_text(encoding="utf-8-sig")
    elif spec.get("url"):
        text = fetch_text(spec["url"], ttl_s=int(spec.get("ttl_s", 86400))) if fetch is None else fetch(spec["url"])
    else:
        raise ValueError(f"source {spec.get('name')}: needs url or file")
    if fmt == "json":
        import json
        rows = _dig(json.loads(text), spec.get("records"))
        return [r for r in rows if isinstance(r, dict)]
    return list(csv.DictReader(io.StringIO(text), delimiter=spec.get("delimiter", ",")))


def parse_rows(rows: list[dict], spec: dict, q: Query, source: str) -> tuple[list[Repeater], list[dict]]:
    f = spec.get("fields") or OWN_FIELDS
    mode_map = {str(k).upper(): str(v).upper() for k, v in (spec.get("mode_map") or {}).items()}
    active = {str(v).upper() for v in spec.get("active_values") or []}

    def g(row, key):
        col = f.get(key)
        v = row.get(col) if col else None
        return v.strip() if isinstance(v, str) else v

    out, skipped = [], []
    for row in rows:
        call = str(g(row, "callsign") or "").upper()
        raw_mode = g(row, "mode")
        modes = ({mode_map.get(str(raw_mode).upper(), str(raw_mode).upper())} | mode_parts(raw_mode)) if raw_mode \
            else {str(spec.get("default_mode", "FM")).upper()}
        modes = {mode_map.get(m, m) for m in modes}
        want = [m for m in ("FM", "DMR") if m in modes and q.wants(m)]
        if not want:
            continue
        if active and f.get("status") and str(g(row, "status") or "").upper() not in active:
            skipped.append(skip(call, source, f"status {g(row, 'status')}"))
            continue
        out_hz = hz_from_mhz(g(row, "output_mhz")) or (int(num(g(row, "output_hz")) or 0) or None)
        in_hz = hz_from_mhz(g(row, "input_mhz")) or (int(num(g(row, "input_hz")) or 0) or None)
        if out_hz and not in_hz:
            off = num(g(row, "offset_mhz"))
            off = off * 1e6 if off is not None else num(g(row, "offset_hz"))
            in_hz = out_hz + int(round(off)) if off else None
        if not out_hz or not in_hz or out_hz == in_hz:
            skipped.append(skip(call, source, "no duplex frequencies"))
            continue
        lat, lon = num(g(row, "lat")), num(g(row, "lon"))
        if lat is None or lon is None:
            try:
                lat, lon = geo.locator_to_latlon(str(g(row, "locator") or ""))
            except ValueError:
                skipped.append(skip(call, source, "no location"))
                continue
        if not q.in_scope(lat, lon) and q.near:
            continue
        tgs = {}
        if isinstance(row.get("talkgroups"), dict):
            tgs = {int(k): [int(t) for t in v] for k, v in row["talkgroups"].items()}
        for m in want:
            cc = colour_code(g(row, "colour_code")) if m == "DMR" else None
            if m == "DMR" and cc is None:
                skipped.append(skip(call, source, "no colour code"))
                continue
            out.append(Repeater(callsign=call, mode=m, output_hz=out_hz, input_hz=in_hz, lat=lat, lon=lon,
                                source=source, antenna_agl_m=num(g(row, "antenna_m")), town=g(row, "town") or None,
                                ctcss_access=tone(g(row, "ctcss")) if m == "FM" else None, colour_code=cc,
                                talkgroups=tgs if m == "DMR" else {},
                                country=str(g(row, "country") or q.country.code).upper()))
    return out, skipped


def _coverage(spec: dict):
    if spec.get("coverage") == "world":
        return "world"
    cov = spec.get("coverage") or ([spec["country"]] if spec.get("country") else None)
    return [c.upper() for c in cov] if cov else "world"


def source_from_spec(spec: dict, base: Path, name: str) -> Source:
    def run(q: Query):
        return parse_rows(records(spec, base), spec, q, name)
    return Source(name=name, modes=[m.upper() for m in spec.get("modes", ["FM", "DMR"])], run=run,
                  coverage=_coverage(spec), priority=int(spec.get("priority", 90)),
                  credit=spec.get("credit", f"your own source {name}"), terms=spec.get("terms"), origin="user")


def own_source(path: Path) -> Source:
    def run(q: Query):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        rows = [r for r in doc.get("repeaters", []) if str(r.get("country", q.country.code)).upper() == q.country.code]
        return parse_rows(rows, {"fields": OWN_FIELDS}, q, "own")
    return Source(name="own", modes=["FM", "DMR"], run=run, priority=100, credit="your own list (own.yaml)",
                  origin="user")


def load(base: Path) -> dict[str, Source]:
    out: dict[str, Source] = {}
    d = base / "sources"
    if d.is_dir():
        for p in sorted(d.glob("*.y*ml")):
            spec = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            name = str(spec.get("name") or p.stem)
            out[name] = source_from_spec(spec, base, name)
    if (base / "own.yaml").exists():
        out["own"] = own_source(base / "own.yaml")
    return out
