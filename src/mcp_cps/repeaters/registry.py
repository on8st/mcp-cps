# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Repeater sources as plugins, countries, and the user's own additions.

A source is a `Source`: a name, the modes it gives, the countries it covers, a priority (which source wins when
two list the same repeater) and a `run(query)` that returns (repeaters, skipped). Built-in sources live in
`plugins/`; a user adds a source without code by dropping a YAML file in `<repeaters dir>/sources/` (a CSV or
JSON list with a column map), or lists repeaters by hand in `<repeaters dir>/own.yaml` (see docs/repeaters.md).

The repeaters dir is, in order: the `user_dir` argument, $MCP_CPS_REPEATERS, `<data folder>/repeaters`.
Keys for sources that need one come from the environment or `<data folder>/keys.yaml` (never from the repo).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Callable

import yaml

from . import geo
from .sources import Repeater, fetch_json

KEY_ENV = {"openrepeater": "MCP_CPS_OPENREPEATER_KEY", "repeaterbook": "MCP_CPS_REPEATERBOOK_TOKEN",
           "repeaterbook_user_agent": "MCP_CPS_REPEATERBOOK_UA"}


# ---------------------------------------------------------------- countries
@dataclass
class Country:
    code: str
    name: str
    mcc: list[str]
    national_tg: int | None = None
    names: list[str] = field(default_factory=list)
    bm_masters: list[int] | None = None
    bbox: list[float] | None = None
    sources: list[str] | None = None
    areas: str | None = None
    repeaterbook: str | None = None

    def all_names(self) -> list[str]:
        return [self.name, *self.names]

    def named_in(self, text: str | None) -> bool:
        return bool(text) and any(re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", text, re.I) for n in self.all_names())

    def in_bbox(self, lat: float, lon: float) -> bool:
        if not self.bbox:
            return False
        a, b, c, d = self.bbox
        return a <= lat <= c and b <= lon <= d


def repeaters_dir(user_dir: str | Path | None = None) -> Path:
    if user_dir:
        return Path(user_dir).expanduser()
    if os.environ.get("MCP_CPS_REPEATERS"):
        return Path(os.environ["MCP_CPS_REPEATERS"]).expanduser()
    from hytera_sdk.service import default_data_dir
    return default_data_dir() / "repeaters"


@lru_cache(maxsize=1)
def _builtin_countries() -> dict:
    return yaml.safe_load(files("mcp_cps.repeaters").joinpath("data/countries.yaml").read_text(encoding="utf-8"))


def load_countries(user_dir: str | Path | None = None) -> tuple[dict[str, Country], list[str]]:
    """Built-in countries, overridden or extended by <repeaters dir>/countries.yaml. Returns (countries, default sources)."""
    doc = _builtin_countries()
    raw = {str(k).upper(): dict(v) for k, v in doc["countries"].items()}
    default_sources = list(doc.get("default_sources", []))
    user = repeaters_dir(user_dir) / "countries.yaml"
    if user.exists():
        u = yaml.safe_load(user.read_text(encoding="utf-8")) or {}
        default_sources = list(u.get("default_sources", default_sources))
        for k, v in (u.get("countries") or {}).items():
            raw[str(k).upper()] = {**raw.get(str(k).upper(), {}), **v}
    out = {}
    for k, v in raw.items():
        out[k.upper()] = Country(code=k.upper(), name=v["name"], mcc=[str(m) for m in v.get("mcc", [])],
                                 national_tg=v.get("national_tg"), names=list(v.get("names", [])),
                                 bm_masters=v.get("bm_masters"), bbox=v.get("bbox"), sources=v.get("sources"),
                                 areas=v.get("areas"), repeaterbook=v.get("repeaterbook"))
    return out, default_sources


def resolve_countries(spec: str | None, countries: dict[str, Country], mcc: str | None = None) -> list[Country]:
    """'BE', 'BE,NL', a DMR country code ('206'), or None with mcc."""
    want = [s.strip() for s in (spec or mcc or "BE").split(",") if s.strip()]
    out = []
    for w in want:
        hit = countries.get(w.upper()) or next((c for c in countries.values() if w in c.mcc), None) \
            or next((c for c in countries.values() if w.lower() in (n.lower() for n in c.all_names())), None)
        if hit is None:
            raise ValueError(f"unknown country {w!r}; known: {', '.join(sorted(countries))} "
                             "(add one in <repeaters dir>/countries.yaml)")
        out.append(hit)
    return out


# ---------------------------------------------------------------- keys
def load_keys(env: dict | None = None) -> dict[str, str]:
    """Source keys: <data folder>/keys.yaml, overridden by the environment. Never logged or cached."""
    env = os.environ if env is None else env
    keys: dict[str, str] = {}
    from hytera_sdk.service import default_data_dir
    p = default_data_dir() / "keys.yaml"
    if p.exists():
        keys.update({k: str(v) for k, v in (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).items() if v})
    for k, e in KEY_ENV.items():
        if env.get(e):
            keys[k] = env[e]
    return keys


# ---------------------------------------------------------------- query and source
@dataclass
class Query:
    country: Country
    modes: tuple[str, ...] = ("DMR", "FM")
    max_age_days: float | None = 30
    talkgroups: bool = True
    fetch: Callable = fetch_json
    near: tuple[float, float] | None = None
    radius_km: float | None = None
    keys: dict = field(default_factory=dict)
    user_dir: Path | None = None
    countries: dict = field(default_factory=dict)

    def wants(self, mode: str) -> bool:
        return mode in self.modes

    def in_scope(self, lat: float | None, lon: float | None, place: str | None = None) -> bool:
        """For world-wide lists: near a place (find), else in this country (named in the place text, or inside
        its rough box when the text names no other known country)."""
        if self.near and self.radius_km is not None:
            return lat is not None and lon is not None and geo.km(*self.near, lat, lon) <= self.radius_km
        if self.country.named_in(place):
            return True
        if place and any(c.named_in(place) for c in self.countries.values() if c.code != self.country.code):
            return False
        return lat is not None and lon is not None and self.country.in_bbox(lat, lon)


@dataclass
class Source:
    name: str
    modes: list[str]
    credit: str
    run: Callable[[Query], tuple[list[Repeater], list[dict]]]
    coverage: list[str] | str = "world"      # "world" or ISO country codes
    priority: int = 50                        # higher wins when two sources list the same repeater
    key: str | None = None                    # name of the key it needs (load_keys)
    terms: str | None = None                  # what the source's terms allow, shown with the credit
    origin: str = "built-in"

    def covers(self, code: str) -> bool:
        return self.coverage == "world" or code in self.coverage

    def describe(self) -> dict:
        return {"modes": self.modes, "coverage": self.coverage if self.coverage == "world" else list(self.coverage),
                "priority": self.priority, "key": self.key, "credit": self.credit, "terms": self.terms,
                "origin": self.origin}


REGISTRY: dict[str, Source] = {}


def register(src: Source) -> Source:
    REGISTRY[src.name] = src
    return src


def all_sources(user_dir: str | Path | None = None) -> dict[str, Source]:
    """Built-in sources plus the user's (sources/*.yaml, own.yaml). A user source may replace a built-in one."""
    from . import plugins  # noqa: F401  (registers the built-in sources)
    from .plugins import userfile
    out = dict(REGISTRY)
    out.update(userfile.load(repeaters_dir(user_dir)))
    return out
