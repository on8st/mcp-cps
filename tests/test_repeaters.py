# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Repeater import: sources parsing, provinces, zone rules, reuse, and applying to a codeplug.
All data here is fictional (made-up callsigns and frequencies); no network."""
import datetime as dt

import pytest

from hytera_sdk.codeplug import Codeplug
from hytera_sdk.service import apply_change, profile_to_changes, validate_profile_shape
from mcp_cps.repeaters import api, geo, plan, sources
from tests.fixtures import synth

NOW = dt.datetime(2026, 12, 14, 12, 0, 0)
MAASMECHELEN, ANTWERPEN, LEUVEN, BRUSSEL = (50.96, 5.69), (51.22, 4.40), (50.88, 4.70), (50.85, 4.35)

BM = [
    {"id": 206901, "callsign": "ON0XA", "tx": "438.2000", "rx": "430.6000", "colorcode": 1, "lat": ANTWERPEN[0],
     "lng": ANTWERPEN[1], "city": "Antwerpen", "agl": 80, "last_seen": "2026-12-14 11:00:00"},
    {"id": 206902, "callsign": "ON0XB", "tx": "439.3000", "rx": "431.7000", "colorcode": 2, "lat": MAASMECHELEN[0],
     "lng": MAASMECHELEN[1], "city": "Maasmechelen", "agl": 5, "last_seen": "2026-12-01 11:00:00"},
    {"id": 206903, "callsign": "ON0XC", "tx": "438.4000", "rx": "430.8000", "colorcode": 1, "lat": LEUVEN[0],
     "lng": LEUVEN[1], "agl": 20, "last_seen": "2025-01-01 00:00:00"},           # silent for long: dropped
    {"id": 206904999, "callsign": "ON9ZZZ", "tx": "433.0000", "rx": "433.0000", "colorcode": 1,
     "lat": 51.0, "lng": 4.0, "last_seen": "2026-12-14 11:00:00"},            # hotspot id: ignored
    {"id": 204901, "callsign": "PA0XX", "tx": "438.5000", "rx": "430.9000", "colorcode": 1,
     "lat": 52.0, "lng": 5.0, "last_seen": "2026-12-14 11:00:00"},            # other country
]
TG = {206901: [{"talkgroup": "206", "slot": "1"}, {"talkgroup": "2061", "slot": "2"}], 206902: []}
ON0 = {"repeaters": [
    {"callsign": "ON0XF", "sites": [{"latitude": BRUSSEL[0], "longitude": BRUSSEL[1], "town": "1000 Brussel",
                                     "antennaHeightM": 60, "receiveOnly": False, "frequencies": [
        {"frequencyMHz": 439.1, "inputMHz": 431.5, "direction": "OUTPUT", "kind": "REPEATER", "mode": "FM",
         "ctcssInHz": 131.8, "online": True},
        {"frequencyMHz": 145.6, "inputMHz": 145.0, "direction": "OUTPUT", "kind": "REPEATER", "mode": "FM",
         "ctcssInHz": None, "online": True},
        {"frequencyMHz": 438.6, "inputMHz": 431.0, "direction": "OUTPUT", "kind": "REPEATER", "mode": "DV",
         "online": True}]}]},
    {"callsign": "ON0XG", "sites": [{"latitude": 50.0, "longitude": 5.5, "town": "6600 Bastogne",
                                     "receiveOnly": False, "frequencies": [
        {"frequencyMHz": 438.7, "inputMHz": 431.1, "direction": "OUTPUT", "kind": "REPEATER", "mode": "FM",
         "online": False}]}]},
]}


def fake_fetch(url, ttl_s=600):
    if url.endswith("/byMaster/2061"):
        return BM
    if "/talkgroup" in url:
        return TG.get(int(url.split("/")[-2]), [])
    if url == sources.ON0_API:
        return ON0
    raise AssertionError(url)


def test_geo_basics():
    assert geo.province_of(*BRUSSEL) == "Brussel" and geo.province_of(*LEUVEN) == "Vlaams-Brabant"
    assert geo.province_of(52.37, 4.90) is None
    assert geo.province_of_postcode("3500 Hasselt") == "Limburg" and geo.province_of_postcode("x") is None
    lat, lon = geo.locator_to_latlon("JO20ex")
    assert 50.9 < lat < 51.0 and 4.3 < lon < 4.45
    assert geo.parse_location("50.5,4.5") == (50.5, 4.5)
    assert round(geo.radio_horizon_km(70), 0) == 40


def test_bm_parse_filters():
    reps, skipped = sources.parse_bm_devices(BM, "206", 30, now=NOW)
    assert [r.callsign for r in reps] == ["ON0XA", "ON0XB"]
    assert any("not seen" in s["reason"] for s in skipped)
    assert sources.parse_bm_talkgroups(TG[206901]) == {1: [206], 2: [2061]}


def test_on0_parse_fm_only():
    reps, skipped = sources.parse_on0(ON0)
    assert [(r.callsign, r.output_hz, r.ctcss_access) for r in reps] == \
        [("ON0XF", 439_100_000, "131.8"), ("ON0XF", 145_600_000, None)]
    assert {s["reason"].split(" (")[0] for s in skipped} == {"off air"}      # DV was not asked for


def test_on0_dstar_and_c4fm():
    """ON0 writes D-Star as DV and a mixed repeater as 'FM + C4FM': that one gives an FM and a YSF repeater."""
    doc = {"repeaters": ON0["repeaters"] + [{"callsign": "ON0XH", "sites": [{
        "latitude": 51.0, "longitude": 4.0, "town": "9000 Gent", "receiveOnly": False, "frequencies": [
            {"frequencyMHz": 439.2, "inputMHz": 431.6, "direction": "OUTPUT", "kind": "REPEATER",
             "mode": "FM + C4FM", "ctcssInHz": 79.7, "online": True},
            {"frequencyMHz": 1298.0, "inputMHz": 1270.0, "direction": "OUTPUT", "kind": "REPEATER",
             "mode": "DATV", "online": True}]}]}]}
    reps, skipped = sources.parse_on0(doc, ("FM", "YSF", "DSTAR"))
    got = {(r.callsign, r.mode, r.output_hz, r.ctcss_access) for r in reps}
    assert ("ON0XF", "DSTAR", 438_600_000, None) in got
    assert {("ON0XH", "FM", 439_200_000, "79.7"), ("ON0XH", "YSF", 439_200_000, None)} <= got
    assert any(s["reason"].startswith("mode DATV") for s in skipped)


def test_mode_names_from_the_sources():
    from mcp_cps.repeaters.plugins._util import mode_parts
    assert mode_parts("YSF/FM ") >= {"YSF", "FM"} and "DSTAR" in mode_parts("D-star")
    assert "DSTAR" in mode_parts("DSTAR") and "YSF" in mode_parts("C4FM") and "FM" in mode_parts("NFM")


def _plan(**kw):
    import mcp_cps.repeaters.sources as S
    reps, skipped = [], []
    r, s = S.parse_bm_devices(BM, "206", 30, now=NOW)
    for x in r:
        x.talkgroups = S.parse_bm_talkgroups(TG.get(x.bm_id, []))
    reps += r
    skipped += s
    r, s = S.parse_on0(ON0)
    return plan.build_plan(reps + r, skipped=skipped + s, **kw)


def test_plan_channels_contacts_and_band():
    p = _plan(band_hz=(350_000_000, 470_000_000))
    prof = p["profile"]
    names = [c["name"] for c in prof["digital_channels"]]
    assert names == ["ON0XA-1", "ON0XA-2", "ON0XB-1", "ON0XB-2"]
    xa1 = prof["digital_channels"][0]
    assert (xa1["colour_code"], xa1["timeslot"], xa1["tx_contact"]) == (1, 1, "TG 206")
    assert prof["digital_channels"][1]["tx_contact"] == "TG 2061"
    assert prof["digital_channels"][3]["tx_contact"] == "TG 9"            # no static TG on TS2: local
    assert [c["name"] for c in prof["analog_channels"]] == ["ON0XF"]      # 2 m output is out of band
    assert any(s["reason"] == "outside the radio's band" for s in p["report"]["skipped"])
    assert {c["dmr_id"] for c in prof["contacts"]} == {206, 2061, 9}


def test_zones_coverage_vs_border():
    p = _plan()
    zones = {z["name"]: z["members"] for z in p["profile"]["zones"]}
    # ON0XA: 80 m mast in Antwerpen reaches Vlaams-Brabant; ON0XB: 5 m in Maasmechelen does not
    assert "digital:ON0XA-1" in zones["Vlaams-Brabant"]
    assert "digital:ON0XB-1" not in zones["Vlaams-Brabant"]
    assert zones["Limburg"][:2] == ["digital:ON0XB-1", "digital:ON0XB-2"]   # own province first
    tight = {z["name"]: z["members"] for z in _plan(rule="border", border_km=1)["profile"]["zones"]}
    assert "digital:ON0XA-1" not in tight.get("Vlaams-Brabant", [])
    sl = p["report"]["scan_lists"]
    assert sl["applied"] and all(e["members"] > 0 for e in sl["applied"])


def test_reuse_existing_by_frequency_and_zone_name_collision():
    existing = {"digital_channels": [{"name": "My XA 1", "rx_hz": 438_200_000, "tx_hz": 430_600_000,
                                      "timeslot": 1, "colour_code": 3}],
                "analog_channels": [{"name": "ON0XF", "rx_hz": 1, "tx_hz": 1}],
                "contacts": [{"name": "Belgie", "call_type": "group", "dmr_id": 206}],
                "zones": [{"name": "Antwerpen", "members": []}]}
    p = _plan(existing=existing, band_hz=(350_000_000, 470_000_000))
    prof = p["profile"]
    xa1 = next(c for c in prof["digital_channels"] if c["name"] == "My XA 1")
    assert xa1["colour_code"] == 1                                                 # CC corrected, not duplicated
    assert xa1["scan_list"] == "Antwerpen RPT"                                     # own scan list = home province
    assert "ON0XA-1" not in [c["name"] for c in prof["digital_channels"]]
    assert prof["analog_channels"][0]["name"] == "ON0XF~2"                         # name taken by another freq
    assert all(c["dmr_id"] != 206 for c in prof.get("contacts", []))              # existing TG contact reused
    assert prof["digital_channels"][-1]["tx_contact"] != "TG 206"
    assert "Antwerpen RPT" in [z["name"] for z in prof["zones"]]


def test_zone_capacity_error():
    p = _plan(existing={"zones": [{"name": f"z{i}", "members": []} for i in range(63)]})
    assert p["report"]["errors"]


def test_profile_applies_to_a_codeplug():
    cp = Codeplug(synth.build())
    p = _plan(existing=cp.to_dict(), band_hz=(350_000_000, 470_000_000))
    keep = ("Limburg", "Brussel")  # synth: 8 zones / small scan-list cap
    p["profile"]["zones"] = [z for z in p["profile"]["zones"] if z["name"] in keep]
    p["profile"]["scan_lists"] = [s for s in p["profile"]["scan_lists"] if s["name"] in keep]
    validate_profile_shape(p["profile"])
    for ch in profile_to_changes(p["profile"], cp):
        assert ch["op"] != "unsupported"
        apply_change(cp, ch)
    d = cp.to_dict()
    assert "ON0XA-1" in [c["name"] for c in d["digital_channels"]]
    xa = next(c for c in d["digital_channels"] if c["name"] == "ON0XA-1")
    assert (xa["rx_hz"], xa["colour_code"], xa["tx_contact"]) == (438_200_000, 1, "TG 206")
    assert "Limburg" in [z["name"] for z in d["zones"]]
    assert cp._companion_counts() == []
    assert [i for i in cp.validate() if i.severity == "error"] == []


def test_find_and_write_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("MCP_CPS_DATA", str(tmp_path / "data"))
    res = api.find("51.2,4.4", 20, fetch=fake_fetch)
    assert res["repeaters"][0]["callsign"] == "ON0XA" and res["repeaters"][0]["distance_km"] < 5
    reps, skipped = api.collect(fetch=fake_fetch)
    out = api.write_profile(plan.build_plan(reps, skipped=skipped), tmp_path / "my" / "rep.yaml")
    text = out.read_text()
    assert text.startswith("# Generated by mcp-cps") and "Brandmeister" in text and "Statbel" in text
    with pytest.raises(ValueError, match="exists"):
        api.write_profile(plan.build_plan(reps), out)
    from pathlib import Path
    with pytest.raises(ValueError, match="inside the mcp-cps checkout"):
        api.write_profile(plan.build_plan(reps), Path(__file__).parents[1] / "rep.yaml")
