# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The dashboard's application layer (decision 0007): one configuration for every radio, a status per radio,
writing with one deliberate action, undo, and the check for new radios. JSON in, JSON out; the HTTP part is in
dashboard.py, the page in web/.

The configuration stays the user's own folder (decision 0005). The dashboard manages two layers in it:
  templates/alle-radios.yaml   what every radio gets (each radio file lists it first)
  templates/<radio>-eigen.yaml what only that radio gets (the exceptions)
Channels made here live in channels/dashboard.yaml, tagged 'alle-radios' or 'radio-<radio>'. Everything the
folder already holds (other templates, channel files) keeps working and is shown as it is.

Writing (decision 0007): the page asks for a diff (stage); the server answers with the diff and a one-time write
key bound to that radio, the backup the diff was made against and the diff itself. Writing needs that key: the
page sends it after the user held the write button. Approval and commit then run in the service's chain: a fresh
backup, a check that the radio did not change, the write, a read-back that must match. Undo puts back the backup
taken just before the write, the same way. Agents never use this: the MCP rule stays (approve only after the human
approved the diff in the conversation).
"""
from __future__ import annotations

import copy
import datetime as dt
import functools
import hashlib
import json
import threading
import time
from pathlib import Path

from mcp_cps import build as B
from mcp_cps import concepts as C
from mcp_cps.configstore import ConfigError, ConfigStore, short_model

ALL = "alle-radios"
CHAN_FILE = "dashboard"
def _supported() -> tuple[str, ...]:
    """Models a driver writes (level write), plus the HM785 (written from its own catalogue, read-only until checked)."""
    from mcp_cps import drivers
    return tuple(sorted({m.model for d in drivers.drivers() for m in d.info.models if m.level == "write"} | {"HM785"}))


SUPPORTED = _supported()
IDENTITY = {"DM-32": ["radio_id"], "UV-5R Mini": []}     # what a model keeps of its own identity (default: both)
FAMILY = {"HP785": "Hytera", "HM785": "Hytera", "DM-32": "WaveX DM-32", "UV-5R Mini": "UV-5R Mini"}
KEY_PART, SOUND_PARTS = "/Buttons/", ("Volume", "Limiter", "Audio")
# settings by category (design study 2026-12-20): the first rule that matches the CPS page wins; sound by name
CATEGORIES = [("keys", ("/Buttons", "Keys")), ("menu", ("/Menu",)), ("display", ("UI Setting", "Display", "LED")),
              ("gps", ("Accessories", "Microphone", "GPS", "GNSS")), ("emergency", ("Emergency",)),
              ("digital", ("Digital", "Network", "Contact")), ("general", ("Setting", "RTC", "Notice", "Voice Notify",
                                                                           "Telemetry", "Access Manager", "Rent"))]


def category(page: str, name: str) -> str:
    if "/Buttons/" not in page + "/" and any(p in name for p in SOUND_PARTS):
        return "sound"
    for cid, needles in CATEGORIES:
        if any(n in page for n in needles):
            return cid
    return "other"


@functools.lru_cache(maxsize=None)
def setting_links(model: str) -> dict:
    """{cps name: {"master": {...} | None, "also": [...], "unlocks": n}} from src/hytera_sdk/fields_groups.tsv
    (tools/settings_groups.py): the CPS greys a setting out until its master has a value; changing a setting in the
    CPS also rewrites others. Empty for models without that table (the serial radios)."""
    import csv
    p = Path(__file__).resolve().parents[1] / "hytera_sdk" / "fields_groups.tsv"
    out: dict = {}
    if not p.exists():
        return out
    with p.open(encoding="utf-8") as fh:
        for r in csv.DictReader((x for x in fh if not x.startswith("#")), delimiter="\t"):
            if r["model"] != model:
                continue
            e = out.setdefault(r["key"], {"master": None, "also": [], "unlocks": 0})
            if r["kind"] == "master" and e["master"] is None:
                e["master"] = {"key": r["other"], "label": r["other_label"], "page": r["other_page"], "when": r["when"]}
                out.setdefault(r["other"], {"master": None, "also": [], "unlocks": 0})["unlocks"] += 1
            elif r["kind"] == "also" and r["other_label"] not in e["also"]:
                e["also"].append(r["other_label"])
    return out

# what to check when a radio does not answer, per family (shown in the page; owner 2026-12-18)
CONNECT_HELP = {
    "Hytera": ["Radio on, programming cable firmly in (the side connector, screw tight).",
               "Close the Hytera CPS and any browser tab that uses WebUSB on the radio.",
               "macOS: libusb installed (brew install libusb)."],
    "WaveX DM-32": ["Radio on, cable fully in the radio's jack.", "Settings > Scan & more > Cable = PC link.",
                    "One radio on the cable at a time: the DM-32 and the UV-5R Mini share it."],
    "UV-5R Mini": ["Radio on, on its normal screen (not in a menu).",
                   "Both plugs of the cable fully in the side jacks: push until they click.",
                   "One radio on the cable at a time: the DM-32 and the UV-5R Mini share it."],
}


def own_tpl(radio: str) -> str:
    return f"{radio}-eigen"


GROUP_PREFIX, MODEL_PREFIX, FAMILY_PREFIX = "groep-", "model-", "familie-"


def model_tpl(model: str) -> str:
    import re
    return MODEL_PREFIX + re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")


def family_tpl(family: str) -> str:
    import re
    return FAMILY_PREFIX + re.sub(r"[^a-z0-9]+", "-", family.lower()).strip("-")


def group_tpl(name: str) -> str:
    return GROUP_PREFIX + name


def here_tag(radio: str) -> str:
    return f"radio-{radio}"


def _digest(diff: list) -> str:
    return hashlib.sha256(json.dumps(diff, sort_keys=True, default=str).encode()).hexdigest()[:16]


def summarize(diff: list[dict], extra: list[dict] | None = None) -> list[str]:
    """The diff in short sentences: '+3 channels', 'zone Roam TG206 changed', 'P2 Long: Monitor'."""
    by: dict[tuple[str, str], set] = {}
    values = [d for d in diff if d.get("section") in ("settings", "general") and "new" in d]
    if len(values) > 12:
        values = []                          # many: counted below, the full list is in 'Show what changes'
    lines = [f"{d.get('name')}: {d.get('old')} \u2192 {d.get('new')}" for d in values]
    for d in diff:
        if any(d is v for v in values):
            continue
        by.setdefault((d.get("section", "?"), d.get("change", "changed")), set()).add(d.get("name") or "")
    out = []
    for (sec, change), names in sorted(by.items()):
        label = sec.replace("_", " ")
        change = {"add": "added", "delete": "removed", "remove": "removed", "update": "changed", "set": "set"}.get(change, change)
        names = sorted(n for n in names if n)
        if len(names) <= 2 and names:
            out.append(f"{label}: {', '.join(names)} {change}")
        else:
            out.append(f"{len(names) or 1} {label} {change}")
    out += lines
    for s in extra or []:
        out.append(f"{s.get('label') or s.get('key')}: {s.get('value')}")
    return out


class App:
    def __init__(self, svc, cfg: ConfigStore):
        from mcp_cps.radios import Radios
        self.svc, self.cfg = (svc if isinstance(svc, Radios) else Radios(svc)), cfg
        self.pending: dict[str, dict] = {}       # radio -> {"token", "digest", "restore_of"?}
        self.jobs: dict[str, dict] = {}
        self.last_write: dict[str, dict] = {}    # radio -> {"before": backup path, "after_sha": ..., "time": ...}
        self.edits: list[tuple[str, str]] = []   # (kind, file) of the dashboard's own edits, for undo
        self.lock = threading.Lock()
        self._discovered = 0.0
        self._status_cache: dict = {}
        self._load_state()

    # ------------------------------------------------------------ state kept between runs
    def _state_path(self) -> Path:
        return Path(self.svc.data) / "dashboard-state.json"

    def _load_state(self):
        p = self._state_path()
        if p.exists():
            try:
                self.last_write = json.loads(p.read_text()).get("last_write", {})
            except (ValueError, OSError):
                self.last_write = {}

    def _save_state(self):
        p = self._state_path()
        p.write_text(json.dumps({"last_write": self.last_write}, indent=1))
        p.chmod(0o600)

    # ------------------------------------------------------------ layers
    def _devices(self) -> list[dict]:
        """The radios in the folder. The example file the setup writes is not a radio until it is bound to one."""
        return [d for d in self.cfg.devices() if not (d["file"] == "example" and not d.get("fingerprint"))]

    def role(self, tname: str) -> str:
        """What a template line in a radio file is (decision 0008): the settings hierarchy all / group / model / own,
        or content: a repeater list or a set of own channels."""
        if tname == ALL:
            return "all"
        if tname.startswith(GROUP_PREFIX):
            return "group"
        if tname.startswith(FAMILY_PREFIX):
            return "family"
        if tname.startswith(MODEL_PREFIX):
            return "model"
        if tname.endswith("-eigen") and tname[:-6] in self.cfg.files("devices"):
            return "own"
        if tname.startswith("repeaters"):
            return "repeaters"
        return "channels"

    def _ordered(self, radio: str, names: list[str], model: str | None) -> list[str]:
        """alle-radios, its family (when the folder holds more than one model of it), its model, the content lines
        (in their order), its own layer: the more specific a layer, the later it comes, so it wins."""
        groups = [n for n in names if self.role(n) == "group"]
        content = [n for n in names if self.role(n) in ("repeaters", "channels")]
        fam = next((f for f in self.families() if model in f["models"]), None)
        fams = [fam["template"]] if fam else [n for n in names if self.role(n) == "family" and not self._empty(n)]
        mid = [model_tpl(model)] if model else [n for n in names if self.role(n) == "model"][:1]
        return [ALL] + groups + fams + mid + content + [own_tpl(radio)]

    def _empty(self, tname: str) -> bool:
        t = self.cfg.load("templates", tname)
        return not any(t.get(k) for k in ("common", "settings", "channels", "zones", "scan_lists", "roam_lists"))

    def ensure_layers(self) -> None:
        """alle-radios, model-<model> and <radio>-eigen exist, and every radio file lists its layers in order."""
        if ALL not in self.cfg.files("templates"):
            self.cfg.save("templates", ALL, {"comment": "managed by the dashboard: what every radio gets",
                                             "channels": {"include": [{"tags": [ALL]}]}, "zones": [],
                                             "scan_lists": [], "roam_lists": []})
        for d in self._devices():
            f = d["file"]
            if own_tpl(f) not in self.cfg.files("templates"):
                self.cfg.save("templates", own_tpl(f), {"comment": f"managed by the dashboard: only for {f}",
                                                        "channels": {"include": [{"tags": [here_tag(f)]}]},
                                                        "zones": [], "scan_lists": [], "roam_lists": []})
            model = short_model(d.get("model"))
            fam = next((x for x in self.families() if model in x["models"]), None)
            if fam and fam["template"] not in self.cfg.files("templates"):
                self.cfg.save("templates", fam["template"], {
                    "comment": f"managed by the dashboard: every {fam['family']} radio ({', '.join(fam['models'])})",
                    "common": {}, "settings": {}})
            if model and model_tpl(model) not in self.cfg.files("templates"):
                self.cfg.save("templates", model_tpl(model), {"comment": f"managed by the dashboard: every {model}",
                                                             "common": {}, "settings": {}})
            names = list(d.get("templates") or d.get("profiles") or [])
            keep = [n for n in names if not (self.role(n) == "group" and self._empty(n))]   # 0009: no groups
            want = self._ordered(f, keep, model)
            if names != want:
                data = self.cfg.load("devices", f)
                data["templates"] = want
                data.pop("profiles", None)
                self.cfg.save("devices", f, data)

    # ------------------------------------------------------------ radios
    def _bound(self, radio: str):
        """The device this radio file is bound to. The same radio may be remembered on several USB ports (it was
        plugged in elsewhere before): the one that is there now wins, then the one with a codeplug."""
        found = []
        for d in self.svc.devices.values():
            if d.radio_id and self.cfg.device_for(d.radio_id) == radio:
                try:
                    cp = self.svc.codeplug(d.id)
                except Exception:
                    cp = None
                found.append((d.status == "unavailable", cp is None, d, cp))
        if not found:
            return None, None
        found.sort(key=lambda x: (x[0], x[1]))
        return found[0][2], found[0][3]

    def _build(self, radio: str, cp=None):
        return B.build(self.cfg, radio, cp.capabilities() if cp is not None else None)

    def radio_status(self, radio: str) -> dict:
        """What the page shows for one radio. Building and comparing takes a second on a full codeplug, so the
        answer is kept until the folder, a radio (connected, read, backup) or the last write changes."""
        key = (radio, self.folder_version(), json.dumps(self.last_write.get(radio), sort_keys=True), tuple(sorted(
            (d.id, d.status, d.last_read, d.last_backup, d.radio_id, d.model) for d in self.svc.devices.values())))
        hit = self._status_cache.get(radio)
        if hit and hit[0] == key:
            return copy.deepcopy(hit[1])
        out = self._radio_status(radio)
        self._status_cache[radio] = (key, out)
        return copy.deepcopy(out)

    def _radio_status(self, radio: str) -> dict:
        d = self.cfg.load("devices", radio)
        dev, cp = self._bound(radio)
        out = {"radio": radio, "model": short_model(d.get("model")), "connected": bool(dev and dev.status != "unavailable"),
               "device_id": dev.id if dev else None, "read": cp is not None, "fixes": []}
        if out["model"] not in SUPPORTED:
            out.update(status="read-only", why=f"{out['model']}: no driver in mcp-cps yet")
            return out
        if not out["connected"]:
            out.update(status="offline", why="not connected")
            out["fixes"].append({"kind": "help", "family": FAMILY.get(out["model"], "Hytera")})
            cable = self._free_cable()
            if cable and self.svc.family(cable) == "serial" and FAMILY.get(out["model"]) != "Hytera":
                out["fixes"].append({"kind": "read", "device_id": cable})
            return out
        if cp is None:
            out.update(status="not-read", why="connected, not read yet")
            out["fixes"].append({"kind": "read", "device_id": dev.id})
            return out
        if d.get("firmware") and dev.model and d["firmware"] != dev.model:
            out.update(status="firmware-changed", why=f"firmware {d['firmware']} -> {dev.model}: writing is closed "
                       "until the layout is checked", writable=False)
            out["fixes"].append({"kind": "accept-firmware", "radio": radio})
            return out
        caps = cp.capabilities()
        out["bands_mhz"] = caps.get("bands_mhz") or ([caps["band_mhz"]] if caps.get("band_mhz") else None)
        out["band_mhz"] = caps.get("band_mhz") or (out["bands_mhz"][0] if out["bands_mhz"] else None)
        out["modes"] = list(caps.get("modes") or ("dmr", "fm"))
        if self.svc.family(dev.id) == "serial":
            out["fixes"].append({"kind": "read", "device_id": dev.id, "again": True})
        try:
            plan, rep = self._build(radio, cp)
            changes = self.svc.plan_diff(dev.id, plan)
        except Exception as e:
            out.update(status="error", why=str(e))
            return out
        lw = self.last_write.get(radio)
        outside = False
        if lw and lw.get("after"):
            try:
                outside = self.svc.changed_since(dev.id, lw["after"])
            except Exception:
                outside = False
        n = len({(c["section"], c.get("name")) for c in changes})
        if outside:
            out.update(status="changed-outside", why="the radio was changed outside the dashboard")
        else:
            out.update(status="up-to-date" if n == 0 else "changes", why="")
        out.update(changes=n, left_out=rep["left_out"], undo=bool(lw and lw.get("before")),
                   summary=summarize(changes),
                   not_applied=[{"what": "priority channel", "name": s["name"],
                                 "why": "kept in your configuration; this radio's driver does not write it yet"}
                                for s in plan.get("scan_lists") or [] if any(s.get("priority") or [])])
        return out

    def new_radios(self) -> list[dict]:
        """Connected radios no radio file is bound to, with what the dashboard can do with them."""
        out = []
        for dev in self.svc.devices.values():
            if dev.connection.get("kind") == "file" or dev.status == "unavailable" or (
                    dev.radio_id and self.cfg.device_for(dev.radio_id)):
                continue
            if dev.connection.get("kind") == "cable":
                if dev.connection.get("claimed"):
                    continue                   # a known radio is on this cable: its card offers Read
                out.append({"device_id": dev.id, "model": None, "read": False, "verdict": "unread", "next": "read",
                            "cable": dev.connection.get("port", "").rsplit("/", 1)[-1]})
                continue
            row = {"device_id": dev.id, "model": dev.model, "read": dev.last_read is not None}
            if dev.last_read is None:
                row.update(verdict="unread", next="read")
            else:
                m = short_model(dev.model)
                try:
                    cp = self.svc.codeplug(dev.id)
                    errors = [i for i in cp.validate() if i.severity == "error"]
                except Exception as e:
                    cp, errors = None, [str(e)]
                if m in SUPPORTED and not errors:
                    row.update(verdict="known", next="adopt")
                elif m in SUPPORTED or str(dev.model or "").startswith(("HP", "HM", "PD", "MD")):
                    row.update(verdict="related", next="fingerprint",
                               why="same family, the layout differs: read-only until checked")
                else:
                    row.update(verdict="unknown", next="fingerprint")
            out.append(row)
        return out

    def _free_cable(self) -> str | None:
        """A serial cable that is plugged in (to read whatever radio is on it now)."""
        for d in self.svc.devices.values():
            if d.connection.get("kind") in ("cable", "serial") and d.status != "unavailable":
                return d.id
        return None

    # ------------------------------------------------------------ what changed (the page polls this)
    def folder_version(self) -> str:
        """Changes when any file in the configuration folder changes, whoever changed it (page, agent, editor).
        build/ (plans this page writes itself) and hidden folders (.history) do not count."""
        h = hashlib.sha256()
        root = self.cfg.root
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root)
            if p.is_file() and rel.parts[0] != "build" and not any(part.startswith(".") for part in rel.parts):
                st = p.stat()
                h.update(f"{rel}|{st.st_mtime_ns}|{st.st_size}\n".encode())
        return h.hexdigest()[:16]

    def version(self) -> dict:
        """A short hash of everything the page shows: the folder, the radios (connected, read, backups), the last
        writes and running jobs. Cheap: no radio is talked to. USB is enumerated at most every 5 s."""
        if time.time() - self._discovered > 5:
            self._discovered = time.time()
            self.svc.discover()
        h = hashlib.sha256(self.folder_version().encode())
        for d in sorted(self.svc.devices.values(), key=lambda d: d.id):
            h.update(f"{d.id}|{d.status}|{d.last_read}|{d.last_backup}|{d.radio_id}|{d.model}\n".encode())
        h.update(json.dumps(self.last_write, sort_keys=True).encode())
        h.update(json.dumps(sorted((j["id"], j["state"]) for j in self.jobs.values())).encode())
        return {"version": h.hexdigest()[:16], "edits": len(self.edits)}

    def state(self) -> dict:
        self.svc.discover()
        self._discovered = time.time()
        self.ensure_layers()
        return {"radios": [self.radio_status(d["file"]) for d in self._devices()],
                "new_radios": self.new_radios(), "help": CONNECT_HELP, "folder": self.cfg.root.name,
                "can_undo_edit": bool(self.edits), "job": self.current_job()}

    def current_job(self) -> dict | None:
        """The running write, or one that ended in the last 60 s (a reopened page picks it up)."""
        recent = [j for j in self.jobs.values() if j["state"] == "running" or time.time() - j.get("ended", 0) < 60]
        return self.job(max(recent, key=lambda j: j["started"])["id"]) if recent else None

    # ------------------------------------------------------------ one radio, as cards
    def radio(self, radio: str) -> dict:
        dev, cp = self._bound(radio)
        plan, rep = self._build(radio, cp)
        model = rep["model"]
        everywhere = self._channel_scope()
        chans = []
        for c in self.cfg.channels():
            scope = everywhere.get((c.get("file"), c["name"]), [])
            if radio not in scope and not (c.get("file") == CHAN_FILE and here_tag(radio) in (c.get("tags") or [])):
                continue
            tags = c.get("tags") or []
            chans.append({**c, "scope": "here" if here_tag(radio) in tags else
                          "all" if ALL in tags or len(scope) == len(self._devices()) else "via-template",
                          "editable_scope": c.get("file") == CHAN_FILE})
        on = {x["name"] for x in plan.get("digital_channels", []) + plan.get("analog_channels", [])
              + plan.get("other_channels", [])}
        left = {r["name"]: r["why"] for r in rep["left_out"] if r["what"] == "channel"}
        for c in chans:
            c["on_radio"] = c["name"] in on
            c["note"] = left.get(c["name"])
        scans = {s["name"] for s in plan.get("scan_lists", [])}
        roams = {r["name"] for r in plan.get("roam_lists", [])}
        zones = [{"name": z["name"], "members": [m.split(":", 1)[-1] for m in z["members"]],
                  "scan": z["name"] in scans, "roam": z["name"] in roams, "where": self._zone_where(z["name"], radio)}
                 for z in plan.get("zones", [])]
        keys, sound, more = [], [], []
        own = self.cfg.load("devices", radio).get("settings") or {}
        for s in rep["settings"]:
            label = str(s.get("label") or s["key"])
            page, _, name = label.rpartition("/")
            row = {**s, "options": self._options(s["key"], model), "group": page, "name": name.split(" #")[0],
                   "here": label in own, "writable": s.get("level", 0) >= 3}
            (keys if KEY_PART in label else sound if any(p in label for p in SOUND_PARTS) else more).append(row)
        used: dict[str, int] = {}
        for c in self.cfg.channels():
            if c.get("tx_contact"):
                used[c["tx_contact"]] = used.get(c["tx_contact"], 0) + 1
        contacts = [{**c, "used": used.get(c["name"], 0)} for c in self.cfg.contacts()]
        return {"radio": radio, "model": model, "channels": chans, "zones": zones, "keys": keys, "sound": sound,
                "more": more, "left_out": rep["left_out"], "contacts": contacts, "status": self.radio_status(radio)}

    def _options(self, key: str, model: str) -> list[str]:
        try:
            f = B.find_setting(key, model)
        except KeyError:
            return []
        return ["on", "off"] if f.encoding == "bit" else list(f.table or {})

    def _channel_scope(self) -> dict[tuple, list[str]]:
        """(file, channel name) -> the radios whose build selects it (ignoring band and capacity). Two radios may
        each have a channel of the same name in their own file: those are two channels."""
        out: dict[str, list[str]] = {}
        for d in self._devices():
            try:
                tpl = {}
                for n in d.get("templates") or []:
                    tpl = B._merge(tpl, B.resolve(self.cfg, n))
                for c in B.select_channels(self.cfg, tpl):
                    out.setdefault((c.get("file"), c["name"]), []).append(d["file"])
            except ConfigError:
                continue
        return out

    def _zone_where(self, zone: str, radio: str) -> str:
        """'all', 'here', or the name of the other template of this radio that holds the zone (last one wins)."""
        names = self.cfg.load("devices", radio).get("templates") or []
        for tname in reversed(names):
            if any(z["name"] == zone for z in self.cfg.load("templates", tname).get("zones") or []):
                return "all" if tname == ALL else "here" if tname == own_tpl(radio) else tname
        return "all"

    def _zone_tpl(self, radio: str, scope: str) -> str:
        if scope == "all":
            return ALL
        if scope == "here":
            return own_tpl(radio)
        if scope not in (self.cfg.load("devices", radio).get("templates") or []):
            raise ConfigError(f"{scope!r} is not a template of {radio}")
        return scope

    # ------------------------------------------------------------ edits (the user's folder only)
    def _edited(self, kind: str, file: str):
        self.edits.append((kind, file))
        self.pending.clear()                       # every diff is stale now

    def save_channel(self, radio: str, ch: dict, scope: str = "all", old_name: str | None = None,
                     file: str | None = None) -> dict:
        file = file or CHAN_FILE
        tags = [t for t in (ch.get("tags") or []) if t != ALL and not str(t).startswith("radio-")]
        if file == CHAN_FILE:
            tags.append(ALL if scope == "all" else here_tag(radio))
        clean = self.cfg.upsert_channel(file, {**ch, "tags": tags}, old_name)
        self._edited("channels", file)
        return clean

    def delete_channel(self, name: str, file: str) -> None:
        self.cfg.delete_channel(file, name)
        self._edited("channels", file)

    def save_zone(self, radio: str, zone: dict, scope: str = "all", old_name: str | None = None) -> dict:
        """A zone of channel names; scan: a scan list with the same members; roam: roam over this zone."""
        name = zone["name"].strip()
        if not name or len(name) > 16:
            raise ConfigError("a zone name has 1 to 16 characters")
        tname = self._zone_tpl(radio, scope)
        t = self.cfg.load("templates", tname)
        for other in (ALL, own_tpl(radio)):             # moving between scopes: take it out of the other one
            if other != tname:
                o = self.cfg.load("templates", other)
                if any(z["name"] in (name, old_name) for z in o.get("zones") or []):
                    for k in ("zones", "scan_lists", "roam_lists"):
                        o[k] = [z for z in o.get(k) or [] if z["name"] not in (name, old_name)]
                    self.cfg.save("templates", other, o)
        return {**self._write_zone(tname, t, zone, name, old_name), "scope": scope}

    def _write_zone(self, tname: str, t: dict, zone: dict, name: str, old_name: str | None) -> dict:
        members = [m for m in zone.get("members") or [] if m]
        keep = {}
        for k in ("zones", "scan_lists", "roam_lists"):
            rows = list(t.get(k) or [])
            at = next((i for i, z in enumerate(rows) if z["name"] in (name, old_name)), len(rows))
            keep[k] = at
            t[k] = [z for z in rows if z["name"] not in (name, old_name)]
        t["zones"].insert(keep["zones"], {"name": name, "members": members})   # an edited zone keeps its place
        if zone.get("scan", True):
            t["scan_lists"].insert(keep["scan_lists"], {"name": name, "members": members[:31]})
        if zone.get("roam"):
            t["roam_lists"].insert(keep["roam_lists"], {"name": name, "members": members})
        self.cfg.save("templates", tname, t)
        self._edited("templates", tname)
        return {"name": name, "members": members, "template": tname}

    def save_zone_in(self, template: str, zone: dict, old_name: str | None = None) -> dict:
        """A zone in one channel layer (alle-radios, a radio's own layer, or a set of own channels)."""
        name = zone["name"].strip()
        if not name or len(name) > 16:
            raise ConfigError("a zone name has 1 to 16 characters")
        if template not in self.cfg.files("templates") or self.role(template) not in ("all", "own", "channels", "repeaters"):
            raise ConfigError(f"{template!r} holds no zones")
        return self._write_zone(template, self.cfg.load("templates", template), zone, name, old_name)

    def delete_zone_in(self, template: str, name: str) -> None:
        t = self.cfg.load("templates", template)
        if not any(z["name"] == name for z in t.get("zones") or []):
            raise ConfigError(f"no zone {name!r} in {template}")
        for k in ("zones", "scan_lists", "roam_lists"):
            t[k] = [z for z in t.get(k) or [] if z["name"] != name]
        self.cfg.save("templates", template, t)
        self._edited("templates", template)

    def delete_zone(self, radio: str, name: str) -> None:
        tname = self._zone_tpl(radio, self._zone_where(name, radio))
        t = self.cfg.load("templates", tname)
        if not any(z["name"] == name for z in t.get("zones") or []):
            raise ConfigError(f"no zone {name!r} on {radio}")
        for k in ("zones", "scan_lists", "roam_lists"):
            t[k] = [z for z in t.get(k) or [] if z["name"] != name]
        self.cfg.save("templates", tname, t)
        self._edited("templates", tname)

    def save_setting(self, radio: str, key: str, value, scope: str = "here") -> None:
        """Keys and sound are per radio by default (models differ); scope 'model' sets it on every radio of
        the same model."""
        model = short_model(self.cfg.load("devices", radio).get("model"))
        f = B.find_setting(key, model)
        if not f.writable:
            raise ConfigError(f"{key}: not tested on the {model} yet")
        B.to_radio(f, value)                       # refuses a bad value
        targets = [radio] if scope != "model" else [d["file"] for d in self._devices()
                                                    if short_model(d.get("model")) == model]
        for r in targets:
            d = self.cfg.load("devices", r)
            d.setdefault("settings", {})[B.cps_name(f)] = value
            self.cfg.save("devices", r, d)
            self._edited("devices", r)

    def add_repeater(self, r: dict, zone: str | None = None, list_name: str = "repeaters-eigen") -> dict:
        """A repeater from the map, as channels in a repeater list (channels/<list>.yaml, template <list>); which
        radios get the list is chosen in Program. DMR: one channel per timeslot, TS1 its static or national talkgroup,
        TS2 its static or TG 9. Optionally into a zone of that list."""
        if not str(list_name).startswith("repeaters"):
            raise ConfigError("a repeater list is named repeaters-...")
        if list_name not in self.cfg.files("templates"):
            self.cfg.save("templates", list_name, {"comment": "repeaters added in the dashboard",
                                                   "channels": {"include": [{"file": list_name}]}, "zones": [],
                                                   "scan_lists": [], "roam_lists": []})
        names = []
        if r["mode"] == "DMR":
            tgs = r.get("talkgroups") or {}
            nat = r.get("national_tg") or (int(r["country_mcc"]) if r.get("country_mcc") else 9)
            have = {c["name"] for c in self.cfg.contacts()}
            for ts in (1, 2):
                tg = int((tgs.get(str(ts)) or tgs.get(ts) or [nat if ts == 1 else 9])[0])
                cname = f"TG {tg}"
                if cname not in have:
                    self.cfg.upsert_contact("talkgroups", {"name": cname, "call_type": "group", "dmr_id": tg})
                    have.add(cname)
                n = f"{r['callsign'][:13]} {ts}"
                self.cfg.upsert_channel(list_name, {"name": n, "mode": "dmr", "rx_hz": r["output_hz"],
                                                    "tx_hz": r["input_hz"], "colour_code": r.get("colour_code") or 1,
                                                    "timeslot": ts, "tx_contact": cname}, n)
                names.append(n)
        elif r["mode"] in ("YSF", "DSTAR"):           # C4FM or D-Star: radios without the mode leave it out
            mode = r["mode"].lower()
            n = f"{r['callsign'][:11]} {'C4FM' if mode == 'ysf' else 'DV'}"
            self.cfg.upsert_channel(list_name, {"name": n, "mode": mode, "rx_hz": r["output_hz"],
                                                "tx_hz": r["input_hz"]}, n)
            names.append(n)
        else:
            n = r["callsign"][:16]
            ch = {"name": n, "mode": "fm", "rx_hz": r["output_hz"], "tx_hz": r["input_hz"]}
            if r.get("ctcss_access"):
                ch["tx_tone"] = r["ctcss_access"]
            self.cfg.upsert_channel(list_name, ch, n)
            names.append(n)
        self._edited("channels", list_name)
        if zone:
            t = self.cfg.load("templates", list_name)
            cur = next((z for z in t.get("zones") or [] if z["name"] == zone), None)
            members = (cur["members"] if cur else []) + [n for n in names if not cur or n not in cur["members"]]
            roam = any(z["name"] == zone for z in t.get("roam_lists") or [])
            self.save_zone_in(list_name, {"name": zone, "members": members, "scan": True, "roam": roam},
                              zone if cur else None)
        return {"added": names, "zone": zone, "list": list_name,
                "radios": [d["file"] for d in self._devices() if list_name in (d.get("templates") or [])]}

    def save_contact(self, c: dict, old_name: str | None = None, file: str = "talkgroups") -> dict:
        """A talkgroup (or private contact) for every radio. Renaming one renames it in the channels that use it."""
        clean = self.cfg.upsert_contact(file, c, old_name)
        self._edited("contacts", file)
        if old_name and old_name != clean["name"]:
            for ch in self.cfg.channels():
                if ch.get("tx_contact") == old_name:
                    self.cfg.upsert_channel(ch["file"], {**{k: v for k, v in ch.items() if k != "file"},
                                                         "tx_contact": clean["name"]}, ch["name"])
                    self._edited("channels", ch["file"])
        return clean

    def delete_contact(self, name: str, file: str) -> None:
        self.cfg.delete_contact(file, name)          # refuses one that a channel still uses
        self._edited("contacts", file)

    def rename_radio(self, radio: str, new: str) -> dict:
        """devices/<radio>.yaml, its own template and its 'only this radio' channels follow the new name."""
        from mcp_cps.configstore import NAME_RE
        if not NAME_RE.match(new or "") or new in self.cfg.files("devices"):
            raise ConfigError(f"{new!r}: letters, digits, - and _, and not the name of another radio")
        d = self.cfg.load("devices", radio)
        if not d:
            raise ConfigError(f"no radio {radio!r}")
        d["templates"] = [own_tpl(new) if n == own_tpl(radio) else n for n in d.get("templates") or []]
        t = self.cfg.load("templates", own_tpl(radio))
        if t:
            t["channels"] = {"include": [{"tags": [here_tag(new)]}]}
            t["comment"] = f"managed by the dashboard: only for {new}"
            self.cfg.save("templates", own_tpl(new), t)
            self._retire("templates", own_tpl(radio))
        for ch in self.cfg.channels():
            if here_tag(radio) in (ch.get("tags") or []):
                tags = [here_tag(new) if x == here_tag(radio) else x for x in ch["tags"]]
                self.cfg.upsert_channel(ch["file"], {**{k: v for k, v in ch.items() if k != "file"}, "tags": tags},
                                        ch["name"])
        self.cfg.save("devices", new, d)
        self._retire("devices", radio)
        if radio in self.last_write:
            self.last_write[new] = self.last_write.pop(radio)
            self._save_state()
        self.pending.pop(radio, None)
        self.edits.clear()                             # undo across a rename would split the radio in two
        return {"radio": new}

    def delete_radio(self, radio: str) -> dict:
        """Forget a radio: its file and own template go to .history (backups of the radio stay)."""
        if not self.cfg.load("devices", radio):
            raise ConfigError(f"no radio {radio!r}")
        self._retire("devices", radio)
        if self.cfg.load("templates", own_tpl(radio)):
            self._retire("templates", own_tpl(radio))
        self.pending.pop(radio, None)
        self.edits.clear()
        return {"deleted": radio}

    def _retire(self, kind: str, name: str) -> None:
        import shutil
        p = self.cfg.root / kind / f"{name}.yaml"
        if p.exists():
            h = self.cfg.root / ".history" / kind
            h.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), h / f"{name}.{dt.datetime.now().strftime('%Y%m%dT%H%M%S%f')}.deleted.yaml")

    def reset_setting(self, radio: str, label: str) -> None:
        """Drop this radio's own value: the setting follows its templates again."""
        d = self.cfg.load("devices", radio)
        if label not in (d.get("settings") or {}):
            raise ConfigError(f"{label}: this radio has no own value")
        del d["settings"][label]
        self.cfg.save("devices", radio, d)
        self._edited("devices", radio)

    def undo_edit(self) -> dict:
        while self.edits:
            kind, file = self.edits.pop()
            if self.cfg.undo(kind, file):
                self.pending.clear()
                return {"undone": f"{kind}/{file}"}
        return {"undone": None}

    # ------------------------------------------------------------ settings: all / group / model / radio (0008)
    def _model_of(self, radio: str) -> str | None:
        return short_model(self.cfg.load("devices", radio).get("model"))

    def groups(self) -> list[dict]:
        out = []
        for t in self.cfg.files("templates"):
            if t.startswith(GROUP_PREFIX):
                members = [d["file"] for d in self._devices() if t in (d.get("templates") or [])]
                out.append({"name": t[len(GROUP_PREFIX):], "template": t, "radios": members,
                            "models": sorted({m for m in (self._model_of(r) for r in members) if m})})
        return out

    def models(self) -> list[dict]:
        by: dict[str, list] = {}
        for d in self._devices():
            m = short_model(d.get("model"))
            if m:
                by.setdefault(m, []).append(d["file"])
        return [{"model": m, "template": model_tpl(m), "radios": rs} for m, rs in sorted(by.items())]

    def families(self) -> list[dict]:
        """Models of one maker that share most of their codeplug (HP785 and HM785: about 90 % of the settings): a
        level between all radios and the model, only when the folder holds radios of more than one of its models."""
        by: dict[str, list] = {}
        for m in self.models():
            f = FAMILY.get(m["model"])
            if f:
                by.setdefault(f, []).append(m)
        return [{"family": f, "template": family_tpl(f), "models": [m["model"] for m in ms],
                 "radios": [r for m in ms for r in m["radios"]]} for f, ms in sorted(by.items()) if len(ms) > 1]

    def hierarchy(self) -> dict:
        """The tree of the Radios tab: all radios, the families, the models, the radios (no groups, see 0009)."""
        return {"radios": [d["file"] for d in self._devices()], "families": self.families(), "models": self.models()}

    def _level(self, level: str) -> tuple[str, str, list[str], list[str]]:
        """'all' | 'family:<family>' | 'model:<MODEL>' | 'radio:<radio>' -> (kind, file, models, radios it reaches)."""
        kind, _, arg = level.partition(":")
        if kind == "all":
            ms = self.models()
            return "templates", ALL, [m["model"] for m in ms], [r for m in ms for r in m["radios"]]
        if kind == "family":
            f = next((f for f in self.families() if f["family"] == arg), None)
            if not f:
                raise ConfigError(f"no family {arg!r} with more than one model here")
            return "templates", f["template"], f["models"], f["radios"]
        if kind == "model":
            m = next((m for m in self.models() if m["model"] == arg), None)
            if not m:
                raise ConfigError(f"no radio of model {arg!r}")
            return "templates", m["template"], [arg], m["radios"]
        if kind == "radio" and arg in self.cfg.files("devices"):
            return "devices", arg, [self._model_of(arg)], [arg]
        raise ConfigError(f"no level {level!r}")

    def _row(self, f, value, model: str) -> dict:
        name = B.cps_name(f)
        page, _, label = name.rpartition("/")
        concept = C.by_key(model).get(f.key)
        if isinstance(value, bool):
            value = "on" if value else "off"
        link = setting_links(model).get(name) or {}
        return {"key": name, "label": name, "group": page, "name": label.split(" #")[0], "options": C.options(f),
                "value": value, "level": f.level, "writable": f.writable, "concept": concept,
                "part": category(page, label), "master": link.get("master"), "also": link.get("also") or [],
                "unlocks": link.get("unlocks", 0)}

    def _with_masters(self, rows: list[dict], model: str) -> list[dict]:
        """Add, as a head row of its group, every master the shown settings wait for but that is not shown itself
        (the catalogue knows it, its bytes are not decoded yet): the page can then show master and dependants as
        one group. A head row is never writable and has no value."""
        shown = {r["key"] for r in rows}
        want = {}
        for r in rows:
            m = r.get("master")
            if m and m["key"] not in shown and m["key"] not in want:
                want[m["key"]] = m
        if not want:
            return rows
        links = setting_links(model)
        heads = []
        for key, m in want.items():
            page, _, label = key.rpartition("/")
            heads.append({"key": key, "label": key, "group": page, "name": label.split(" #")[0], "options": [],
                          "value": None, "level": 1, "writable": False, "concept": None, "head": True,
                          "part": category(page, key), "master": None, "also": [],
                          "unlocks": (links.get(key) or {}).get("unlocks", 0), "from": "n/a"})
        return rows + heads

    def _fields(self, model: str):
        return [f for f in B.catalog_fields(model) if f.model == model and f.decoded and f.writable]

    def _shared(self, models: list[str]):
        """The settings every one of these models has and can write (a family level): the first model's fields."""
        if len(models) == 1:
            return self._fields(models[0])
        others = [{B.cps_name(f) for f in self._fields(m)} for m in models[1:]]
        return [f for f in self._fields(models[0]) if all(B.cps_name(f) in o for o in others)]

    def level(self, level: str) -> dict:
        """What one level sets: its concepts and, for one model, its settings (None = not set at this level)."""
        kind, file, models, radios = self._level(level)
        if kind == "devices":
            return self.radio_settings(file)
        data = self.cfg.load(kind, file) or {}
        common = data.get("common") or {}
        concepts = [{**c, "value": common.get(c["id"])} for c in C.describe(models)]
        rows = []
        raw = len(models) == 1 or level.startswith("family:")
        if raw and models:
            m = models[0]
            own = {B.canonical(k, m): v for k, v in (data.get("settings") or {}).items()}
            rows = self._with_masters([self._row(f, own.get(B.cps_name(f)), m) for f in self._shared(models)], m)
        return {"level": level, "file": file, "models": models, "radios": radios, "concepts": concepts,
                "settings": rows, "raw": raw}

    def _origin(self, layer: str, radio: str) -> str:
        if layer in (f"radio:{radio}", own_tpl(radio)):
            return "own"
        r = self.role(layer)
        if r == "family":
            return "family:" + next((f["family"] for f in self.families() if f["template"] == layer), layer)
        return {"all": "all", "model": "model", "group": "group:" + layer[len(GROUP_PREFIX):]}.get(r, "layer:" + layer)

    def radio_settings(self, radio: str) -> dict:
        """Every writable setting of this radio with its value and where it comes from: all, group:<g>, model,
        own (this radio), layer:<template>, or radio (named in no layer: it stays as on the radio)."""
        d = self.cfg.load("devices", radio)
        m = self._model_of(radio)
        src: dict[str, tuple] = {}
        for n in d.get("templates") or []:
            try:
                t = B.layer_settings(B.resolve(self.cfg, n), m)
            except ConfigError:
                continue
            for k, v in t["settings"].items():
                src[k] = (v, n)
        for k, v in (d.get("settings") or {}).items():
            src[B.canonical(k, m)] = (v, f"radio:{radio}")
        _dev, cp = self._bound(radio)
        rows = []
        for f in self._fields(m):
            name = B.cps_name(f)
            if name in src:
                v, layer = src[name]
                origin = self._origin(layer, radio)
            else:
                v, origin = None, "radio"
                if cp is not None:
                    try:
                        v = B.to_template(f, B.read_setting(cp, f))
                    except Exception:
                        v = None
            rows.append({**self._row(f, v, m), "from": origin})
        rows = self._with_masters(rows, m)
        by_concept = {r["concept"]: r for r in rows if r["concept"]}
        concepts = []
        for c in C.describe([m]):
            r = by_concept.get(c["id"])
            concepts.append({**c, "value": r["value"] if r else None, "from": r["from"] if r else "n/a"})
        return {"level": f"radio:{radio}", "file": radio, "models": [m], "radios": [radio], "concepts": concepts,
                "settings": rows, "raw": True,
                "identity": {**{k: d.get(k) for k in ("radio_name", "radio_id", "model", "firmware")},
                             "has": IDENTITY.get(m, ["radio_name", "radio_id"])}}

    def save_level_setting(self, level: str, key: str, value=None) -> dict:
        """Set (or with value None: drop) one setting at one level. key 'concept:<id>' is a concept; a raw CPS
        setting only on a level of one model."""
        kind, file, models, radios = self._level(level)
        data = self.cfg.load(kind, file) or {}
        if key.startswith("concept:") and kind == "devices":          # one radio: the concept is its field
            f = C.field(key[8:], models[0])
            if f is None:
                raise ConfigError(f"{key[8:]}: not applicable on the {models[0]}")
            key = B.cps_name(f)
        if key.startswith("concept:"):
            cid = key[8:]
            if cid not in C.CONCEPTS:
                raise ConfigError(f"no concept {cid!r}")
            common = data.setdefault("common", {})
            if value is None:
                common.pop(cid, None)
            else:
                if models and all(C.check(cid, m, value) for m in models):
                    raise ConfigError(f"{value!r}: no radio at this level takes this value")
                common[cid] = value
        else:
            if not (len(models) == 1 or file.startswith(FAMILY_PREFIX)):
                raise ConfigError("a CPS setting is per model: set it on a model, its family or a radio")
            for m in models[1:]:                       # a family: every model must have it and write it
                try:
                    g = B.find_setting(key, m)
                except KeyError:
                    g = None
                if g is None or not g.writable or B.cps_name(g) != B.cps_name(B.find_setting(key, models[0])):
                    raise ConfigError(f"{key}: not the same setting on the {m}: set it per model")
            f = B.find_setting(key, models[0])
            if not f.writable:
                raise ConfigError(f"{key}: not tested on the {models[0]} yet")
            name = B.cps_name(f)
            sets = data.setdefault("settings", {})
            for k in [k for k in sets if B.canonical(k, models[0]) == name]:
                del sets[k]
            if value is not None:
                B.to_radio(f, value)                      # refuses a bad value
                sets[name] = value
        self.cfg.save(kind, file, data)
        self._edited(kind, file)
        here = "own" if kind == "devices" else {"all": "all", "model": "model"}.get(level.split(":")[0], level)
        if level.startswith("family:"):
            here = level
        shadowed = []
        if value is not None:                       # a more specific level that keeps its own value wins: say so
            for r in radios:
                rs = self.radio_settings(r)
                rows = rs["concepts"] if key.startswith("concept:") else rs["settings"]
                row = next((x for x in rows if x.get("id") == key[8:] or x.get("key") == key), None)
                if row and row.get("from") not in (here, "n/a", None):
                    shadowed.append({"radio": r, "from": row["from"]})
        return {"level": level, "key": key, "value": value, "radios": radios, "shadowed": shadowed}

    def save_identity(self, radio: str, radio_name: str | None, radio_id) -> dict:
        d = self.cfg.load("devices", radio)
        if not d:
            raise ConfigError(f"no radio {radio!r}")
        if radio_name is not None:
            if len(radio_name) > 16:
                raise ConfigError("a radio name has at most 16 characters")
            d["radio_name"] = radio_name
        if radio_id not in (None, ""):
            rid = int(radio_id)
            if not 1 <= rid <= 16776415:
                raise ConfigError("a DMR ID is 1 to 16776415")
            d["radio_id"] = rid
        self.cfg.save("devices", radio, d)
        self._edited("devices", radio)
        return {k: d.get(k) for k in ("radio_name", "radio_id")}

    # ------------------------------------------------------------ program: what goes into each radio (0008)
    def set_layer(self, radio: str, template: str, on: bool) -> dict:
        """Turn a repeater list or a set of own channels on or off for one radio (one line in its radio file)."""
        if template not in self.cfg.files("templates") or self.role(template) not in ("repeaters", "channels"):
            raise ConfigError(f"{template!r} is not a repeater list or a set of channels")
        d = self.cfg.load("devices", radio)
        names = [n for n in d.get("templates") or [] if n != template] + ([template] if on else [])
        d["templates"] = self._ordered(radio, names, self._model_of(radio))
        self.cfg.save("devices", radio, d)
        self._edited("devices", radio)
        return {"radio": radio, "template": template, "on": on}

    def _set_files(self, template: str) -> list[str]:
        """The channel files a repeater list or channel set reads (channels: include: - file: X)."""
        inc = (self.cfg.load("templates", template).get("channels") or {}).get("include") or []
        return [x["file"] for x in inc if isinstance(x, dict) and x.get("file")]

    def _check_set(self, template: str) -> None:
        if template not in self.cfg.files("templates") or self.role(template) not in ("repeaters", "channels") \
                or template == "base":
            raise ConfigError(f"{template!r} is not a repeater list or a set of channels")

    def delete_set(self, template: str) -> dict:
        """Delete a repeater list or a set of own channels, imported or not: off every radio, the template and the
        channel files only it reads go to .history (nothing is lost)."""
        self._check_set(template)
        radios = []
        for d in self._devices():
            if template in (d.get("templates") or []):
                data = self.cfg.load("devices", d["file"])
                data["templates"] = [n for n in data["templates"] if n != template]
                self.cfg.save("devices", d["file"], data)
                radios.append(d["file"])
        others = {f for t in self.cfg.files("templates") if t != template for f in self._set_files(t)}
        files = [f for f in self._set_files(template) if f not in others and f in self.cfg.files("channels")]
        for f in files:
            self._retire("channels", f)
        self._retire("templates", template)
        self.edits.clear()
        self.pending.clear()
        return {"deleted": template, "files": files, "radios": radios}

    def rename_set(self, template: str, new: str) -> dict:
        """Rename a repeater list or a set of own channels (and its channel file when it has the same name)."""
        from mcp_cps.configstore import NAME_RE
        self._check_set(template)
        if not NAME_RE.match(new or "") or new in self.cfg.files("templates"):
            raise ConfigError(f"{new!r}: letters, digits, - and _, and not the name of another template")
        if self.role(template) == "repeaters" and not new.startswith("repeaters"):
            raise ConfigError("a repeater list keeps a name that starts with repeaters")
        t = self.cfg.load("templates", template)
        if template in self._set_files(template) and new not in self.cfg.files("channels"):
            self.cfg.save("channels", new, self.cfg.load("channels", template))
            self._retire("channels", template)
            for x in (t.get("channels") or {}).get("include") or []:
                if isinstance(x, dict) and x.get("file") == template:
                    x["file"] = new
        self.cfg.save("templates", new, t)
        self._retire("templates", template)
        for d in self._devices():
            if template in (d.get("templates") or []):
                data = self.cfg.load("devices", d["file"])
                data["templates"] = [new if n == template else n for n in data["templates"]]
                self.cfg.save("devices", d["file"], data)
        self.edits.clear()
        self.pending.clear()
        return {"renamed": template, "to": new}

    def _content(self) -> list[dict]:
        out = []
        for t in self.cfg.files("templates"):
            r = self.role(t)
            if r in ("repeaters", "channels") and t != "base":
                try:
                    tpl = B.resolve(self.cfg, t)
                    n = len(B.select_channels(self.cfg, tpl))
                except ConfigError:
                    tpl, n = {}, 0
                out.append({"template": t, "role": r, "channels": n, "zones": len(tpl.get("zones") or []),
                            "files": self._set_files(t),
                            "comment": (self.cfg.load("templates", t).get("comment") or "")[:160]})
        return out

    def program(self, radio: str) -> dict:
        """The Program tab for one radio: its settings layers (fixed), the repeater lists and channel sets it
        takes (switchable), what the build gives and what it leaves out."""
        d = self.cfg.load("devices", radio)
        names = d.get("templates") or []
        dev, cp = self._bound(radio)
        try:
            _plan, rep = self._build(radio, cp)
            rep = {**rep, "left_out": list(rep.get("left_out") or []) + [
                {"what": "priority channel", "name": s["name"], "why": "kept in your configuration; not written yet"}
                for s in _plan.get("scan_lists") or [] if any(s.get("priority") or [])]}
        except ConfigError as e:
            rep = {"counts": {}, "left_out": [{"what": "build", "name": radio, "why": str(e)}], "not_applicable": []}
        fixed = [{"template": n, "role": self.role(n)} for n in names if self.role(n) in ("all", "group", "model", "own")]
        content = [{**c, "on": c["template"] in names} for c in self._content()]
        return {"radio": radio, "model": self._model_of(radio), "fixed": fixed, "content": content,
                "counts": rep.get("counts", {}), "left_out": rep.get("left_out", []),
                "not_applicable": rep.get("not_applicable", []), "status": self.radio_status(radio)}

    # ------------------------------------------------------------ own channels and repeater lists (0008)
    def own_channels(self) -> dict:
        """Channels that are not from a repeater list, the zones of the channel layers, the talkgroups."""
        scope = self._channel_scope()
        chans = []
        for c in self.cfg.channels():
            if str(c.get("file", "")).startswith("repeaters"):
                continue
            tags = c.get("tags") or []
            here = next((t[6:] for t in tags if str(t).startswith("radio-")), None)
            chans.append({**c, "radios": scope.get((c.get("file"), c["name"]), []),
                          "scope": "all" if ALL in tags else ("here:" + here) if here else "file",
                          "editable_scope": c.get("file") == CHAN_FILE})
        zones = []
        for t in self.cfg.files("templates"):
            if self.role(t) in ("all", "own", "channels"):
                tpl = self.cfg.load("templates", t)
                scans = {z["name"] for z in tpl.get("scan_lists") or []}
                roams = {z["name"] for z in tpl.get("roam_lists") or []}
                for z in tpl.get("zones") or []:
                    zones.append({"name": z["name"], "members": [str(m).split(":", 1)[-1] for m in z.get("members") or []],
                                  "template": t, "role": self.role(t), "scan": z["name"] in scans,
                                  "roam": z["name"] in roams})
        used: dict[str, int] = {}
        for c in self.cfg.channels():
            if c.get("tx_contact"):
                used[c["tx_contact"]] = used.get(c["tx_contact"], 0) + 1
        contacts = [{**c, "used": used.get(c["name"], 0)} for c in self.cfg.contacts()]
        layers = [t for t in self.cfg.files("templates") if self.role(t) in ("all", "own", "channels")]
        return {"channels": chans, "zones": zones, "contacts": contacts, "layers": layers,
                "radios": [d["file"] for d in self._devices()]}

    def repeater_lists(self) -> dict:
        """Public repeater lists (repeater templates and their files) and the owner's corrections over them."""
        files: dict[str, list] = {}
        for c in self.cfg.channels():
            if str(c.get("file", "")).startswith("repeaters"):
                files.setdefault(c["file"], []).append(c)
        names_by_file = {f: {c["name"] for c in cs} for f, cs in files.items()}
        lists = []
        for t in self._content():
            if t["role"] != "repeaters":
                continue
            tpl = self.cfg.load("templates", t["template"])
            radios = [d["file"] for d in self._devices() if t["template"] in (d.get("templates") or [])]
            excl = [x for x in (tpl.get("channels") or {}).get("exclude") or [] if x.get("name")]
            lists.append({**t, "radios": radios, "excluded": len(excl),
                          "regions": [z["name"] for z in tpl.get("zones") or []]})
        chans = []
        for f, cs in sorted(files.items()):
            for c in cs:
                other = [g for g, ns in names_by_file.items() if g != f and c["name"] in ns]
                chans.append({**c, "correction_of": other[0] if other else None})
        return {"lists": lists, "channels": chans}

    # ------------------------------------------------------------ zones, scan lists, contacts per radio (design 2026-12-20)
    # Everything goes to every radio whose layers hold it; an exception is a name in that radio's own layer
    # (exclude_zones / exclude_scan_lists / exclude_contacts, read by mcp_cps.build), never a copy per radio.
    CHANNEL_ROLES = ("all", "own", "channels", "repeaters")

    def _radios(self) -> list[dict]:
        out = []
        for d in self._devices():
            model = short_model(d.get("model"))
            out.append({"radio": d["file"], "model": model, "templates": list(d.get("templates") or []),
                        "dmr": "radio_id" in IDENTITY.get(model, ["radio_id"]),
                        "excluded": {k: set(self.cfg.load("templates", own_tpl(d["file"])).get(k) or [])
                                     for k in B.EXCLUDES}})
        return out

    def _left_out(self, radio: str, what: str) -> dict[str, str]:
        """Names the last build of this radio left out (band, mode, capacity), with why; empty when not built yet."""
        try:
            st = self.radio_status(radio)
        except Exception:
            return {}
        return {x["name"]: x["why"] for x in st.get("left_out") or [] if x.get("what") == what
                and x.get("why") != "left out for this radio"}

    def _set_exclude(self, radio: str, key: str, name: str, on: bool) -> dict:
        if radio not in self.cfg.files("devices"):
            raise ConfigError(f"no radio {radio!r}")
        tname = own_tpl(radio)
        t = self.cfg.load("templates", tname)
        lst = [x for x in t.get(key) or [] if x != name]
        if not on:
            lst.append(name)
        if lst:
            t[key] = lst
        else:
            t.pop(key, None)
        self.cfg.save("templates", tname, t)
        self._edited("templates", tname)
        return {"radio": radio, "name": name, "on": on}

    def zones_matrix(self) -> dict:
        """Zones x radios: on (default), off (left out for this radio), none (its layer is not on this radio)."""
        radios = self._radios()
        left = {r["radio"]: self._left_out(r["radio"], "zone") for r in radios}
        zones = []
        for t in self.cfg.files("templates"):
            role = self.role(t)
            if role not in self.CHANNEL_ROLES or t == "base":
                continue
            tpl = self.cfg.load("templates", t)
            scans = {z["name"] for z in tpl.get("scan_lists") or []}
            roams = {z["name"] for z in tpl.get("roam_lists") or []}
            for z in tpl.get("zones") or []:
                cells = {}
                for r in radios:
                    if t not in r["templates"]:
                        cells[r["radio"]] = {"state": "none", "why": f"{t} is not on this radio"}
                    elif z["name"] in r["excluded"]["exclude_zones"]:
                        cells[r["radio"]] = {"state": "off"}
                    else:
                        cells[r["radio"]] = {"state": "on", "why": left[r["radio"]].get(z["name"], "")}
                members = z.get("members")
                zones.append({"name": z["name"], "template": t, "role": role, "scan": z["name"] in scans,
                              "roam": z["name"] in roams,
                              "members": [str(m).split(":", 1)[-1] for m in members] if isinstance(members, list) else [],
                              "rule": members if isinstance(members, dict) else None, "cells": cells})
        return {"radios": [{"radio": r["radio"], "model": r["model"]} for r in radios], "zones": zones}

    def set_zone_on(self, zone: str, radio: str, on: bool) -> dict:
        return self._set_exclude(radio, "exclude_zones", zone, on)

    def scan_lists(self) -> dict:
        """Scan lists per layer: the one of each zone (same name, same channels) and your own; per radio on/off."""
        radios = self._radios()
        left = {r["radio"]: self._left_out(r["radio"], "scan list") for r in radios}
        out = []
        for t in self.cfg.files("templates"):
            role = self.role(t)
            if role not in self.CHANNEL_ROLES or t == "base":
                continue
            tpl = self.cfg.load("templates", t)
            zones = {z["name"]: z.get("members") for z in tpl.get("zones") or []}
            for s in tpl.get("scan_lists") or []:
                m = s.get("members")
                zone = s["name"] if s["name"] in zones else None
                cells = {}
                for r in radios:
                    if t not in r["templates"]:
                        cells[r["radio"]] = {"state": "none", "why": f"{t} is not on this radio"}
                    elif zone and zone in r["excluded"]["exclude_zones"]:
                        cells[r["radio"]] = {"state": "off", "why": f"zone {zone} is left out"}
                    elif s["name"] in r["excluded"]["exclude_scan_lists"]:
                        cells[r["radio"]] = {"state": "off"}
                    else:
                        cells[r["radio"]] = {"state": "on", "why": left[r["radio"]].get(s["name"], "")}
                out.append({"name": s["name"], "template": t, "role": role, "zone": zone,
                            "follows_zone": bool(zone) and (zones[zone] == m or (isinstance(m, list) and isinstance(
                                zones[zone], list) and m == zones[zone][:31])),
                            "members": [str(x).split(":", 1)[-1] for x in m] if isinstance(m, list) else [],
                            "rule": m if isinstance(m, dict) else None, "cells": cells,
                            "priority": list(s.get("priority") or [])})
        layers = [t for t in self.cfg.files("templates") if self.role(t) in ("all", "own", "channels")]
        return {"radios": [{"radio": r["radio"], "model": r["model"]} for r in radios], "scan_lists": out,
                "layers": layers}

    def save_scan_list(self, template: str, scan: dict, old_name: str | None = None) -> dict:
        name = (scan.get("name") or "").strip()
        if not name or len(name) > 16:
            raise ConfigError("a scan list name has 1 to 16 characters")
        if template not in self.cfg.files("templates") or self.role(template) not in ("all", "own", "channels", "repeaters"):
            raise ConfigError(f"{template!r} holds no scan lists")
        members = [m for m in scan.get("members") or [] if m]
        if len(members) > 31:
            raise ConfigError(f"{len(members)} channels: a scan list holds at most 31")
        known = {c["name"] for c in self.cfg.channels()}
        bad = [m for m in members if m not in known]
        if bad:
            raise ConfigError(f"not a channel: {', '.join(bad[:5])}")
        prio = [p or None for p in (scan.get("priority") or [])[:2]]
        bad = [p for p in prio if p and p != "<selected>" and p not in members]
        if bad:
            raise ConfigError(f"a priority channel is the selected channel or one of the list: {bad[0]!r} is neither")
        if len(prio) == 2 and prio[1] and not prio[0]:
            prio = [prio[1], None]                   # priority 2 only counts after priority 1
        t = self.cfg.load("templates", template)
        rows = list(t.get("scan_lists") or [])
        if any(s["name"] == name for s in rows) and name != old_name:
            raise ConfigError(f"{template} already has a scan list {name!r}")
        at = next((i for i, s in enumerate(rows) if s["name"] == (old_name or name)), len(rows))
        rows = [s for s in rows if s["name"] not in (name, old_name)]
        row = {"name": name, "members": members}
        if any(prio):
            row["priority"] = prio
        rows.insert(at, row)
        t["scan_lists"] = rows
        self.cfg.save("templates", template, t)
        self._edited("templates", template)
        return {"name": name, "members": members, "template": template, "priority": row.get("priority")}

    def delete_scan_list(self, template: str, name: str) -> None:
        t = self.cfg.load("templates", template)
        if not any(s["name"] == name for s in t.get("scan_lists") or []):
            raise ConfigError(f"no scan list {name!r} in {template}")
        t["scan_lists"] = [s for s in t["scan_lists"] if s["name"] != name]
        for ch, sl in list((t.get("own_scan_list") or {}).items()):
            if sl == name:
                del t["own_scan_list"][ch]
        self.cfg.save("templates", template, t)
        self._edited("templates", template)

    def set_scan_on(self, name: str, radio: str, on: bool) -> dict:
        return self._set_exclude(radio, "exclude_scan_lists", name, on)

    def contacts_view(self) -> dict:
        """Every contact: who uses it, and per radio why it is there (its channels, every radio) or not."""
        radios = self._radios()
        scope = self._channel_scope()
        every = set(self.cfg.load("templates", ALL).get("contacts") or [])
        tx: dict[str, dict[str, int]] = {}          # contact -> radio -> channels on it that transmit to it
        used: dict[str, int] = {}
        for c in self.cfg.channels():
            k = c.get("tx_contact")
            if not k:
                continue
            used[k] = used.get(k, 0) + 1
            for r in scope.get((c.get("file"), c["name"]), []):
                tx.setdefault(k, {})[r] = tx.setdefault(k, {}).get(r, 0) + 1
        out = []
        for c in self.cfg.contacts():
            cells = {}
            for r in radios:
                n = tx.get(c["name"], {}).get(r["radio"], 0)
                if not r["dmr"]:
                    cells[r["radio"]] = {"state": "none", "why": "no DMR on this model"}
                elif n:
                    cells[r["radio"]] = {"state": "channels", "why": f"{n} channel{'s' if n > 1 else ''} transmit to it"}
                elif c["name"] in every and c["name"] in r["excluded"]["exclude_contacts"]:
                    cells[r["radio"]] = {"state": "off"}
                elif c["name"] in every:
                    cells[r["radio"]] = {"state": "every"}
                else:
                    cells[r["radio"]] = {"state": "none", "why": "no channel on this radio uses it"}
            out.append({**c, "used": used.get(c["name"], 0), "every": c["name"] in every, "cells": cells})
        return {"radios": [{"radio": r["radio"], "model": r["model"]} for r in radios], "contacts": out}

    def set_contact_every(self, name: str, on: bool) -> dict:
        if name not in {c["name"] for c in self.cfg.contacts()}:
            raise ConfigError(f"no contact {name!r}")
        t = self.cfg.load("templates", ALL)
        lst = [x for x in t.get("contacts") or [] if x != name] + ([name] if on else [])
        t["contacts"] = lst
        self.cfg.save("templates", ALL, t)
        self._edited("templates", ALL)
        return {"name": name, "every": on}

    def set_contact_on(self, name: str, radio: str, on: bool) -> dict:
        view = self.contacts_view()
        c = next((x for x in view["contacts"] if x["name"] == name), None)
        if c is None:
            raise ConfigError(f"no contact {name!r}")
        cell = c["cells"].get(radio)
        if cell and cell["state"] == "channels" and not on:
            raise ConfigError(f"{name} stays on {radio}: {cell['why']}")
        return self._set_exclude(radio, "exclude_contacts", name, on)

    # ------------------------------------------------------------ read a radio: what differs (design 2026-12-20)
    def differences(self, radio: str) -> dict:
        """After a read: when it was read, and what the radio holds that your configuration does not (settings
        one by one, with the radio's value; the rest summarised)."""
        dev, cp = self._bound(radio)
        out = {"radio": radio, "read_at": None, "settings": [], "summary": []}
        if dev is None or cp is None:
            return out
        out["read_at"] = dt.datetime.fromtimestamp(dev.last_read).strftime("%Y-%m-%d %H:%M") if dev.last_read else None
        try:
            plan, _rep = self._build(radio, cp)
            diff = self.svc.plan_diff(dev.id, plan)
        except Exception as e:
            out["error"] = str(e)
            return out
        out["settings"] = [{"name": d.get("name"), "key": d.get("key"), "radio": d.get("old"), "mine": d.get("new")}
                           for d in diff if d.get("section") == "settings" and d.get("key")]
        out["summary"] = summarize([d for d in diff if d.get("section") != "settings"])
        return out

    def keep_radio_value(self, radio: str, key: str) -> dict:
        """Take the radio's value of one setting into the configuration, as this radio's own value."""
        d = next((x for x in self.differences(radio)["settings"] if x["key"] == key), None)
        if d is None:
            raise ConfigError(f"{key}: no difference on {radio} (read it again)")
        return self.save_level_setting("radio:" + radio, key, d["radio"])

    # ------------------------------------------------------------ backup / restore (design 2026-12-20)
    def backup_view(self) -> dict:
        radios = []
        for r in self._devices():
            try:
                vs = self.versions(r["file"])
            except Exception:
                vs = []
            radios.append({"radio": r["file"], "model": short_model(r.get("model")), "versions": vs,
                           "connected": self.radio_status(r["file"]).get("connected", False)})
        return {"radios": radios, "config": self.config_versions()}

    def backup_file(self, path: str) -> tuple[str, bytes]:
        """A radio backup to save elsewhere: only a file the radios' backup list holds."""
        if path not in {b["path"] for b in self.svc.backups()}:
            raise ConfigError("not a backup")
        p = Path(path)
        return p.name, p.read_bytes()

    def config_versions(self, limit: int = 40) -> list[dict]:
        """Earlier versions of the files in your configuration folder (.history), newest first."""
        h = self.cfg.root / ".history"
        rows = []
        for kind in ("devices", "templates", "channels", "contacts"):
            d = h / kind
            if not d.is_dir():
                continue
            for f in d.glob("*.yaml"):
                name, _, stamp = f.stem.rpartition(".")
                if name and stamp:
                    rows.append({"kind": kind, "name": name, "stamp": stamp,
                                 "exists": name in self.cfg.files(kind)})
        rows.sort(key=lambda x: x["stamp"], reverse=True)
        return rows[:limit]

    def restore_config(self, kind: str, name: str, stamp: str) -> dict:
        """Put an earlier version of one file back; the current one goes to .history first (undo works)."""
        import yaml
        from mcp_cps.configstore import NAME_RE
        if kind not in ("devices", "templates", "channels", "contacts") or not NAME_RE.match(name or "") \
                or not str(stamp).replace("-", "").replace("_", "").replace("T", "").isalnum():
            raise ConfigError("not a version")
        p = self.cfg.root / ".history" / kind / f"{name}.{stamp}.yaml"
        if not p.is_file():
            raise ConfigError("no such version")
        self.cfg.save(kind, name, yaml.safe_load(p.read_text(encoding="utf-8")) or {})
        self._edited(kind, name)
        return {"kind": kind, "name": name, "stamp": stamp}

    def load_radio_file(self, name: str, data: bytes) -> dict:
        """A Hytera radio file (packed .packed or plain image) from elsewhere: its channels, zones, scan lists and
        contacts become a set of channels you can switch on per radio. Nothing is written to a radio."""
        from mcp_cps.configstore import NAME_RE
        from hytera_sdk.codeplug import Codeplug
        if not NAME_RE.match(name or "") or name in self.cfg.files("templates"):
            raise ConfigError(f"{name!r}: letters, digits, - and _, and not the name of another set")
        try:
            cp = Codeplug.from_packed(data) if data[:1] == b"\x5d" else Codeplug(data)
            d = cp.to_dict()
        except Exception as e:
            raise ConfigError(f"not a Hytera radio file this version reads ({e.__class__.__name__})")
        prof = {k: d.get(k) or [] for k in ("contacts", "digital_channels", "analog_channels", "other_channels",
                                            "zones", "scan_lists")}
        r = self.cfg.import_profile(prof, name, header=f"loaded from a {short_model(cp.model) or 'radio'} file")
        self.edits.clear()
        self.pending.clear()
        return {"name": name, "model": short_model(cp.model), **{k: v for k, v in r.items() if isinstance(v, (int, str))}}

    # ------------------------------------------------------------ new radios
    def adopt(self, device_id: str, name: str) -> dict:
        """First backup, a radio file bound to this radio, and a template made from it (so building it gives no
        changes), placed after alle-radios."""
        dev = self.svc._device(device_id)
        if dev.last_read is None:
            self.svc.read_device(device_id)
        cp = self.svc.codeplug(device_id)
        if short_model(cp.model) not in SUPPORTED:
            raise ConfigError(f"{cp.model}: not supported for writing; nothing was added")
        if name in self.cfg.files("devices"):
            raise ConfigError(f"devices/{name}.yaml exists: choose another name")
        r = B.template_from_codeplug(self.cfg, cp, f"{name}-radio", name, source=f"the radio itself ({dt.date.today()})",
                                     with_settings=False)        # settings not named in a layer stay as on the radio
        self.cfg.bind(name, dev.radio_id or "", cp.model)
        d = self.cfg.load("devices", name)
        d["firmware"] = dev.model
        layout = getattr(getattr(cp, "codec", None), "layout_of", None)
        if layout:                                 # a radio without zones keeps its own channel numbers
            d["layout"] = layout(cp)
        self.cfg.save("devices", name, d)
        self.ensure_layers()
        return {"radio": name, **r}

    def accept_firmware(self, radio: str) -> dict:
        dev, cp = self._bound(radio)
        if dev is None:
            raise ConfigError("connect the radio first")
        self.svc.read_device(dev.id)
        cp = self.svc.codeplug(dev.id)
        errors = [i.message for i in cp.validate() if i.severity == "error"]
        if errors:
            raise ConfigError(f"the new firmware's image does not validate: {errors[:3]}; writing stays closed")
        d = self.cfg.load("devices", radio)
        d["firmware"] = dev.model
        self.cfg.save("devices", radio, d)
        return {"radio": radio, "firmware": dev.model}

    def fingerprint(self, device_id: str) -> dict:
        dev = self.svc._device(device_id)
        cp = self.svc.codeplug(device_id)
        if self.svc.family(device_id) == "serial":
            from mcp_cps import drivers
            return drivers.get(cp.family).fingerprint(cp, dev.model)
        from hytera_sdk.fingerprint import fingerprint
        return fingerprint(cp, dev.model)

    # ------------------------------------------------------------ diff and write
    def stage(self, radio: str) -> dict:
        dev, cp = self._bound(radio)
        if dev is None or cp is None:
            raise ConfigError("connect and read this radio first")
        if self.radio_status(radio).get("status") == "firmware-changed":
            raise ConfigError("firmware changed: check it first")
        plan, rep = self._build(radio, cp)
        p, _r = B.write(self.cfg, radio, plan, rep)
        res = self.svc.stage_build(dev.id, str(p))
        return self._pending(radio, res)

    def stage_restore(self, radio: str, backup_path: str | None = None) -> dict:
        dev, _cp = self._bound(radio)
        if dev is None:
            raise ConfigError("connect this radio first")
        path = backup_path or (self.last_write.get(radio) or {}).get("before")
        if not path or path not in {b["path"] for b in self.svc.backups(dev.id)}:
            raise ConfigError("not a backup of this radio")
        res = self.svc.stage_restore(dev.id, path)
        return self._pending(radio, res, restore_of=path)

    def _pending(self, radio: str, res: dict, restore_of: str | None = None) -> dict:
        digest = _digest(res["diff"])
        self.pending[radio] = {"token": res["token"], "digest": digest, "restore_of": restore_of,
                               "folder": None if restore_of else self.folder_version()}
        return {"radio": radio, "write_key": res["token"] + "." + digest, "diff": res["diff"],
                "summary": summarize(res["diff"]), "issues": res["issues"], "writable": res["writable"] and bool(res["diff"]),
                "not_applied": res.get("not_applied", []), "restore_of": restore_of}

    def write(self, radio: str, write_key: str) -> dict:
        """Start the write the user held the button for. The key must be the one of the diff on screen."""
        p = self.pending.get(radio)
        token, _, digest = (write_key or "").partition(".")
        if not p or p["token"] != token or p["digest"] != digest:
            raise ConfigError("this diff is no longer current: look at it again")
        if p["folder"] is not None and p["folder"] != self.folder_version():
            del self.pending[radio]
            raise ConfigError("the configuration changed since this diff was made (by you or the agent): look again")
        pv = self.svc.preview(token)
        if _digest(pv["diff"]) != digest:
            raise ConfigError("the diff changed: look at it again")
        with self.lock:
            if any(j["state"] == "running" for j in self.jobs.values()):
                raise ConfigError("another write is running")
            jid = hashlib.sha256(f"{radio}{time.time()}".encode()).hexdigest()[:10]
            self.jobs[jid] = {"id": jid, "radio": radio, "state": "running", "started": time.time(), "steps": []}
        del self.pending[radio]
        threading.Thread(target=self._run, args=(jid, radio, token, p.get("restore_of")), daemon=True).start()
        return {"job": jid}

    def _run(self, jid: str, radio: str, token: str, restore_of: str | None):
        job = self.jobs[jid]
        try:
            dev_id = self.svc.staged[token].device_id
            before = (self.svc.backups(dev_id) or [{}])[-1].get("path")
            phrase = self.svc.approve(token, f"dashboard owner, held the write button ({radio})")["confirm_phrase"]
            res = self.svc.commit(token, phrase)
            job["steps"] = res.get("steps", [])
            job["state"] = "done" if res.get("ok") else "failed"
            if res.get("ok"):
                pre = next((s.get("path") for s in job["steps"] if s.get("step") == "backup"), None) or before
                after = (self.svc.backups(dev_id) or [{}])[-1].get("path")
                self.last_write[radio] = {"before": None if restore_of else pre, "after": after,
                                          "time": dt.datetime.now().isoformat(timespec="seconds")}
                self._save_state()
        except Exception as e:
            job.update(state="failed", error=f"{type(e).__name__}: {e}")
        job["ended"] = time.time()

    def job(self, jid: str) -> dict:
        j = self.jobs.get(jid)
        if not j:
            raise ConfigError("unknown job")
        return {**j, "elapsed_s": round((j.get("ended") or time.time()) - j["started"], 1)}

    def versions(self, radio: str) -> list[dict]:
        dev, _cp = self._bound(radio)
        if dev is None:
            return []
        lw = self.last_write.get(radio) or {}
        out = []
        for b in reversed(self.svc.backups(dev.id)[-20:]):
            p = b["path"]
            label = "before the last write" if p == lw.get("before") else "after the last write" if p == lw.get("after") else ""
            out.append({"path": p, "time": b.get("time") or Path(p).stem, "label": label})
        return out

    # ------------------------------------------------------------ fixes
    def fix(self, kind: str, args: dict) -> dict:
        if kind == "read":
            r = self.svc.read_device(args["device_id"])
            return {"read": r.get("id", args["device_id"]), "model": r.get("model")}
        if kind == "accept-firmware":
            return self.accept_firmware(args["radio"])
        if kind == "shorten":
            ch = next(c for c in self.cfg.channels() if c["name"] == args["name"] and c["file"] == args["file"])
            new = args["new"][:16]
            self.cfg.upsert_channel(args["file"], {**{k: v for k, v in ch.items() if k != "file"}, "name": new}, args["name"])
            self._edited("channels", args["file"])
            return {"renamed": [args["name"], new]}
        raise ConfigError(f"unknown fix {kind!r}")
