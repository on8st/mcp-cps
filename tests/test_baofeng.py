# SPDX-License-Identifier: GPL-3.0-or-later
"""Serial radios (decision 0009) against simulated radios: probe, read, build, diff, guarded write, restore."""
import struct

import pytest

from baofeng_sdk import uv5rmini as M
from baofeng_sdk import wavex as W
from baofeng_sdk.common import RadioImage, diff
from baofeng_sdk.service import SerialService
from baofeng_sdk.sim import MiniSim, WavexSim

PORT = "/dev/cu.usbserial-TEST"


def svc_with(tmp_path, sim):
    box = {"sim": sim}
    s = SerialService(tmp_path, link_factory=lambda port: box["sim"], ports=lambda: [PORT])
    return s, box


def fm(name, mhz, tone=None, **kw):
    hz = int(round(mhz * 1e6))
    return {"name": name, "rx_hz": hz, "tx_hz": hz, **({"rx_tone": tone, "tx_tone": tone} if tone else {}), **kw}


def dmr(name, rx, tx, contact="TG 206", **kw):
    return {"name": name, "mode": "dmr", "rx_hz": int(rx * 1e6), "tx_hz": int(tx * 1e6), "colour_code": 1,
            "timeslot": 1, "tx_contact": contact, **kw}


def mini_plan():
    return {"model": "UV-5R Mini",
            "analog_channels": [fm("S20", 145.5), fm("S21", 145.525), fm("ON0XA", 438.6, "79.7", tx_hz=int(431e6)),
                                fm("PMR 1", 446.00625, rx_only=True), fm("Long repeater name 145.600", 145.6)],
            "digital_channels": [dmr("ON0XB DMR", 439.4, 431.8)],
            "zones": [{"name": "Simplex", "members": ["analog:S20", "analog:S21"]},
                      {"name": "Repeaters", "members": ["analog:ON0XA", "analog:Long repeater name 145.600"]},
                      {"name": "PMR", "members": ["analog:PMR 1"]}],
            "settings": [{"key": "Settings#4", "value": "180 sec"}, {"key": "Settings#2", "value": False},
                         {"key": "Settings#1", "value": "3"}]}


def test_mini_probe_read_build_write_restore(tmp_path):
    sim = MiniSim()
    s, _ = svc_with(tmp_path, sim)
    devs = s.discover()
    assert [d["id"] for d in devs] == ["cable:cu.usbserial-TEST"]
    r = s.read_device("cable:cu.usbserial-TEST")                   # WaveX probe first: the Mini ignores it
    assert r["id"] == "serial:uv-5r-mini" and r["model"].startswith("UV-5R Mini")
    assert s.discover() and s.devices["cable:cu.usbserial-TEST"].connection["claimed"]
    plan = mini_plan()
    img, left = s.target(r["id"], plan)
    assert {x["name"] for x in left} == {"ON0XB DMR"}            # no DMR on the Mini
    d = s.plan_diff(r["id"], plan)
    added = sorted(x["name"] for x in d if x["change"] == "added")
    assert added == ["Longrepeater", "ON0XA", "PMR 1", "S20", "S21"]
    sets = {x["name"]: (x["old"], x["new"]) for x in d if x["section"] == "settings"}
    assert sets == {"TOT": ("120 sec", "180 sec"), "Save Mode": (True, False)}   # Squelch is level 2: not written
    ch = {c["name"]: c for c in img.to_dict()["analog_channels"]}
    assert ch["S20"]["slot"] == 1 and ch["ON0XA"]["slot"] == 11 and ch["PMR 1"]["slot"] == 21
    assert ch["ON0XA"]["rx_tone"] == "79.7" and ch["ON0XA"]["tx_hz"] == 431000000 and ch["PMR 1"]["rx_only"]
    res = s.stage_build(r["id"], _plan_file(tmp_path, plan))
    assert res["writable"] and res["diff"] == d
    before_own = bytes(sim.image[0x8080:])
    ph = s.approve(res["token"], "test")["confirm_phrase"]
    out = s.commit(res["token"], ph)
    assert out["ok"], out
    assert [x["step"] for x in out["steps"]] == ["backup", "unchanged-check", "rebase", "write", "read-back-verify"]
    assert bytes(sim.image[0x8080:]) == before_own                # the radio's own data is never written
    assert not s.plan_diff(r["id"], plan)                         # up to date now
    first = s.backups(r["id"])[0]["path"]
    res = s.stage_restore(r["id"], first)
    assert any(x["change"] == "removed" for x in res["diff"])
    out = s.commit(res["token"], s.approve(res["token"], "test")["confirm_phrase"])
    assert out["ok"] and not M.decode(s.codeplug(r["id"]))["analog_channels"]


def _plan_file(tmp_path, plan):
    import yaml
    p = tmp_path / "x.plan.yaml"
    p.write_text(yaml.safe_dump(plan))
    return str(p)


def test_mini_changed_since_diff_is_not_written(tmp_path):
    sim = MiniSim()
    s, _ = svc_with(tmp_path, sim)
    s.discover()
    rid = s.read_device("cable:cu.usbserial-TEST")["id"]
    res = s.stage_build(rid, _plan_file(tmp_path, mini_plan()))
    sim.image[0:32] = M.record(fm("HAND", 145.3), "HAND")          # someone edits the radio by hand
    out = s.commit(res["token"], s.approve(res["token"], "t")["confirm_phrase"])
    assert not out["ok"] and out["steps"][-1]["step"] == "unchanged-check"
    assert sim.writes == 0


def test_mini_failed_write_says_restore(tmp_path):
    sim = MiniSim(fail_write_after=1)
    s, _ = svc_with(tmp_path, sim)
    s.discover()
    rid = s.read_device("cable:cu.usbserial-TEST")["id"]
    res = s.stage_build(rid, _plan_file(tmp_path, mini_plan()))
    out = s.commit(res["token"], s.approve(res["token"], "t")["confirm_phrase"])
    assert not out["ok"] and out["steps"][-1]["step"] == "write" and "Restore the backup" in out["steps"][-1]["detail"]


def dm32_plan():
    return {"model": "DM-32",
            "contacts": [{"name": "TG 206", "call_type": "group", "dmr_id": 206},
                         {"name": "TG 2061", "call_type": "group", "dmr_id": 2061}],
            "digital_channels": [dmr("ON0XB DMR", 439.4, 431.8), dmr("ON0XC DMR", 438.2, 430.6, timeslot=2),
                                 dmr("Simplex DMR", 433.45, 433.45)],
            "analog_channels": [fm("S20", 145.5), fm("ON0XA 438.600 MHz", 438.6, "79.7", tx_hz=int(431e6))],
            "other_channels": [{"name": "dPMR 1", "mode": "dpmr", "rx_hz": 446003125, "tx_hz": 446003125},
                               {"name": "ON0XD YSF", "mode": "ysf", "rx_hz": int(439.1e6), "tx_hz": int(431.5e6),
                                "dg_id": 12}],
            "channel_order": ["S20", "ON0XB DMR", "ON0XC DMR", "Simplex DMR", "ON0XA 438.600 MHz", "dPMR 1",
                              "ON0XD YSF"],
            "zones": [{"name": "Mixed", "members": ["analog:S20", "digital:ON0XB DMR", "other:ON0XD YSF"]}],
            "roam_lists": [{"name": "Roam TG206", "members": ["<selected>", "digital:ON0XB DMR",
                                                              "digital:Simplex DMR", "digital:ON0XC DMR"]}],
            "general": {"radio_id": 7654321},
            "settings": [{"key": "Settings/DMR & digital#13", "value": "On"},
                         {"key": "Settings/Keys#18", "value": "Roam now"},
                         {"key": "Settings/Radio#1", "value": "4"}]}


def test_dm32_build_decode_write(tmp_path):
    sim = WavexSim()
    s, _ = svc_with(tmp_path, sim)
    s.discover()
    r = s.read_device("cable:cu.usbserial-TEST")
    assert r["id"] == "serial:dm-32" and r["model"] == "WAVEX DM-32 1.6"
    img, left = s.target(r["id"], dm32_plan())
    assert not left
    d = img.to_dict()
    assert [c["name"] for c in d["analog_channels"]] == ["S20", "ON0XA 438.600"]   # 14 characters, no trailing space
    z = {x["name"]: x["members"] for x in d["zones"]}
    assert z["Roam TG206"] == ["ON0XB DMR", "ON0XC DMR"]                            # simplex is no roam target
    assert z["Mixed"] == ["S20", "ON0XB DMR", "ON0XD YSF"]
    dig = {c["name"]: c for c in d["digital_channels"]}
    assert dig["ON0XC DMR"]["timeslot"] == 2 and dig["ON0XB DMR"]["talkgroup"] == 206
    assert dig["ON0XB DMR"]["tx_contact"] == "TG 206"
    oth = {c["name"]: c for c in d["other_channels"]}
    assert oth["dPMR 1"]["rx_only"] and oth["ON0XD YSF"]["dg_id"] == 12
    assert {c["dmr_id"] for c in d["contacts"]} == {206, 2061}                      # every group contact
    assert d["general"] == {"radio_id": 7654321}
    res = s.stage_build(r["id"], _plan_file(tmp_path, dm32_plan()))
    crc_before = sim.saved[-4:]
    out = s.commit(res["token"], s.approve(res["token"], "t")["confirm_phrase"])
    assert out["ok"], out
    w = next(x for x in out["steps"] if x["step"] == "write")["written"]
    assert w["sectors"][-1] == 0 and sorted(w["settings_bytes"]) == sorted(
        [W.slot("ROAM"), W.slot("SK2"), W.slot("SQ"), W.DMR_ID_AT, W.DMR_ID_AT + 1, W.DMR_ID_AT + 2])
    assert sim.saved[W.slot("SK2")] == 6 and sim.saved[-4:] != crc_before   # committed: the check word moved
    assert struct.unpack_from("<I", sim.saved, W.DMR_ID_AT)[0] == 7654321
    assert not s.plan_diff(r["id"], dm32_plan())


def test_dm32_live_settings_do_not_block_but_a_touched_byte_does(tmp_path):
    sim = WavexSim()
    s, _ = svc_with(tmp_path, sim)
    s.discover()
    rid = s.read_device("cable:cu.usbserial-TEST")["id"]
    res = s.stage_build(rid, _plan_file(tmp_path, dm32_plan()))
    sim.saved[W.slot("MODE")] = 3                                  # live state: the radio keeps it in the same block
    out = s.commit(res["token"], s.approve(res["token"], "t")["confirm_phrase"])
    assert out["ok"], out
    res = s.stage_build(rid, _plan_file(tmp_path, {**dm32_plan(), "settings": [{"key": "Settings/Keys#18",
                                                                                 "value": "Scan"}]}))
    sim.saved[W.slot("SK2")] = 2                                   # the user changed this very setting on the radio
    out = s.commit(res["token"], s.approve(res["token"], "t")["confirm_phrase"])
    assert not out["ok"] and "settings changed" in out["steps"][-1]["detail"]


def test_dm32_refused_sector(tmp_path):
    sim = WavexSim(refuse_sector=3)
    s, _ = svc_with(tmp_path, sim)
    s.discover()
    rid = s.read_device("cable:cu.usbserial-TEST")["id"]
    res = s.stage_build(rid, _plan_file(tmp_path, dm32_plan()))
    out = s.commit(res["token"], s.approve(res["token"], "t")["confirm_phrase"])
    assert not out["ok"] and "sector 3" in out["steps"][-1]["detail"]


def test_swapped_radio_on_the_same_cable(tmp_path):
    s, box = svc_with(tmp_path, WavexSim())
    s.discover()
    assert s.read_device("cable:cu.usbserial-TEST")["id"] == "serial:dm-32"
    res = s.stage_build("serial:dm-32", _plan_file(tmp_path, dm32_plan()))
    box["sim"] = MiniSim()                                         # the Mini goes on the cable
    out = s.commit(res["token"], s.approve(res["token"], "t")["confirm_phrase"])
    assert not out["ok"] and "did not answer" in out["steps"][0]["detail"]
    r = s.read_device("serial:dm-32")                              # read: it is the Mini now
    assert r["id"] == "serial:uv-5r-mini" and s.devices["serial:dm-32"].status == "unavailable"


def test_nothing_on_the_cable(tmp_path):
    sim = MiniSim()
    sim.present = False
    s, _ = svc_with(tmp_path, sim)
    s.discover()
    with pytest.raises(IOError, match="no radio answered"):
        s.read_device("cable:cu.usbserial-TEST")


def test_image_container_round_trip():
    img = RadioImage("wavex-dm32", "WAVEX DM-32 1.6", {"settings": b"\x01" * 10, "channels": b"\x02" * 5})
    back = RadioImage.from_bytes(img.to_bytes())
    assert back.parts == img.parts and back.model == img.model and not diff(img, img)
