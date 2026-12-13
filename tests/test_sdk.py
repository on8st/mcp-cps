# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
import hashlib
import os
from pathlib import Path

import pytest

from hytera_sdk import entities as E
from hytera_sdk import image as I
from hytera_sdk import protocol as P
from hytera_sdk.codeplug import Codeplug, byte_diff, diff
from hytera_sdk.records import Image
from hytera_sdk.session import RadioError, Session, WriteAuthorization
from tests.fixtures import synth
from tests.mocks.fakeradio import FakeRadio

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def plain():
    return synth.build()


# ---------------------------------------------------------------- protocol
def test_connect_frame_matches_cps_capture():
    assert P.connect().pack().hex() == "7e0000fe20100000000c60e5"


def test_read_request_matches_cps_capture():
    assert P.request(P.READ, P.rw_request(1500, 1500)).pack()[:20].hex() == "7e01000020100000001f4da902c7010c00000000"


def test_frame_roundtrip_and_checksum_rejects_corruption():
    f = P.request(P.ENTER_PROG, P.enter_prog(0)).pack()
    assert P.Frame.unpack(f).rcp.opcode == P.ENTER_PROG
    bad = bytearray(f)
    bad[-3] ^= 1
    with pytest.raises(P.FrameError):
        P.Frame.unpack(bytes(bad))


# ---------------------------------------------------------------- image / records
def test_pack_unpack_roundtrip(plain):
    blob = I.pack(plain)
    assert I.PackedHeader.parse(blob).packed_size == len(blob)
    assert I.unpack(blob) == plain


def test_records_found_by_structure(plain):
    img = Image(plain)
    assert {E.DIGITAL_CHANNELS, E.ANALOG_CHANNELS, E.CONTACTS, E.ZONES, E.ZONE_LISTS} <= set(img.records)
    assert img.bytes() == plain


def test_noop_reencode_is_byte_identical(plain):
    cp = Codeplug(plain)
    for i, c in enumerate(cp.digital_channels()):
        cp.set_digital_channel(i, c)
    for i, c in enumerate(cp.analog_channels()):
        cp.set_analog_channel(i, c)
    for i, c in enumerate(cp.contacts()):
        cp.set_contact(i, c)
    for i, (z, cl) in enumerate(cp.zones()):
        cp.set_zone(i, z, cl.members)
    assert cp.to_plain() == plain


# ---------------------------------------------------------------- entities
def test_decode_fields(plain):
    cp = Codeplug(plain)
    d = cp.to_dict()
    a = d["digital_channels"][0]
    assert (a["name"], a["rx_hz"], a["tx_hz"], a["timeslot"], a["colour_code"]) == ("RPT A TS1", 439075000, 431475000, 1, 1)
    assert a["tx_contact"] == "TG 206"  # stored slot 2 holds entry 0
    assert d["digital_channels"][1]["tx_contact"] == "TG 2061"  # slot 0 holds entry 1
    assert d["analog_channels"][0]["tx_tone"] == "131.8"
    assert d["zones"][0] == {"name": "Home", "members": ["analog:Hotspot", "digital:RPT A TS1"]}
    assert d["scan_lists"][0]["members"][0] == "<selected>"
    assert cp.validate() == []


def test_edit_touches_only_intended_bytes(plain):
    cp = Codeplug(plain)
    ch = cp.digital_channels()[0]
    cp.set_digital_channel(0, E.with_changes(ch, name="NEW", colour_code=7))
    bd = byte_diff(plain, cp.to_plain(), cp.img)
    assert set(bd["per_record"]) == {"0x026"}
    assert bd["changed_bytes"] <= 32 + 1
    got = cp.digital_channels()[0]
    assert (got.name, got.colour_code) == ("NEW", 7)
    ch2 = diff(Codeplug(plain), cp)
    assert {c["change"] for c in ch2} >= {"added", "removed"}  # renamed = removed+added by name


def test_add_channel_and_contact(plain):
    cp = Codeplug(plain)
    n = cp.add_contact(0, name="TG 91", dmr_id=91)
    i = cp.add_digital_channel(0, name="New ch", rx_hz=438000000, tx_hz=430400000, tx_contact=n)
    assert cp.to_dict()["digital_channels"][i]["tx_contact"] == "TG 91"
    assert cp.validate() == []
    assert Codeplug(cp.to_plain()).to_dict() == cp.to_dict()


def test_validation_catches_bad_zone_reference(plain):
    cp = Codeplug(plain)
    cp.set_zone(0, members=[E.ChannelRef("digital", 99)])
    assert any(i.severity == "error" for i in cp.validate())


def test_input_validation():
    with pytest.raises(ValueError):
        E.put_name(bytearray(32), "x" * 17)
    with pytest.raises(ValueError):
        E.tone_encode("300.0", 0)


# ---------------------------------------------------------------- session with fake radio
def test_read_via_fake_radio(plain):
    blob = I.pack(plain)
    r = FakeRadio(blob)
    info, got = Session(r).read_packed()
    assert got == blob and info.model.startswith("HP785")
    assert r.mode is None  # left programming mode


def test_write_refused_without_authorization(plain):
    r = FakeRadio(I.pack(plain))
    s = Session(r)
    with pytest.raises(RadioError):
        s._call(P.WRITE, P.rw_request(0, 1, b"\0"))
    with pytest.raises(RadioError):
        s._call(P.ENTER_PROG, P.enter_prog(P.MODE_WRITE_PACKED))


def test_authorized_write_and_misuse(plain):
    r = FakeRadio(I.pack(plain))
    info, cur = Session(r).read_packed()
    cp = Codeplug.from_packed(cur)
    cp.set_contact(0, E.with_changes(cp.contacts()[0], name="Changed"))
    new = cp.to_packed()
    auth = WriteAuthorization(info.serial_hint, hashlib.sha256(new).hexdigest(), hashlib.sha256(cur).hexdigest())
    with pytest.raises(RadioError):
        Session(r).write_packed(new + b"x", auth, info.serial_hint)  # not the authorized image
    auth = WriteAuthorization(info.serial_hint, hashlib.sha256(new).hexdigest(), hashlib.sha256(cur).hexdigest())
    Session(r).write_packed(new, auth, info.serial_hint)
    assert r.packed == new and r.mode is None
    with pytest.raises(RadioError):
        Session(r).write_packed(new, auth, info.serial_hint)  # single use


# ---------------------------------------------------------------- real data (local only)
BACKUPS = sorted((ROOT / "research/corpus/backups").glob("HP785-*/packed.bin"))
LATEST = sorted((ROOT / "research/corpus/data/backups").glob("*/*.packed"))
RADIODATA = ROOT / "research/corpus/cps/setup-3.3.01.008/default data/radiodata.bin"


@pytest.mark.skipif(not BACKUPS, reason="no local HP785 backup")
def test_real_hp785_lossless():
    blob = BACKUPS[0].read_bytes()
    cp = Codeplug.from_packed(blob)
    plain = cp.to_plain()
    for i, c in enumerate(cp.digital_channels()):
        cp.set_digital_channel(i, c)
    for i, c in enumerate(cp.analog_channels()):
        cp.set_analog_channel(i, c)
    for i, c in enumerate(cp.contacts()):
        cp.set_contact(i, c)
    for i, (z, cl) in enumerate(cp.zones()):
        cp.set_zone(i, z, cl.members)
    for g in cp.to_dict()["rx_groups"]:
        from hytera_sdk.service import apply_change
        apply_change(cp, {"op": "set", "section": "rx_groups", "name": g["name"], "fields": {"members": g["members"]}})
    assert cp.to_plain() == plain
    assert I.unpack(I.pack(plain)) == plain
    assert cp.validate() == []


@pytest.mark.skipif(not (BACKUPS and RADIODATA.exists()), reason="no local CPS data")
def test_template_matches_radio_model():
    from hytera_sdk.radiodata import RadioData
    import json
    cp = Codeplug.from_packed(BACKUPS[0].read_bytes())
    full = json.loads((BACKUPS[0].parent / "meta.json").read_text())["model"]  # from RCP 0x0203
    rd = RadioData.load(RADIODATA)
    tpl = rd.plain(full)
    assert I.model(tpl) == cp.model and len(tpl) == len(cp.to_plain())
    t = Codeplug(tpl)
    assert set(t.img.records) == set(cp.img.records)


def test_remove_channel_reindexes_references(plain):
    cp = Codeplug(plain)
    before = cp.to_dict()
    with pytest.raises(ValueError):
        cp.remove_channel("digital", 0)  # member of zone Home and scan list
    cp.remove_channel("digital", 1)  # not in any list; digital 2 moves to index 1
    d = cp.to_dict()
    assert [c["name"] for c in d["digital_channels"]] == ["RPT A TS1", "Simplex D"]
    assert d["zones"] == before["zones"]  # names still resolve to the same channels
    assert cp.validate() == []
    assert Codeplug(cp.to_plain()).to_dict() == d


def test_add_and_remove_zone(plain):
    cp = Codeplug(plain)
    n = cp.add_zone("Trip", [E.ChannelRef("analog", 0), E.ChannelRef("digital", 2)])
    d = cp.to_dict()
    assert d["zones"][n] == {"name": "Trip", "members": ["analog:RPT B", "digital:Simplex D"]}
    cp.remove_zone(0)
    assert [z["name"] for z in cp.to_dict()["zones"]] == ["Car", "Trip"]
    assert cp.validate() == []


def test_remove_contact_in_use_refused(plain):
    cp = Codeplug(plain)
    with pytest.raises(ValueError):
        cp.remove_contact(0)



@pytest.mark.skipif(not LATEST, reason="no local MCP backup")
def test_real_rx_groups_and_name_decode():
    cp = Codeplug.from_packed(LATEST[-1].read_bytes())
    d = cp.to_dict()
    assert d["general"]["radio_name"]
    assert d["rx_groups"] and all(not m.startswith("#slot") for g in d["rx_groups"] for m in g["members"])



@pytest.mark.skipif(not LATEST, reason="no local MCP backup")
def test_real_band_limits_block_out_of_band():
    cp = Codeplug.from_packed(LATEST[-1].read_bytes())
    lo, hi = cp.band_limits()
    assert lo < 439_000_000 < hi
    ch = cp.digital_channels()[0]
    cp.set_digital_channel(0, E.with_changes(ch, tx_hz=hi + 1_000_000))
    assert any(i.severity == "error" and "band" in i.message for i in cp.validate())



@pytest.mark.skipif(not LATEST, reason="no local MCP backup")
def test_real_companions_follow_adds_and_removes():
    cp = Codeplug.from_packed(LATEST[-1].read_bytes())
    assert cp._companion_counts() == []
    n0 = cp.img.records[0x0AD].in_use
    cp.add_digital_channel(0, name="T-D1")
    cp.add_analog_channel(0, name="T-A1")
    assert cp.img.records[0x0AD].in_use == n0 + 2
    z = cp.add_zone("TEST", [E.ChannelRef("digital", 12), E.ChannelRef("analog", 8)])
    assert cp.img.records[0x09E].in_use == cp.img.records[0x024].in_use == cp.img.records[0x0AC].in_use
    assert cp.validate() == []
    cp.remove_zone(z)
    cp.remove_channel("analog", 8)
    cp.remove_channel("digital", 12)
    assert cp._companion_counts() == [] and cp.validate() == []



def test_fingerprint_has_structure_but_no_content(plain):
    import json
    from hytera_sdk.fingerprint import fingerprint
    fp = fingerprint(Codeplug(plain))
    text = json.dumps(fp)
    assert fp["known_entities"]["digital channels"] == "match"
    assert any(r["type"] == "0x026" for r in fp["records"])
    for secret in ("RPT A TS1", "TG 206", "Parrot", "Home", "Hotspot", "439075000", "206,"):
        assert secret not in text


@pytest.mark.skipif(not LATEST, reason="no local MCP backup")
def test_real_fingerprint_is_private():
    import json
    from hytera_sdk.fingerprint import fingerprint
    cp = Codeplug.from_packed(LATEST[-1].read_bytes())
    text = json.dumps(fingerprint(cp, "HP785-000G0000-MB00DC-Uv-0-G"))
    names = [c.name for c in cp.digital_channels() + cp.analog_channels()] + [c.name for c in cp.contacts()]
    assert not any(n and n in text for n in names)
    assert str(cp.radio_id()) not in text and "R26" not in text
