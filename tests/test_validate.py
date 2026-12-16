# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Tests for the image-wide and capacity checks added to Codeplug.validate() (0004).

Core rule of the validator (0004): zero false rejects — a valid image must never raise an
error. Each corruption test therefore starts from a clean synthetic image that validates with
no errors, then mutates one field and asserts exactly the expected new error."""
import struct
from pathlib import Path

import pytest

from hytera_sdk import entities as E
from hytera_sdk.codeplug import Codeplug
from tests.fixtures import synth

ROOT = Path(__file__).resolve().parents[1]
LATEST = sorted((ROOT / "research/corpus/data/backups").glob("*/*.packed"))
BACKUPS = sorted((ROOT / "research/corpus/backups").glob("HP785-*/packed.bin"))


# ---------------------------------------------------------------- regression: no false rejects
def test_clean_synth_image_has_no_errors():
    cp = Codeplug(synth.build())
    assert [i for i in cp.validate() if i.severity == "error"] == []


def test_clean_synth_image_has_no_coverage_warning():
    # the new coverage check must stay quiet on a well-formed image
    cp = Codeplug(synth.build())
    assert not any(i.where == "image coverage" for i in cp.validate())


@pytest.mark.skipif(not (LATEST or BACKUPS), reason="no local HP785 image")
def test_real_image_is_not_falsely_rejected():
    src = (LATEST[-1] if LATEST else BACKUPS[0]).read_bytes()
    cp = Codeplug.from_packed(src)
    issues = cp.validate()
    assert [i for i in issues if i.severity == "error"] == [], \
        f"real CPS/radio image rejected by a new check: {[(i.where, i.message) for i in issues if i.severity == 'error']}"
    assert not any(i.where == "image coverage" for i in issues)


# ---------------------------------------------------------------- record integrity (image-wide)
def test_corrupt_in_use_over_capacity_is_an_error():
    cp = Codeplug(synth.build())
    r = cp.img.records[E.DIGITAL_CHANNELS]
    struct.pack_into("<H", cp.img.buf, r.addr + 4, r.capacity + 1)  # in_use > capacity, straight in the buffer
    errs = [i for i in cp.validate() if i.severity == "error" and i.where == "record 0x026"]
    assert any("in_use" in i.message for i in errs)


def test_corrupt_size_mirror_is_an_error():
    cp = Codeplug(synth.build())
    r = cp.img.records[E.CONTACTS]
    struct.pack_into("<I", cp.img.buf, r.addr + 18, r.size + 1)  # size2 field (addr+18) no longer size+22
    errs = [i for i in cp.validate() if i.severity == "error" and i.where == "record 0x2C0"]
    assert any("size mirror" in i.message for i in errs)


# ---------------------------------------------------------------- per-list member capacity
def test_zone_members_over_list_capacity_is_an_error():
    cp = Codeplug(synth.build())
    r = cp.img.records[E.ZONE_LISTS]
    addr = r.slot_addr(r.entry_slot(0))  # zone 0 has 2 members in the fixture
    struct.pack_into("<H", cp.img.buf, addr + 2, 1)  # shrink the list capacity below the member count
    errs = [i for i in cp.validate() if i.severity == "error" and i.where == "zone 1"]
    assert any("capacity is 1" in i.message for i in errs)


def test_scan_members_over_list_capacity_is_an_error():
    cp = Codeplug(synth.build())
    r = cp.img.records[E.SCAN_MEMBERS]
    addr = r.slot_addr(r.entry_slot(0))  # 3 members in the fixture
    struct.pack_into("<H", cp.img.buf, addr + 2, 2)
    errs = [i for i in cp.validate() if i.severity == "error" and i.where == "scan list 1"]
    assert any("capacity is 2" in i.message for i in errs)


# ---------------------------------------------------------------- coverage (warning only)
def test_large_unexplained_gap_warns_but_does_not_error():
    buf = bytearray(synth.build())
    buf.extend(b"\x00" * 8192)  # a big trailing block that belongs to no record
    cp = Codeplug(bytes(buf))
    issues = cp.validate()
    assert any(i.severity == "warning" and i.where == "image coverage" for i in issues)
    assert not any(i.where == "image coverage" and i.severity == "error" for i in issues)


def test_field_ranges_flag_odd_stored_values():
    """Layer 1 (0004): oracle-verified fields with an out-of-range or unknown stored value warn."""
    from hytera_sdk import entities as E
    from tests.fixtures import synth
    cp = Codeplug(synth.build())
    assert cp.validate() == []
    r = cp.img.records[E.DIGITAL_CHANNELS]
    b = bytearray(r.entry(0)); b[45] = 3; b[46] = 11; r.write_entry(0, bytes(b))   # TOT 15 s ok, pre-alert 11 not
    a = cp.img.records[E.ANALOG_CHANNELS]
    c = bytearray(a.entry(0)); c[48] = 9; c[47] = 0x80; c[46] = 0x14; a.write_entry(0, bytes(c))  # squelch 9, DCS 024
    msgs = [i.message for i in cp.validate()]
    assert any("pre-alert 11" in m for m in msgs)
    assert any("rx squelch mode value 9" in m for m in msgs)
    assert any("not a standard DCS code" in m for m in msgs)
    assert not any("TOT 15" in m for m in msgs)


def test_mode2_flags_changes_outside_writable_records():
    """0004 image-wide #3: an edit may only change records the SDK writes."""
    from hytera_sdk import entities as E
    from tests.fixtures import synth
    base = Codeplug(synth.build())
    cp = Codeplug(base.to_plain())
    cp.set_digital_channel(0, E.with_changes(cp.digital_channels()[0], name="Renamed"))
    assert set(cp.touched_records(base)) == {"0x026"} and cp.untouchable_changes(base) == {}
    other = next(r for t, r in cp.img.records.items() if t not in Codeplug.WRITABLE_RECORDS)
    cp.img.buf[other.addr + 22] ^= 0xFF      # simulate an SDK bug touching unmodelled data
    assert cp.untouchable_changes(base) == {f"0x{other.type:03X}": 1}
