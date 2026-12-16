# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Repeater sources: Brandmeister (DMR) and ON0 (FM, Belgium).

Both are public, key-less JSON APIs. Responses are cached in the data folder (default 10 minutes)
so the servers are not hammered. Parsing is separate from fetching, so tests run on fictional data.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

UA = "mcp-dmr (+https://github.com/on8st/mcp-dmr)"
BM_API = "https://api.brandmeister.network/v2"
ON0_API = "https://on0.be/api/public/repeaters"
SOURCES = {
    "brandmeister": {"modes": ["DMR"], "coverage": "worldwide",
                     "credit": "Brandmeister network (api.brandmeister.network): colour code, last seen, static talkgroups"},
    "on0": {"modes": ["FM"], "coverage": "Belgium",
            "credit": "ON0 register (on0.be, by ON6URE, hosted by RF.Guru): public data, approximate locations"},
}
# DMR country code (MCC) -> Brandmeister master(s). Contribute more (see docs/repeaters.md).
BM_MASTERS = {"206": [2061]}


@dataclass
class Repeater:
    callsign: str
    mode: str                      # "FM" or "DMR"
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

    def public(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, {}, [])}


def _cache_dir() -> Path:
    d = Path(os.environ.get("HYTERA_MCP_DATA", Path.home() / ".local/share/hytera-mcp")) / "cache"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def fetch_json(url: str, ttl_s: int = 600, opener=None):
    """GET url as JSON, cached for ttl_s seconds in the data folder."""
    key = "".join(c if c.isalnum() else "_" for c in url)[-150:] + ".json"
    path = _cache_dir() / key
    if path.exists() and time.time() - path.stat().st_mtime < ttl_s:
        return json.loads(path.read_text(encoding="utf-8"))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


def _mhz(x) -> int | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return int(round(v * 1_000_000)) if v > 0 else None


# ---------------------------------------------------------------- Brandmeister
def parse_bm_devices(devices: list[dict], mcc: str | None = None, max_age_days: float | None = 30,
                     now: dt.datetime | None = None) -> tuple[list[Repeater], list[dict]]:
    """Repeaters (6-digit ids) only; hotspots and personal ids are skipped. Returns (repeaters, skipped)."""
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    out, skipped = [], []
    for d in devices:
        rid = str(d.get("id", ""))
        if len(rid) != 6 or (mcc and not rid.startswith(mcc)):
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
                            last_seen=d.get("last_seen"), country_mcc=rid[:3], bm_id=int(rid)))
    return out, skipped


def parse_bm_talkgroups(rows: list[dict]) -> dict[int, list[int]]:
    tg: dict[int, list[int]] = {}
    for r in rows:
        try:
            tg.setdefault(int(r["slot"]), []).append(int(r["talkgroup"]))
        except (KeyError, ValueError):
            continue
    return tg


def brandmeister(mcc: str = "206", max_age_days: float | None = 30, talkgroups: bool = True,
                 fetch=fetch_json) -> tuple[list[Repeater], list[dict]]:
    if mcc not in BM_MASTERS:
        raise ValueError(f"no Brandmeister master known for country code {mcc}; known: {sorted(BM_MASTERS)}")
    devices = []
    for m in BM_MASTERS[mcc]:
        devices += fetch(f"{BM_API}/device/byMaster/{m}")
    reps, skipped = parse_bm_devices(devices, mcc, max_age_days)
    if talkgroups:
        for r in reps:
            try:
                r.talkgroups = parse_bm_talkgroups(fetch(f"{BM_API}/device/{r.bm_id}/talkgroup", ttl_s=3600))
            except Exception:  # talkgroups are a bonus; the channel still works with defaults
                r.talkgroups = {}
    return reps, skipped


# ---------------------------------------------------------------- ON0 (Belgium)
def parse_on0(doc: dict, modes: tuple[str, ...] = ("FM",)) -> tuple[list[Repeater], list[dict]]:
    """FM repeater outputs that are on air, with an input frequency and not receive-only."""
    out, skipped = [], []
    for r in doc.get("repeaters", []):
        for s in r.get("sites", []):
            for f in s.get("frequencies", []):
                if f.get("direction") != "OUTPUT" or f.get("kind") != "REPEATER":
                    continue
                mode = (f.get("mode") or "").upper()
                fm = mode.startswith("FM")
                why = None
                if not fm:
                    why = f"mode {mode or 'unknown'} (FM only from this source)"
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
                out.append(Repeater(callsign=str(r["callsign"]).upper(), mode="FM", output_hz=_mhz(f["frequencyMHz"]),
                                    input_hz=_mhz(f["inputMHz"]), lat=float(s.get("latitude") or 0),
                                    lon=float(s.get("longitude") or 0), source="on0",
                                    antenna_agl_m=f.get("antennaHeightM") or s.get("antennaHeightM"),
                                    town=s.get("town"), ctcss_access=f"{float(tone):.1f}" if tone else None,
                                    country_mcc="206"))
    return out, skipped


def on0(fetch=fetch_json) -> tuple[list[Repeater], list[dict]]:
    return parse_on0(fetch(ON0_API))
