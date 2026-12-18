# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Repeater source plugins, countries, merging, areas and the user's own sources.
All data here is fictional (made-up callsigns, IDs and frequencies, in each source's own format); no network."""
import json
import urllib.error

import pytest

from mcp_cps.repeaters import api, areas, geo, merge, registry
from mcp_cps.repeaters.plugins import hearham, openrepeater, radioid, repeaterbook, rsgb, userfile
from mcp_cps.repeaters.sources import Repeater

UTRECHT, AMSTERDAM, LONDON = (52.09, 5.12), (52.37, 4.90), (51.50, -0.12)

RADIOID = {"rptrs": [
    {"id": 204991, "callsign": "PI9XA", "city": "Utrecht", "country": "Netherlands", "frequency": "438.20000",
     "offset": "-7.600", "color_code": 1, "status": "ACTIVE", "ipsc_network": "BM",
     "talkgroups": [{"talkgroup": 204, "timeslot": 1}, {"talkgroup": 2041, "timeslot": 2}]},
    {"id": 204992, "callsign": "PI9XB", "city": "Nowhere", "country": "Netherlands", "frequency": "439.00000",
     "offset": "-7.600", "color_code": 2, "status": "ACTIVE", "ipsc_network": "DMR-plus", "talkgroups": []},
    {"id": 204993, "callsign": "PI9XC", "country": "Netherlands", "frequency": "433.0", "offset": "0",
     "color_code": 1, "status": "ACTIVE"},
    {"id": 206991, "callsign": "ON9XX", "country": "Belgium", "frequency": "438.0", "offset": "-7.6", "color_code": 1},
]}
HEARHAM = [
    {"id": 1, "callsign": "PI9XA", "latitude": UTRECHT[0], "longitude": UTRECHT[1], "city": "Utrecht, Netherlands",
     "mode": "DMR", "encode": "CC1", "frequency": 438200000, "offset": -7600000, "internet_node": "204991",
     "operational": 1},
    {"id": 2, "callsign": "PI9XF", "latitude": AMSTERDAM[0], "longitude": AMSTERDAM[1], "city": "Amsterdam",
     "mode": "YSF/FM ", "encode": "88.5", "frequency": 145600000, "offset": -600000, "operational": 1},
    {"id": 3, "callsign": "PI9XG", "latitude": 52.0, "longitude": 5.0, "city": "X, Netherlands", "mode": "FM",
     "frequency": 145650000, "offset": -600000, "operational": 0},
    {"id": 4, "callsign": "ON9XG", "latitude": 51.4, "longitude": 4.9, "city": "Turnhout, Belgium", "mode": "FM",
     "frequency": 145700000, "offset": -600000, "operational": 1},          # inside NL's box, but named Belgium
]
RSGB = {"data": [
    {"repeater": "GB9XA", "status": "OPERATIONAL", "modeCodes": ["A", "M:3"], "tx": 439500000, "rx": 430500000,
     "ctcss": 0, "locator": "IO91WM", "town": "LONDON", "extraDetails": {"antennaHeight": 30}},
    {"repeater": "GB9XB", "status": "NOT OPERATIONAL", "modeCodes": ["A"], "tx": 145600000, "rx": 145000000,
     "ctcss": 77.0, "locator": "IO91", "town": "X"},
    {"repeater": "GB9XC", "status": "OPERATIONAL", "modeCodes": ["A"], "tx": 145575000, "rx": 144975000,
     "ctcss": 103.5, "locator": "IO83", "town": "STOKE", "extraDetails": {"antennaHeight": 0}},
    {"repeater": "MB9XD", "status": "OPERATIONAL", "modeCodes": ["A"], "tx": 145212500, "rx": 145212500,
     "ctcss": 0, "locator": "IO91", "town": "Y"},                          # a simplex gateway
]}
OPENREP = {"data": [
    {"callsign": "PI9XH", "frequency": 430.1, "offset": 1.6, "ctcss": 88.5, "mode": "FM", "lat": 52.1, "lng": 5.1,
     "city": "Utrecht", "status": "active"},
    {"callsign": "PI9XI", "frequency": 438.3, "offset": -7.6, "mode": "DMR", "lat": 52.1, "lng": 5.1,
     "status": "active"},                                                   # no colour code
]}
RB = {"count": 2, "results": [
    {"Callsign": "PI9XJ", "Frequency": "145.7750", "Input Freq": "145.1750", "PL": "88.5", "Lat": "52.2",
     "Long": "5.2", "Nearest City": "Amersfoort", "Operational Status": "On-air", "FM Analog": "Yes", "DMR": "No"},
    {"Callsign": "PI9XK", "Frequency": "438.5000", "Input Freq": "430.9000", "Lat": "52.2", "Long": "5.2",
     "Operational Status": "Off-air", "FM Analog": "No", "DMR": "Yes", "DMR Color Code": "1"},
]}


def q(country="NL", **kw):
    cs, _ = registry.load_countries()
    return registry.Query(country=cs[country], countries=cs, **kw)


def test_countries_and_resolution():
    cs, default = registry.load_countries()
    assert default == ["brandmeister", "radioid", "hearham"]
    assert cs["BE"].sources == ["brandmeister", "on0"] and cs["GB"].sources == ["brandmeister", "rsgb"]
    assert cs["NO"].name == "Norway"                                            # YAML 'NO' is not false
    assert [c.code for c in registry.resolve_countries("be,NL", cs)] == ["BE", "NL"]
    assert registry.resolve_countries(None, cs, "262")[0].code == "DE"
    assert registry.resolve_countries("Netherlands", cs)[0].code == "NL"
    with pytest.raises(ValueError, match="unknown country"):
        registry.resolve_countries("XX", cs)
    assert cs["GB"].named_in("Leeds, UK") and not cs["GB"].named_in("Kyiv, Ukraine")


def test_radioid_has_no_location_and_joins_by_dmr_id():
    reps, skipped = radioid.parse_radioid(RADIOID, q().country)
    assert [r.callsign for r in reps] == ["PI9XA", "PI9XB"]
    assert reps[0].talkgroups == {1: [204], 2: [2041]} and reps[0].network == "Brandmeister"
    assert reps[1].network == "DMR+" and reps[0].lat is None
    assert any(s["reason"] == "no duplex frequencies" for s in skipped)
    hh, _ = hearham.parse_hearham(HEARHAM, q())
    out = merge.merge(reps + hh, {"radioid": 40, "hearham": 30})
    xa = next(r for r in out if r.callsign == "PI9XA" and r.mode == "DMR")
    assert xa.source == "radioid" and xa.has_location and xa.also_in == ["hearham"]
    assert not next(r for r in out if r.callsign == "PI9XB").has_location


def test_hearham_scope_modes_and_status():
    reps, skipped = hearham.parse_hearham(HEARHAM, q())
    assert [(r.callsign, r.mode) for r in reps] == [("PI9XA", "DMR"), ("PI9XF", "FM")]
    assert reps[0].colour_code == 1 and reps[0].dmr_id == 204991 and reps[1].ctcss_access == "88.5"
    assert reps[1].input_hz == 145_000_000
    assert any(s["reason"] == "not operational" for s in skipped)
    near, _ = hearham.parse_hearham(HEARHAM, q(near=(51.4, 4.9), radius_km=5))
    assert [r.callsign for r in near] == ["ON9XG"]                              # a circle ignores the country


def test_rsgb():
    reps, skipped = rsgb.parse_rsgb(RSGB, q("GB"))
    assert [(r.callsign, r.mode) for r in reps] == [("GB9XA", "FM"), ("GB9XA", "DMR"), ("GB9XC", "FM")]
    fm, dmr = reps[0], reps[1]
    assert fm.ctcss_access is None and dmr.colour_code == 3 and fm.antenna_agl_m == 30 and fm.town == "London"
    assert geo.km(fm.lat, fm.lon, *LONDON) < 25
    assert reps[2].antenna_agl_m is None and reps[2].ctcss_access == "103.5"
    reasons = {s["reason"] for s in skipped}
    assert "status NOT OPERATIONAL" in reasons and "no duplex frequencies" in reasons


def test_openrepeater_needs_a_key_and_sends_it_in_a_header():
    reps, skipped = openrepeater.run(q())
    assert reps == [] and "API key" in skipped[0]["reason"]
    calls = []

    def fetch(url, ttl_s=600, headers=None, **kw):
        calls.append((url, headers))
        return OPENREP
    reps, skipped = openrepeater.run(q(keys={"openrepeater": "or_fictional"}, fetch=fetch, near=(52.1, 5.1),
                                       radius_km=30))
    assert "or_fictional" not in calls[0][0] and calls[0][1] == {"X-API-Key": "or_fictional"}
    assert "/search?lat=52.1&lng=5.1&radius=30" in calls[0][0]
    assert [(r.callsign, r.input_hz) for r in reps] == [("PI9XH", 431_700_000)]
    assert skipped[0]["reason"] == "no colour code"


def test_repeaterbook_token_header_no_cache_no_redirect_and_429():
    assert "token" in repeaterbook.run(q())[1][0]["reason"]
    seen = {}

    def fetch(url, ttl_s=600, headers=None, redirects=True, **kw):
        seen.update(url=url, ttl_s=ttl_s, headers=headers, redirects=redirects)
        return RB
    keys = {"repeaterbook": "rbuapp_fictional", "repeaterbook_user_agent": "Approved/1.0"}
    reps, skipped = repeaterbook.run(q(keys=keys, fetch=fetch))
    assert seen["ttl_s"] == 0 and seen["redirects"] is False and "rbuapp" not in seen["url"]
    assert seen["headers"] == {"X-RB-App-Token": "rbuapp_fictional", "User-Agent": "Approved/1.0"}
    assert seen["url"].endswith("exportROW.php?country=Netherlands")
    assert [(r.callsign, r.ctcss_access) for r in reps] == [("PI9XJ", "88.5")]
    assert skipped[0]["reason"] == "status Off-air"
    assert repeaterbook.url_for(q("US")).split("?")[0].endswith("/export.php")

    def limited(url, **kw):
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
    assert repeaterbook.run(q(keys=keys, fetch=limited))[1][0]["reason"].startswith("rate limited")


def test_merge_priority_and_fill():
    a = Repeater("GB9XA", "DMR", 439_500_000, 430_500_000, 51.5, -0.1, "rsgb", colour_code=3, antenna_agl_m=30)
    b = Repeater("GB9XA-1", "DMR", 439_500_000, 430_500_000, 51.6, -0.1, "brandmeister", colour_code=3,
                 talkgroups={1: [235]}, last_seen="2026-12-14 11:00:00")
    c = Repeater("GB9ZZ", "DMR", 439_500_000, 430_500_000, 54.0, -2.0, "brandmeister", colour_code=1)  # far: other
    out = merge.merge([b, a, c], {"rsgb": 80, "brandmeister": 70})
    assert [(r.callsign, r.source) for r in out] == [("GB9XA", "rsgb"), ("GB9ZZ", "brandmeister")]
    assert out[0].talkgroups == {1: [235]} and out[0].last_seen and out[0].also_in == ["brandmeister"]
    # never merged within one source
    d = Repeater("GB9XA", "DMR", 439_500_000, 430_500_000, 51.5, -0.1, "rsgb", colour_code=3)
    assert len(merge.merge([a, d], {"rsgb": 80})) == 2


def test_areas_rings_locator_single_and_regions():
    near = UTRECHT
    reps = [Repeater("A", "FM", 1, 2, 52.10, 5.13, "x"), Repeater("B", "FM", 1, 2, 52.37, 4.90, "x"),
            Repeater("C", "FM", 1, 2, 51.0, 5.5, "x")]
    r = areas.rings(near)
    assert [a.name for a in r.areas] == ["0-25km", "25-50km", "50-100km", "100km+"]
    assert [r.home(x) for x in reps] == ["0-25km", "25-50km", "100km+"]
    assert r.zone_name("0-25km") == "RPT 0-25km"
    assert r.areas[0].distance_km(52.37, 4.90) > 0 and r.areas[1].distance_km(52.37, 4.90) == 0
    lq = areas.locator_squares(reps, near)
    assert lq.areas[0].name == "JO22" and lq.home(reps[2]) == "JO21"
    assert areas.locator4(50.95, 4.35) == "JO20"
    cs, _ = registry.load_countries()
    assert areas.make(None, [cs["NL"]], reps).mode == "locator"
    assert areas.make(None, [cs["NL"]], reps, near=near).mode == "rings"
    assert areas.make(None, [cs["BE"]], reps).mode == "regions"
    assert areas.make("single", [cs["NL"]], reps).home(reps[2]) == "Repeaters NL"
    with pytest.raises(ValueError, match="no region file"):
        areas.make("regions", [cs["NL"]], reps)


def test_user_sources_own_list_and_country_override(tmp_path):
    d = tmp_path / "rep"
    (d / "sources").mkdir(parents=True)
    (d / "lists").mkdir()
    (d / "lists" / "nl.csv").write_text("CALL;TX;RX;TONE;QTH;STATE\nPI9XL;145.6250;145.0250;77;JO22nb;ACTIVE\n"
                                        "PI9XM;145.6500;145.0500;;JO22;OFF\n", encoding="utf-8")
    (d / "sources" / "nl-club.yaml").write_text(
        "file: lists/nl.csv\nformat: csv\ndelimiter: ';'\ncountry: NL\nmodes: [FM]\ncredit: Fictional club list\n"
        "fields: {callsign: CALL, output_mhz: TX, input_mhz: RX, ctcss: TONE, locator: QTH, status: STATE}\n"
        "active_values: [ACTIVE]\n", encoding="utf-8")
    (d / "own.yaml").write_text(
        "repeaters:\n  - {callsign: PI9XN, mode: DMR, output_mhz: 438.4, offset_mhz: -7.6, colour_code: 2,"
        " lat: 52.0, lon: 5.0, country: NL, talkgroups: {1: [204]}}\n", encoding="utf-8")
    (d / "countries.yaml").write_text("countries:\n  NL: {sources: []}\n  XQ: {name: Fictionland, mcc: ['999']}\n",
                                      encoding="utf-8")
    srcs = registry.all_sources(d)
    assert srcs["nl-club"].origin == "user" and srcs["nl-club"].covers("NL") and not srcs["nl-club"].covers("BE")
    def no_network(url, **kw):
        raise AssertionError(url)
    g = api.gather(("DMR", "FM"), "NL", user_dir=d, keys={}, fetch=no_network)
    got = {(r.callsign, r.source) for r in g["repeaters"]}
    assert got == {("PI9XL", "nl-club"), ("PI9XN", "own")}
    xl = next(r for r in g["repeaters"] if r.callsign == "PI9XL")
    assert xl.ctcss_access == "77.0" and xl.input_hz == 145_025_000 and xl.national_tg == 204
    xn = next(r for r in g["repeaters"] if r.callsign == "PI9XN")
    assert xn.input_hz == 430_800_000 and xn.talkgroups == {1: [204]}
    assert any(s["reason"] == "status OFF" for s in g["skipped"])
    cs, _ = registry.load_countries(d)
    assert cs["XQ"].name == "Fictionland" and cs["NL"].name == "Netherlands"
    assert set(g["sources"]) == {"nl-club", "own"}


def test_keyed_sources_join_only_with_a_key(tmp_path, monkeypatch):
    calls = []

    def fetch(url, ttl_s=600, headers=None, **kw):
        calls.append(url)
        if "radioid" in url:
            return {"rptrs": []}
        if "hearham" in url:
            return []
        if "openrepeater" in url:
            return OPENREP
        raise AssertionError(url)
    empty = tmp_path / "none"
    g = api.gather(("FM",), "NL", user_dir=empty, keys={}, fetch=fetch)
    assert not any("openrepeater" in u for u in calls) and "openrepeater" not in g["sources"]
    g = api.gather(("FM",), "NL", user_dir=empty, keys={"openrepeater": "or_fictional"}, fetch=fetch)
    assert "openrepeater" in g["sources"] and [r.callsign for r in g["repeaters"]] == ["PI9XH"]


def test_a_failing_source_does_not_stop_the_others(tmp_path):
    def fetch(url, ttl_s=600, **kw):
        if "radioid" in url:
            raise OSError("down")
        return HEARHAM if "hearham" in url else []
    g = api.gather(("FM",), "NL", user_dir=tmp_path, keys={}, fetch=fetch)
    assert [r.callsign for r in g["repeaters"]] == ["PI9XF"]
    assert not any(s.get("source") == "radioid" for s in g["skipped"])     # FM only: radioid not asked


def test_bm_masters_from_the_api():
    from mcp_cps.repeaters.plugins import brandmeister

    def fetch(url, ttl_s=600, **kw):
        assert url.endswith("/v2/master")
        return [{"id": 2041, "country": "NL"}, {"id": 2061, "country": "BE"}]
    assert brandmeister.masters(q(fetch=fetch)) == [2041]
    assert brandmeister.masters(q("BE", fetch=fetch)) == [2061]               # from countries.yaml, no call


def test_plan_with_rings_for_another_country(tmp_path):
    reps = [Repeater("PI9XA", "DMR", 438_200_000, 430_600_000, UTRECHT[0], UTRECHT[1], "brandmeister",
                     colour_code=1, national_tg=204, country="NL"),
            Repeater("PI9XF", "FM", 145_600_000, 145_000_000, AMSTERDAM[0], AMSTERDAM[1], "hearham", country="NL")]
    from mcp_cps.repeaters.plan import build_plan
    p = build_plan(reps, areas=areas.rings(UTRECHT), sources_used={"hearham": "x"})
    zones = {z["name"]: z["members"] for z in p["profile"]["zones"]}
    assert zones["RPT 0-25km"][0] == "digital:PI9XA-1" and "analog:PI9XF" in zones["RPT 25-50km"]
    assert p["profile"]["digital_channels"][0]["tx_contact"] == "TG 204"
    assert p["meta"]["areas"]["source"].startswith("distance rings")
    assert json.dumps(p["report"]["settings"]).count("rings") == 1
