# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
import asyncio

import pytest

from hytera_sdk import image as I
from hytera_sdk.service import Service
from tests.fixtures import synth
from tests.mocks.fakeradio import FakeRadio


@pytest.fixture
def env(tmp_path):
    radios = {
        "usb:1-1": FakeRadio(I.pack(synth.build("HP785-000G0000-MB00DC-Uv-0-")), "HP785-000G0000-MB00DC-Uv-0-G", b"SN-HP"),
        "udp:10.0.0.5:30001": FakeRadio(I.pack(synth.build("HM785-000G0000-MB00DC-Uv-0-", n_extra=5)), "HM785-000G0000-MB00DC-Uv-0-A", b"SN-HM"),
    }
    by_conn = {("usb", 1, 1): radios["usb:1-1"], ("udp", "10.0.0.5", 30001): radios["udp:10.0.0.5:30001"]}

    def factory(conn):
        key = (conn["kind"], conn.get("bus", conn.get("host")), conn.get("address", conn.get("port")))
        return by_conn[key]

    s = Service(tmp_path, transport_factory=factory)
    s.devices.clear()
    from hytera_sdk.service import Device
    s.devices["usb:1-1"] = Device("usb:1-1", {"kind": "usb", "bus": 1, "address": 1})
    s.add_network_device("10.0.0.5", 30001)
    return s, radios


def test_read_both_devices_and_backups(env):
    s, radios = env
    for d in ("usb:1-1", "udp:10.0.0.5:30001"):
        info = s.read_device(d)
        assert info["status"] == "live" and info["freshness"] == "cached"
    assert len(s.backups()) == 2
    assert s.codeplug("usb:1-1").model.startswith("HP785")
    assert s.codeplug("udp:10.0.0.5:30001").model.startswith("HM785")


def test_stage_approve_commit_full_cycle(env):
    s, radios = env
    s.read_device("usb:1-1")
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "digital_channels", "name": "RPT A TS1",
                                      "fields": {"name": "Renamed", "colour_code": 3}}])
    assert st["writable"] and st["diff"]
    with pytest.raises(ValueError):
        s.commit(st["token"], "WRITE usb:1-1 " + st["token"])  # not approved
    ap = s.approve(st["token"], "test")
    with pytest.raises(ValueError):
        s.commit(st["token"], "yes")
    res = s.commit(st["token"], ap["confirm_phrase"])
    assert res["ok"], res
    assert [x["step"] for x in res["steps"]] == ["backup", "unchanged-check", "rebase", "write", "read-back-verify"]
    names = [c["name"] for c in s.codeplug("usb:1-1").to_dict()["digital_channels"]]
    assert "Renamed" in names
    assert radios["udp:10.0.0.5:30001"].writes == 0  # other device untouched


def test_commit_compares_the_diff_that_was_approved(env, monkeypatch):
    """approve() records full_diff (settings, the radio's own values); the rebase check must compare that same diff,
    or a settings-only change never writes (2026-12-21, HP785 level-4 batch 1 stopped at 'rebase'). The synthetic
    image has no settings records, so a settings entry is simulated on top of full_diff."""
    import hytera_sdk.service as svcmod
    orig = svcmod.full_diff
    monkeypatch.setattr(svcmod, "full_diff", lambda a, b: orig(a, b) + (
        [{"section": "settings", "name": "simulated", "change": "modified"}] if a.to_plain() != b.to_plain() else []))
    s, radios = env
    s.read_device("usb:1-1")
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "contacts", "name": "TG 206", "fields": {"dmr_id": 207}}])
    assert any(d["section"] == "settings" for d in st["diff"])
    ap = s.approve(st["token"], "test")
    res = s.commit(st["token"], ap["confirm_phrase"])
    assert res["ok"], res


def test_commit_stops_if_radio_changed(env):
    s, radios = env
    s.read_device("usb:1-1")
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "contacts", "name": "TG 206", "fields": {"dmr_id": 207}}])
    ap = s.approve(st["token"], "test")
    from hytera_sdk.codeplug import Codeplug
    from hytera_sdk import entities as E
    cp = Codeplug.from_packed(radios["usb:1-1"].packed)  # someone edits the radio meanwhile
    cp.set_contact(1, E.with_changes(cp.contacts()[1], name="Other"))
    radios["usb:1-1"].packed = cp.to_packed()
    res = s.commit(st["token"], ap["confirm_phrase"])
    assert not res["ok"] and res["steps"][-1]["step"] == "unchanged-check"
    assert radios["usb:1-1"].writes == 0


def test_commit_rebases_over_volatile_state(env):
    """The radio rewrites record 0x05D in normal use (E5); commit must keep that and still apply."""
    import struct
    s, radios = env
    s.read_device("usb:1-1")
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "contacts", "name": "TG 206", "fields": {"dmr_id": 207}}])
    ap = s.approve(st["token"], "test")
    from hytera_sdk.codeplug import Codeplug
    cp = Codeplug.from_packed(radios["usb:1-1"].packed)
    r = cp.img.records[0x300]
    s_ = cp.img  # simulate volatile change in a record listed as volatile
    import hytera_sdk.service as svcmod
    svcmod.VOLATILE_RECORDS.add("0x300")
    try:
        s_.buf[r.data_addr + r.mapping(0)[0] * r.element_size] ^= 0xFF
        radios["usb:1-1"].packed = cp.to_packed()
        res = s.commit(st["token"], ap["confirm_phrase"])
        assert res["ok"], res
        after = s.codeplug("usb:1-1")
        assert after.img.buf[r.data_addr + r.mapping(0)[0] * r.element_size] == s_.buf[r.data_addr + r.mapping(0)[0] * r.element_size]
        assert any(c["dmr_id"] == 207 for c in after.to_dict()["contacts"])
    finally:
        svcmod.VOLATILE_RECORDS.discard("0x300")


def test_validation_blocks_approval(env):
    s, _ = env
    s.read_device("usb:1-1")
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "zones", "name": "Home", "fields": {"members": ["digital:RPT A TS1"]}}])
    assert st["writable"]
    from hytera_sdk import entities as E
    tok = st["token"]
    s.staged[tok].codeplug.set_zone(0, members=[E.ChannelRef("digital", 50)])  # corrupt the staged image
    with pytest.raises(ValueError):
        s.approve(tok, "test")


def test_profile_sync_across_models(env):
    s, radios = env
    s.read_device("usb:1-1")
    s.read_device("udp:10.0.0.5:30001")
    # make HP785 differ: new contact + channel using it, and a power setting that must NOT sync
    st = s.stage_changes("usb:1-1", [{"op": "add", "section": "contacts", "fields": {"name": "TG 91", "dmr_id": 91}},
                                     {"op": "add", "section": "digital_channels", "template_index": 0,
                                      "fields": {"name": "WW TG91", "rx_hz": 438100000, "tx_hz": 430500000, "tx_contact": "TG 91"}}])
    s.commit(st["token"], s.approve(st["token"], "test")["confirm_phrase"])
    s.profile_from_device("usb:1-1", "shared", channels=["WW TG91"], contacts=["TG 91"], zones=[])
    comp = s.compliance("udp:10.0.0.5:30001", "shared")
    assert not comp["compliant"]
    st2 = s.stage_profile("udp:10.0.0.5:30001", "shared")
    assert st2["writable"]
    res = s.commit(st2["token"], s.approve(st2["token"], "test")["confirm_phrase"])
    assert res["ok"]
    hm = s.codeplug("udp:10.0.0.5:30001").to_dict()
    ch = next(c for c in hm["digital_channels"] if c["name"] == "WW TG91")
    assert ch["tx_contact"] == "TG 91" and ch["rx_hz"] == 438100000
    assert s.compliance("udp:10.0.0.5:30001", "shared")["compliant"]
    assert hm["model"].startswith("HM785")  # device identity preserved


def test_mcp_tools_registered():
    from hytera_mcp.server import mcp
    tools = {t.name for t in asyncio.run(mcp.list_tools())}
    expected = {"list_devices", "get_device_info", "read_configuration", "get_device_capabilities", "list_channels",
                "list_contacts", "list_zones", "import_codeplug", "export_codeplug", "stage_changes", "validate_changes",
                "preview_diff", "compare_devices", "create_profile", "get_profile", "validate_profile",
                "preview_profile_application", "stage_profile_application", "approve_changes", "commit_changes",
                "verify_configuration", "dashboard_start", "dashboard_status", "dashboard_stop",
                "list_drivers", "describe_radio", "list_quick_texts"}
    assert expected <= tools


def test_restore_writes_backup_verbatim(env):
    s, radios = env
    s.read_device("usb:1-1")
    original = radios["usb:1-1"].packed
    bpath = s.devices["usb:1-1"].last_backup
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "contacts", "name": "TG 206", "fields": {"dmr_id": 207}}])
    s.commit(st["token"], s.approve(st["token"], "t")["confirm_phrase"])
    assert radios["usb:1-1"].packed != original
    r = s.stage_restore("usb:1-1", bpath)
    res = s.commit(r["token"], s.approve(r["token"], "t")["confirm_phrase"])
    assert res["ok"], res
    assert radios["usb:1-1"].packed == original  # byte-identical stream, not re-encoded


def test_yaml_spec_roundtrip_and_stage(env, tmp_path):
    import yaml
    s, _ = env
    s.read_device("usb:1-1")
    out = tmp_path / "cp.yaml"
    s.export_codeplug("usb:1-1", str(out), "yaml")
    spec = yaml.safe_load(out.read_text())
    assert s.stage_spec("usb:1-1", str(out))["diff"] == []  # exporting then importing changes nothing
    spec["contacts"].append({"name": "TG 91", "call_type": "group", "dmr_id": 91})
    spec["zones"].append({"name": "New zone", "members": ["digital:RPT A TS2"]})
    out.write_text(yaml.safe_dump(spec, allow_unicode=True))
    st = s.stage_spec("usb:1-1", str(out))
    changes = {(c["section"], c["change"]) for c in st["diff"]}
    assert ("contacts", "added") in changes and ("zones", "added") in changes
    assert st["writable"]


class _Flaky:
    """Wraps a FakeRadio; raises a timeout on the n-th call of an opcode."""
    def __init__(self, radio, opcode, nth=1):
        self.r, self.op, self.left = radio, opcode, nth

    def describe(self):
        return "flaky"

    def close(self):
        pass

    def xfer(self, frame, timeout=4.0):
        from hytera_sdk.transport import TransportError
        if frame.rcp and frame.rcp.opcode == self.op:
            self.left -= 1
            if self.left == 0:
                raise TransportError("radio did not answer (timeout)")
        return self.r.xfer(frame, timeout)


def test_read_retries_after_timeout(env):
    from hytera_sdk import protocol as P
    s, radios = env
    wrappers = [_Flaky(radios["usb:1-1"], P.ENTER_PROG), radios["usb:1-1"]]
    s._factory = lambda conn: wrappers.pop(0)
    assert s.read_device("usb:1-1")["status"] == "live"
    assert any(j["event"] == "read-retry" for j in s.journal)


def test_partial_write_is_not_retried(env):
    from hytera_sdk import protocol as P
    s, radios = env
    s.read_device("usb:1-1")
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "contacts", "name": "TG 206", "fields": {"dmr_id": 207}}])
    ap = s.approve(st["token"], "t")
    calls = {"n": 0}
    real = radios["usb:1-1"]

    def factory(conn):
        calls["n"] += 1
        return _Flaky(real, P.WRITE, nth=1) if calls["n"] == 2 else real  # 1: backup read, 2: write
    s._factory = factory
    res = s.commit(st["token"], ap["confirm_phrase"])
    assert not res["ok"] and res["steps"][-1]["step"] == "write"
    assert "incomplete codeplug" in res["steps"][-1]["detail"]
    assert calls["n"] == 2  # no second write attempt


def test_write_then_reset_is_success_not_retry(env):
    """HP785 resets right after 'Programming complete' and never answers 0x01C6 (E4)."""
    from hytera_sdk import protocol as P
    s, radios = env
    s.read_device("usb:1-1")
    st = s.stage_changes("usb:1-1", [{"op": "set", "section": "contacts", "name": "TG 206", "fields": {"dmr_id": 207}}])
    ap = s.approve(st["token"], "t")
    real = radios["usb:1-1"]

    class ResetAfterWrite(_Flaky):
        def xfer(self, frame, timeout=4.0):
            from hytera_sdk.transport import TransportError
            if frame.rcp and frame.rcp.opcode == P.LEAVE_PROG and real.mode == P.MODE_WRITE_PACKED:
                real._handle(P.LEAVE_PROG, b"\x00")  # radio commits the image, then resets
                raise TransportError("radio did not answer (timeout)")
            return real.xfer(frame, timeout)
    calls = {"n": 0}

    def factory(conn):
        calls["n"] += 1
        return ResetAfterWrite(real, None) if calls["n"] == 2 else real
    s._factory = factory
    res = s.commit(st["token"], ap["confirm_phrase"])
    assert res["ok"], res
    assert calls["n"] == 3  # backup read, ONE write session, read-back; no second write
    assert any(j["event"] == "write-unconfirmed" for j in s.journal)


def test_default_data_dir(tmp_path, monkeypatch):
    from hytera_sdk.service import default_data_dir
    monkeypatch.delenv("MCP_CPS_DATA", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert default_data_dir() == tmp_path / ".local/share/mcp-cps"
    monkeypatch.setenv("MCP_CPS_DATA", str(tmp_path / "z"))
    assert default_data_dir() == tmp_path / "z"
    monkeypatch.setenv("MCP_CPS_DATA", str(tmp_path / "z"))
    assert default_data_dir() == tmp_path / "z"


def test_server_main_chooses_http_only_when_asked(monkeypatch):
    from hytera_mcp import server
    calls = []
    monkeypatch.setattr(server.mcp, "run", lambda t, **kw: calls.append((t, kw)))
    server.main([])
    server.main(["--http", "--host", "0.0.0.0", "--port", "8790"])
    assert calls == [("stdio", {}), ("streamable-http", {"host": "0.0.0.0", "port": 8790,
                                                                 "stateless_http": True, "json_response": True})]
