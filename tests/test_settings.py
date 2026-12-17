"""hytera_sdk.settings: the catalogue-driven field layer (read every mapped field, write only clean ones)."""
from __future__ import annotations

import pytest

from hytera_sdk import settings as S
from hytera_sdk.codeplug import Codeplug
from tests.fixtures import synth



@pytest.fixture(autouse=True)
def all_decoded_fields_validated(request, monkeypatch):
    """Most tests exercise the write path: treat every decoded field as CPS-validated (level 3)."""
    if 'no_evidence' in request.keywords:
        return
    monkeypatch.setattr(S, 'validated', lambda: {(f.model, f.key): 3 for f in S._all() if f.decoded})


@pytest.mark.no_evidence
def test_without_evidence_decoded_fields_are_read_only():
    cp = Codeplug(synth.build())
    vox = next(f for f in S.fields() if f.label == "VOX" and f.encoding == "bit")
    assert vox.decoded and vox.level == 2 and not vox.writable
    with pytest.raises(ValueError, match="not validated"):
        S.write(cp, vox, True)

def test_catalogue_loads_and_marks_writable_fields():
    fs = S.fields()
    assert len(fs) > 500
    vox = [f for f in fs if f.record == 0x026 and f.offset == 58 and f.encoding == "bit" and f.mask == 0x40]
    assert vox and vox[0].writable and vox[0].label == "VOX"
    assert all(not f.writable for f in fs if f.status != "clean" or f.encoding in ("multi", "bits", "bit?"))


def test_read_and_write_a_bit_and_an_enum_on_the_digital_channel():
    cp = Codeplug(synth.build())
    vox = next(f for f in S.fields() if f.record == 0x026 and f.offset == 58 and f.mask == 0x40)
    before = cp.img.records[0x026].entry(0)[58]
    S.write(cp, vox, True)
    assert S.read(cp, vox) is True and cp.img.records[0x026].entry(0)[58] == before | 0x40
    assert cp.digital_channels()[0].vox is True                       # the typed SDK sees the same bit
    S.write(cp, vox, False)
    assert S.read(cp, vox) is False
    tx_admit = next(f for f in S.fields() if f.record == 0x026 and f.offset == 44 and f.encoding == "enum")
    S.write(cp, tx_admit, "Color Code Free")
    assert cp.img.records[0x026].entry(0)[44] == 2 and S.read(cp, tx_admit) == "Color Code Free"
    with pytest.raises(ValueError, match="not a value the CPS wrote"):
        S.write(cp, tx_admit, "Sometimes")


def test_read_only_fields_refuse_writes_and_settings_lists_by_page():
    cp = Codeplug(synth.build())
    ro = next(f for f in S.fields() if not f.writable)
    with pytest.raises(ValueError, match="read-only"):
        S.write(cp, ro, True)
    rows = S.settings(cp, "Channel/Digital Channel/*")
    assert rows and all(r["page"].endswith("Channel/Digital Channel/*") for r in rows)
    assert any(r["label"] == "VOX" and isinstance(r["value"], bool) for r in rows)


def test_apply_change_settings_section():
    from hytera_sdk.service import apply_change
    cp = Codeplug(synth.build())
    vox = next(f for f in S.fields() if f.record == 0x026 and f.offset == 58 and f.mask == 0x40)
    apply_change(cp, {"op": "set", "section": "settings", "key": vox.key, "value": True})
    assert S.read(cp, vox) is True


from pathlib import Path

RADIODATA = Path(__file__).resolve().parents[1] / "research/corpus/cps/setup-3.3.01.008/default data/radiodata.bin"


def _template() -> bytes:
    if not RADIODATA.exists():
        pytest.skip("CPS radiodata.bin not present (off-repo)")
    from hytera_sdk.radiodata import RadioData
    return RadioData.load(RADIODATA).plain("HP785-000G0000-MB00DC-Uv-0-G")


def test_every_catalogue_field_reads_on_the_real_hp785_template():
    cp = Codeplug(_template())
    missing = sorted({f.record for f in S.fields()} - set(cp.img.records))
    assert not missing, ["0x%03X" % t for t in missing]
    rows = S.settings(cp)
    assert len(rows) >= 0.9 * len(S.fields())                         # some elements are absent in a template


def test_settings_writes_pass_the_untouchable_check_and_others_do_not():
    plain = _template()
    base, cp = Codeplug(plain), Codeplug(plain)
    f = next(f for f in S.fields() if f.writable and f.encoding == "bit" and f.record not in cp.WRITABLE_RECORDS
             and cp.img.records[f.record].in_use)
    S.write(cp, f, not S.read(cp, f))
    assert cp.untouchable_changes(base) == {}
    writable = {g.record for g in S.fields() if g.writable} | set(cp.WRITABLE_RECORDS)
    blocked = next(t for t, r in cp.img.records.items() if t not in writable and r.in_use)
    r = cp.img.records[blocked]
    b = bytearray(r.entry(0)); b[0] ^= 1; r.write_entry(0, bytes(b))
    assert "0x%03X" % blocked in cp.untouchable_changes(base)


def test_logical_diff_ignores_slot_placement():
    from hytera_sdk.codeplug import logical_diff
    plain = synth.build()
    a, b = Codeplug(plain), Codeplug(plain)
    r = b.img.records[0x026]
    free = r.free_slots()
    if r.in_use and free:                              # move entry 0 to a free slot: bytes differ, content does not
        import struct
        s0 = r.entry_slot(0)
        data = r.entry(0)
        buf = b.img.buf
        buf[r.slot_addr(free[0]):r.slot_addr(free[0]) + r.element_size] = data
        idx, off = struct.unpack_from('<HI', buf, r.map_addr)
        struct.pack_into('<HI', buf, r.map_addr, free[0], off)
        b2 = Codeplug(bytes(buf))
        assert bytes(a.img.buf) != bytes(b2.img.buf)
        assert logical_diff(a, b2) == {}
    c = Codeplug(plain)
    S.write(c, next(f for f in S.fields() if f.record == 0x026 and f.mask == 0x40), True)
    assert logical_diff(a, c) == {"0x026": {"entries": [0]}}


def test_model_selection_hp785_and_hm785_templates():
    if not RADIODATA.exists():
        pytest.skip("CPS radiodata.bin not present (off-repo)")
    from hytera_sdk.radiodata import RadioData
    rd = RadioData.load(RADIODATA)
    hm = Codeplug(rd.plain(rd.models("HM785")[0]))
    assert S.model_of(hm) == "HM785" and S.model_of(Codeplug(_template())) == "HP785"
    rows = S.settings(hm)                    # HM785 falls back on the HP785 catalogue until its own sweep is in
    assert len(rows) > 400


def test_inverted_check_boxes_read_and_write_the_cps_state():
    inv = [f for f in S.fields() if f.encoding == "bit" and f.inverted and f.writable and f.record in Codeplug(synth.build()).img.records]
    if not inv:
        pytest.skip("no inverted bit field in the synth image's records")
    f, cp = inv[0], Codeplug(synth.build())
    S.write(cp, f, True)                           # checked in the CPS = bit clear
    rec, i, data = S._element(cp, f, None)
    assert not data[f.offset] & f.mask and S.read(cp, f) is True
    S.write(cp, f, False)
    rec, i, data = S._element(cp, f, None)
    assert data[f.offset] & f.mask and S.read(cp, f) is False
