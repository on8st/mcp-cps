# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Support matrix: structure, consistency with the code, and the generated docs."""
from dataclasses import fields as dc_fields
from pathlib import Path

import pytest

from hytera_sdk import entities as E
from hytera_sdk.codeplug import Codeplug
from hytera_sdk.service import apply_change
from mcp_cps import support
from mcp_cps.drivers import get
from tests.fixtures import synth

ROOT = Path(__file__).resolve().parents[1]
H = get("hytera-h").support()


def test_matrix_is_well_formed():
    assert support.validate(H) == []
    mx = support.matrix()
    assert [d["driver"] for d in mx["drivers"]] == ["hytera-h", "wavex-dm32", "baofeng-uv17pro"]
    assert all(support.validate(get(d["driver"]).support()) == [] for d in mx["drivers"])
    f = mx["drivers"][0]["shared"]["digital_channels"]["fields"]
    assert f["name"]["per_model"] == {"HP785": "write", "HM785": "read"}  # model level caps the field
    assert f["vox"]["per_model"]["HP785"] == "unverified"
    assert support.matrix("hm785")["drivers"][0]["models"].keys() == {"HM785"}
    assert support.matrix("XYZ")["drivers"] == []


def test_effective_caps():
    assert support.effective("write", "write") == "write"
    assert support.effective("write", "read") == "read"
    assert support.effective("unverified", "read") == "unverified"
    assert support.effective("read", "fingerprint") == "preserved"
    assert support.effective("hidden", "planned") == "hidden"


# matrix field name -> dataclass field(s) of the codec
DIGITAL = {f.name for f in dc_fields(E.DigitalChannel)}
ANALOG = {f.name for f in dc_fields(E.AnalogChannel)} | {"ctcss", "dcs"}   # both live in rx_tone / tx_tone
CONTACT = {f.name for f in dc_fields(E.Contact)}


def _status(layer, sec):
    return {k: v["status"] for k, v in H[layer][sec]["fields"].items()}


@pytest.mark.parametrize("sec,known", [("digital_channels", DIGITAL), ("analog_channels", ANALOG), ("contacts", CONTACT)])
def test_write_and_read_fields_exist_in_the_codec(sec, known):
    for f, st in _status("shared", sec).items():
        if st in ("write", "read"):
            assert f in known, f"{sec}.{f} is {st} in support.yaml but not decoded"


def test_codec_read_only_fields_are_not_write_in_matrix():
    d, a = _status("shared", "digital_channels"), _status("shared", "analog_channels")
    assert all(d[f] != "write" for f in E.DigitalChannel.READ_ONLY)
    assert all(a[f] != "write" for f in E.AnalogChannel.READ_ONLY)


def test_unverified_fields_are_refused():
    cp = Codeplug(synth.build())
    with pytest.raises(ValueError, match="read-only"):  # rx_group index semantics still unverified
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"rx_group": 2}})


def test_scan_list_field_is_writable():
    cp = Codeplug(synth.build())
    # digital: clear then reassign index 0; analog: assign index 0
    apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"scan_list": None}})
    assert cp.digital_channels()[0].scan_list is None
    apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"scan_list": 0}})
    assert cp.digital_channels()[0].scan_list == 0
    apply_change(cp, {"op": "set", "section": "analog_channels", "index": 0, "fields": {"scan_list": 0}})
    assert cp.analog_channels()[0].scan_list == 0
    assert cp.validate() == []


def test_write_fields_really_change_bytes():
    cp = Codeplug(synth.build())
    cases = {"name": "Renamed", "rx_hz": 433_100_000, "tx_hz": 433_100_000, "colour_code": 7,
             "rx_only": True, "power": E.POWER_LOW if cp.digital_channels()[0].power != E.POWER_LOW else E.POWER_HIGH}
    for f, v in cases.items():
        assert _status("shared", "digital_channels")[f] == "write"
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {f: v}})
        assert getattr(cp.digital_channels()[0], f) == v, f


def test_tot_fields_write_the_verified_bytes():
    """oracle v4 (2026-12-15): digital +45 = TOT/5, +46 = pre-alert s; analog +54 = TOT/5."""
    cp = Codeplug(synth.build())
    apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0,
                      "fields": {"tot_s": 65, "tot_pre_alert_s": 3}})
    raw = cp.digital_channels()[0].raw
    assert (raw[45], raw[46]) == (0x0D, 3)
    assert (cp.digital_channels()[0].tot_s, cp.digital_channels()[0].tot_pre_alert_s) == (65, 3)
    apply_change(cp, {"op": "set", "section": "analog_channels", "index": 0, "fields": {"tot_s": 0}})
    assert cp.analog_channels()[0].raw[54] == 0 and cp.analog_channels()[0].tot_s == 0   # infinite
    for bad in ({"tot_s": 17}, {"tot_s": 500}, {"tot_pre_alert_s": 11}):
        with pytest.raises(ValueError):
            apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": bad})
    apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"rssi_threshold_dbm": -100}})
    assert cp.digital_channels()[0].raw[74] == 100                       # -124..-80 dBm (CPS help)
    with pytest.raises(ValueError, match="RSSI"):
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"rssi_threshold_dbm": -70}})


def test_in_call_tx_admit_matches_what_the_cps_writes():
    """pagesweep 1 (2026-12-16): the CPS wrote +65 = 00 / 01 / 03; item #2 (Priority Interrupt) was refused."""
    cp = Codeplug(synth.build())
    for label, byte in (("Color Code Free", 3), ("Always Allow", 0), ("Follow TX Admit", 1)):
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"in_call_tx_admit": label}})
        d = cp.digital_channels()[0]
        assert d.raw[65] == byte and d.in_call_tx_admit == label, label
    with pytest.raises(ValueError, match="not verified"):
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0,
                          "fields": {"in_call_tx_admit": "Priority Interrupt"}})
    raw = bytearray(cp.digital_channels()[0].raw)
    raw[65] = 2
    from hytera_sdk.entities import DigitalChannel
    assert DigitalChannel.decode(bytes(raw)).in_call_tx_admit == "Priority Interrupt"


def test_analog_auto_reset_mode_carrier_independent_is_2():
    """pagesweep-all page 01 (2026-12-16): the CPS wrote +58 = 02 for Carrier Independent."""
    cp = Codeplug(synth.build())
    apply_change(cp, {"op": "set", "section": "analog_channels", "index": 0, "fields": {"auto_reset_mode": "Carrier Independent"}})
    a = cp.analog_channels()[0]
    assert a.raw[58] == 2 and a.auto_reset_mode == "Carrier Independent"


def test_batch2_enum_fields_write_only_verified_values():
    """oracle batch 2: TX admit, squelch modes, carrier level, analog pre-alert; re-key/reset read-only."""
    cp = Codeplug(synth.build())
    apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"tx_admit": "Channel Free"}})
    d = cp.digital_channels()[0]
    assert d.tx_admit == "Channel Free" and d.raw[44] & 0x03 == 1
    a_fields = {"tx_admit": ("Channel Free", 53, 1), "rx_squelch_mode": ("Optional Signaling", 48, 2),
                "monitor_squelch_mode": ("Squelch Off", 49, 2), "carrier_squelch_level": ("Tight", 52, 2)}
    for f, (v, off, byte) in a_fields.items():
        apply_change(cp, {"op": "set", "section": "analog_channels", "index": 0, "fields": {f: v}})
        a = cp.analog_channels()[0]
        assert getattr(a, f) == v and a.raw[off] == byte, f
    apply_change(cp, {"op": "set", "section": "analog_channels", "index": 0, "fields": {"tot_pre_alert_s": 3}})
    assert cp.analog_channels()[0].raw[55] == 3
    apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"tx_admit": "Color Code Free"}})
    assert cp.digital_channels()[0].raw[44] & 0x03 == 2          # verified in batch 3
    with pytest.raises(ValueError, match="not verified"):         # a label the CPS never showed
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"tx_admit": "Sometimes"}})
    # ranges from the CPS help: re-key 0..60, reset 0..255, auto reset / call answer 1..255
    writes = (("digital_channels", "tot_rekey_s", 47, 9), ("digital_channels", "tot_reset_s", 48, 200),
              ("analog_channels", "tot_rekey_s", 56, 60), ("analog_channels", "tot_reset_s", 57, 9),
              ("analog_channels", "auto_reset_time_s", 59, 15), ("analog_channels", "call_answer_time_s", 60, 255))
    for sec, f, off, v in writes:
        apply_change(cp, {"op": "set", "section": sec, "index": 0, "fields": {f: v}})
        ch = (cp.digital_channels() if sec == "digital_channels" else cp.analog_channels())[0]
        assert getattr(ch, f) == v and ch.raw[off] == v, f
    for sec, f, bad in (("digital_channels", "tot_rekey_s", 61), ("analog_channels", "auto_reset_time_s", 0),
                        ("analog_channels", "tot_reset_s", 256)):
        with pytest.raises(ValueError):
            apply_change(cp, {"op": "set", "section": sec, "index": 0, "fields": {f: bad}})
    assert cp.validate() == []


def test_quick_texts_set_existing_only():
    """0x02C: UTF-16 text in a 512-byte element; set works, add is refused until verified."""
    cp = Codeplug(synth.build())
    if not cp.quick_texts():
        pytest.skip("synth image has no quick texts")
    apply_change(cp, {"op": "set", "section": "quick_texts", "index": 0, "fields": {"text": "QRV op ON0XQ"}})
    assert cp.quick_texts()[0] == "QRV op ON0XQ"
    with pytest.raises(ValueError, match="only 'set'"):
        apply_change(cp, {"op": "add", "section": "quick_texts", "fields": {"text": "x"}})
    with pytest.raises(ValueError, match="256"):
        apply_change(cp, {"op": "set", "section": "quick_texts", "index": 0, "fields": {"text": "x" * 257}})


def test_generated_doc_is_current():
    doc = ROOT / "docs" / "support-matrix.md"
    assert doc.read_text(encoding="utf-8") == support.to_markdown(), \
        "regenerate: mcp-cps support --format md > docs/support-matrix.md"


def test_init_config(tmp_path):
    from mcp_cps.userconfig import init_config
    made = init_config(tmp_path / "my-radios")
    assert {p.name for p in made} == {".gitignore", "README.md", "example.yaml"}
    assert "*.packed" in (tmp_path / "my-radios" / ".gitignore").read_text()
    with pytest.raises(SystemExit, match="overwrite"):
        init_config(tmp_path / "my-radios")
    with pytest.raises(SystemExit, match="inside the mcp-cps checkout"):
        init_config(ROOT / "my-radios")


def test_example_profile_is_a_valid_spec(tmp_path):
    import yaml
    from hytera_sdk.service import validate_profile_shape
    from mcp_cps.userconfig import PROFILE
    validate_profile_shape(yaml.safe_load(PROFILE))


def test_set_scan_list_members_and_name():
    from hytera_sdk import entities as E
    cp = Codeplug(synth.build())
    before = cp.scan_lists()[0][1].members
    apply_change(cp, {"op": "set", "section": "scan_lists", "index": 0,
                      "fields": {"name": "QTH2", "members": ["digital:" + cp.digital_channels()[0].name]}})
    s, cl = cp.scan_lists()[0]
    assert s.name == "QTH2"
    # entry 0 of a scan list is always 'Selected' (CPS rule, V); the SDK prepends it
    assert [(m.kind, m.index) for m in cl.members] == [("selected", None), ("digital", 0)]
    assert cp.validate() == []
    # a list whose entry 0 is a real channel is an error (the CPS would drop that channel)
    sm = cp.img.records[E.SCAN_MEMBERS]
    bad = E.ChannelList.decode(sm.entry(0)); bad.members = [E.ChannelRef("digital", 0)]
    sm.write_entry(0, bad.encode())
    assert any("Selected" in i.message and i.severity == "error" for i in cp.validate())


def test_add_and_remove_scan_list():
    cp = Codeplug(synth.build())
    n0 = len(cp.scan_lists())
    dc0 = cp.digital_channels()[0].name
    apply_change(cp, {"op": "add", "section": "scan_lists",
                      "fields": {"name": "Prov1", "members": ["digital:" + dc0]}})
    assert [s.name for s, _ in cp.scan_lists()][-1] == "Prov1"
    assert len(cp.scan_lists()) == n0 + 1
    # point a channel at the new list, then remove the list -> channel is cleared
    new_i = len(cp.scan_lists()) - 1
    apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"scan_list": new_i}})
    assert cp.digital_channels()[0].scan_list == new_i
    apply_change(cp, {"op": "remove", "section": "scan_lists", "name": "Prov1"})
    assert len(cp.scan_lists()) == n0
    assert cp.digital_channels()[0].scan_list is None
    assert cp.validate() == []
