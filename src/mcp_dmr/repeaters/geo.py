# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Small geometry helpers: distances, Maidenhead locators, radio horizon, Belgian provinces."""
from __future__ import annotations

import json
import math
from functools import lru_cache
from importlib.resources import files

R_EARTH = 6371.0


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(a))


def locator_to_latlon(loc: str) -> tuple[float, float]:
    """Centre of a 4-, 6- or 8-character Maidenhead locator."""
    s = loc.strip().upper()
    if len(s) not in (4, 6, 8) or not (s[0:2].isalpha() and s[2:4].isdigit()):
        raise ValueError(f"not a Maidenhead locator: {loc!r}")
    lon, lat = (ord(s[0]) - 65) * 20 - 180, (ord(s[1]) - 65) * 10 - 90
    lon, lat, w, h = lon + int(s[2]) * 2, lat + int(s[3]), 2.0, 1.0
    if len(s) >= 6:
        w, h = w / 24, h / 24
        lon, lat = lon + (ord(s[4]) - 65) * w, lat + (ord(s[5]) - 65) * h
    if len(s) == 8:
        w, h = w / 10, h / 10
        lon, lat = lon + int(s[6]) * w, lat + int(s[7]) * h
    return lat + h / 2, lon + w / 2


def parse_location(near: str) -> tuple[float, float]:
    """'JO20ex' or '50.88,4.70'."""
    if "," in near:
        a, b = near.split(",", 1)
        return float(a), float(b)
    return locator_to_latlon(near)


def radio_horizon_km(h_repeater_m: float, h_user_m: float = 1.5) -> float:
    """Radio horizon (4/3 earth): 4.12 * (sqrt(h1) + sqrt(h2)) km. A first estimate, not a coverage model."""
    return 4.12 * (math.sqrt(max(h_repeater_m, 0.0)) + math.sqrt(max(h_user_m, 0.0)))


def _seg_dist_km(lat, lon, a, b) -> float:
    """Point to segment distance, local equirectangular projection (fine at province scale)."""
    kx = math.cos(math.radians(lat)) * math.pi / 180 * R_EARTH
    ky = math.pi / 180 * R_EARTH
    ax, ay = (a[0] - lon) * kx, (a[1] - lat) * ky
    bx, by = (b[0] - lon) * kx, (b[1] - lat) * ky
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy)


class Province:
    def __init__(self, name: str, rings: list[list[list[float]]]):
        self.name, self.rings = name, rings
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self.centre = (sum(ys) / len(ys), sum(xs) / len(xs))

    def contains(self, lat: float, lon: float) -> bool:
        inside = False
        for ring in self.rings:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                    inside = not inside
        return inside

    def distance_km(self, lat: float, lon: float) -> float:
        """0 inside, else the distance to the nearest border point."""
        if self.contains(lat, lon):
            return 0.0
        return min(_seg_dist_km(lat, lon, a, b) for ring in self.rings for a, b in zip(ring, ring[1:]))


@lru_cache(maxsize=1)
def be_provinces() -> tuple[dict, list[Province]]:
    doc = json.loads(files("mcp_dmr.repeaters").joinpath("data/be_provinces.json").read_text(encoding="utf-8"))
    return {"source": doc["source"], "license": doc["license"]}, [Province(p["name"], p["rings"]) for p in doc["provinces"]]


# Belgian postcode ranges -> province (bpost)
_POSTCODES = [(1000, 1299, "Brussel"), (1300, 1499, "Waals-Brabant"), (1500, 1999, "Vlaams-Brabant"),
              (2000, 2999, "Antwerpen"), (3000, 3499, "Vlaams-Brabant"), (3500, 3999, "Limburg"),
              (4000, 4999, "Luik"), (5000, 5999, "Namen"), (6000, 6599, "Henegouwen"),
              (6600, 6999, "Luxemburg"), (7000, 7999, "Henegouwen"), (8000, 8999, "West-Vlaanderen"),
              (9000, 9999, "Oost-Vlaanderen")]


def province_of_postcode(town: str | None) -> str | None:
    if not town or not town[:4].isdigit():
        return None
    pc = int(town[:4])
    return next((n for lo, hi, n in _POSTCODES if lo <= pc <= hi), None)


def province_of(lat: float, lon: float) -> str | None:
    _meta, provs = be_provinces()
    hit = [p.name for p in provs if p.contains(lat, lon)]
    return hit[0] if hit else None
