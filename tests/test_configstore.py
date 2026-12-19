"""Decision 0005/0006: the private configuration folder, templates and the build (fictional values only)."""
from __future__ import annotations

import pytest

from mcp_cps.configstore import ConfigError, ConfigStore, check_channel
from tests.test_service_mcp import env  # noqa: F401  the fake-radio service fixture


def _store(tmp_path):
    root = tmp_path / "my-radios"
    root.mkdir()
    return ConfigStore(root)


def test_channel_rules():
    c = check_channel({"name": "Simplex DMR 1", "mode": "DMR", "rx_hz": "433450000", "tx_hz": 433450000,
                       "colour_code": "1", "timeslot": 2, "tags": "simplex, dmr"})
    assert c == {"name": "Simplex DMR 1", "mode": "dmr", "rx_hz": 433450000, "tx_hz": 433450000,
                 "colour_code": 1, "timeslot": 2, "tags": ["simplex", "dmr"]}
    for bad in ({"name": "", "mode": "dmr", "rx_hz": 1, "tx_hz": 1}, {"name": "X" * 17, "mode": "fm"},
                {"name": "A", "mode": "fm", "rx_hz": 10, "tx_hz": 10},
                {"name": "A", "mode": "dmr", "rx_hz": 433e6, "tx_hz": 433e6, "colour_code": 16}):
        with pytest.raises(ConfigError):
            check_channel(bad)
    with pytest.raises(ConfigError, match="not in contacts"):
        check_channel({"name": "A", "mode": "dmr", "rx_hz": 433e6, "tx_hz": 433e6, "tx_contact": "TG 1"}, {"TG 9"})


def test_store_upsert_rename_delete_undo_and_history(tmp_path):
    s = _store(tmp_path)
    s.upsert_contact("talkgroups", {"name": "TG 99", "call_type": "group", "dmr_id": 99})
    s.upsert_channel("simplex", {"name": "S1", "mode": "dmr", "rx_hz": 433450000, "tx_hz": 433450000,
                                 "tx_contact": "TG 99"})
    s.upsert_channel("simplex", {"name": "S2", "mode": "fm", "rx_hz": 145500000, "tx_hz": 145500000})
    s.upsert_channel("simplex", {"name": "S1b", "mode": "dmr", "rx_hz": 433450000, "tx_hz": 433450000}, old_name="S1")
    assert [c["name"] for c in s.channels()] == ["S1b", "S2"]
    with pytest.raises(ConfigError, match="already exists"):
        s.upsert_channel("simplex", {"name": "S2", "mode": "fm", "rx_hz": 145500000, "tx_hz": 145500000}, old_name="S1b")
    s.delete_channel("simplex", "S2")
    assert s.undo("channels", "simplex") and [c["name"] for c in s.channels()] == ["S1b", "S2"]
    assert (s.root / ".history" / "channels").is_dir()
    with pytest.raises(ConfigError):
        s.load("channels", "../etc")


def test_contact_in_use_is_not_deleted(tmp_path):
    s = _store(tmp_path)
    s.upsert_contact("talkgroups", {"name": "TG 99", "call_type": "group", "dmr_id": 99})
    s.upsert_channel("simplex", {"name": "S1", "mode": "dmr", "rx_hz": 433450000, "tx_hz": 433450000,
                                 "tx_contact": "TG 99"})
    with pytest.raises(ConfigError, match="TX contact of S1"):
        s.delete_contact("talkgroups", "TG 99")


def test_bind_by_fingerprint(tmp_path):
    s = _store(tmp_path)
    s.save("devices", "portable", {"model": "HP785", "radio_name": "EXAMPLE-1"})
    s.bind("portable", "fp-a", "HP785")
    assert s.device_for("fp-a") == "portable" and s.device_for("fp-b") is None
    with pytest.raises(ConfigError, match="already bound"):
        s.bind("spare", "fp-a", "HP785")
    with pytest.raises(ConfigError, match="is a HP785"):
        s.bind("portable", "fp-c", "HM785")


def test_refuses_inside_checkout(tmp_path):
    (tmp_path / "src" / "mcp_cps").mkdir(parents=True)
    with pytest.raises(ConfigError, match="inside the mcp-cps checkout"):
        ConfigStore(tmp_path)


def test_import_profile_splits_into_layers(tmp_path):
    s = _store(tmp_path)
    prof = {"contacts": [{"name": "TG 206", "call_type": "group", "dmr_id": 206}],
            "digital_channels": [{"name": "ON0XA TS1", "rx_hz": 439000000, "tx_hz": 431400000, "colour_code": 1,
                                  "timeslot": 1, "tx_contact": "TG 206", "scan_list": "Antwerpen"},
                                 {"name": "Old stub", "scan_list": "Antwerpen"}],
            "analog_channels": [{"name": "ON0XB", "rx_hz": 145600000, "tx_hz": 145000000, "tx_tone": "79.7"}],
            "zones": [{"name": "Antwerpen", "members": ["digital:ON0XA TS1", "analog:ON0XB"]}],
            "scan_lists": [{"name": "Antwerpen", "members": ["digital:ON0XA TS1"]}]}
    r = s.import_profile(prof, "repeaters-be")
    assert r == {"channels": 2, "contacts_added": 1, "zones": 1, "scan_lists": 1, "skipped": []}
    chans = {c["name"]: c for c in s.channels()}
    assert chans["ON0XA TS1"]["tags"] == ["Antwerpen"] and chans["ON0XB"]["mode"] == "fm"
    t = s.load("templates", "repeaters-be")
    assert t["zones"] == [{"name": "Antwerpen", "members": ["ON0XA TS1", "ON0XB"]}]
    assert t["own_scan_list"] == {"ON0XA TS1": "Antwerpen", "Old stub": "Antwerpen"}
    assert s.import_profile(prof, "repeaters-be")["contacts_added"] == 0


def _setup_build(tmp_path, model="HP785"):
    s = _store(tmp_path)
    s.upsert_contact("talkgroups", {"name": "TG 99", "call_type": "group", "dmr_id": 99})
    s.upsert_channel("simplex", {"name": "Simplex 1", "mode": "dmr", "rx_hz": 433450000, "tx_hz": 433450000,
                                 "tx_contact": "TG 99", "tags": ["simplex"]})
    s.upsert_channel("simplex", {"name": "FM 1", "mode": "fm", "rx_hz": 433500000, "tx_hz": 433500000, "tags": ["simplex"]})
    s.upsert_channel("simplex", {"name": "Far 2m", "mode": "fm", "rx_hz": 145500000, "tx_hz": 145500000, "tags": ["simplex"]})
    s.upsert_channel("simplex", {"name": "Not me", "mode": "fm", "rx_hz": 433600000, "tx_hz": 433600000, "tags": ["other"]})
    s.save("templates", "base", {"settings": {"Common/Setting#999999": 1}})
    s.save("templates", "portable", {"extends": "base", "channels": {"include": [{"tags": ["simplex"]}]},
                                     "zones": [{"name": "Simplex", "members": {"tags": ["simplex"]}}],
                                     "scan_lists": [{"name": "Simplex", "members": ["Simplex 1", "FM 1"]}],
                                     "own_scan_list": {"Simplex 1": "Simplex"}})
    s.save("devices", "radio1", {"model": model, "radio_name": "EXAMPLE-1", "radio_id": 1234567,
                                 "templates": ["portable"]})
    return s


def test_build_merges_filters_and_reports(tmp_path):
    from mcp_cps import build as B
    s = _setup_build(tmp_path)
    caps = {"model": "HP785", "band_mhz": [400.0, 470.0], "digital_channels": {"capacity": 10},
            "analog_channels": {"capacity": 10}, "zones": {"capacity": 5}, "scan_lists": {"capacity": 5}}
    plan, rep = B.build(s, "radio1", caps)
    assert [c["name"] for c in plan["digital_channels"]] == ["Simplex 1"]
    assert [c["name"] for c in plan["analog_channels"]] == ["FM 1"]           # 'Far 2m' out of band, 'Not me' not selected
    assert plan["digital_channels"][0]["scan_list"] == "Simplex"
    assert plan["zones"] == [{"name": "Simplex", "members": ["digital:Simplex 1", "analog:FM 1"]}]
    assert plan["general"] == {"radio_name": "EXAMPLE-1", "radio_id": 1234567} and plan["contacts"][0]["name"] == "TG 99"
    why = {r["name"]: r["why"] for r in rep["left_out"]}
    assert "outside the radio's band" in why["Far 2m"] and "no such setting" in why["Common/Setting#999999"]
    p, r = B.write(s, "radio1", plan, rep)
    assert p.exists() and "Left out (2)" in r.read_text()


def test_build_refuses_loops_and_missing(tmp_path):
    from mcp_cps import build as B
    s = _store(tmp_path)
    s.save("templates", "a", {"extends": "b"})
    s.save("templates", "b", {"extends": "a"})
    s.save("devices", "r", {"model": "HP785", "templates": ["a"]})
    with pytest.raises(ConfigError, match="loop"):
        B.build(s, "r")
    with pytest.raises(ConfigError, match="no device"):
        B.build(s, "nope")


def test_stage_build_on_the_fake_radio(env, tmp_path):  # noqa: F811
    from mcp_cps import build as B
    svc, _ = env
    svc.read_device("usb:1-1")
    cp = svc.codeplug("usb:1-1")
    s = _setup_build(tmp_path, cp.model)
    s.save("devices", "radio1", {"model": cp.model, "templates": ["portable"]})   # the synthetic image has no
    plan, rep = B.build(s, "radio1", cp.capabilities())                           # general record (name, ID)
    p, _ = B.write(s, "radio1", plan, rep)
    res = svc.stage_build("usb:1-1", str(p))
    assert res["token"]
    secs = {c["section"] for c in svc.staged[res["token"]].changes}
    assert "contacts" in secs and "digital_channels" in secs
    plan["model"] = "HM785" if cp.model != "HM785" else "HP785"
    with pytest.raises(ValueError, match="plan is for"):
        svc.build_changes("usb:1-1", plan)


def test_hand_edits_survive_a_new_import(tmp_path):
    s = _store(tmp_path)
    prof = {"analog_channels": [{"name": "ON0XB", "rx_hz": 145600000, "tx_hz": 145000000, "tx_tone": "79.7"}]}
    s.import_profile(prof, "repeaters-be")
    s.upsert_channel("repeaters-be", {"name": "ON0XB", "mode": "fm", "rx_hz": 145600000, "tx_hz": 145000000,
                                      "tx_tone": "88.5"}, old_name="ON0XB")
    s.import_profile(prof, "repeaters-be")
    ch = s.channels()[0]
    assert ch["tx_tone"] == "88.5" and ch["edited"] is True


def test_template_from_codeplug_reproduces_the_radio(env, tmp_path):  # noqa: F811
    from mcp_cps import build as B
    svc, _ = env
    svc.read_device("usb:1-1")
    cp = svc.codeplug("usb:1-1")
    s = _store(tmp_path)
    r = B.template_from_codeplug(s, cp, "orig", "radio1", "fake")
    assert r["template"] == "orig" and s.load("devices", "radio1")["templates"] == ["orig"]
    plan, _rep = B.build(s, "radio1", cp.capabilities())
    assert svc.build_changes("usb:1-1", plan) == []


def test_cps_names_resolve_and_values_convert():
    from hytera_sdk import settings as S
    from mcp_cps import build as B
    f = next(f for f in S.fields("HP785") if f.writable and f.encoding == "bit" and f.label)
    name = B.cps_name(f)
    assert "#" not in name.split("/")[-1] or name.endswith("#%d" % f.control)
    assert B.find_setting(name, "HP785") is f and B.find_setting(f.key, "HP785") is f
    assert B.to_radio(f, "on") is True and B.to_radio(f, "off") is False and B.to_template(f, True) == "on"
    with pytest.raises(ValueError):
        B.to_radio(f, "maybe")
    with pytest.raises(KeyError):
        B.find_setting("No/Such/Page", "HP785")


def test_build_roam_lists_group_same_talkgroup(tmp_path):
    from mcp_cps import build as B
    s = _store(tmp_path)
    s.upsert_contact("talkgroups", {"name": "TG 99", "call_type": "group", "dmr_id": 99})
    for n, ts in (("RPT A", 1), ("RPT B", 1), ("RPT C", 2), ("RPT D", 1)):
        s.upsert_channel("rpt", {"name": n, "mode": "dmr", "rx_hz": 439000000, "tx_hz": 431400000,
                                 "tx_contact": "TG 99", "timeslot": ts, "tags": ["rpt"]})
    s.save("templates", "t", {"channels": {"include": [{"tags": ["rpt"]}]}, "roam_lists": [
        {"name": "Roam TG99", "members": {"file": "rpt", "tx_contact": "TG 99", "timeslot": 1}, "rssi_threshold_dbm": -105},
        {"name": "Again", "members": ["RPT A", "RPT B"]},          # already roaming: a channel joins one list only
        {"name": "Alone", "members": {"timeslot": 2}}]})
    s.save("devices", "r", {"model": "HP785", "templates": ["t"]})
    plan, rep = B.build(s, "r")
    assert plan["roam_lists"] == [{"name": "Roam TG99", "rssi_threshold_dbm": -105,
                                   "members": ["<selected>", "digital:RPT A", "digital:RPT B", "digital:RPT D"]}]
    why = {r["name"]: r["why"] for r in rep["left_out"] if r["what"] == "roam list"}
    assert "nothing to roam to" in why["Again"] and "nothing to roam to" in why["Alone"]
    assert "Roam TG99" not in why and rep["counts"]["roam_lists"] == 1


def test_channel_modes_dstar_ysf_and_hytera_leaves_them_out(tmp_path):
    from mcp_cps import build as B
    s = _store(tmp_path)
    s.upsert_channel("dig", {"name": "RPT DV", "mode": "dstar", "rx_hz": 439500000, "tx_hz": 431900000, "tags": ["x"]})
    s.upsert_channel("dig", {"name": "RPT YSF", "mode": "ysf", "rx_hz": 439250000, "tx_hz": 431650000, "dg_id": 4, "tags": ["x"]})
    with pytest.raises(ConfigError, match="dg_id"):
        s.upsert_channel("dig", {"name": "Bad", "mode": "ysf", "rx_hz": 439250000, "tx_hz": 431650000, "dg_id": 200})
    assert {c["name"]: c.get("dg_id") for c in s.channels()} == {"RPT DV": None, "RPT YSF": 4}
    s.save("templates", "t", {"channels": {"include": [{"tags": ["x"]}]}})
    s.save("devices", "r", {"model": "HP785", "templates": ["t"]})
    plan, rep = B.build(s, "r")
    assert plan["digital_channels"] == [] and plan["analog_channels"] == []
    assert {r["name"] for r in rep["left_out"] if "not on the HP785" in r["why"]} == {"RPT DV", "RPT YSF"}
