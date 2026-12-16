#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Build src/mcp_dmr/repeaters/data/be_provinces.json from Statbel's statistical sectors (CC BY 4.0).

Dev-only tool (needs shapely + pyproj; the runtime does not). Input: the GeoJSON of
"Statistical sectors 2026" (EPSG 3812) from https://statbel.fgov.be/en/open-data/statistical-sectors-2026.
Dissolves sectors into the 10 provinces + the Brussels-Capital Region, simplifies (~150 m) and stores
WGS84 rings rounded to 5 decimals.

Usage: build_be_provinces.py <sectors.geojson> <out.json>
"""
import json
import sys

from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform, unary_union  # noqa: deprecated transform is fine for a one-off build

NAMES = {"10000": "Antwerpen", "70000": "Limburg", "40000": "Oost-Vlaanderen", "30000": "West-Vlaanderen",
         "20001": "Vlaams-Brabant", "20002": "Waals-Brabant", "50000": "Henegouwen", "60000": "Luik",
         "80000": "Luxemburg", "90000": "Namen", "BRU": "Brussel"}


def main(src, out):
    feats = json.load(open(src, encoding="utf-8"))["features"]
    groups = {}
    for f in feats:
        p = f["properties"]
        key = p["cd_prov_refnis"] or ("BRU" if p["cd_rgn_refnis"] == "04000" else None)
        if key is None:
            raise SystemExit(f"no province for {p['cd_sector']}")
        groups.setdefault(key, []).append(shape(f["geometry"]).buffer(0))
    to_wgs = Transformer.from_crs(3812, 4326, always_xy=True).transform
    provinces = []
    for key, geoms in sorted(groups.items()):
        g = unary_union(geoms).buffer(1).buffer(-1).simplify(150, preserve_topology=True)
        g = transform(to_wgs, g)
        polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
        # exterior and interior rings (holes: Vlaams-Brabant around Brussels); even-odd ray casting uses all
        rings = [[[round(x, 5), round(y, 5)] for x, y in r.coords]
                 for p in polys if p.area > 1e-6 for r in [p.exterior, *p.interiors] if len(r.coords) > 3]
        provinces.append({"name": NAMES[key], "refnis": key, "rings": rings})
    doc = {"source": "Statbel (Directorate-General Statistics - Statistics Belgium), statistical sectors 2026",
           "license": "CC BY 4.0 (https://statbel.fgov.be/en/open-data); modified: dissolved into provinces, "
                      "simplified to about 150 m, converted to WGS84",
           "provinces": provinces}
    json.dump(doc, open(out, "w", encoding="utf-8"), separators=(",", ":"), ensure_ascii=False)
    print(out, sum(len(r) for p in provinces for r in p["rings"]), "points")


if __name__ == "__main__":
    main(*sys.argv[1:3])
