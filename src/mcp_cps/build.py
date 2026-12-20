# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""mcp-cps build (decisions 0005, 0006): one radio's configuration, merged and checked, before it becomes changes.

base template -> the device's templates (each with its 'extends' chain) -> the device's own overrides.
The result is a plan in profile shape (contacts, digital_channels, analog_channels, zones, scan_lists) plus the
device's general values (radio name, DMR ID) and the settings, each checked against what this model can write
with evidence (hytera_sdk.settings level >= 3). Anything left out is listed in the report with the reason.
A build never talks to a radio; the plan is staged with the MCP tool stage_build (diff, approval, commit).
"""
from __future__ import annotations

import datetime as dt
import re as _re
from functools import lru_cache
from pathlib import Path

import yaml

from .configstore import ConfigError, ConfigStore, short_model

MAX_DEPTH = 8


# ------------------------------------------------------------------ templates
def _merge(base: dict, top: dict) -> dict:
    """top over base: include/exclude lists add up; zones and scan lists replace by name; maps merge by key."""
    out = {k: v for k, v in base.items() if k not in ("extends", "file", "comment")}
    for k in ("include", "exclude"):
        a = (base.get("channels") or {}).get(k) or []
        b = (top.get("channels") or {}).get(k) or []
        out.setdefault("channels", {})[k] = a + b
    for k in ("zones", "scan_lists", "roam_lists"):
        named = {z["name"]: z for z in base.get(k) or []}
        for z in top.get(k) or []:
            named[z["name"]] = z
        out[k] = list(named.values())
    for k in ("own_scan_list", "settings", "common"):
        out[k] = {**(base.get(k) or {}), **(top.get(k) or {})}
    out["contacts"] = list(dict.fromkeys((base.get("contacts") or []) + (top.get("contacts") or [])))
    for k in EXCLUDES:                             # exceptions for one radio (its own layer): they add up
        out[k] = list(dict.fromkeys((base.get(k) or []) + (top.get(k) or [])))
    return out


# What a radio's own layer may leave out of what the wider layers give it (by name): the dashboard's exceptions.
EXCLUDES = ("exclude_zones", "exclude_scan_lists", "exclude_contacts")


def _drop_excluded(tpl: dict, report: dict) -> dict:
    """A zone left out takes its scan and roam list of the same name along; a scan list can be left out alone."""
    xz, xs = set(tpl.get("exclude_zones") or []), set(tpl.get("exclude_scan_lists") or [])
    for z in tpl.get("zones") or []:
        if z["name"] in xz:
            report["left_out"].append({"what": "zone", "name": z["name"], "why": "left out for this radio"})
    for s in tpl.get("scan_lists") or []:
        if s["name"] in xs and s["name"] not in xz:
            report["left_out"].append({"what": "scan list", "name": s["name"], "why": "left out for this radio"})
    tpl["zones"] = [z for z in tpl.get("zones") or [] if z["name"] not in xz]
    tpl["scan_lists"] = [s for s in tpl.get("scan_lists") or [] if s["name"] not in xz | xs]
    tpl["roam_lists"] = [r for r in tpl.get("roam_lists") or [] if r["name"] not in xz]
    return tpl


def resolve(store: ConfigStore, name: str, _seen: tuple = ()) -> dict:
    """A template with its 'extends' chain merged in (base first)."""
    if name in _seen or len(_seen) > MAX_DEPTH:
        raise ConfigError(f"template loop: {' -> '.join(_seen + (name,))}")
    t = store.load("templates", name)
    if not t and name not in store.files("templates"):
        raise ConfigError(f"no template {name!r}")
    parents = t.get("extends") or []
    if isinstance(parents, str):
        parents = [parents]
    acc: dict = {}
    for p in parents:
        acc = _merge(acc, resolve(store, p, _seen + (name,)))
    return _merge(acc, t)


def _match(ch: dict, rule: dict) -> bool:
    """Every key the rule gives must hold (e.g. name + file: that channel from that file only)."""
    tests = []
    if "name" in rule:
        tests.append(ch["name"] == rule["name"])
    if "file" in rule:
        tests.append(ch.get("file") == rule["file"])
    if "tags" in rule:
        tests.append(bool(set(rule["tags"]) & set(ch.get("tags") or [])))
    if "mode" in rule:
        tests.append(ch.get("mode") == rule["mode"])
    for k in ("tx_contact", "timeslot"):          # e.g. roam lists: the same talkgroup on the same slot
        if k in rule:
            tests.append(ch.get(k) == rule[k])
    return bool(tests) and all(tests)


def select_channels(store: ConfigStore, tpl: dict) -> list[dict]:
    rules = tpl.get("channels") or {}
    inc, exc = rules.get("include") or [], rules.get("exclude") or []
    out = []
    for ch in store.channels():
        if any(_match(ch, r) for r in inc) and not any(_match(ch, r) for r in exc):
            out.append(ch)
    return out


# ------------------------------------------------------------------ settings: CPS names, evidence
# A setting is named as on the CPS screen: "<page>/<label>", e.g. "Common/Setting/Language". When a label is not
# unique on its page (or the CPS shows none) the control id follows: "Common/UI Setting/Conventional/Interval
# Time [ms] #1818". The old catalogue key "<page>#<control>" is still accepted. Check boxes take on/off.
_ID = _re.compile(r"^(.*?)\s*#(\d+)$")


HYTERA = ("HP785", "HM785")


def catalog_fields(model: str) -> list:
    """Every catalogue field of one model: the Hytera sweep catalogue, or a serial radio's own (baofeng_sdk)."""
    if model in HYTERA:
        from hytera_sdk import settings as S
        return list(S.fields(model))
    from baofeng_sdk.families import fields
    return fields(model)


def read_setting(cp, f):
    """A field's value in a radio image, whatever the family."""
    if hasattr(f, "part"):
        return f.read(cp)
    from hytera_sdk import settings as S
    return S.read(cp, f)


@lru_cache(maxsize=None)
def _names(model: str) -> tuple[dict, dict]:
    """({cps name: field}, {catalogue key: cps name}) for one model."""
    fs = catalog_fields(model)
    count: dict = {}
    for f in fs:
        if f.label:
            count[(f.page, f.label)] = count.get((f.page, f.label), 0) + 1
    by_name, by_key = {}, {}
    for f in fs:
        if f.label and count[(f.page, f.label)] == 1:
            n = f"{f.page}/{f.label}"
        elif f.label:
            n = f"{f.page}/{f.label} #{f.control}"
        else:
            n = f"{f.page} #{f.control}"
        by_name.setdefault(n, f)
        by_key[f.key] = n
    return by_name, by_key


def find_setting(name: str, model: str):
    """The catalogue field of `model` for a CPS name or an old key; KeyError with candidates when none or several."""
    if model in HYTERA:
        from hytera_sdk import settings as S
        try:
            return S.find(name, model)                   # old form "page#control"
        except KeyError:
            pass
    else:
        hit = [f for f in catalog_fields(model) if f.key == name]
        if hit:
            return hit[0]
    by_name, _ = _names(model)
    if name in by_name:
        return by_name[name]
    m = _ID.match(name)
    if m:                                                # "page/label #id" or "page #id": the id decides
        prefix, cid = m.group(1), int(m.group(2))
        hits = [f for f in by_name.values() if f.control == cid and prefix.startswith(f.page)]
        if len(hits) == 1:
            return hits[0]
    low = name.lower()
    cands = [n for n in by_name if n.lower().startswith(low)]
    if len(cands) == 1:
        return by_name[cands[0]]
    raise KeyError(f"{name!r} on {model}: " + (f"several fields: {', '.join(sorted(cands)[:6])}" if cands
                                                 else "no such setting"))


def cps_name(f) -> str:
    return _names(f.model)[1].get(f.key, f.key)


def to_radio(f, value):
    """A template value as the SDK writes it: on/off/yes/no/true/false for a check box, the CPS text for an enum."""
    if f.encoding == "bit":
        if isinstance(value, bool):
            return value
        v = str(value).strip().lower()
        if v in ("on", "yes", "true", "1", "checked"):
            return True
        if v in ("off", "no", "false", "0", "unchecked"):
            return False
        raise ValueError(f"{cps_name(f)}: a check box takes on or off, not {value!r}")
    return value if isinstance(value, str) else str(value)


def to_template(f, value):
    return ("on" if value else "off") if f.encoding == "bit" and isinstance(value, bool) else value


def setting_levels(name: str) -> dict:
    """{model: level} for one setting name; 0 when the model does not have it."""
    out = {}
    for m in ("HP785", "HM785"):
        try:
            f = find_setting(name, m)
            out[m] = f.level if f.model == m else 0
        except KeyError:
            out[m] = 0
    return out


def setting_label(name: str, model: str = "HP785") -> str:
    try:
        return cps_name(find_setting(name, model))
    except KeyError:
        return name


def canonical(name: str, model: str) -> str:
    """One spelling per field (the CPS name), so that a more specific layer overrides a less specific one even when
    they name the field differently (old key, short prefix). An unknown name stays as written (reported later)."""
    try:
        return cps_name(find_setting(name, model))
    except KeyError:
        return name


def layer_settings(t: dict, model: str, report: dict | None = None, layer: str = "") -> dict:
    """One layer with its concepts (common:) turned into this model's settings and every setting name made
    canonical; its own raw settings win over its concepts. Concepts the model has no field for are 'not applicable'."""
    from . import concepts as C
    conv, skipped = C.to_settings(t.get("common"), model)
    for x in skipped:
        if report is not None:
            row = {"what": "setting", "name": C.CONCEPTS.get(x["concept"], {}).get("en", x["concept"]), "why": x["why"],
                   "layer": layer}
            (report["not_applicable"] if x["why"] == "not applicable" else report["left_out"]).append(row)
    raw = {canonical(k, model): v for k, v in (t.get("settings") or {}).items()}
    out = {k: v for k, v in t.items() if k not in ("common", "settings")}
    out["settings"] = {**conv, **raw}
    return out


# ------------------------------------------------------------------ build
def build(store: ConfigStore, device: str, caps: dict | None = None) -> tuple[dict, dict]:
    """(plan, report) for devices/<device>.yaml. caps = the target radio's Codeplug.capabilities(), when known:
    band and capacities are then checked; without it they are reported as unchecked."""
    dev = store.load("devices", device)
    if not dev:
        raise ConfigError(f"no device file devices/{device}.yaml")
    model = short_model(dev.get("model") or (caps or {}).get("model"))
    if not model:
        raise ConfigError(f"devices/{device}.yaml has no model")
    names = dev.get("templates") or dev.get("profiles") or []
    if isinstance(names, str):
        names = [names]
    report: dict = {"device": device, "model": model, "templates": names, "generated": dt.datetime.now().isoformat(
        timespec="seconds"), "left_out": [], "checked": bool(caps), "not_applicable": []}
    tpl: dict = {}
    layers = (["base"] if "base" in store.files("templates") and "base" not in names else []) + list(names)
    for n in layers:
        tpl = _merge(tpl, layer_settings(resolve(store, n), model, report, n))
    tpl = _merge(tpl, layer_settings({"settings": dev.get("settings") or {}}, model, report, device))
    tpl = _drop_excluded(tpl, report)

    chans = select_channels(store, tpl)
    bands = (caps or {}).get("bands_mhz") or ([caps["band_mhz"]] if (caps or {}).get("band_mhz") else None)
    if bands:
        inb = lambda f: any(lo * 1e6 <= f <= hi * 1e6 for lo, hi in bands)   # noqa: E731
        txt = ", ".join(f"{lo:g}-{hi:g}" for lo, hi in bands)
        keep = []
        for c in chans:
            if inb(c["rx_hz"]) and (c.get("rx_only") or inb(c["tx_hz"])):
                keep.append(c)
            else:
                report["left_out"].append({"what": "channel", "name": c["name"],
                                           "why": f"outside the radio's band{'s' if len(bands) > 1 else ''} {txt} MHz"})
        chans = keep
    modes = set((caps or {}).get("modes") or ("dmr", "fm"))
    dig = [c for c in chans if c["mode"] == "dmr" and "dmr" in modes]
    ana = [c for c in chans if c["mode"] == "fm" and "fm" in modes]
    oth = [c for c in chans if c["mode"] not in ("dmr", "fm") and c["mode"] in modes]
    for c in chans:
        if c["mode"] not in modes:
            report["left_out"].append({"what": "channel", "name": c["name"], "why": f"mode {c['mode']} not on the {model}"})
    for kind, lst in (("digital_channels", dig), ("analog_channels", ana)):
        cap = ((caps or {}).get(kind) or {}).get("capacity")
        if cap is not None and len(lst) > cap:
            for c in lst[cap:]:
                report["left_out"].append({"what": "channel", "name": c["name"], "why": f"{kind} full ({cap})"})
            del lst[cap:]
    ref = {c["name"]: {"dmr": "digital:", "fm": "analog:"}.get(c["mode"], "other:") + c["name"] for c in dig + ana + oth}

    # a radio gets the contacts its channels transmit to, plus the ones a layer lists for every radio; its own layer
    # can leave one of the latter out (never one a channel of it transmits to)
    tx_needed = {c.get("tx_contact") for c in dig if c.get("tx_contact")}
    xc = set(tpl.get("exclude_contacts") or [])
    contacts_needed = tx_needed | (set(tpl.get("contacts") or []) - xc)
    every = (caps or {}).get("contacts") == "all"          # a radio that shows every group's name (WaveX)
    contacts = [{k: v for k, v in c.items() if k != "file"} for c in store.contacts()
                if c["name"] in contacts_needed or (every and c.get("call_type", "group") == "group"
                                                    and c["name"] not in xc)]

    def members(spec) -> list[str]:
        if isinstance(spec, dict):
            return [ref[c["name"]] for c in dig + ana + oth if _match(c, spec)]
        return [ref[m] if m in ref else m for m in spec or [] if m in ref or m == "<selected>"]

    zones = []
    for z in tpl.get("zones") or []:
        m = members(z.get("members"))
        if m:
            zones.append({"name": z["name"], "members": m})
        else:
            report["left_out"].append({"what": "zone", "name": z["name"], "why": "none of its channels is on this radio"})
    zcap = ((caps or {}).get("zones") or {}).get("capacity")
    if zcap is not None and len(zones) > zcap:
        for z in zones[zcap:]:
            report["left_out"].append({"what": "zone", "name": z["name"], "why": f"zones full ({zcap})"})
        zones = zones[:zcap]
    scans = []
    for s in tpl.get("scan_lists") or []:
        m = members(s.get("members"))[:31]
        if m:
            sl = {"name": s["name"], "members": m}
            # priority channels 1 and 2: "<selected>" or a member of the list (the CPS offers only those)
            prio = []
            for p in (s.get("priority") or [])[:2]:
                if p in (None, "", "<selected>"):
                    prio.append(p or None)
                elif ref.get(p) in m:
                    prio.append(ref[p])
                else:
                    prio.append(None)
                    report["left_out"].append({"what": "priority channel", "name": f"{s['name']}: {p}",
                                               "why": "not a channel of this scan list on this radio"})
            if "priority" in s:                        # named (also cleared) in the layer: the radio follows it
                sl["priority"] = prio
            scans.append(sl)
    scap = ((caps or {}).get("scan_lists") or {}).get("capacity")
    if scap is not None and len(scans) > scap:
        for s in scans[scap:]:
            report["left_out"].append({"what": "scan list", "name": s["name"], "why": f"scan lists full ({scap})"})
        scans = scans[:scap]
    own = {k: v for k, v in (tpl.get("own_scan_list") or {}).items() if v in {s["name"] for s in scans}}
    # roam lists: digital channels only, <Selected> first, at most 31 more (record 0x079 holds 32 pointers). A channel
    # carries one scan/roam list, so it joins only the first roam list that selects it, and its roam list replaces its
    # own scan list. Members get IP Site Connect on (the CPS offers a channel to a roam list only with it on) and,
    # unless auto_start_roam is false, Auto Start Roam (V: CPS-PC roam check 2026-12-18).
    roams, in_roam = [], set()
    ROAM_KEYS = ("rssi_threshold_dbm", "rssi_offset_db", "interval_s", "active_site_roam", "return_to_selected_ch",
                 "follow_all_master_site_config", "roaming_stay", "auto_start_roam")
    for r in tpl.get("roam_lists") or []:
        spec = r.get("members")
        if isinstance(spec, dict) and spec.get("file"):
            # match in the member file itself: a channel of the same name from another template (for example
            # ON0XA-1 with a differently named contact) is the same repeater and stays a member
            want = {c["name"] for c in store.channels() if _match(c, spec)}
            spec = [c["name"] for c in dig if c["name"] in want]
        first = [n for n in r.get("first") or [] if f"digital:{n}" in ref.values()]
        if first:                                  # named channels go first, in the order given
            spec = first + [n for n in (spec if isinstance(spec, list) else [c["name"] for c in dig if _match(c, spec)])
                            if n not in first]
        m = [x for x in members(spec) if x.startswith("digital:") and x not in in_roam]
        if len(m) > 31:
            for x in m[31:]:
                report["left_out"].append({"what": "roam list member", "name": f"{r['name']}: {x.split(':', 1)[1]}",
                                           "why": "a roam list holds <Selected> plus 31 channels"})
            m = m[:31]
        if len(m) < 2:
            report["left_out"].append({"what": "roam list", "name": r["name"], "why": "fewer than two channels: nothing to roam to"})
            continue
        in_roam.update(m)
        roams.append({"name": r["name"], **{k: r[k] for k in ROAM_KEYS if k in r}, "members": ["<selected>", *m]})

    def chan(c, keep_mode=False):
        drop = ("file", "tags", "edited", "comment") + (() if keep_mode else ("mode",))
        e = {k: v for k, v in c.items() if k not in drop}   # comment: the owner's note, not a radio field
        if c["name"] in own:
            e["scan_list"] = own[c["name"]]
        return e

    settings, report["settings"] = [], []
    for name, value in (tpl.get("settings") or {}).items():
        try:
            f = find_setting(name, model)
        except KeyError as e:
            report["settings"].append({"key": name, "label": name, "value": value, "level": 0})
            report["left_out"].append({"what": "setting", "name": name, "why": str(e).strip('"')})
            continue
        lv = f.level if f.model == model else 0
        row = {"key": f.key, "label": cps_name(f), "value": value, "level": lv}
        report["settings"].append(row)
        if lv < 3:
            report["left_out"].append({"what": "setting", "name": row["label"],
                                       "why": "not in this model's catalogue" if lv == 0 else
                                       f"level {lv} on {model}: not validated by the CPS yet"})
            continue
        try:
            settings.append({"key": f.key, "value": to_radio(f, value)})
        except ValueError as e:
            report["left_out"].append({"what": "setting", "name": row["label"], "why": str(e)})
    general = {k: dev[k] for k in ("radio_name", "radio_id") if dev.get(k) not in (None, "")}
    plan = {"model": model, "general": general, "contacts": contacts,
            "digital_channels": [chan(c) for c in dig], "analog_channels": [chan(c) for c in ana],
            "zones": zones, "scan_lists": scans, "roam_lists": roams, "settings": settings}
    if oth:
        plan["other_channels"] = [chan(c, keep_mode=True) for c in oth]
    # what this radio's own layer leaves out: a driver that writes by name (Hytera) takes these off the radio
    xz = set(tpl.get("exclude_zones") or [])
    rm = {"zones": sorted(xz), "scan_lists": sorted(xz | set(tpl.get("exclude_scan_lists") or [])),
          "contacts": sorted(xc - tx_needed)}
    rm = {k: v for k, v in rm.items() if v}
    if rm:
        plan["remove"] = rm
    if (caps or {}).get("keep_order"):                 # a radio whose records follow the template order
        keep_names = {c["name"] for c in dig + ana + oth}
        plan["channel_order"] = [c["name"] for c in chans if c["name"] in keep_names]
    if dev.get("layout"):                              # a radio without zones: where each zone's channels go
        plan["layout"] = dev["layout"]
    report["counts"] = {"contacts": len(contacts), "digital_channels": len(dig), "analog_channels": len(ana),
                        "zones": len(zones), "scan_lists": len(scans), "roam_lists": len(roams), "settings": len(settings),
                        "left_out": len(report["left_out"])}
    return plan, report


def report_md(report: dict) -> str:
    c = report["counts"]
    lines = [f"# Build of {report['device']} ({report['model']})", "",
             f"Generated {report['generated']} from templates: {', '.join(report['templates']) or '(none)'}.",
             "" if report["checked"] else "Band and capacities NOT checked: read the radio first (no capabilities known).",
             "", f"- digital channels: {c['digital_channels']}, analog: {c['analog_channels']}, contacts: {c['contacts']}",
             f"- zones: {c['zones']}, scan lists: {c['scan_lists']}, roam lists: {c.get('roam_lists', 0)}, settings: {c['settings']}", ""]
    if report["left_out"]:
        lines += [f"## Left out ({len(report['left_out'])})", ""]
        lines += [f"- {r['what']} {r['name']}: {r['why']}" for r in report["left_out"]]
    lines += ["", "Next: MCP `stage_build <device_id> <plan file>`, check the diff, approve, commit."]
    return "\n".join(lines) + "\n"


def write(store: ConfigStore, device: str, plan: dict, report: dict) -> tuple[Path, Path]:
    d = store.root / "build"
    d.mkdir(exist_ok=True)
    p, r = d / f"{device}.plan.yaml", d / f"{device}.report.md"
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_text("# Generated by mcp-cps build; do not edit (edit channels/, templates/, devices/ and rebuild).\n"
                   + yaml.safe_dump(plan, sort_keys=False, allow_unicode=True), encoding="utf-8")
    tmp.replace(p)
    r.write_text(report_md(report), encoding="utf-8")
    return p, r


def template_from_codeplug(store: ConfigStore, cp, name: str, device: str, source: str = "",
                           with_settings: bool = True) -> dict:
    """A template (and a radio file) that reproduces one radio: its channels, contacts, zones, scan lists and the
    values of every CPS-validated setting. Building `device` against that radio then gives no changes."""
    d = cp.to_dict()
    prof = {k: d.get(k) or [] for k in ("contacts", "digital_channels", "analog_channels", "other_channels", "zones",
                                        "scan_lists")}
    r = store.import_profile(prof, name, header=f"from {source or 'a radio'}")
    model = short_model(cp.model)
    sets = {}
    for f in catalog_fields(model) if with_settings else ():
        if f.model == model and f.writable:
            try:
                sets[cps_name(f)] = to_template(f, read_setting(cp, f))
            except Exception:
                pass
    t = store.load("templates", name)
    if sets:
        t["settings"] = sets
    t["comment"] = (f"original configuration of the {model} ({source or 'radio'}): channels, zones, scan lists, "
                    f"and the {len(sets)} CPS-validated settings with their values")
    store.save("templates", name, t)
    dev = store.load("devices", device)
    dev.update({"model": model, "templates": [name]})
    g = d.get("general") or {}
    for k in ("radio_name", "radio_id"):
        if g.get(k) not in (None, ""):
            dev[k] = g[k]
    store.save("devices", device, dev)
    return {**r, "settings": len(sets), "device": device, "template": name}
