# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Areas that become zones: one zone per area, each repeater in its own area first, then in the areas its range
reaches (rule coverage) or that lie within border_km (rule border).

  regions   polygons from a region file (Belgium: provinces); a country without one cannot use this
  rings     distance rings around your place (needs near): 0-25, 25-50, 50-100, 100+ km by default
  locator   one zone per 4-character Maidenhead square (JO20, JO21, ...) that holds a repeater
  single    one zone for everything

A region file is JSON: {"source": "...", "license": "...", "order": [names], "regions": [{"name": ..., "rings":
[[[lon, lat], ...], ...]}]} ("provinces" is read as "regions"). Put your own in <repeaters dir>/areas/ and name it
in countries.yaml (areas: <file>); mcp-cps ships only the Belgian one.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from importlib.resources import files
from typing import Callable

from . import geo
from .registry import Country, repeaters_dir
from .sources import Repeater

MODES = ("regions", "rings", "locator", "single")
RING_EDGES_KM = (25, 50, 100)
BE_ORDER = ["Antwerpen", "Limburg", "Oost-Vlaanderen", "West-Vlaanderen", "Vlaams-Brabant", "Brussel",
            "Waals-Brabant", "Henegouwen", "Luik", "Namen", "Luxemburg"]


class Ring:
    def __init__(self, name: str, centre: tuple[float, float], lo: float, hi: float):
        self.name, self.centre, self.lo, self.hi = name, centre, lo, hi

    def contains(self, lat: float, lon: float) -> bool:
        return self.lo <= geo.km(*self.centre, lat, lon) < self.hi

    def distance_km(self, lat: float, lon: float) -> float:
        d = geo.km(*self.centre, lat, lon)
        return max(0.0, self.lo - d, d - self.hi)


class Everywhere:
    def __init__(self, name: str):
        self.name = name

    def contains(self, lat: float, lon: float) -> bool:
        return True

    def distance_km(self, lat: float, lon: float) -> float:
        return 0.0


def square(loc4: str) -> geo.Province:
    lat, lon = geo.locator_to_latlon(loc4)
    a, b, c, d = lat - 0.5, lon - 1.0, lat + 0.5, lon + 1.0
    return geo.Province(loc4, [[[b, a], [d, a], [d, c], [b, c], [b, a]]])


def locator4(lat: float, lon: float) -> str:
    x, y = lon + 180, lat + 90
    return f"{chr(65 + int(x // 20))}{chr(65 + int(y // 10))}{int(x % 20 // 2)}{int(y % 10)}"


@dataclass
class AreaSet:
    mode: str
    areas: list
    meta: dict = field(default_factory=dict)
    home: Callable[[Repeater], str | None] = lambda r: None
    outside: str = "outside every area"
    zone_prefix: str = ""

    def zone_name(self, area_name: str) -> str:
        return f"{self.zone_prefix}{area_name}"


def _load_region_file(name: str, user_dir) -> dict:
    p = repeaters_dir(user_dir) / "areas" / name
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return json.loads(files("mcp_cps.repeaters").joinpath(f"data/{name}").read_text(encoding="utf-8"))


def regions(countries: list[Country], user_dir=None) -> AreaSet:
    areas, metas, homes = [], [], []
    for c in countries:
        if not c.areas:
            raise ValueError(f"no region file for {c.code}: use zones rings, locator or single, "
                             f"or add one (<repeaters dir>/areas/, countries.yaml areas:)")
        doc = _load_region_file(c.areas, user_dir)
        regs = [geo.Province(p["name"], p["rings"]) for p in doc.get("regions") or doc.get("provinces")]
        order = doc.get("order") or (BE_ORDER if c.code == "BE" else [p.name for p in regs])
        by = {p.name: p for p in regs}
        areas += [by[n] for n in order if n in by] + [p for p in regs if p.name not in order]
        metas.append({"source": doc.get("source"), "license": doc.get("license")})

        def home(r, regs=regs, code=c.code):
            if code == "BE":
                pc = geo.province_of_postcode(r.town)
                if pc:
                    return pc
            hit = [p.name for p in regs if p.contains(r.lat, r.lon)]
            return hit[0] if hit else None
        homes.append(home)
    meta = metas[0] if len(metas) == 1 else {"source": "; ".join(str(m["source"]) for m in metas),
                                              "license": "; ".join(str(m["license"]) for m in metas)}

    def any_home(r):
        return next((h for h in (f(r) for f in homes) if h), None)
    names = " / ".join(c.name for c in countries)
    return AreaSet("regions", areas, meta, any_home, outside=f"not in {names}")


def rings(near: tuple[float, float], edges_km=RING_EDGES_KM) -> AreaSet:
    edges = [0.0, *[float(e) for e in edges_km], math.inf]
    areas = [Ring(f"{lo:g}-{hi:g}km" if hi != math.inf else f"{lo:g}km+", near, lo, hi)
             for lo, hi in zip(edges, edges[1:])]

    def home(r):
        return next((a.name for a in areas if a.contains(r.lat, r.lon)), None)
    return AreaSet("rings", areas, {"source": f"distance rings around {near[0]:.2f},{near[1]:.2f}",
                                    "license": "n/a"}, home, zone_prefix="RPT ")


def locator_squares(reps: list[Repeater], near: tuple[float, float] | None = None) -> AreaSet:
    locs = sorted({locator4(r.lat, r.lon) for r in reps if r.has_location})
    areas = [square(x) for x in locs]
    if near:
        areas.sort(key=lambda a: geo.km(*near, *a.centre))
    return AreaSet("locator", areas, {"source": "Maidenhead locator squares", "license": "n/a"},
                   lambda r: locator4(r.lat, r.lon), zone_prefix="RPT ")


def single(name: str) -> AreaSet:
    return AreaSet("single", [Everywhere(name)], {"source": "one zone", "license": "n/a"}, lambda r: name)


def make(mode: str | None, countries: list[Country], reps: list[Repeater], near=None, user_dir=None,
         ring_edges_km=RING_EDGES_KM) -> AreaSet:
    """mode None: regions when every country has a region file, else rings around near, else locator squares."""
    if mode is None:
        mode = "regions" if all(c.areas for c in countries) else ("rings" if near else "locator")
    if mode == "regions":
        return regions(countries, user_dir)
    if mode == "rings":
        if not near:
            raise ValueError("zones rings needs a place (near: locator or lat,lon)")
        return rings(near, ring_edges_km)
    if mode == "locator":
        return locator_squares(reps, near)
    if mode == "single":
        return single("Repeaters " + "/".join(c.code for c in countries))
    raise ValueError(f"unknown zones mode {mode!r}; use one of {', '.join(MODES)}")
