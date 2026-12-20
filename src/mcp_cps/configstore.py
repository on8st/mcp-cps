# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The user's private configuration folder ("my-radios", decision 0005/0006), read and edited safely.

Layers: channels/*.yaml and contacts/*.yaml (the channel database), templates/*.yaml, devices/*.yaml.
Every write is validated, written to a temporary file and renamed into place (atomic), and the previous
version is kept under .history/ so a change can be undone. The folder must not be inside an mcp-cps checkout.
Nothing here talks to a radio.
"""
from __future__ import annotations

import copy
import datetime as dt
import os
import re
import shutil
from pathlib import Path

import yaml

_Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)   # the C parser when libyaml is there
_PARSED: dict = {}                                       # path -> ((mtime, size, inode), parsed data)

from .userconfig import _inside_mcp_cps

KINDS = ("channels", "contacts", "templates", "devices")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
CALL_TYPES = ("group", "private", "all-call")     # as hytera_sdk names them
MAX_NAME = 16                                   # the radios' channel and contact name length
TIMESLOTS = (1, 2, "pseudo-trunk")
# channel properties a radio export carries (Codeplug.to_dict); kept as they are, so a template made from a radio
# reproduces it. Device-specific ones (power, rx_group, scan_list) are still left alone when applied (DEVICE_SPECIFIC).
PASS_THROUGH = ("power", "rx_only", "tot_s", "tot_pre_alert_s", "tot_rekey_s", "tot_reset_s", "tx_admit",
                "in_call_tx_admit", "talk_around", "vox", "rx_group", "rssi_threshold_dbm", "repeater",
                "auto_start_scan", "priority_interrupt_encode", "priority_interrupt_decode",
                "emergency_alarm_indication", "emergency_call_indication", "emergency_system",
                "rx_squelch_mode", "monitor_squelch_mode", "carrier_squelch_level")


class ConfigError(ValueError):
    pass


def short_model(model) -> str | None:
    """'HP785-000G0000-MB00DC-Uv-0-' (a radio's full model) -> 'HP785'; other text unchanged."""
    if not model:
        return None
    m = str(model).upper()
    for prefix, short in (("HP785", "HP785"), ("HM785", "HM785"), ("WAVEX DM-32", "DM-32"), ("DM-32", "DM-32"),
                          ("UV-5R MINI", "UV-5R Mini")):
        if m.startswith(prefix):
            return short
    return str(model)


def _now() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")


# A channel's mode is a fact about the repeater; a radio without that mode leaves the channel out at build time.
MODES = ("dmr", "fm", "dstar", "ysf", "dpmr")


def check_channel(ch: dict, contacts: set[str] | None = None) -> dict:
    """A channel as the channel database keeps it: facts only, nothing about a radio. Returns a clean copy."""
    name = str(ch.get("name", "")).strip()
    if not name or len(name) > MAX_NAME:
        raise ConfigError(f"channel name must be 1-{MAX_NAME} characters")
    mode = str(ch.get("mode", "")).lower()
    if mode not in MODES:
        raise ConfigError(f"{name}: mode must be one of {', '.join(MODES)}")
    out: dict = {"name": name, "mode": mode}
    for k in ("rx_hz", "tx_hz"):
        try:
            v = int(ch.get(k))
        except (TypeError, ValueError):
            raise ConfigError(f"{name}: {k} must be a frequency in Hz") from None
        if not 30_000_000 <= v <= 1_000_000_000:
            raise ConfigError(f"{name}: {k} {v} is outside 30-1000 MHz")
        out[k] = v
    if mode == "dmr":
        cc, ts = ch.get("colour_code", 1), ch.get("timeslot", 1)
        try:
            cc = int(cc)
            ts = ts if ts == "pseudo-trunk" else int(ts)
        except (TypeError, ValueError):
            raise ConfigError(f"{name}: colour code must be a number, timeslot 1, 2 or pseudo-trunk") from None
        if not 0 <= cc <= 15 or ts not in TIMESLOTS:
            raise ConfigError(f"{name}: colour code 0-15, timeslot 1, 2 or pseudo-trunk")
        out.update(colour_code=cc, timeslot=ts)
        tc = ch.get("tx_contact")
        if tc:
            if contacts is not None and str(tc) not in contacts:
                raise ConfigError(f"{name}: tx_contact {tc!r} is not in contacts/")
            out["tx_contact"] = str(tc)
    elif mode == "ysf":
        dg = ch.get("dg_id", 0)
        try:
            dg = int(dg)
        except (TypeError, ValueError):
            raise ConfigError(f"{name}: dg_id must be a number 0-99") from None
        if not 0 <= dg <= 99:
            raise ConfigError(f"{name}: dg_id must be 0-99")
        out["dg_id"] = dg
    elif mode == "fm":
        for k in ("rx_tone", "tx_tone"):
            t = ch.get(k)
            if t not in (None, ""):
                out[k] = str(t)
    for k in PASS_THROUGH:
        if k in ch and ch[k] is not None and not isinstance(ch[k], (dict, list)):
            out[k] = ch[k]
    if ch.get("edited"):
        out["edited"] = True
    tags = ch.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    tags = [str(t) for t in tags if str(t).strip()]
    if tags:
        out["tags"] = tags
    return out


def check_contact(c: dict) -> dict:
    name = str(c.get("name", "")).strip()
    if not name or len(name) > MAX_NAME:
        raise ConfigError(f"contact name must be 1-{MAX_NAME} characters")
    ct = str(c.get("call_type", "group")).lower()
    ct = "all-call" if ct in ("all", "all call", "allcall") else ct
    if ct not in CALL_TYPES:
        raise ConfigError(f"{name}: call_type must be one of {', '.join(CALL_TYPES)}")
    try:
        did = int(c.get("dmr_id"))
    except (TypeError, ValueError):
        raise ConfigError(f"{name}: dmr_id must be a number") from None
    if not 1 <= did <= 16_776_415:
        raise ConfigError(f"{name}: dmr_id out of range")
    return {"name": name, "call_type": ct, "dmr_id": did}


class ConfigStore:
    def __init__(self, root: str | Path):
        r = Path(root).expanduser().resolve()
        if not r.is_dir():
            raise ConfigError(f"{r} is not a folder")
        repo = _inside_mcp_cps(r)
        if repo is not None:
            raise ConfigError(f"refused: {r} is inside the mcp-cps checkout {repo}")
        self.root = r

    # ------------------------------------------------------------ files
    def _path(self, kind: str, name: str) -> Path:
        if kind not in KINDS:
            raise ConfigError(f"unknown kind {kind!r}")
        if not NAME_RE.match(name or ""):
            raise ConfigError(f"bad file name {name!r}: letters, digits, - and _ only")
        return self.root / kind / f"{name}.yaml"

    def files(self, kind: str) -> list[str]:
        d = self.root / kind
        return sorted(p.stem for p in d.glob("*.yaml")) if d.is_dir() else []

    def load(self, kind: str, name: str) -> dict:
        p = self._path(kind, name)
        if not p.exists():
            return {}
        st = p.stat()
        key = (st.st_mtime_ns, st.st_size, st.st_ino)
        hit = _PARSED.get(p)
        if hit and hit[0] == key:
            return copy.deepcopy(hit[1])     # parsing is the slow part; callers may change what they get
        data = yaml.load(p.read_text(encoding="utf-8"), Loader=_Loader) or {}
        if not isinstance(data, dict):
            raise ConfigError(f"{kind}/{name}.yaml is not a mapping")
        _PARSED[p] = (key, data)
        return copy.deepcopy(data)

    def save(self, kind: str, name: str, data: dict) -> Path:
        """Atomic write; the previous version goes to .history/<kind>/<name>.<time>.yaml."""
        p = self._path(kind, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            h = self.root / ".history" / kind
            h.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, h / f"{name}.{_now()}.yaml")
        tmp = p.with_name(f".{p.name}.tmp")
        tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        os.replace(tmp, p)
        return p

    def undo(self, kind: str, name: str) -> bool:
        """Put back the newest saved version of one file. False when there is none."""
        p = self._path(kind, name)
        h = self.root / ".history" / kind
        versions = sorted(h.glob(f"{name}.*.yaml")) if h.is_dir() else []
        if not versions:
            return False
        last = versions[-1]
        tmp = p.with_name(f".{p.name}.tmp")
        shutil.copy2(last, tmp)
        os.replace(tmp, p)
        last.unlink()
        return True

    # ------------------------------------------------------------ channel database
    def contacts(self) -> list[dict]:
        out = []
        for f in self.files("contacts"):
            for c in self.load("contacts", f).get("contacts") or []:
                out.append({**c, "file": f})
        return out

    def channels(self) -> list[dict]:
        out = []
        for f in self.files("channels"):
            for c in self.load("channels", f).get("channels") or []:
                out.append({**c, "file": f})
        return out

    def _upsert(self, kind: str, file: str, entry: dict, old_name: str | None) -> None:
        data = self.load(kind, file)
        rows = list(data.get(kind) or [])
        key = old_name or entry["name"]
        names = [r.get("name") for r in rows]
        if entry["name"] != key and entry["name"] in names:
            raise ConfigError(f"{entry['name']!r} already exists in {kind}/{file}.yaml")
        if key in names:
            rows[names.index(key)] = entry
        else:
            if entry["name"] in names:
                raise ConfigError(f"{entry['name']!r} already exists in {kind}/{file}.yaml")
            rows.append(entry)
        data[kind] = rows
        self.save(kind, file, data)

    def _delete(self, kind: str, file: str, name: str) -> None:
        data = self.load(kind, file)
        rows = [r for r in data.get(kind) or [] if r.get("name") != name]
        if len(rows) == len(data.get(kind) or []):
            raise ConfigError(f"{name!r} not found in {kind}/{file}.yaml")
        data[kind] = rows
        self.save(kind, file, data)

    def upsert_channel(self, file: str, ch: dict, old_name: str | None = None) -> dict:
        names = {c["name"] for c in self.contacts()}
        clean = check_channel(ch, names if names else None)
        if self.load("channels", file).get("generated"):
            clean["edited"] = True               # a hand change in an imported file survives the next import
        self._upsert("channels", file, clean, old_name)
        return clean

    def delete_channel(self, file: str, name: str) -> None:
        self._delete("channels", file, name)

    def upsert_contact(self, file: str, c: dict, old_name: str | None = None) -> dict:
        clean = check_contact(c)
        self._upsert("contacts", file, clean, old_name)
        return clean

    def delete_contact(self, file: str, name: str) -> None:
        used = [ch["name"] for ch in self.channels() if ch.get("tx_contact") == name]
        if used:
            raise ConfigError(f"{name!r} is the TX contact of {', '.join(used[:5])}")
        self._delete("contacts", file, name)

    # ------------------------------------------------------------ templates (read here; edited in step 2)
    def templates(self) -> list[dict]:
        return [{**self.load("templates", f), "file": f} for f in self.files("templates")]

    def import_profile(self, profile: dict, name: str, header: str = "") -> dict:
        """A radio-shaped profile (export_codeplug yaml, or the repeater import) split into the 0005 layers:
        channels/<name>.yaml (facts, mode dmr|fm, tags = its zones), contacts/talkgroups.yaml (merged by name),
        templates/<name>.yaml (zones, scan lists and each channel's own scan list, by channel name).
        Re-running replaces channels/<name>.yaml and templates/<name>.yaml; contacts are only added."""
        zones = profile.get("zones") or []
        tags: dict[str, list[str]] = {}
        for z in zones:
            for m in z.get("members") or []:
                tags.setdefault(m.split(":", 1)[-1], []).append(z["name"])
        cons = {c["name"]: c for c in self.contacts()}
        new_cons = [check_contact(c) for c in profile.get("contacts") or [] if c.get("name") not in cons]
        if new_cons:
            data = self.load("contacts", "talkgroups")
            data["contacts"] = list(data.get("contacts") or []) + new_cons
            self.save("contacts", "talkgroups", data)
        names = set(cons) | {c["name"] for c in new_cons}
        chans, own_scan, skipped = [], {}, []
        for kind, mode in (("digital_channels", "dmr"), ("analog_channels", "fm"), ("other_channels", None)):
            for c in profile.get(kind) or []:
                if "rx_hz" not in c:               # a stub: an existing radio channel that only gets a scan list
                    if c.get("scan_list"):
                        own_scan[c["name"]] = c["scan_list"]
                    continue
                try:
                    clean = check_channel({**c, "mode": mode or c.get("mode"), "tags": tags.get(c["name"], [])},
                                          names or None)
                except ConfigError as e:
                    skipped.append(str(e))
                    continue
                chans.append(clean)
                if c.get("scan_list"):
                    own_scan[c["name"]] = c["scan_list"]
        old = [c for c in self.load("channels", name).get("channels") or [] if c.get("edited")]
        if old:                                  # the user's own changes in this file win over the import
            mine = {c["name"]: c for c in old}
            chans = [mine.pop(c["name"], c) for c in chans] + list(mine.values())
        self.save("channels", name, {"generated": header or "import_profile", "channels": chans})
        tpl = {"comment": header or f"made from a profile by import_profile ({name})",
               "channels": {"include": [{"file": name}]},
               "zones": [{"name": z["name"], "members": [m.split(":", 1)[-1] for m in z.get("members") or []]}
                         for z in zones],
               "scan_lists": [{"name": s["name"], "members": [m.split(":", 1)[-1] for m in s.get("members") or []],
                               **({"priority": [p and p.split(":", 1)[-1] for p in s["priority"]]}
                                  if any(s.get("priority") or []) else {})}
                              for s in profile.get("scan_lists") or []],
               "own_scan_list": own_scan,
               "contacts": [c["name"] for c in profile.get("contacts") or [] if c.get("name")]}
        self.save("templates", name, tpl)
        return {"channels": len(chans), "contacts_added": len(new_cons), "zones": len(tpl["zones"]),
                "scan_lists": len(tpl["scan_lists"]), "skipped": skipped}

    # ------------------------------------------------------------ devices (one physical radio each)
    def devices(self) -> list[dict]:
        return [{**self.load("devices", f), "file": f} for f in self.files("devices")]

    def device_for(self, fingerprint: str | None) -> str | None:
        """The devices/ file bound to this radio's fingerprint (service Device.radio_id), or None."""
        if not fingerprint:
            return None
        hits = [d["file"] for d in self.devices() if d.get("fingerprint") == fingerprint]
        return hits[0] if len(hits) == 1 else None

    def bind(self, file: str, fingerprint: str, model: str | None = None) -> None:
        """Record which physical radio a devices/ file is. A fingerprint belongs to one file only."""
        if not fingerprint:
            raise ConfigError("this radio has no fingerprint yet: read it first")
        other = [d["file"] for d in self.devices() if d.get("fingerprint") == fingerprint and d["file"] != file]
        if other:
            raise ConfigError(f"this radio is already bound to devices/{other[0]}.yaml")
        data = self.load("devices", file)
        model = short_model(model)
        if model and data.get("model") and short_model(data["model"]) != model:
            raise ConfigError(f"devices/{file}.yaml is a {data['model']}, this radio is a {model}")
        data["fingerprint"] = fingerprint
        if model and not data.get("model"):
            data["model"] = model
        self.save("devices", file, data)
