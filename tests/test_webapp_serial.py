# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The dashboard with radios on a serial cable (decision 0009): find, read, adopt, settings, hold-to-write, undo,
and another radio on the same cable. Simulated radios only."""
import time

import yaml

from baofeng_sdk import wavex as W
from baofeng_sdk.service import SerialService
from baofeng_sdk.sim import MiniSim, WavexSim
from mcp_cps.configstore import ConfigStore
from mcp_cps.radios import Radios
from tests.test_baofeng import dm32_plan, mini_plan
from tests.test_service_mcp import env  # noqa: F401  (fixture)

PORT = "/dev/cu.usbserial-TEST"


def _setup(env, tmp_path, sim):  # noqa: F811
    from hytera_mcp.webapp import App
    s, _ = env
    s.discover = lambda: []
    box = {"sim": sim}
    serial = SerialService(tmp_path / "data", link_factory=lambda port: box["sim"], ports=lambda: [PORT])
    (tmp_path / "my-radios").mkdir()
    cfg = ConfigStore(tmp_path / "my-radios")
    return App(Radios(s, serial), cfg), serial, cfg, box


def _wait(app, jid):
    for _ in range(300):
        j = app.job(jid)
        if j["state"] != "running":
            return j
        time.sleep(0.02)
    raise AssertionError("job did not end")


def _fill(serial, plan):
    """Put a configuration on the simulated radio first (as if programmed before)."""
    did = next(d.id for d in serial.devices.values() if d.connection["kind"] == "serial")
    res = serial._stage(did, serial.target(did, plan)[0], plan)
    assert serial.commit(res["token"], serial.approve(res["token"], "setup")["confirm_phrase"])["ok"]


def test_dm32_find_read_adopt_set_write_undo(env, tmp_path):  # noqa: F811
    app, serial, cfg, box = _setup(env, tmp_path, WavexSim())
    st = app.state()
    cable = [r for r in st["new_radios"] if r.get("cable")]
    assert cable and cable[0]["next"] == "read" and cable[0]["cable"] == "cu.usbserial-TEST"
    r = app.fix("read", {"device_id": cable[0]["device_id"]})
    assert r["read"] == "serial:dm-32"
    _fill(serial, dm32_plan())
    st = app.state()
    assert not [x for x in st["new_radios"] if x.get("cable")]          # the cable is the DM-32's now
    row = next(x for x in st["new_radios"] if x["device_id"] == "serial:dm-32")
    assert row["verdict"] == "known" and row["next"] == "adopt"
    app.adopt("serial:dm-32", "dm32")
    d = cfg.load("devices", "dm32")
    assert d["model"] == "DM-32" and d["templates"][:2] == ["alle-radios", "model-dm-32"]
    status = app.radio_status("dm32")
    assert status["status"] == "up-to-date", status                    # adopted: building gives no changes
    assert status["bands_mhz"] == [[136, 174], [400, 480]]
    rs = app.radio_settings("dm32")
    names = {x["key"]: x for x in rs["settings"]}
    assert names["Settings/DMR & digital/Roaming"]["value"] == "On" and names["Settings/Radio/Squelch"]["value"] == "4"
    assert {c["id"]: c["from"] for c in rs["concepts"]}["gps"] == "radio"
    app.save_level_setting("model:DM-32", "Settings/Keys/SK2 key", "Scan")
    app.save_level_setting("all", "concept:time_format", "24 Hour")       # a concept, worded '24 h' on the DM-32
    status = app.radio_status("dm32")
    assert status["status"] == "changes" and {"SK2 key: Roam now \u2192 Scan", "Clock: 12 h \u2192 24 h"} <= set(
        status["summary"])
    sg = app.stage("dm32")
    assert sg["writable"]
    j = _wait(app, app.write("dm32", sg["write_key"])["job"])
    assert j["state"] == "done", j
    assert box["sim"].saved[W.slot("SK2")] == 3 and box["sim"].saved[W.slot("HOURS")] == 1
    assert app.radio_status("dm32")["status"] == "up-to-date"
    assert [v["label"] for v in app.versions("dm32")][:2] == ["after the last write", "before the last write"]
    un = app.stage_restore("dm32")
    j = _wait(app, app.write("dm32", un["write_key"])["job"])
    assert j["state"] == "done" and box["sim"].saved[W.slot("SK2")] == 6


def test_mini_layout_and_the_other_radio_on_the_cable(env, tmp_path):  # noqa: F811
    app, serial, cfg, box = _setup(env, tmp_path, MiniSim())
    app.state()
    assert app.fix("read", {"device_id": "cable:cu.usbserial-TEST"})["read"] == "serial:uv-5r-mini"
    _fill(serial, mini_plan())
    app.adopt("serial:uv-5r-mini", "mini")
    assert app.radio_status("mini")["status"] == "up-to-date"
    d = cfg.load("devices", "mini")
    d["layout"] = [{"zones": ["mini-radio"], "first": 101}]             # adopted channels sit in one zone
    cfg.save("devices", "mini", d)
    st = app.radio_status("mini")
    assert st["status"] == "changes" and any("slot" in x or "channels" in x for x in st["summary"])
    box["sim"] = WavexSim()                                              # now the DM-32 is on the cable
    st = app.radio_status("mini")
    read_fix = next(f for f in st["fixes"] if f["kind"] == "read")
    assert app.fix("read", read_fix)["read"] == "serial:dm-32"
    st = app.state()
    assert next(r for r in st["radios"] if r["radio"] == "mini")["status"] == "offline"
    assert any(r["device_id"] == "serial:dm-32" and r["next"] == "adopt" for r in st["new_radios"])


def test_plan_file_for_a_serial_radio_keeps_modes_and_order(env, tmp_path):  # noqa: F811
    app, serial, cfg, box = _setup(env, tmp_path, WavexSim())
    app.state()
    app.fix("read", {"device_id": "cable:cu.usbserial-TEST"})
    _fill(serial, dm32_plan())
    app.adopt("serial:dm-32", "dm32")
    from mcp_cps import build as B
    plan, rep = B.build(cfg, "dm32", serial.codeplug("serial:dm-32").capabilities())
    assert {c["mode"] for c in plan["other_channels"]} == {"dpmr", "ysf"}
    assert len(plan["channel_order"]) == 7 and "TG 206" in {c["name"] for c in plan["contacts"]}
    yaml.safe_dump(plan)
