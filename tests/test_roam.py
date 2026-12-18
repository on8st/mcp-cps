import struct

from hytera_sdk import entities as E


def roam_record(name="Roam List 1", thr=108, flags=0x12, off=5, interval=15):
    b = bytearray(40)
    E.put_name(b, name)
    b[32], b[36], b[37], b[38] = thr, flags, off, interval
    return bytes(b)


def members_record(ptrs, cap=32):
    dsz = 0x40
    b = bytearray(14 + dsz + 6 * cap)
    struct.pack_into("<HHHII", b, 0, 0, cap, len(ptrs), dsz, 14 + dsz)
    for i, p in enumerate(ptrs):
        struct.pack_into("<H", b, 14 + 2 * i, p)
        struct.pack_into("<HI", b, 14 + dsz + 6 * i, i, 2 * i)
    return bytes(b)


def test_roam_list_decodes_cps_defaults():
    r = E.RoamList.decode(roam_record())
    assert (r.name, r.rssi_threshold_dbm, r.rssi_offset_db, r.interval_s) == ("Roam List 1", -108, 5, 15)
    assert r.active_site_roam and r.roaming_stay and not r.return_to_selected_ch and not r.follow_all_master_site_config


def test_roam_list_round_trip_and_edit():
    raw = roam_record()
    r = E.RoamList.decode(raw)
    assert r.encode() == raw
    r.name, r.rssi_threshold_dbm, r.active_site_roam, r.return_to_selected_ch = "Roam TG206", -105, False, True
    r2 = E.RoamList.decode(r.encode())
    assert (r2.name, r2.rssi_threshold_dbm, r2.active_site_roam, r2.return_to_selected_ch, r2.roaming_stay) == \
        ("Roam TG206", -105, False, True, True)


def test_roam_members_selected_first_then_positions():
    m = E.RoamMembers.decode(members_record([0xFFFF, 1, 5]))
    assert m.members == [None, 0, 4]


def test_cps_default_member_record_size_is_270():
    assert len(members_record([0xFFFF])) == 270


def _digital_with(b56, b58):
    from hytera_sdk.codeplug import Codeplug  # noqa: F401  (keeps import order as in other tests)
    b = bytearray(E.DigitalChannel.SIZE if hasattr(E.DigitalChannel, "SIZE") else 96)
    E.put_name(b, "X")
    b[56], b[58] = b56, b58
    return E.DigitalChannel.decode(bytes(b))


def test_channel_scan_versus_roam_bits():
    # as the CPS saved them (CPS-PC roam check 2026-12-18): QTH scan list, Roam List 2, Auto Start Roam
    assert (_digital_with(1, 0x10).scan_list, _digital_with(1, 0x10).roam_list) == (0, None)
    assert (_digital_with(2, 0x20).scan_list, _digital_with(2, 0x20).roam_list) == (None, 1)
    assert _digital_with(2, 0x24).roam_list == 1
    assert (_digital_with(0, 0).scan_list, _digital_with(0, 0).roam_list) == (None, None)


def test_roam_members_encode_as_the_cps():
    # the CPS's 'Add >> member' x3 on the HM785 (CPS-PC roam check): ffff 0001 0002 0003, n = 4
    raw = members_record([0xFFFF])
    m = E.RoamMembers.decode(raw)
    m.members = [None, 0, 1, 2]
    b = m.encode()
    assert b[:22].hex() == "000020000400400000004e000000ffff010002000300"
    assert E.RoamMembers.decode(b).members == [None, 0, 1, 2]
    m.members = [0, None]
    try:
        m.encode()
        assert False
    except ValueError:
        pass


def test_channel_roam_bits_as_the_cps():
    b = bytearray(96)
    b[56], b[57], b[58] = 1, 0xC0, 0x10           # on a scan list, IP Site Connect off
    r = E.set_channel_roam(bytes(b), 1, auto_start=True)
    assert (r[56], r[57], r[58]) == (2, 0xE0, 0x24)  # Roam List 2, IP Site Connect on, roam + Auto Start Roam
    r = E.set_channel_roam(r, None)
    assert (r[56], r[57], r[58]) == (0, 0xE0, 0x00)
