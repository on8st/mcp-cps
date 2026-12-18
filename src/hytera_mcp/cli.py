# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""mcp-cps command line.

    mcp-cps serve                         run the MCP server (stdio)
    mcp-cps drivers                       list supported vendors, families and models
    mcp-cps support [--format json|md] [--model M]   what works: operations and fields, 4 layers
    mcp-cps init-config DIR               create a private "my-radios" folder for your own configuration
    mcp-cps repeaters find --near JO20xx [--radius 30] [--modes DMR,FM] [--country BE] [--sources a,b]
                                          live: repeaters around a place
    mcp-cps repeaters import --out FILE [--backup FILE] [--country BE] [--zones regions|rings|locator|single]
                         [--near PLACE] [--rule coverage|border] [--radio portable|mobile]
                                          build a profile: channels + one zone per area (writes no radio)
    mcp-cps repeaters sources [--country C]   the sources and countries known, with their terms
    mcp-cps fingerprint FILE              structural fingerprint of a .packed backup or plain image
    mcp-cps fingerprint --usb             read the connected radio (read-only session) and fingerprint it
    mcp-cps backup [--out DIR]            read-only backup of the connected radio
    mcp-cps template --backup FILE --config DIR --name N --device D   a template that reproduces that radio
    mcp-cps build DEVICE --config DIR [--backup FILE]   merge templates + device into build/DEVICE.plan.yaml
                                          (checked against the backup's band and capacities; writes no radio)

The fingerprint is safe to paste into a GitHub issue: structure only, no names, frequencies or IDs.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _load(path: Path):
    from mcp_cps import drivers
    raw = path.read_bytes()
    d = drivers.for_image(raw)
    if d is None:
        sys.exit(f"{path}: not a codeplug format any driver knows ({[x.info.id for x in drivers.drivers()]})")
    return d, d.load_image(raw)


def _read_usb():
    from mcp_cps import drivers
    devs = drivers.list_usb()
    if not devs:
        sys.exit("no supported radio found on USB (see: mcp-cps drivers)")
    dev = devs[0]
    d = drivers.get(dev["driver"])
    model, blob, cp = d.read_usb(dev)
    return d, model, blob, cp, dev


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mcp-cps", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve")
    sub.add_parser("drivers")
    sp = sub.add_parser("support")
    sp.add_argument("--format", choices=["json", "md"], default="json")
    sp.add_argument("--model")
    ic = sub.add_parser("init-config")
    ic.add_argument("dir")
    rp = sub.add_parser("repeaters")
    rsub = rp.add_subparsers(dest="rcmd", required=True)
    rf = rsub.add_parser("find")
    rf.add_argument("--near", required=True, help="Maidenhead locator or lat,lon")
    rf.add_argument("--radius", type=float, default=30)
    rs = rsub.add_parser("sources")
    ri = rsub.add_parser("import")
    for x in (rf, ri, rs):
        x.add_argument("--country", help="ISO code(s) like BE or BE,NL, or a DMR country code (default BE)")
        x.add_argument("--repeaters-dir", help="your own sources, countries and region files "
                       "(default $MCP_CPS_REPEATERS or <data folder>/repeaters)")
    for x in (rf, ri):
        x.add_argument("--sources", help="source names, comma-separated (default: the country's list, "
                       "plus sources whose key you set, plus your own)")
    for x in (rf,):
        x.add_argument("--modes", default="DMR,FM")
        x.add_argument("--max-age", type=float, default=30, help="drop DMR repeaters not seen for this many days")
        x.add_argument("--radio", choices=["portable", "mobile"], default="portable")
    ri.add_argument("--zones", choices=["regions", "rings", "locator", "single"],
                    help="one zone per region, distance ring, locator square, or one zone "
                         "(default: regions when the country has a region file, else rings with --near, else locator)")
    ri.add_argument("--near", help="your place (locator or lat,lon), for --zones rings")
    ri.add_argument("--out", required=True, help="profile YAML in your own folder (e.g. ~/my-radios/profiles/repeaters-be.yaml)")
    ri.add_argument("--backup", help="your radio's backup: band limits and existing channels are taken into account")
    ri.add_argument("--rule", choices=["coverage", "border"], default="coverage")
    ri.add_argument("--radio", choices=["portable", "mobile"], default="portable")
    ri.add_argument("--margin", type=float, default=0.0, help="km added to each repeater's estimated range")
    ri.add_argument("--border-km", type=float, default=25.0, help="for --rule border")
    ri.add_argument("--modes", default="DMR,FM")
    ri.add_argument("--max-age", type=float, default=30)
    ri.add_argument("--force", action="store_true", help="overwrite --out")
    ri.add_argument("--to-config", metavar="DIR", help="also split the result into your configuration folder "
                    "(channels/<name>.yaml, contacts/talkgroups.yaml, templates/<name>.yaml; decision 0005)")
    tp = sub.add_parser("template")
    tp.add_argument("--backup", required=True, help="a radio backup (.packed) or plain image")
    tp.add_argument("--config", required=True, help="your configuration folder (e.g. ~/my-radios)")
    tp.add_argument("--name", required=True, help="template name, e.g. hp785-original")
    tp.add_argument("--device", required=True, help="radio file to create or update, e.g. hp785")
    bp = sub.add_parser("build")
    bp.add_argument("device", help="a devices/<name>.yaml in your configuration folder")
    bp.add_argument("--config", required=True, help="your configuration folder (e.g. ~/my-radios)")
    bp.add_argument("--backup", help="the radio's backup: its band and capacities are checked")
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
        from mcp_cps import drivers
        print(json.dumps(drivers.catalogue(), indent=1))
        return 0
    if a.cmd == "support":
        from mcp_cps import support
        mx = support.matrix(a.model)
        print(support.to_markdown(mx) if a.format == "md" else json.dumps(mx, indent=1, ensure_ascii=False), end="")
        return 0
    if a.cmd == "init-config":
        from mcp_cps.userconfig import init_config
        for p in init_config(Path(a.dir)):
            print(f"created {p}")
        print("Private by design: keep this folder out of the mcp-cps checkout and never make it public.")
        return 0
    if a.cmd == "repeaters":
        from mcp_cps.repeaters import api
        if a.rcmd == "sources":
            print(json.dumps(api.describe(a.country, a.repeaters_dir), indent=1, ensure_ascii=False))
            return 0
        modes = tuple(m.strip().upper() for m in a.modes.split(","))
        if a.rcmd == "find":
            print(json.dumps(api.find(a.near, a.radius, modes, max_age_days=a.max_age, radio=a.radio, country=a.country,
                                      sources_spec=a.sources, user_dir=a.repeaters_dir), indent=1, ensure_ascii=False))
            return 0
        existing, band, kw = None, None, {}
        if a.backup:
            _d, cp = _load(Path(a.backup))
            existing = cp.to_dict()
            b = cp.band_limits()
            band = (b[0], b[1]) if b else None
            caps = cp.capabilities()
            kw["zones_capacity"] = caps["zones"]["capacity"]
            if "scan_lists" in caps:
                kw["scan_lists_capacity"] = caps["scan_lists"]["capacity"]
        plan = api.plan(modes, a.country, a.sources, a.zones, a.near, a.max_age, user_dir=a.repeaters_dir,
                        existing=existing, band_hz=band, rule=a.rule, radio=a.radio, margin_km=a.margin,
                        border_km=a.border_km, **kw)
        out = api.write_profile(plan, a.out, overwrite=a.force)
        rep = plan["report"]
        if a.to_config:
            from mcp_cps.configstore import ConfigStore
            r = ConfigStore(a.to_config).import_profile(plan["profile"], Path(a.out).stem,
                                                        header=f"repeater import {plan['meta']['generated']}")
            print(json.dumps({"config": r}, ensure_ascii=False), file=sys.stderr)
        print(json.dumps({"profile": str(out), "counts": rep["counts"], "zones": rep["zones"],
                          "errors": rep.get("errors", [])}, indent=1, ensure_ascii=False))
        print("Next: stage_from_file <device> " + str(out) + "  (diff -> approve -> commit)", file=sys.stderr)
        return 0
    if a.cmd == "template":
        from mcp_cps import build as B
        from mcp_cps.configstore import ConfigStore
        cp = _load(Path(a.backup))[1]
        print(json.dumps(B.template_from_codeplug(ConfigStore(a.config), cp, a.name, a.device, Path(a.backup).name), indent=1))
        return 0
    if a.cmd == "build":
        from mcp_cps import build as B
        from mcp_cps.configstore import ConfigStore
        caps = _load(Path(a.backup))[1].capabilities() if a.backup else None
        store = ConfigStore(a.config)
        plan, rep = B.build(store, a.device, caps)
        p, r = B.write(store, a.device, plan, rep)
        print(json.dumps({"plan": str(p), "report": str(r), "counts": rep["counts"]}, indent=1))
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
