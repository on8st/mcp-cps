# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""High-level calls used by the CLI and the MCP server: find repeaters near a place, build a profile."""
from __future__ import annotations

from pathlib import Path

from . import areas as A
from . import geo, sources
from .merge import merge
from .plan import build_plan, estimated_range_km
from .registry import Query, all_sources, load_countries, load_keys, repeaters_dir, resolve_countries


def _names(spec) -> list[str] | None:
    if spec is None:
        return None
    return [s.strip().lower() for s in (spec.split(",") if isinstance(spec, str) else spec) if s.strip()]


def gather(modes=("DMR", "FM"), country: str | None = None, sources_spec=None, max_age_days: float | None = 30,
           talkgroups: bool = True, near: tuple[float, float] | None = None, radius_km: float | None = None,
           user_dir=None, keys: dict | None = None, fetch=sources.fetch_json, mcc: str | None = None) -> dict:
    """Every chosen source for every chosen country, merged. Returns repeaters, skipped, the sources used
    (name -> credit, terms) and the countries.

    Sources: `sources_spec` (names, comma-separated) or, per country, its default list (countries.yaml), plus
    every source with a key the user has set, plus the user's own sources that cover the country."""
    countries, default_sources = load_countries(user_dir)
    chosen = resolve_countries(country, countries, mcc)
    registry = all_sources(user_dir)
    keys = load_keys() if keys is None else keys
    explicit = _names(sources_spec)
    reps, skipped, used = [], [], {}
    for c in chosen:
        if explicit is not None:
            names = explicit
        else:
            names = list(c.sources if c.sources is not None else default_sources)
            names += [n for n, s in registry.items() if s.key and keys.get(s.key) and n not in names]
            names += [n for n, s in registry.items() if s.origin == "user" and s.covers(c.code) and n not in names]
        for n in names:
            src = registry.get(n)
            if src is None:
                raise ValueError(f"unknown source {n!r}; known: {', '.join(sorted(registry))}")
            if not set(src.modes) & set(modes):
                continue
            if not src.covers(c.code):
                skipped.append({"source": n, "reason": f"does not cover {c.code}"})
                continue
            q = Query(country=c, modes=tuple(modes), max_age_days=max_age_days, talkgroups=talkgroups, fetch=fetch,
                      near=near, radius_km=radius_km, keys=keys, user_dir=user_dir, countries=countries)
            try:
                r, s = src.run(q)
            except Exception as e:  # one source down must not stop the others
                if explicit is None and len(names) > 1:
                    skipped.append({"source": n, "reason": f"source failed: {type(e).__name__}: {e}"})
                    continue
                raise
            for x in r:
                x.country = x.country or c.code
                if x.national_tg is None and x.country == c.code:
                    x.national_tg = c.national_tg
            reps += r
            skipped += s
            if r or not any(k.get("source") == n and "needs" in k.get("reason", "") for k in s):
                used[n] = {"credit": src.credit, **({"terms": src.terms} if src.terms else {})}
    prio = {n: s.priority for n, s in registry.items()}
    merged = merge(reps, prio)
    out = []
    for r in merged:
        if r.has_location:
            out.append(r)
        else:
            skipped.append({"callsign": r.callsign, "source": r.source,
                            "reason": "no location (no other source lists this repeater)"})
    return {"repeaters": out, "skipped": skipped, "sources": used, "countries": chosen}


def collect(modes=("DMR", "FM"), mcc: str = "206", max_age_days: float | None = 30, talkgroups: bool = True,
            fetch=sources.fetch_json, country: str | None = None, sources_spec=None, user_dir=None,
            keys: dict | None = None):
    """(repeaters, skipped) for a country (default Belgium, as before)."""
    g = gather(modes, country, sources_spec, max_age_days, talkgroups, user_dir=user_dir, keys=keys, fetch=fetch,
               mcc=None if country else mcc)
    return g["repeaters"], g["skipped"]


def find(near: str, radius_km: float = 30, modes=("DMR", "FM"), mcc: str = "206", max_age_days: float | None = 30,
         radio: str = "portable", fetch=sources.fetch_json, country: str | None = None, sources_spec=None,
         user_dir=None, keys: dict | None = None) -> dict:
    lat, lon = geo.parse_location(near)
    g = gather(modes, country, sources_spec, max_age_days, talkgroups="DMR" in modes, near=(lat, lon),
               radius_km=radius_km, user_dir=user_dir, keys=keys, fetch=fetch, mcc=None if country else mcc)
    reps = g["repeaters"]
    try:
        aset = A.make(None, g["countries"], reps, near=None, user_dir=user_dir)
    except ValueError:
        aset = A.locator_squares(reps)
    out = []
    for r in reps:
        d = geo.km(lat, lon, r.lat, r.lon)
        if d <= radius_km:
            area = aset.home(r)
            out.append({**r.public(), "distance_km": round(d, 1), "est_range_km": round(estimated_range_km(r, radio), 1),
                        "likely_in_range": d <= estimated_range_km(r, radio), "area": area,
                        **({"province": area} if aset.mode == "regions" else {})})
    out.sort(key=lambda x: x["distance_km"])
    return {"near": near, "radius_km": radius_km, "count": len(out), "repeaters": out,
            "countries": [c.code for c in g["countries"]],
            "sources": {k: v["credit"] for k, v in g["sources"].items()},
            "terms": {k: v["terms"] for k, v in g["sources"].items() if v.get("terms")},
            "note": "range is a radio-horizon estimate from the antenna height, not a coverage prediction"}


def plan(modes=("DMR", "FM"), country: str | None = None, sources_spec=None, zones: str | None = None,
         near: str | None = None, max_age_days: float | None = 30, user_dir=None, keys: dict | None = None,
         fetch=sources.fetch_json, **plan_kw) -> dict:
    """Collect and build the profile plan in one call (CLI and MCP)."""
    g = gather(modes, country, sources_spec, max_age_days, user_dir=user_dir, keys=keys, fetch=fetch)
    where = geo.parse_location(near) if near else None
    aset = A.make(zones, g["countries"], g["repeaters"], near=where, user_dir=user_dir)
    return build_plan(g["repeaters"], skipped=g["skipped"], areas=aset,
                      sources_used={k: v["credit"] for k, v in g["sources"].items()}, **plan_kw)


def write_profile(plan: dict, out: str | Path, overwrite: bool = False) -> Path:
    import yaml
    from mcp_cps.userconfig import _inside_mcp_cps
    p = Path(out).expanduser().resolve()
    repo = _inside_mcp_cps(p)
    if repo is not None:
        raise ValueError(f"refused: {p} is inside the mcp-cps checkout {repo}; use your own folder (mcp-cps init-config)")
    if p.exists() and not overwrite:
        raise ValueError(f"refused: {p} exists (pass overwrite to replace it)")
    p.parent.mkdir(parents=True, exist_ok=True)
    m = plan["meta"]
    areas_meta = m.get("areas") or m.get("provinces") or {}
    head = ["# Generated by mcp-cps repeaters import. Edit freely, or regenerate.",
            f"# Generated: {m['generated']}. Settings: {plan['report']['settings']}"]
    head += [f"# Source: {v}" for v in m["sources"].values()]
    head += [f"# Zones: {areas_meta.get('source')} ({areas_meta.get('license')})",
             "# Apply with: stage_from_file <device> <this file>, check the diff, approve, commit.", ""]
    p.write_text("\n".join(head) + yaml.safe_dump(plan["profile"], sort_keys=False, allow_unicode=True), encoding="utf-8")
    p.chmod(0o600)
    return p


def describe(country: str | None = None, user_dir=None) -> dict:
    """The sources (built-in and the user's) and countries known, with which key is set. No network."""
    countries, default_sources = load_countries(user_dir)
    keys = load_keys()
    srcs = {n: {**s.describe(), **({"key_set": bool(keys.get(s.key))} if s.key else {})}
            for n, s in sorted(all_sources(user_dir).items())}
    chosen = resolve_countries(country, countries) if country else list(countries.values())
    return {"sources": srcs, "default_sources": default_sources,
            "countries": {c.code: {"name": c.name, "mcc": c.mcc, "national_tg": c.national_tg,
                                   "sources": c.sources or default_sources, "zones": "regions" if c.areas else
                                   "rings / locator / single"} for c in chosen},
            "repeaters_dir": str(repeaters_dir(user_dir))}
