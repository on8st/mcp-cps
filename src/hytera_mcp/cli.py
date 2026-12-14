# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""mcp-dmr command line.

    mcp-dmr serve                         run the MCP server (stdio)
    mcp-dmr drivers                       list supported vendors, families and models
    mcp-dmr support [--format json|md] [--model M]   what works: operations and fields, 4 layers
    mcp-dmr init-config DIR               create a private "my-radios" folder for your own configuration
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
    from mcp_dmr import drivers
    raw = path.read_bytes()
    d = drivers.for_image(raw)
    if d is None:
        sys.exit(f"{path}: not a codeplug format any driver knows ({[x.info.id for x in drivers.drivers()]})")
    return d, d.load_image(raw)


def _read_usb():
    from mcp_dmr import drivers
    devs = drivers.list_usb()
    if not devs:
        sys.exit("no supported radio found on USB (see: mcp-dmr drivers)")
    dev = devs[0]
    d = drivers.get(dev["driver"])
    model, blob, cp = d.read_usb(dev)
    return d, model, blob, cp, dev


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mcp-dmr", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve")
    sub.add_parser("drivers")
    sp = sub.add_parser("support")
    sp.add_argument("--format", choices=["json", "md"], default="json")
    sp.add_argument("--model")
    ic = sub.add_parser("init-config")
    ic.add_argument("dir")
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
    if a.cmd == "drivers":
        from mcp_dmr import drivers
        print(json.dumps(drivers.catalogue(), indent=1))
        return 0
    if a.cmd == "support":
        from mcp_dmr import support
        mx = support.matrix(a.model)
        print(support.to_markdown(mx) if a.format == "md" else json.dumps(mx, indent=1, ensure_ascii=False), end="")
        return 0
    if a.cmd == "init-config":
        from mcp_dmr.userconfig import init_config
        for p in init_config(Path(a.dir)):
            print(f"created {p}")
        print("Private by design: keep this folder out of the mcp-dmr checkout and never make it public.")
        return 0
    if a.cmd == "fingerprint":
        if a.usb:
            d, model, _blob, cp, dev = _read_usb()
            out = d.fingerprint(cp, model, {"vid": f"0x{dev['vid']:04X}", "pid": f"0x{dev['pid']:04X}"})
        elif a.file:
            d, cp = _load(Path(a.file))
            out = d.fingerprint(cp)
        else:
            ap.error("give a FILE or --usb")
        print(json.dumps(out, indent=1))
        return 0
    if a.cmd == "backup":
        import datetime as dt
        import os
        _d, model, blob, _cp, _dev = _read_usb()
        d = Path(a.out)
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        p = d / f"{model}-{dt.datetime.now():%Y%m%d-%H%M%S}.packed"
        with open(p, "xb") as f:
            f.write(blob)
        os.chmod(p, 0o600)
        print(f"saved {p} ({len(blob)} bytes). This file contains your serial number and keys: never share it.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
