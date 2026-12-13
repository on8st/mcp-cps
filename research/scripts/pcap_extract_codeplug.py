#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Rebuild the packed (LZMA) codeplug from a usbmon pcap of a CPS write session.

Input: a pcap with link type 220 (LINKTYPE_USB_LINUX_MMAPPED, 64-byte usbmon header),
such as hytera-arm64-driver/protocol/usb-write.pcap (HP780, H-series).

It collects every HRNP request carrying RCP 0x01C8 (write block), checks the HRNP and
RCP checksums, orders blocks by address, verifies they are contiguous, then decodes the
LZMA stream. Outputs go to the given directory, which must be git-ignored: the plain
image contains a radio's serial number and key tables.

Usage: python3 -I pcap_extract_codeplug.py <pcap> <outdir>
"""
import hashlib
import json
import lzma
import pathlib
import struct
import sys

USBMON_HDR = 64


def hrnp_checksum(frame: bytes) -> int:
    f = bytearray(frame)
    f[10:12] = b"\0\0"
    if len(f) % 2:
        f.append(0)
    s = sum(struct.unpack("<%dH" % (len(f) // 2), f))
    while s > 0xFFFF:
        s = (s >> 16) + (s & 0xFFFF)
    return s ^ 0xFFFF


def rcp_checksum(msg: bytes) -> int:
    # msg = 02 | opcode | len | payload | csum | 03 ; sum over opcode..payload
    return ((~sum(msg[1:-2])) + 0x33) & 0xFF


def packets(pcap: bytes):
    magic, = struct.unpack("<I", pcap[:4])
    assert magic == 0xA1B2C3D4, hex(magic)
    linktype, = struct.unpack("<I", pcap[20:24])
    assert linktype == 220, linktype
    off = 24
    while off + 16 <= len(pcap):
        _, _, incl, _ = struct.unpack("<IIII", pcap[off:off + 16])
        off += 16
        yield pcap[off:off + incl]
        off += incl


def main() -> int:
    pcap_path, outdir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    outdir.mkdir(parents=True, exist_ok=True)
    blocks, opcodes, bad = {}, {}, 0
    for pkt in packets(pcap_path.read_bytes()):
        data = pkt[USBMON_HDR:]
        if len(data) < 12 or data[0] != 0x7E:
            continue
        total, = struct.unpack(">H", data[8:10])
        frame = data[:total]
        if struct.unpack("<H", frame[10:12])[0] != hrnp_checksum(frame):
            bad += 1
            continue
        msg = frame[12:]
        if len(msg) < 7 or msg[0] != 0x02:
            continue
        op, ln = struct.unpack("<HH", msg[1:5])
        opcodes[f"0x{op:04X}"] = opcodes.get(f"0x{op:04X}", 0) + 1
        if msg[-2] != rcp_checksum(msg):
            bad += 1
        if op == 0x01C8:
            p = msg[5:5 + ln]
            assert p[:6] == bytes([0, 0, 0, 1, 0, 0]), p[:6].hex()
            addr, blen = struct.unpack("<IH", p[6:12])
            blocks[addr] = p[12:12 + blen]
    addrs = sorted(blocks)
    packed = b""
    for a in addrs:
        assert a == len(packed), f"gap at 0x{a:X} (have 0x{len(packed):X})"
        packed += blocks[a]
    hdr = dict(props=packed[0], dict_size=struct.unpack("<I", packed[1:5])[0],
               plain_size=struct.unpack("<I", packed[5:9])[0],
               packed_size=struct.unpack("<I", packed[9:13])[0])
    # Rebuild a standard .lzma (13-byte) header: props, dict, u64 size
    std = packed[:5] + struct.pack("<Q", hdr["plain_size"]) + packed[13:]
    plain = lzma.decompress(std, format=lzma.FORMAT_ALONE)
    (outdir / "packed.bin").write_bytes(packed)
    (outdir / "plain.bin").write_bytes(plain)
    report = dict(source=str(pcap_path.name),
                  source_sha256=hashlib.sha256(pcap_path.read_bytes()).hexdigest(),
                  checksum_failures=bad, opcodes=opcodes, write_blocks=len(addrs),
                  packed_len=len(packed), header=hdr, plain_len=len(plain),
                  plain_len_matches_header=len(plain) == hdr["plain_size"],
                  packed_len_matches_header=len(packed) == hdr["packed_size"],
                  packed_sha256=hashlib.sha256(packed).hexdigest(),
                  plain_sha256=hashlib.sha256(plain).hexdigest())
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
