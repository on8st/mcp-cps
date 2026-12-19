# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The dashboard of decision 0007 against the fake radios: layers, status, edits, stage, hold-to-write, undo."""
import json
import time
import urllib.error
import urllib.request

import pytest

from mcp_cps.configstore import ConfigError, ConfigStore
from tests.test_service_mcp import env  # noqa: F401  (fixture)


def _app(env, tmp_path):  # noqa: F811
    from hytera_mcp.webapp import App
    s, radios = env
    s.read_device("usb:1-1")
    (tmp_path / "my-radios").mkdir()
    cfg = ConfigStore(tmp_path / "my-radios")
    from mcp_cps import build as B
    B.template_from_codeplug(cfg, s.codeplug("usb:1-1"), "portable-radio", "portable", source="test")
    cfg.bind("portable", s._device("usb:1-1").radio_id, s.codeplug("usb:1-1").model)
    s.discover = lambda: []                       # no USB scan in tests
    return App(s, cfg), s, cfg, radios


def _wait(app, jid):
    for _ in range(200):
        j = app.job(jid)
        if j["state"] != "running":
            return j
        time.sleep(0.02)
    raise AssertionError("job did not end")


def test_layers_status_and_new_radio(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    st = app.state()
    assert cfg.load("devices", "portable")["templates"] == ["alle-radios", "model-hp785", "portable-radio", "portable-eigen"]
    r = st["radios"][0]
    assert r["radio"] == "portable" and r["status"] == "up-to-date" and r["changes"] == 0
    assert st["new_radios"] and st["new_radios"][0]["device_id"] == "udp:10.0.0.5:30001"
    assert st["new_radios"][0]["verdict"] == "unread"
    s.read_device("udp:10.0.0.5:30001")
    assert app.new_radios()[0]["next"] == "adopt"
    res = app.adopt("udp:10.0.0.5:30001", "mobile")
    assert res["radio"] == "mobile" and app.radio_status("mobile")["status"] == "up-to-date"
    with pytest.raises(ConfigError, match="exists"):
        app.adopt("udp:10.0.0.5:30001", "mobile")


def test_edit_for_all_and_only_here(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    app.save_channel("portable", {"name": "Simplex 9", "mode": "fm", "rx_hz": 433500000, "tx_hz": 433500000}, "all")
    app.save_channel("portable", {"name": "Mine only", "mode": "fm", "rx_hz": 433525000, "tx_hz": 433525000}, "here")
    d = app.radio("portable")
    scope = {c["name"]: c["scope"] for c in d["channels"]}
    assert scope["Simplex 9"] == "all" and scope["Mine only"] == "here"
    assert app.radio_status("portable")["status"] == "changes"
    app.save_zone("portable", {"name": "Simplex", "members": ["Simplex 9", "Mine only"], "scan": True, "roam": False})
    t = cfg.load("templates", "alle-radios")
    assert t["zones"] == [{"name": "Simplex", "members": ["Simplex 9", "Mine only"]}]
    assert t["scan_lists"][0]["name"] == "Simplex" and t["roam_lists"] == []
    assert app.undo_edit()["undone"] == "templates/alle-radios"
    assert cfg.load("templates", "alle-radios")["zones"] == []
    with pytest.raises(ConfigError):
        app.save_zone("portable", {"name": "x" * 17, "members": []})


def test_stage_hold_write_and_undo(env, tmp_path):  # noqa: F811
    app, s, cfg, radios = _app(env, tmp_path)
    app.state()
    app.save_channel("portable", {"name": "Simplex 9", "mode": "fm", "rx_hz": 433500000, "tx_hz": 433500000}, "all")
    sg = app.stage("portable")
    assert sg["writable"] and sg["summary"] and "." in sg["write_key"]
    with pytest.raises(ConfigError, match="no longer current"):
        app.write("portable", sg["write_key"] + "x")
    before = radios["usb:1-1"].sha256()
    j = _wait(app, app.write("portable", sg["write_key"])["job"])
    assert j["state"] == "done", j
    assert radios["usb:1-1"].sha256() != before
    assert app.radio_status("portable")["status"] == "up-to-date"
    assert app.last_write["portable"]["before"]
    with pytest.raises(ConfigError):                 # a key is used once
        app.write("portable", sg["write_key"])
    un = app.stage_restore("portable")
    assert un["restore_of"] and un["writable"]
    j = _wait(app, app.write("portable", un["write_key"])["job"])
    assert j["state"] == "done", j
    assert radios["usb:1-1"].sha256() == before
    assert app.radio_status("portable")["status"] == "changes"    # the dashboard still has Simplex 9


def test_edit_after_stage_makes_the_key_stale(env, tmp_path):  # noqa: F811
    app, *_ = _app(env, tmp_path)
    app.state()
    app.save_channel("portable", {"name": "A", "mode": "fm", "rx_hz": 433500000, "tx_hz": 433500000})
    sg = app.stage("portable")
    app.save_channel("portable", {"name": "B", "mode": "fm", "rx_hz": 433550000, "tx_hz": 433550000})
    with pytest.raises(ConfigError, match="no longer current"):
        app.write("portable", sg["write_key"])


def test_settings_per_radio(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    d = app.radio("portable")
    keys = d["keys"] + d["sound"] + d["more"]
    if not keys:
        pytest.skip("no validated settings on the synthetic image")
    k = next(x for x in keys if x["options"])
    other = next(o for o in k["options"] if str(o).lower() != str(k["value"]).lower())
    app.save_setting("portable", k["key"], other)
    assert other in cfg.load("devices", "portable")["settings"].values()


def _req(url, path, body=None, token=None, ctype="application/json"):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(url.rstrip("/") + path, data=data, method="POST" if data is not None else "GET")
    if data is not None:
        r.add_header("Content-Type", ctype)
        if token:
            r.add_header("X-Token", token)
    return json.loads(urllib.request.urlopen(r).read())


def test_http_api(env, tmp_path):  # noqa: F811
    from hytera_mcp import dashboard
    s, _ = env
    s.read_device("usb:1-1")
    s.discover = lambda: []
    cfg = tmp_path / "my-radios"
    cfg.mkdir()
    st = dashboard.start(s, 0, config_dir=str(cfg))
    try:
        url, tok = st["url"], dashboard._token
        page = urllib.request.urlopen(url).read().decode()
        assert tok in page and "/web/app.js" in page
        assert "holdButton" in urllib.request.urlopen(url + "web/app.js").read().decode()
        state = _req(url, "/api/state")
        assert state["new_radios"][0]["next"] == "adopt"
        with pytest.raises(urllib.error.HTTPError) as e:
            _req(url, "/api/adopt", {"device_id": "usb:1-1", "name": "portable"}, token="wrong")
        assert e.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as e:
            _req(url, "/api/adopt", {"device_id": "usb:1-1", "name": "portable"}, token=tok, ctype="text/plain")
        assert e.value.code == 415
        assert _req(url, "/api/adopt", {"device_id": "usb:1-1", "name": "portable"}, token=tok)["radio"] == "portable"
        _req(url, "/api/channel", {"radio": "portable", "channel": {"name": "Simplex 9", "mode": "fm", "rx_hz": 433500000,
                                                                     "tx_hz": 433500000}}, token=tok)
        sg = _req(url, "/api/stage", {"radio": "portable"}, token=tok)
        jid = _req(url, "/api/write", {"radio": "portable", "write_key": sg["write_key"]}, token=tok)["job"]
        for _ in range(200):
            j = _req(url, f"/api/job?id={jid}")
            if j["state"] != "running":
                break
            time.sleep(0.02)
        assert j["state"] == "done"
        with pytest.raises(urllib.error.HTTPError) as e:
            _req(url, "/api/channel", {"radio": "portable", "channel": {"name": "x" * 17, "mode": "fm",
                                                                         "rx_hz": 1, "tx_hz": 1}}, token=tok)
        assert e.value.code == 400
    finally:
        dashboard.stop()


def test_zone_from_the_radio_template_is_edited_in_place(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    z = next(z for z in app.radio("portable")["zones"])
    assert z["where"] == "portable-radio"
    names = [x["name"] for x in cfg.load("templates", "portable-radio")["zones"]]
    app.save_zone("portable", {"name": z["name"], "members": z["members"][:1], "scan": False}, z["where"], z["name"])
    t = cfg.load("templates", "portable-radio")
    assert [x["name"] for x in t["zones"]] == names                  # same place
    assert next(x for x in t["zones"] if x["name"] == z["name"])["members"] == z["members"][:1]
    with pytest.raises(ConfigError, match="not a template"):
        app.save_zone("portable", {"name": "Z", "members": []}, "someone-else")
    app.delete_zone("portable", z["name"])
    assert z["name"] not in [x["name"] for x in cfg.load("templates", "portable-radio")["zones"]]


def test_dashboard_needs_a_folder_and_has_no_other_pages(env, tmp_path):  # noqa: F811
    from hytera_mcp import dashboard
    s, _ = env
    with pytest.raises(ConfigError, match="configuration folder"):
        dashboard.start(s, 0)
    (tmp_path / "cfg").mkdir()
    st = dashboard.start(s, 0, config_dir=str(tmp_path / "cfg"))
    try:
        assert st["url"].startswith("http://127.0.0.1:")
        for p in ("classic", "config", "program", "device?id=usb:1-1"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(st["url"] + p)
            assert e.value.code == 404
        r = urllib.request.Request(st["url"] + "config/channel", data=b"a=1", method="POST",
                                   headers={"Content-Type": "application/x-www-form-urlencoded"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r)
        assert e.value.code == 404
    finally:
        dashboard.stop()
    assert dashboard.status() == {"running": False}


def test_add_repeater_goes_to_a_list_and_a_radio_takes_the_list(env, tmp_path):  # noqa: F811
    """Decision 0008: a repeater from the map goes into a repeater list; Program turns the list on per radio."""
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    rep = {"callsign": "ON0XA", "mode": "DMR", "output_hz": 439100000, "input_hz": 431500000, "colour_code": 1,
           "talkgroups": {"1": [206]}, "lat": 51.0, "lon": 4.0, "source": "test"}
    r = app.add_repeater(rep, zone="Test")
    assert r["added"] == ["ON0XA 1", "ON0XA 2"] and r["list"] == "repeaters-eigen" and r["radios"] == []
    tx = {c["name"]: c["tx_contact"] for c in cfg.channels() if c["name"].startswith("ON0XA")}
    assert tx == {"ON0XA 1": "TG 206", "ON0XA 2": "TG 9"}
    assert app.radio_status("portable")["status"] == "up-to-date"        # not on any radio yet
    lists = app.repeater_lists()["lists"]
    assert [x["template"] for x in lists] == ["repeaters-eigen"] and lists[0]["regions"] == ["Test"]
    app.set_layer("portable", "repeaters-eigen", True)
    names = cfg.load("devices", "portable")["templates"]
    assert names[-2:] == ["repeaters-eigen", "portable-eigen"]           # content before the radio's own layer
    p = app.program("portable")
    assert next(c for c in p["content"] if c["template"] == "repeaters-eigen")["on"]
    assert app.radio_status("portable")["status"] == "changes"
    z = next(z for z in app.radio("portable")["zones"] if z["name"] == "Test")
    assert z["members"] == ["ON0XA 1", "ON0XA 2"]
    app.set_layer("portable", "repeaters-eigen", False)
    assert app.radio_status("portable")["status"] == "up-to-date"


def test_changes_by_the_agent_show_and_make_a_shown_diff_stale(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    v0 = app.version()["version"]
    assert app.version()["version"] == v0                          # nothing changed: same hash
    app.save_channel("portable", {"name": "A", "mode": "fm", "rx_hz": 433500000, "tx_hz": 433500000})
    sg = app.stage("portable")                                       # writes build/<radio>.plan.yaml: not a change
    v1 = app.version()["version"]
    assert v1 != v0
    # the agent edits the folder directly (not through the page)
    other = ConfigStore(cfg.root)
    other.upsert_channel("agent", {"name": "From agent", "mode": "fm", "rx_hz": 433600000, "tx_hz": 433600000,
                                   "tags": ["alle-radios"]})
    assert app.version()["version"] != v1
    assert "From agent" in [c["name"] for c in app.radio("portable")["channels"]]
    with pytest.raises(ConfigError, match="configuration changed"):
        app.write("portable", sg["write_key"])
    v2 = app.version()["version"]
    s.read_device("usb:1-1")                                         # the agent reads the radio: a new backup
    assert app.version()["version"] != v2


def test_a_list_on_one_radio_only_changes_that_radio(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    s.read_device("udp:10.0.0.5:30001")
    app.adopt("udp:10.0.0.5:30001", "mobiel")
    assert app.radio_status("mobiel")["status"] == "up-to-date"
    rep = {"callsign": "ON0XA", "mode": "DMR", "output_hz": 439112500, "input_hz": 431512500, "colour_code": 1,
           "talkgroups": {"1": [206]}, "lat": 51.0, "lon": 4.0, "source": "test"}
    app.add_repeater(rep, zone="Demo")
    app.set_layer("mobiel", "repeaters-eigen", True)
    assert app.radio_status("mobiel")["status"] == "changes"
    assert app.radio_status("portable")["status"] == "up-to-date"


def test_same_channel_name_on_two_radios_is_shown_once_per_radio(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    s.read_device("udp:10.0.0.5:30001")
    app.adopt("udp:10.0.0.5:30001", "mobiel")
    for radio in ("portable", "mobiel"):
        names = [c["name"] for c in app.radio(radio)["channels"]]
        assert len(names) == len(set(names)), (radio, names)


def test_the_setup_example_is_not_a_radio(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    ex = tmp_path / "my-radios/devices/example.yaml"
    ex.write_text("model: HP785\nradio_name: ON0XZ\ntemplates: []\nsettings: {}\n")
    names = [r["radio"] for r in app.state()["radios"]]
    assert "example" not in names
    assert "alle-radios" not in ex.read_text()


def test_radio_moved_to_another_usb_port(env, tmp_path, monkeypatch):  # noqa: F811
    """Remembered on an old port (devices.json from an earlier run) and now plugged in elsewhere: the old port is
    not 'connected'; the new port is a radio to read; once read it is the same radio again, up to date."""
    import copy
    from hytera_sdk import service as S
    app, s, cfg, _ = _app(env, tmp_path)
    old = s._device("usb:1-1")
    old.connection = {"kind": "usb", "driver": "hytera-h", "pid": 1, "bus": 1, "port_path": "9"}
    monkeypatch.setattr(S, "list_usb", lambda: [])
    del s.discover                                 # the real discovery, with no radio on the bus
    s.discover()
    assert old.status == "unavailable"
    st = app.radio_status("portable")
    assert st["status"] == "offline" and not st["connected"]
    new = S.Device("usb:1-2", dict(old.connection, port_path="2"))   # now present on another port
    new.radio_id, new.model, new.status = old.radio_id, old.model, "live"
    s.devices["usb:1-2"] = new
    monkeypatch.setattr(s, "codeplug", lambda did: copy.deepcopy(s.__class__.codeplug(s, "usb:1-1")))
    st = app.radio_status("portable")
    assert st["device_id"] == "usb:1-2" and st["connected"], st
    assert all(r["device_id"] != "usb:1-1" for r in app.new_radios())


def test_diff_counts_what_really_changes(env, tmp_path):  # noqa: F811
    """A change that only writes a value differently (a scan list by name, the radio has its index) is no change;
    the radio's own values are (they were missing from the diff, so 'nothing to write' hid them)."""
    from hytera_sdk.service import changes_diff
    app, s, cfg, _ = _app(env, tmp_path)
    cp = s.codeplug("usb:1-1")
    ch = cp.to_dict()["digital_channels"][0]
    same = {"op": "set", "section": "digital_channels", "name": ch["name"], "fields": {"name": ch["name"]}}
    assert changes_diff(cp, [same]) == []
    d = changes_diff(cp, [{"op": "set", "section": "digital_channels", "name": ch["name"], "fields": {"colour_code": (ch["colour_code"] + 1) % 16}}])
    assert [(x["section"], x["field"]) for x in d] == [("digital_channels", "colour_code")]
    assert app.radio_status("portable")["status"] == "up-to-date"


def test_settings_hierarchy_all_model_radio(env, tmp_path):  # noqa: F811
    """Decision 0008 (groups dropped in 0009): all -> model -> radio, the more specific wins; concepts become the
    model's field. An empty group layer an older folder still lists is dropped."""
    from mcp_cps import build as B
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    tf = "Common/RTC/Time Format"

    def value():
        plan, rep = B.build(cfg, "portable", None)
        f = B.find_setting(tf, "HP785")
        return next(x["value"] for x in plan["settings"] if x["key"] == f.key)

    def origin():
        return next(r["from"] for r in app.radio_settings("portable")["settings"] if r["key"] == tf)

    assert origin() == "radio"                                      # named nowhere: stays as on the radio
    app.save_level_setting("all", "concept:time_format", "12 Hour")
    assert value() == "12 Hour" and origin() == "all"
    app.save_level_setting("model:HP785", tf, "12 Hour")
    assert value() == "12 Hour" and origin() == "model"
    app.save_level_setting("radio:portable", "concept:time_format", "24 Hour")
    assert value() == "24 Hour" and origin() == "own"
    app.save_level_setting("radio:portable", tf, None)              # back to inherited
    assert origin() == "model"
    lv = app.level("all")
    assert lv["radios"] == ["portable"] and next(c for c in lv["concepts"] if c["id"] == "time_format")["value"] == "12 Hour"
    assert app.level("model:HP785")["raw"] and any(r["key"] == tf for r in app.level("model:HP785")["settings"])
    with pytest.raises(ConfigError, match="no radio at this level"):
        app.save_level_setting("all", "concept:time_format", "25 Hour")
    r = app.save_level_setting("all", "concept:time_format", "24 Hour")   # the page says the model still wins
    assert r["shadowed"] == [{"radio": "portable", "from": "model"}] and value() == "12 Hour"
    cfg.save("templates", "groep-auto", {"common": {}, "settings": {}})          # left over from 0008, empty
    d = cfg.load("devices", "portable")
    d["templates"] = d["templates"][:1] + ["groep-auto"] + d["templates"][1:]
    cfg.save("devices", "portable", d)
    app.ensure_layers()
    assert "groep-auto" not in cfg.load("devices", "portable")["templates"]
    assert "groups" not in app.hierarchy()


def test_raw_settings_only_on_one_model_and_identity(env, tmp_path):  # noqa: F811
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    s.read_device("udp:10.0.0.5:30001")
    app.adopt("udp:10.0.0.5:30001", "mobiel")
    if len(app.level("all")["models"]) > 1:                         # an HP and an HM: only concepts
        with pytest.raises(ConfigError, match="per model"):
            app.save_level_setting("all", "Common/RTC/Time Format", "12 Hour")
    assert app.save_identity("portable", "ON0XQ/P", 2069999) == {"radio_name": "ON0XQ/P", "radio_id": 2069999}
    with pytest.raises(ConfigError):
        app.save_identity("portable", None, 99999999)
    assert app.radio_settings("portable")["identity"]["radio_id"] == 2069999


def test_family_level_hp_and_hm(env, tmp_path):  # noqa: F811
    """An HP785 and an HM785 share about 90 % of their codeplug: a 'Hytera' level between all radios and the model
    takes raw CPS settings for both; it appears only when both models are in the folder."""
    from mcp_cps import build as B
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    assert app.families() == []                                     # one model: no family level
    s.read_device("udp:10.0.0.5:30001")
    app.adopt("udp:10.0.0.5:30001", "mobiel")
    if sorted(m["model"] for m in app.models()) != ["HM785", "HP785"]:
        pytest.skip("the second fake radio is not an HM785")
    app.ensure_layers()
    fam = app.families()
    assert [f["family"] for f in fam] == ["Hytera"] and app.hierarchy()["families"] == fam
    for r in ("portable", "mobiel"):
        assert cfg.load("devices", r)["templates"][:2] == ["alle-radios", "familie-hytera"]
    tf = "Common/RTC/Time Format"
    lv = app.level("family:Hytera")
    assert lv["raw"] and any(x["key"] == tf for x in lv["settings"])
    app.save_level_setting("family:Hytera", tf, "24 Hour")
    for r in ("portable", "mobiel"):
        assert next(x["from"] for x in app.radio_settings(r)["settings"] if x["key"] == tf) == "family:Hytera"
        plan, _rep = B.build(cfg, r, None)
        f = B.find_setting(tf, app._model_of(r))
        assert next(x["value"] for x in plan["settings"] if x["key"] == f.key) == "24 Hour"


def test_rename_and_delete_a_repeater_list_and_a_channel_set(env, tmp_path):  # noqa: F811
    """Imported or not, a repeater list or a set of own channels can be renamed and deleted (to .history)."""
    app, s, cfg, _ = _app(env, tmp_path)
    app.state()
    app.add_repeater({"callsign": "ON0XA", "mode": "FM", "output_hz": 439_100_000, "input_hz": 431_500_000},
                     list_name="repeaters-test")
    app.set_layer("portable", "repeaters-test", True)
    assert app.rename_set("repeaters-test", "repeaters-demo") == {"renamed": "repeaters-test", "to": "repeaters-demo"}
    assert "repeaters-demo" in cfg.load("devices", "portable")["templates"]
    assert "repeaters-demo" in cfg.files("channels") and "repeaters-test" not in cfg.files("channels")
    assert any(c["name"] == "ON0XA" for c in app.repeater_lists()["channels"] if c["file"] == "repeaters-demo")
    with pytest.raises(ConfigError, match="starts with repeaters"):
        app.rename_set("repeaters-demo", "demo")
    r = app.delete_set("repeaters-demo")
    assert r["files"] == ["repeaters-demo"] and r["radios"] == ["portable"]
    assert "repeaters-demo" not in cfg.files("templates") and "repeaters-demo" not in cfg.files("channels")
    assert "repeaters-demo" not in cfg.load("devices", "portable")["templates"]
    assert list((cfg.root / ".history" / "templates").glob("repeaters-demo.*.deleted.yaml"))
    r = app.delete_set("portable-radio")                         # the set made from the radio when it was read
    assert "portable-radio" not in cfg.files("templates")
    with pytest.raises(ConfigError, match="not a repeater list"):
        app.delete_set("alle-radios")
