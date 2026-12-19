# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Repeater record, HTTP fetch with cache, and the two original sources: Brandmeister (DMR) and ON0 (FM, Belgium).

The other sources are plugins in `plugins/`; `registry.py` lists them all. Responses are cached in the data
folder so the servers are not hammered (never for sources whose terms forbid it). Parsing is separate from
fetching, so tests run on fictional data. mcp-cps ships no repeater data: every list is fetched by the user.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

UA = "mcp-cps (+https://github.com/on8st/mcp-cps)"
BM_API = "https://api.brandmeister.network/v2"
ON0_API = "https://on0.be/api/public/repeaters"
SOURCES = {
    "brandmeister": {"modes": ["DMR"], "coverage": "worldwide",
                     "credit": "Brandmeister network (api.brandmeister.network): colour code, last seen, static talkgroups"},
    "on0": {"modes": ["FM", "YSF", "DSTAR"], "coverage": "Belgium",
            "credit": "ON0 register (on0.be, by ON6URE, hosted by RF.Guru): public data, approximate locations"},
}
# DMR country code (MCC) -> Brandmeister master(s), when known without asking the API. Other countries: their
# masters come from the Brandmeister API (/v2/master) or from countries.yaml (see docs/repeaters.md).
BM_MASTERS = {"206": [2061]}


@dataclass
class Repeater:
    callsign: str
    mode: str                      # "FM", "DMR", "YSF" (C4FM) or "DSTAR"
    output_hz: int                 # what you listen to (channel rx)
    input_hz: int                  # what you transmit on (channel tx)
    lat: float
    lon: float
    source: str
    antenna_agl_m: float | None = None
    town: str | None = None
    ctcss_access: str | None = None          # FM: tone to send ("88.5")
    colour_code: int | None = None           # DMR
    talkgroups: dict[int, list[int]] = field(default_factory=dict)  # DMR: slot -> static TGs
    last_seen: str | None = None
    country_mcc: str | None = None
    bm_id: int | None = None
    dmr_id: int | None = None                # the repeater's DMR ID (RadioID, HearHam node), to join sources
    national_tg: int | None = None           # TS1 talkgroup when no static one is known
    country: str | None = None               # ISO 3166 alpha-2
    network: str | None = None               # DMR network (Brandmeister, DMR+, ...)
    also_in: list[str] = field(default_factory=list)   # other sources that list the same repeater

    @property
    def has_location(self) -> bool:
        return self.lat is not None and self.lon is not None and not (self.lat == 0 and self.lon == 0)

    def public(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, {}, [])}


def _cache_dir() -> Path:
    from hytera_sdk.service import default_data_dir
    d = default_data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"redirect refused ({code}) for an authenticated request",
                                     headers, fp)


def fetch_json(url: str, ttl_s: int = 600, opener=None, headers: dict | None = None, redirects: bool = True,
               timeout: int = 60):
    """GET url as JSON. ttl_s > 0: cached that long in the data folder (keyed on the URL only, so put keys in
    headers, never in the URL); ttl_s <= 0: nothing is read from or written to disk. redirects=False refuses
    any redirect (for requests that carry a token)."""
    key = "".join(c if c.isalnum() else "_" for c in url)[-150:] + ".json"
    path = _cache_dir() / key if ttl_s > 0 else None
    if path and path.exists() and time.time() - path.stat().st_mtime < ttl_s:
        return json.loads(path.read_text(encoding="utf-8"))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    if opener is None:
        opener = (urllib.request.urlopen if redirects
                  else urllib.request.build_opener(_NoRedirect).open)
    with opener(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    if path:
        path.write_text(json.dumps(data), encoding="utf-8")
    return data


def fetch_text(url: str, ttl_s: int = 86400, timeout: int = 60) -> str:
    """GET url as text (a CSV list), cached like fetch_json."""
    key = "".join(c if c.isalnum() else "_" for c in url)[-150:] + ".txt"
    path = _cache_dir() / key if ttl_s > 0 else None
    if path and path.exists() and time.time() - path.stat().st_mtime < ttl_s:
        return path.read_text(encoding="utf-8")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode("utf-8-sig", errors="replace")
    if path:
        path.write_text(text, encoding="utf-8")
    return text


def _mhz(x) -> int | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return int(round(v * 1_000_000)) if v > 0 else None


# ---------------------------------------------------------------- Brandmeister
def parse_bm_devices(devices: list[dict], mcc: str | tuple[str, ...] | None = None, max_age_days: float | None = 30,
                     now: dt.datetime | None = None) -> tuple[list[Repeater], list[dict]]:
    """Repeaters (6-digit ids) only; hotspots and personal ids are skipped. Returns (repeaters, skipped).
    mcc: one DMR country code or several (Germany 262/263)."""
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    mccs = (mcc,) if isinstance(mcc, str) else tuple(mcc or ())
    out, skipped = [], []
    for d in devices:
        rid = str(d.get("id", ""))
        if len(rid) != 6 or (mccs and not rid.startswith(mccs)):
            continue
        tx, rx = _mhz(d.get("tx")), _mhz(d.get("rx"))
        why = None
        if not tx or not rx or tx == rx:
            why = "no duplex frequencies"
        elif d.get("colorcode") is None:
            why = "no colour code"
        elif max_age_days is not None:
            try:
                age = (now - dt.datetime.strptime(d.get("last_seen") or "", "%Y-%m-%d %H:%M:%S")).total_seconds() / 86400
            except ValueError:
                age = None
            if age is None or age > max_age_days:
                why = f"not seen for more than {max_age_days:g} days (last seen {d.get('last_seen')})"
        if why:
            skipped.append({"callsign": d.get("callsign"), "source": "brandmeister", "reason": why})
            continue
        out.append(Repeater(callsign=str(d["callsign"]).upper(), mode="DMR", output_hz=tx, input_hz=rx,
                            lat=float(d.get("lat") or 0), lon=float(d.get("lng") or 0), source="brandmeister",
                            antenna_agl_m=d.get("agl"), town=d.get("city"), colour_code=int(d["colorcode"]),
                            last_seen=d.get("last_seen"), country_mcc=rid[:3], bm_id=int(rid), dmr_id=int(rid),
                            network="Brandmeister"))
    return out, skipped


def parse_bm_talkgroups(rows: list[dict]) -> dict[int, list[int]]:
    tg: dict[int, list[int]] = {}
    for r in rows:
        try:
            tg.setdefault(int(r["slot"]), []).append(int(r["talkgroup"]))
        except (KeyError, ValueError):
            continue
    return tg


def bm_masters_for(iso2: str, fetch=fetch_json) -> list[int]:
    """The Brandmeister masters serving a country, from the API's master list (cached a day)."""
    return [int(m["id"]) for m in fetch(f"{BM_API}/master", ttl_s=86400)
            if str(m.get("country", "")).upper() == iso2.upper()]


def brandmeister(mcc: str | tuple[str, ...] = "206", max_age_days: float | None = 30, talkgroups: bool = True,
                 fetch=fetch_json, masters: list[int] | None = None) -> tuple[list[Repeater], list[dict]]:
    mccs = (mcc,) if isinstance(mcc, str) else tuple(mcc)
    if masters is None:
        masters = [m for c in mccs for m in BM_MASTERS.get(c, [])]
    if not masters:
        raise ValueError(f"no Brandmeister master known for country code {'/'.join(mccs)}")
    devices = []
    for m in masters:
        devices += fetch(f"{BM_API}/device/byMaster/{m}")
    reps, skipped = parse_bm_devices(devices, mccs, max_age_days)
    if talkgroups:
        for r in reps:
            try:
                r.talkgroups = parse_bm_talkgroups(fetch(f"{BM_API}/device/{r.bm_id}/talkgroup", ttl_s=3600))
            except Exception:  # talkgroups are a bonus; the channel still works with defaults
                r.talkgroups = {}
    return reps, skipped


# ---------------------------------------------------------------- ON0 (Belgium)
def on0_modes(text: str) -> set[str]:
    """ON0's mode text -> our modes: 'FM', 'FM + C4FM' (FM and YSF), 'C4FM', 'DV' and 'D-STAR' (D-Star)."""
    from .plugins._util import mode_parts
    return mode_parts(text) & {"FM", "YSF", "DSTAR"}


def parse_on0(doc: dict, modes: tuple[str, ...] = ("FM",)) -> tuple[list[Repeater], list[dict]]:
    """Repeater outputs that are on air, with an input frequency and not receive-only: FM, YSF (C4FM) and D-Star
    (ON0 writes it DV). DMR comes from Brandmeister, not from here."""
    out, skipped = [], []
    for r in doc.get("repeaters", []):
        for s in r.get("sites", []):
            for f in s.get("frequencies", []):
                if f.get("direction") != "OUTPUT" or f.get("kind") != "REPEATER":
                    continue
                mode = (f.get("mode") or "").upper()
                got = [m for m in ("FM", "YSF", "DSTAR") if m in on0_modes(mode) and m in modes]
                why = None
                if not got:
                    if on0_modes(mode):
                        continue                  # a mode that was not asked for
                    why = f"mode {mode or 'unknown'} (FM, C4FM and D-Star from this source)"
                elif not f.get("online"):
                    why = "off air"
                elif s.get("receiveOnly"):
                    why = "receive-only site"
                elif not _mhz(f.get("inputMHz")):
                    why = "no input frequency"
                if why:
                    skipped.append({"callsign": r.get("callsign"), "source": "on0", "reason": why,
                                    "mhz": f.get("frequencyMHz")})
                    continue
                tone = f.get("ctcssInHz")
                for m in got:
                    out.append(Repeater(callsign=str(r["callsign"]).upper(), mode=m, output_hz=_mhz(f["frequencyMHz"]),
                                        input_hz=_mhz(f["inputMHz"]), lat=float(s.get("latitude") or 0),
                                        lon=float(s.get("longitude") or 0), source="on0",
                                        antenna_agl_m=f.get("antennaHeightM") or s.get("antennaHeightM"),
                                        town=s.get("town"),
                                        ctcss_access=f"{float(tone):.1f}" if tone and m == "FM" else None,
                                        country_mcc="206", country="BE"))
    return out, skipped


def on0(fetch=fetch_json) -> tuple[list[Repeater], list[dict]]:
    return parse_on0(fetch(ON0_API))
