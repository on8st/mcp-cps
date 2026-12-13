# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""mcp-dmr command line.

    mcp-dmr serve                         run the MCP server (stdio)
    mcp-dmr fingerprint FILE              structural fingerprint of a .packed backup or plain image
    mcp-dmr fingerprint --usb             read the connected radio (read-only session) and fingerprint it
    mcp-dmr backup [--out DIR]            read-only backup of the connected radio

The fingerprint is safe to paste into a GitHub issue: structure only, no names, frequencies or IDs.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _load(path: Path):
    from hytera_sdk.codeplug import Codeplug
    raw = path.read_bytes()
    return Codeplug.from_packed(raw) if raw[:1] == b"\x5d" else Codeplug(raw)


def _read_usb():
    from hytera_sdk.codeplug import Codeplug
    from hytera_sdk.session import Session
    from hytera_sdk.transport import UsbTransport, list_usb
    devs = list_usb()
    if not devs:
        sys.exit("no radio found on USB")
    t = UsbTransport(pid=devs[0]["pid"], bus=devs[0]["bus"], address=devs[0]["address"])
    try:
        info, blob = Session(t).read_packed()
    finally:
        t.close()
    return info, blob, Codeplug.from_packed(blob), devs[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mcp-dmr", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve")
    fp = sub.add_parser("fingerprint")
    fp.add_argument("file", nargs="?")
    fp.add_argument("--usb", action="store_true")
    bk = sub.add_parser("backup")
    bk.add_argument("--out", default="backups")
    a = ap.parse_args(argv)
    if a.cmd in (None, "serve"):
        from hytera_mcp.server import main as serve
        serve()
        return 0
    from hytera_sdk.fingerprint import fingerprint
    if a.cmd == "fingerprint":
        if a.usb:
            info, _blob, cp, dev = _read_usb()
            out = fingerprint(cp, info.model, {"vid": f"0x{dev['vid']:04X}", "pid": f"0x{dev['pid']:04X}"})
        elif a.file:
            out = fingerprint(_load(Path(a.file)))
        else:
            ap.error("give a FILE or --usb")
        print(json.dumps(out, indent=1))
        return 0
    if a.cmd == "backup":
        import datetime as dt
        import os
        info, blob, cp, _dev = _read_usb()
        d = Path(a.out)
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        p = d / f"{info.model}-{dt.datetime.now():%Y%m%d-%H%M%S}.packed"
        with open(p, "xb") as f:
            f.write(blob)
        os.chmod(p, 0o600)
        print(f"saved {p} ({len(blob)} bytes). This file contains your serial number and keys: never share it.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
