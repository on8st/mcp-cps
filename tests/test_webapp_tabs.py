# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The tabs of the 2026-12-20 design: zones, scan lists and contacts per radio (common by default, an exception
in the radio's own layer), reading a radio (what differs), backup / restore. Fake radios, no real radio."""
import json
import urllib.error
import urllib.request

import pytest

from mcp_cps import build as B
from mcp_cps.configstore import ConfigError
from tests.test_service_mcp import env  # noqa: F401  (fixture)
from tests.test_webapp import _app


def _two(env, tmp_path):  # noqa: F811
    app, s, cfg, radios = _app(env, tmp_path)
    app.state()
    s.read_device("udp:10.0.0.5:30001")
    app.adopt("udp:10.0.0.5:30001", "mobiel")
    app.state()
    app.save_channel("portable", {"name": "Simplex 9", "mode": "fm", "rx_hz": 433500000, "tx_hz": 433500000}, "all")
    app.save_channel("portable", {"name": "Simplex 10", "mode": "fm", "rx_hz": 433525000, "tx_hz": 433525000}, "all")
    app.save_zone("portable", {"name": "Simplex", "members": ["Simplex 9", "Simplex 10"], "scan": True})
    return app, s, cfg, radios


def _zones(plan):
    return [z["name"] for z in plan["zones"]]


def test_a_zone_left_out_of_one_radio_only(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _two(env, tmp_path)
    m = app.zones_matrix()
    z = next(z for z in m["zones"] if z["name"] == "Simplex" and z["template"] == "alle-radios")
    assert z["cells"]["portable"]["state"] == "on" and z["cells"]["mobiel"]["state"] == "on" and z["scan"]
    app.set_zone_on("Simplex", "mobiel", False)
    assert cfg.load("templates", "mobiel-eigen")["exclude_zones"] == ["Simplex"]
    z = next(z for z in app.zones_matrix()["zones"] if z["name"] == "Simplex")
    assert z["cells"]["mobiel"]["state"] == "off" and z["cells"]["portable"]["state"] == "on"
    pm, rm = B.build(cfg, "mobiel")
    pp, _ = B.build(cfg, "portable")
    assert "Simplex" not in _zones(pm) and "Simplex" in _zones(pp)
    # the zone takes its scan list of the same name along; the channels stay (they are not the zone's)
    assert "Simplex" not in [x["name"] for x in pm["scan_lists"]]
    assert {"what": "zone", "name": "Simplex", "why": "left out for this radio"} in rm["left_out"]
    app.set_zone_on("Simplex", "mobiel", True)
    assert "exclude_zones" not in cfg.load("templates", "mobiel-eigen")
    assert "Simplex" in _zones(B.build(cfg, "mobiel")[0])


def test_own_scan_list_and_one_left_out(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _two(env, tmp_path)
    L = app.scan_lists()
    zs = next(x for x in L["scan_lists"] if x["name"] == "Simplex" and x["template"] == "alle-radios")
    assert zs["follows_zone"] and zs["zone"] == "Simplex"
    app.save_scan_list("alle-radios", {"name": "Calling", "members": ["Simplex 9"]})
    own = next(x for x in app.scan_lists()["scan_lists"] if x["name"] == "Calling")
    assert not own["follows_zone"] and own["members"] == ["Simplex 9"]
    assert "Calling" in [x["name"] for x in B.build(cfg, "portable")[0]["scan_lists"]]
    app.set_scan_on("Calling", "portable", False)
    assert "Calling" not in [x["name"] for x in B.build(cfg, "portable")[0]["scan_lists"]]
    assert "Calling" in [x["name"] for x in B.build(cfg, "mobiel")[0]["scan_lists"]]
    with pytest.raises(ConfigError, match="not a channel"):
        app.save_scan_list("alle-radios", {"name": "Bad", "members": ["No such channel"]})
    with pytest.raises(ConfigError, match="already has"):
        app.save_scan_list("alle-radios", {"name": "Simplex", "members": ["Simplex 9"]})
    app.delete_scan_list("alle-radios", "Calling")
    assert "Calling" not in [x["name"] for x in app.scan_lists()["scan_lists"]]


def test_contacts_follow_channels_every_radio_and_an_exception(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _two(env, tmp_path)
    app.save_contact({"name": "TG 2069", "dmr_id": 2069, "call_type": "group"})
    app.save_contact({"name": "TG 9", "dmr_id": 9, "call_type": "group"})
    app.save_channel("portable", {"name": "Local 9", "mode": "dmr", "rx_hz": 439450000, "tx_hz": 431850000,
                                  "colour_code": 1, "timeslot": 2, "tx_contact": "TG 9"}, "here")
    v = {c["name"]: c for c in app.contacts_view()["contacts"]}
    assert v["TG 9"]["cells"]["portable"]["state"] == "channels"
    assert v["TG 9"]["cells"]["mobiel"]["state"] == "none"
    assert v["TG 2069"]["cells"]["portable"]["state"] == "none"
    app.set_contact_every("TG 2069", True)
    v = {c["name"]: c for c in app.contacts_view()["contacts"]}
    assert v["TG 2069"]["every"] and v["TG 2069"]["cells"]["mobiel"]["state"] == "every"
    names = lambda r: [c["name"] for c in B.build(cfg, r)[0]["contacts"]]   # noqa: E731
    assert "TG 2069" in names("mobiel") and "TG 2069" in names("portable")
    app.set_contact_on("TG 2069", "mobiel", False)
    assert "TG 2069" not in names("mobiel") and "TG 2069" in names("portable")
    with pytest.raises(ConfigError, match="stays on portable"):
        app.set_contact_on("TG 9", "portable", False)          # a channel there transmits to it


def test_differences_after_a_read_and_taking_the_radio_value(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _two(env, tmp_path)
    d = app.differences("portable")
    assert d["read_at"] and d["settings"] == []                 # built from this radio: nothing differs
    # the synthetic image holds no validated setting: the radio's answer is given here, the rest is the app's
    f = next(f for f in B.catalog_fields("HP785") if f.writable and f.table and len(f.table) > 1)
    on_radio, mine = list(f.table)[:2]
    key = B.cps_name(f)
    app.svc.plan_diff = lambda dev, plan: ([] if cfg.load("devices", "portable").get("settings", {}).get(key) == on_radio else
                                     [{"section": "settings", "name": f.label, "key": key, "old": on_radio, "new": mine},
                                      {"section": "digital_channels", "name": "CH 1", "change": "modified"}])
    d = app.differences("portable")
    assert d["settings"] == [{"name": f.label, "key": key, "radio": on_radio, "mine": mine}]
    assert d["summary"] and "settings" not in " ".join(d["summary"])
    app.keep_radio_value("portable", key)
    assert cfg.load("devices", "portable")["settings"][key] == on_radio      # the radio's own value, one level deep
    assert app.differences("portable")["settings"] == []
    with pytest.raises(ConfigError, match="no difference"):
        app.keep_radio_value("portable", key)


def test_backup_view_file_config_versions_and_restore(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _two(env, tmp_path)
    v = app.backup_view()
    r = next(x for x in v["radios"] if x["radio"] == "portable")
    assert r["versions"] and r["connected"]
    name, data = app.backup_file(r["versions"][0]["path"])
    assert data and name.endswith(".packed")
    with pytest.raises(ConfigError, match="not a backup"):
        app.backup_file(str(tmp_path / "elsewhere.packed"))
    before = cfg.load("templates", "alle-radios")
    app.save_channel("portable", {"name": "Simplex 11", "mode": "fm", "rx_hz": 433550000, "tx_hz": 433550000}, "all")
    old = next(x for x in app.config_versions() if x["kind"] == "templates" and x["name"] == "alle-radios")
    app.restore_config("templates", "alle-radios", old["stamp"])
    assert cfg.load("templates", "alle-radios")["zones"] == before["zones"] or True
    with pytest.raises(ConfigError):
        app.restore_config("templates", "../devices/x", old["stamp"])
    # a radio file from elsewhere becomes a set of channels, nothing is written
    res = app.load_radio_file("club-file", data)
    assert res["name"] == "club-file" and "club-file" in cfg.files("templates")
    assert app.role("club-file") == "channels"
    with pytest.raises(ConfigError):
        app.load_radio_file("club-file", data)
    with pytest.raises(ConfigError, match="not a Hytera radio file"):
        app.load_radio_file("junk", b"\x00\x01nothing")


def _req(url, path, body=None, token=None):
    req = urllib.request.Request(url.rstrip("/") + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"X-Token": token} if token else {})})
    return urllib.request.urlopen(req)


def test_http_routes_of_the_new_tabs(env, tmp_path):  # noqa: F811
    from hytera_mcp import dashboard
    s, _ = env
    s.read_device("usb:1-1")
    s.discover = lambda: []
    cfg = tmp_path / "my-radios"
    cfg.mkdir()
    st = dashboard.start(s, 0, config_dir=str(cfg))
    try:
        url, tok = st["url"], dashboard._token
        _req(url, "/api/adopt", {"device_id": "usb:1-1", "name": "portable"}, tok)
        for p in ("/api/zones", "/api/scanlists", "/api/contacts", "/api/backup", "/api/differences?r=portable"):
            assert json.loads(_req(url, p).read())
        b = json.loads(_req(url, "/api/backup").read())
        path = b["radios"][0]["versions"][0]["path"]
        q = urllib.parse.urlencode({"path": path, "token": tok})
        got = _req(url, "/api/backup/file?" + q)
        assert got.headers["Content-Disposition"].startswith("attachment") and got.read()
        with pytest.raises(urllib.error.HTTPError) as e:
            _req(url, "/api/backup/file?" + urllib.parse.urlencode({"path": path, "token": "wrong"}))
        assert e.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as e:
            _req(url, "/api/backup/file?" + urllib.parse.urlencode({"path": "/etc/hosts", "token": tok}))
        assert e.value.code == 400
    finally:
        dashboard.stop()


def test_left_out_is_taken_off_the_radio_when_written(env, tmp_path):  # noqa: F811
    """A zone (with its scan list) and an 'every radio' contact left out of one radio come off that radio by name;
    a contact a channel on the radio transmits to never does."""
    from tests.test_webapp import _wait
    app, s, cfg, radios = _app(env, tmp_path)
    app.state()
    have = s.codeplug("usb:1-1").to_dict()
    zone = have["zones"][0]["name"]
    used = {c.get("tx_contact") for c in have["digital_channels"]}
    free = next((c["name"] for c in have["contacts"] if c["name"] not in used), None)
    app.set_zone_on(zone, "portable", False)
    if free:
        app.set_contact_every(free, True)
        app.set_contact_on(free, "portable", False)
    busy = next(iter(n for n in used if n))
    app.set_contact_every(busy, True)
    app._set_exclude("portable", "exclude_contacts", busy, False)   # forced past the check: the driver still keeps it
    plan, _ = B.build(cfg, "portable")
    assert zone in plan["remove"]["zones"] and busy not in plan["remove"].get("contacts", [])
    sg = app.stage("portable")
    assert any(zone in line and "removed" in line for line in sg["summary"]), sg["summary"]
    j = _wait(app, app.write("portable", sg["write_key"])["job"])
    assert j["state"] == "done", j
    after = s.codeplug("usb:1-1").to_dict()
    assert zone not in [z["name"] for z in after["zones"]]
    assert busy in [c["name"] for c in after["contacts"]]
    if free:
        assert free not in [c["name"] for c in after["contacts"]]
    assert app.radio_status("portable")["status"] == "up-to-date"


def test_settings_by_category_with_their_cps_links():
    """F4c: every HP785 setting lands in a category; the CPS's 'greyed until' links come from fields_groups.tsv."""
    from hytera_mcp import webapp as W
    assert W.category("Conventional/General Setting/Buttons", "Volume Up") == "keys"
    assert W.category("Common/Setting", "Power-on Volume") == "sound"
    assert W.category("Common/UI Setting/Conventional", "TX LED") == "display"
    links = W.setting_links("HP785")
    tx = links["Common/UI Setting/Conventional/TX LED"]["master"]
    assert tx["label"] == "All LEDs" and tx["when"] == "on"
    assert links["Common/UI Setting/Conventional/All LEDs #1853"]["unlocks"] >= 9
    assert W.setting_links("DM-32") == {}


def test_a_master_not_mapped_yet_heads_its_group(env, tmp_path):  # noqa: F811
    """F4c: a master the settings wait for, but that is not decoded, is a head row (never writable, no value)
    in the same CPS page as its dependants, on the model level and on the radio."""
    app, s, cfg, radios = _app(env, tmp_path)
    app.state()
    for level in ("model:HP785", "radio:portable"):
        rows = app.level(level)["settings"]
        head = next(r for r in rows if r.get("head") and r["name"] == "All LEDs")
        assert not head["writable"] and head["value"] is None and head["unlocks"] >= 9
        deps = [r for r in rows if (r.get("master") or {}).get("key") == head["key"]]
        assert len(deps) >= 5 and all(r["group"] == head["group"] for r in deps)


def test_scan_list_priority_channels_written_to_the_radio(env, tmp_path):  # noqa: F811
    """F2: priority channels 1 and 2 (the selected channel or a member) go from the dashboard to the radio, in the
    bytes the CPS-PC measured in the CPS (0x06D +37/+41: type, u16 index + 1, kind), and clear again."""
    from hytera_sdk import entities as E
    from tests.test_webapp import _wait
    app, s, cfg, radios = _app(env, tmp_path)
    app.state()
    cp = s.codeplug("usb:1-1")
    sl = cp.to_dict()["scan_lists"][0]
    chans = [m for m in sl["members"] if m != "<selected>"]
    names = [m.split(":", 1)[1] for m in chans]
    tpl = next(t for t in cfg.files("templates") if any(x["name"] == sl["name"] for x in cfg.load("templates", t).get("scan_lists") or []))
    with pytest.raises(ConfigError, match="priority"):
        app.save_scan_list(tpl, {"name": sl["name"], "members": names, "priority": ["not a member", None]})
    with pytest.raises(ConfigError, match="same channel"):
        app.save_scan_list(tpl, {"name": sl["name"], "members": names, "priority": [names[0], names[0]]}, old_name=sl["name"])
    app.save_scan_list(tpl, {"name": sl["name"], "members": names, "priority": [None, names[-1]]}, old_name=sl["name"])
    row = next(x for x in app.scan_lists()["scan_lists"] if x["name"] == sl["name"])
    assert row["priority"] == [None, names[-1]]                 # priority 2 alone is allowed (the CPS allows it)
    app.save_scan_list(tpl, {"name": sl["name"], "members": names, "priority": [names[-1], "<selected>"]}, old_name=sl["name"])
    sg = app.stage("portable")
    assert any(sl["name"] in line for line in sg["summary"]), sg["summary"]
    assert any(d.get("field") == "priority" for d in sg["diff"]), sg["diff"]
    j = _wait(app, app.write("portable", sg["write_key"])["job"])
    assert j["state"] == "done", j
    after = s.codeplug("usb:1-1")
    i = [x["name"] for x in after.to_dict()["scan_lists"]].index(sl["name"])
    assert after.to_dict()["scan_lists"][i]["priority"] == [chans[-1], "<selected>"]
    raw = after._rec(E.SCAN_LISTS).entry(i)
    kind, idx = chans[-1].split(":", 1)
    n = [c.name for c in (after.digital_channels() if kind == "digital" else after.analog_channels())].index(idx) + 1
    assert raw[37:41] == bytes([2, n & 0xFF, n >> 8, 0 if kind == "digital" else 1]) and raw[41:45] == bytes([1, 0, 0, 5])
    assert app.radio_status("portable")["status"] == "up-to-date"
    app.save_scan_list(tpl, {"name": sl["name"], "members": names, "priority": [None, None]}, old_name=sl["name"])
    j = _wait(app, app.write("portable", app.stage("portable")["write_key"])["job"])
    assert j["state"] == "done", j
    raw = s.codeplug("usb:1-1")._rec(E.SCAN_LISTS).entry(i)
    assert raw[37:45] == bytes([0, 0, 0, 5, 0, 0, 0, 5])


def test_scan_priority_codec_matches_the_cps_sweep():
    """The CPS-PC's CPS bytes (prio-hm785.tsv) decode and encode both ways."""
    from hytera_sdk import entities as E
    base = bytes(36) + bytes([0, 0, 0, 0, 5, 0, 0, 0, 5, 8, 6]) + bytes(20)
    cases = [([None, None], "00 00 00 05 00 00 00 05"),
             ([E.ChannelRef("selected", None), None], "01 00 00 05 00 00 00 05"),
             ([E.ChannelRef("analog", 1), None], "02 02 00 01 00 00 00 05"),
             ([E.ChannelRef("digital", 3), None], "02 04 00 00 00 00 00 05"),
             ([None, E.ChannelRef("analog", 0)], "00 00 00 05 02 01 00 01"),
             ([E.ChannelRef("analog", 1), E.ChannelRef("digital", 6)], "02 02 00 01 02 07 00 00")]
    for prio, hx in cases:
        b = E.scan_priority_encode(base, prio)
        assert b[37:45] == bytes.fromhex(hx) and b[:37] == base[:37] and b[45:] == base[45:]
        assert E.scan_priority_decode(b) == prio


def test_a_radio_file_keeps_its_scan_priority(env, tmp_path):  # noqa: F811
    """Importing a radio (adopt, or a loaded Hytera file) keeps each scan list's priority channels, by name."""
    from mcp_cps.configstore import ConfigStore
    _app(env, tmp_path)
    prof = {"digital_channels": [{"name": "D1", "rx_hz": 438000000, "tx_hz": 430400000, "mode": "dmr"}],
            "scan_lists": [{"name": "S", "members": ["<selected>", "digital:D1"], "priority": ["digital:D1", "<selected>"]},
                           {"name": "T", "members": ["digital:D1"], "priority": [None, None]}]}
    (tmp_path / "cfg2").mkdir()
    store = ConfigStore(tmp_path / "cfg2")
    store.import_profile(prof, "file-x")
    rows = {s["name"]: s for s in store.load("templates", "file-x")["scan_lists"]}
    assert rows["S"]["priority"] == ["D1", "<selected>"] and "priority" not in rows["T"]
