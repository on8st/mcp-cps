# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Configuration management service: devices, backups, staging, profiles, controlled writes.

Used by the MCP server and the dashboard. State lives under a data directory
(default ~/.local/share/mcp-cps; see default_data_dir): backups/<device>/<time>.packed (+ .json), profiles/*.json.
Backups contain serial numbers and key tables: the directory is private (0700).
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from . import entities as E
from .codeplug import Codeplug, byte_diff, diff
from .session import PartialWriteError, RadioError, Session, WriteAuthorization, WriteUnconfirmedError
from .transport import TransportError, UdpTransport, UsbTransport, list_usb, wait_present

STALE_AFTER_S = 3600
# records the radio itself rewrites during normal use (E5: 0x05D byte 1 changed between reads)
VOLATILE_RECORDS = {"0x05D", "0x05B"}  # 0x05B bytes 92-93 change on every write (E6)


def verify_readback(expected: Codeplug, actual: Codeplug) -> dict:
    """Read-back check: identical except radio-maintained (volatile) records, which are reported."""
    bd = byte_diff(expected.to_plain(), actual.to_plain(), expected.img)
    foreign = {k: v for k, v in bd["per_record"].items() if k not in VOLATILE_RECORDS}
    return {"ok": not foreign and len(expected.to_plain()) == len(actual.to_plain()),
            "identical": bd["changed_bytes"] == 0, "radio_maintained_changes": {k: v for k, v in bd["per_record"].items() if k in VOLATILE_RECORDS},
            **({"unexpected_changes": foreign} if foreign else {})}


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


@dataclass
class Device:
    id: str  # "usb:<bus>-<addr>", "udp:<host>:<port>", or "file:<name>"
    connection: dict
    model: str | None = None
    radio_id: str | None = None  # hash of identify reply
    last_read: float | None = None
    last_backup: str | None = None
    status: str = "unknown"  # live | cached | stale | unavailable | offline-file
    error: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def public(self) -> dict:
        from dataclasses import fields as _f
        d = {f.name: copy.deepcopy(getattr(self, f.name)) for f in _f(self) if f.name != "lock"}
        d["freshness"] = self.freshness()
        return d

    def freshness(self) -> str:
        if self.connection.get("kind") == "file":
            return "offline-file"
        if self.last_read is None:
            return "unavailable" if self.status == "unavailable" else "not-read"
        return "stale" if time.time() - self.last_read > STALE_AFTER_S else "cached"


@dataclass
class Staged:
    token: str
    device_id: str
    base_sha256: str
    codeplug: Codeplug
    changes: list
    created: str
    approved_diff: list | None = None
    approved_by: str | None = None


def default_data_dir() -> Path:
    """The data folder: $MCP_CPS_DATA, else ~/.local/share/mcp-cps."""
    if os.environ.get("MCP_CPS_DATA"):
        return Path(os.environ["MCP_CPS_DATA"])
    return Path.home() / ".local/share/mcp-cps"


class Service:
    def __init__(self, data_dir: str | Path | None = None, transport_factory: Callable | None = None):
        self.data = Path(data_dir) if data_dir else default_data_dir()
        for sub in ("backups", "profiles", "files"):
            (self.data / sub).mkdir(parents=True, exist_ok=True)
        os.chmod(self.data, 0o700)
        self.devices: dict[str, Device] = {}
        self.codeplugs: dict[str, Codeplug] = {}
        self.staged: dict[str, Staged] = {}
        self.journal: list[dict] = []
        self._factory = transport_factory or self._default_transport
        self.retry_pause = 10.0 if transport_factory is None else 0.0
        self._load_state()

    # ------------------------------------------------------------ devices
    def _default_transport(self, conn: dict):
        if conn["kind"] == "usb":
            if conn.get("port_path"):
                wait_present(conn.get("pid"), conn["port_path"], timeout=conn.get("wait", 90))
                return UsbTransport(pid=conn.get("pid"), bus=conn.get("bus"), port_path=conn["port_path"])
            return UsbTransport(pid=conn.get("pid"), bus=conn.get("bus"), address=conn.get("address"))
        if conn["kind"] == "udp":
            return UdpTransport(conn["host"], conn["port"])
        raise TransportError(f"no transport for {conn['kind']}")

    def discover(self) -> list[dict]:
        try:
            seen = set()
            for d in list_usb():
                did = f"usb:{d['bus']}-{d['port_path'] or d['address']}"  # port-based: survives re-enumeration
                if did not in self.devices:
                    conn = {"kind": "usb", "driver": "hytera-h", "pid": d["pid"], "bus": d["bus"]}
                    conn.update({"port_path": d["port_path"]} if d["port_path"] else {"address": d["address"]})
                    self.devices[did] = Device(did, conn)
                self.devices[did].status = "connected"
                seen.add(did)
            for did, dev in self.devices.items():   # remembered from an earlier run, or unplugged: not there now
                if dev.connection.get("kind") == "usb" and did not in seen and not dev.lock.locked():
                    dev.status = "unavailable"
        except Exception as e:  # libusb missing etc.
            self.journal.append({"time": now(), "event": "usb-discovery-failed", "error": str(e)})
        return [d.public() for d in self.devices.values()]

    def add_network_device(self, host: str, port: int) -> dict:
        did = f"udp:{host}:{port}"
        self.devices.setdefault(did, Device(did, {"kind": "udp", "host": host, "port": port}))
        return self.devices[did].public()

    def _device(self, device_id: str) -> Device:
        if device_id not in self.devices:
            raise KeyError(f"unknown device {device_id}; call list_devices first")
        return self.devices[device_id]

    # ------------------------------------------------------------ reading
    def read_device(self, device_id: str) -> dict:
        dev = self._device(device_id)
        if dev.connection["kind"] == "file":
            return dev.public()
        if not dev.lock.acquire(timeout=1):
            raise RadioError(f"{device_id} is busy")
        try:
            info, blob = self._read_with_retry(dev)
            cp = Codeplug.from_packed(blob)
            dev.model, dev.radio_id, dev.last_read, dev.status, dev.error = info.model, info.serial_hint, time.time(), "live", None
            dev.last_backup = str(self._store_backup(dev, blob, info.model))
            self.codeplugs[device_id] = cp
            self.journal.append({"time": now(), "event": "read", "device": device_id, "sha256": hashlib.sha256(blob).hexdigest()})
            self._save_state()
            return dev.public()
        except (TransportError, RadioError, OSError) as e:
            dev.status, dev.error = "unavailable", str(e)
            raise
        finally:
            dev.lock.release()

    def _read_with_retry(self, dev: Device, attempts: int = 3):
        """Read sessions are safe to repeat. On a timeout the radio may reset and re-enumerate
        (seen 2026-12-13), so wait for it and try again."""
        last = None
        for k in range(attempts):
            try:
                t = self._factory(dev.connection)
            except TransportError as e:
                last = e
                time.sleep(self.retry_pause)
                continue
            try:
                return Session(t).read_packed()
            except (TransportError, RadioError) as e:
                last = e
                self.journal.append({"time": now(), "event": "read-retry", "device": dev.id, "attempt": k + 1, "error": str(e)})
            finally:
                try:
                    t.close()
                except Exception:
                    pass
            time.sleep(self.retry_pause)
        raise last

    def _store_backup(self, dev: Device, blob: bytes, model: str) -> Path:
        d = self.data / "backups" / dev.id.replace(":", "_")
        d.mkdir(parents=True, exist_ok=True)
        stamp = f"{dt.datetime.now():%Y%m%d-%H%M%S-%f}"
        n = 0
        while True:  # never overwrite a backup
            p = d / f"{stamp}{'-' + str(n) if n else ''}.packed"
            try:
                with open(p, "xb") as f:
                    f.write(blob)
                break
            except FileExistsError:
                n += 1
        os.chmod(p, 0o600)
        p.with_suffix(".json").write_text(json.dumps({"device": dev.id, "model": model, "radio_id": dev.radio_id,
                                                      "sha256": hashlib.sha256(blob).hexdigest(), "time": now()}))
        return p

    def backups(self, device_id: str | None = None) -> list[dict]:
        out = []
        for j in sorted((self.data / "backups").glob("*/*.json")):
            m = json.loads(j.read_text())
            if device_id is None or m["device"] == device_id:
                out.append({**m, "path": str(j.with_suffix(".packed"))})
        return out

    def codeplug(self, device_id: str) -> Codeplug:
        if device_id not in self.codeplugs:
            dev = self._device(device_id)
            if dev.last_backup and Path(dev.last_backup).exists():
                self.codeplugs[device_id] = Codeplug.from_packed(Path(dev.last_backup).read_bytes())
            else:
                raise KeyError(f"{device_id} has not been read yet; call read_configuration")
        return self.codeplugs[device_id]

    # ------------------------------------------------------------ offline files
    def import_codeplug(self, path: str, name: str | None = None) -> dict:
        raw = Path(path).expanduser().read_bytes()
        cp = Codeplug.from_packed(raw) if raw[:1] == b"\x5d" else Codeplug(raw)
        did = f"file:{name or Path(path).stem}"
        self.devices[did] = Device(did, {"kind": "file", "path": str(Path(path).expanduser())}, model=cp.model,
                                   status="offline-file", last_read=time.time())
        self.codeplugs[did] = cp
        return self.devices[did].public()

    def export_codeplug(self, device_id: str, path: str, fmt: str = "packed") -> dict:
        cp = self.codeplug(device_id)
        p = Path(path).expanduser()
        if fmt == "packed":
            p.write_bytes(cp.to_packed())
        elif fmt == "plain":
            p.write_bytes(cp.to_plain())
        elif fmt == "json":
            p.write_text(json.dumps(cp.to_dict(), indent=2, ensure_ascii=False))
        elif fmt == "yaml":
            import yaml
            p.write_text(yaml.safe_dump(cp.to_dict(), allow_unicode=True, sort_keys=False))
        else:
            raise ValueError("fmt must be packed, plain, json or yaml")
        os.chmod(p, 0o600)
        return {"path": str(p), "format": fmt, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}

    # ------------------------------------------------------------ staging
    def stage_changes(self, device_id: str, changes: list[dict]) -> dict:
        """changes: [{"op": "set"|"add"|"remove", "section": ..., "name"|"index": ..., "fields": {...}}]"""
        base = self.codeplug(device_id)
        cp = Codeplug(base.to_plain())
        for ch in changes:
            apply_change(cp, ch)
        token = hashlib.sha256(f"{device_id}{time.time()}{os.urandom(8).hex()}".encode()).hexdigest()[:16]
        st = Staged(token, device_id, base.sha256(), cp, changes, now())
        self.staged[token] = st
        return self.preview(token)

    def preview(self, token: str) -> dict:
        st = self.staged[token]
        base = self.codeplug(st.device_id)
        issues = [asdict(i) for i in st.codeplug.validate()]
        if not hasattr(st, "raw_packed"):          # edits (not a verbatim restore): mode-2 check
            bad = st.codeplug.untouchable_changes(base)
            if bad:
                issues.append({"severity": "error", "where": "image",
                               "message": f"edit changed data the SDK does not write: {bad}"})
        return {"token": token, "device": st.device_id, "base_sha256": st.base_sha256, "staged_sha256": st.codeplug.sha256(),
                "diff": full_diff(base, st.codeplug), "issues": issues,
                "writable": not any(i["severity"] == "error" for i in issues)}

    def stage_restore(self, device_id: str, backup_path: str) -> dict:
        """Stage writing a stored backup back VERBATIM (no re-encoding; PLAN E3). Same radio only."""
        dev = self._device(device_id)
        meta_p = Path(backup_path).with_suffix(".json")
        blob = Path(backup_path).read_bytes()
        meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
        if meta.get("radio_id") and dev.radio_id and meta["radio_id"] != dev.radio_id:
            raise ValueError("backup belongs to another radio")
        cp = Codeplug.from_packed(blob)
        token = hashlib.sha256(f"restore{device_id}{time.time()}{os.urandom(8).hex()}".encode()).hexdigest()[:16]
        st = Staged(token, device_id, self.codeplug(device_id).sha256(), cp, [], now())
        st.raw_packed = blob
        self.staged[token] = st
        res = self.preview(token)
        res["restore_of"] = backup_path
        return res

    def approve(self, token: str, approved_by: str) -> dict:
        """Record the human approval of a staged change (its semantic diff); returns the confirm phrase."""
        st = self.staged[token]
        dev = self._device(st.device_id)
        if dev.connection["kind"] == "file":
            raise ValueError("offline files are exported, not written")
        pv = self.preview(token)
        if not pv["writable"]:
            raise ValueError("staged change has validation errors")
        st.approved_diff = pv["diff"]
        st.approved_by = approved_by
        self.journal.append({"time": now(), "event": "approved", "token": token, "by": approved_by})
        return {"token": token, "confirm_phrase": f"WRITE {st.device_id} {token}", "approved_diff": pv["diff"]}

    def commit(self, token: str, confirm_phrase: str) -> dict:
        """Fresh backup -> rebase the approved changes onto it -> checks -> write -> read back -> compare.

        Rebase: the radio stores operating state in its codeplug (VOLATILE_RECORDS, E5), so the
        approved changes are re-applied to the fresh image instead of writing the staged image.
        Stops if the radio changed outside volatile records, or if the rebased semantic diff is not
        exactly the approved one.
        """
        st = self.staged[token]
        if getattr(st, "approved_diff", None) is None:
            raise ValueError("not approved: call approve_changes after the human has reviewed the diff")
        if confirm_phrase != f"WRITE {st.device_id} {token}":
            raise ValueError("confirm phrase does not match")
        dev = self._device(st.device_id)
        steps = []
        if getattr(st, "raw_packed", None) is not None:
            return self._commit_restore(st, dev, steps)
        base_before = Codeplug(self.codeplug(st.device_id).to_plain())
        self.read_device(st.device_id)  # fresh backup
        steps.append({"step": "backup", "ok": True, "path": dev.last_backup})
        fresh = self.codeplug(st.device_id)
        changed = byte_diff(base_before.to_plain(), fresh.to_plain(), base_before.img)["per_record"]
        foreign = {k: v for k, v in changed.items() if k not in VOLATILE_RECORDS}
        if foreign:
            steps.append({"step": "unchanged-check", "ok": False, "detail": f"radio changed since staging in {foreign}"})
            return {"ok": False, "steps": steps}
        steps.append({"step": "unchanged-check", "ok": True, "volatile_changes": changed})
        target = Codeplug(fresh.to_plain())
        for ch in st.changes:
            apply_change(target, ch)
        if full_diff(fresh, target) != st.approved_diff:  # the diff approve() recorded (preview: full_diff)
            steps.append({"step": "rebase", "ok": False, "detail": "rebased diff differs from the approved diff"})
            return {"ok": False, "steps": steps}
        if any(i.severity == "error" for i in target.validate()):
            steps.append({"step": "rebase", "ok": False, "detail": "rebased image fails validation"})
            return {"ok": False, "steps": steps}
        steps.append({"step": "rebase", "ok": True})
        packed = target.to_packed()
        auth = WriteAuthorization(dev.radio_id or "", hashlib.sha256(packed).hexdigest(), fresh.sha256())
        err = self._write_with_retry(dev, packed, auth)
        steps.append({"step": "write", "ok": err is None, **({"detail": err} if err else {})})
        if err:
            return {"ok": False, "steps": steps}
        self.read_device(st.device_id)
        after = self.codeplug(st.device_id)
        v = verify_readback(target, after)
        ok = v["ok"]
        steps.append({"step": "read-back-verify", **v})
        self.journal.append({"time": now(), "event": "commit", "token": token, "ok": ok, "by": st.approved_by})
        del self.staged[token]
        return {"ok": ok, "steps": steps}

    def _write_with_retry(self, dev: Device, blob: bytes, auth: WriteAuthorization, attempts: int = 4) -> str | None:
        """Write; retry ONLY if no write block reached the radio. Returns None or an error text."""
        import dataclasses
        for k in range(attempts):
            a = dataclasses.replace(auth, used=False)
            with dev.lock:
                try:
                    t = self._factory(dev.connection)
                except TransportError as e:
                    err = str(e)
                    time.sleep(self.retry_pause)
                    continue
                try:
                    Session(t).write_packed(blob, a, dev.radio_id)
                    return None
                except WriteUnconfirmedError as e:
                    # all blocks accepted; the radio resets instead of answering "leave" (E4). Never retry.
                    self.journal.append({"time": now(), "event": "write-unconfirmed", "device": dev.id, "detail": str(e)})
                    return None
                except PartialWriteError as e:
                    self.journal.append({"time": now(), "event": "PARTIAL-WRITE", "device": dev.id, "error": str(e)})
                    return (f"{e}. The radio may hold an incomplete codeplug: restore the latest backup "
                            f"(stage_restore with {dev.last_backup}) once it answers again.")
                except (TransportError, RadioError) as e:
                    err = str(e)
                    self.journal.append({"time": now(), "event": "write-retry", "device": dev.id, "attempt": k + 1, "error": err})
                finally:
                    try:
                        t.close()
                    except Exception:
                        pass
            time.sleep(self.retry_pause * 1.5)  # the radio may be resetting (seen E6/E4: USB gone ~10-25 s)
        return err

    def _commit_restore(self, st: Staged, dev: Device, steps: list) -> dict:
        self.read_device(st.device_id)
        steps.append({"step": "backup", "ok": True, "path": dev.last_backup})
        blob = st.raw_packed
        fresh = self.codeplug(st.device_id)
        target = Codeplug(st.codeplug.to_plain())
        target.adopt_radio_owned(fresh)  # as the CPS: never overwrite radio-owned regions
        if target.to_plain() != st.codeplug.to_plain():
            blob = target.to_packed()  # re-encode (accepted by the HP785, E7)
            st.codeplug = target
            steps.append({"step": "keep radio-owned regions", "ok": True, "re_encoded": True})
        auth = WriteAuthorization(dev.radio_id or "", hashlib.sha256(blob).hexdigest(), self.codeplug(st.device_id).sha256())
        err = self._write_with_retry(dev, blob, auth)
        steps.append({"step": "write (verbatim backup)", "ok": err is None, **({"detail": err} if err else {})})
        if err:
            return {"ok": False, "steps": steps}
        self.read_device(st.device_id)
        after = self.codeplug(st.device_id)
        v = verify_readback(st.codeplug, after)
        ok = v["ok"]
        steps.append({"step": "read-back-verify", **v})
        self.journal.append({"time": now(), "event": "restore", "token": st.token, "ok": ok, "by": st.approved_by})
        del self.staged[st.token]
        return {"ok": ok, "steps": steps}

    # ------------------------------------------------------------ profiles
    def save_profile(self, name: str, profile: dict) -> dict:
        validate_profile_shape(profile)
        p = self.data / "profiles" / f"{name}.json"
        p.write_text(json.dumps(profile, indent=2, ensure_ascii=False))
        return {"name": name, "path": str(p)}

    def get_profile(self, name: str) -> dict:
        return json.loads((self.data / "profiles" / f"{name}.json").read_text())

    def list_profiles(self) -> list[str]:
        return sorted(p.stem for p in (self.data / "profiles").glob("*.json"))

    def profile_from_device(self, device_id: str, name: str, channels: list[str] | None = None,
                            zones: list[str] | None = None, contacts: list[str] | None = None) -> dict:
        d = self.codeplug(device_id).to_dict()
        pick = lambda lst, names: [e for e in lst if names is None or e["name"] in names]
        prof = {"contacts": pick(d["contacts"], contacts),
                "digital_channels": pick(d["digital_channels"], channels),
                "analog_channels": pick(d["analog_channels"], channels),
                "zones": pick(d["zones"], zones)}
        return self.save_profile(name, prof)

    def stage_profile(self, device_id: str, profile_name: str) -> dict:
        changes = profile_to_changes(self.get_profile(profile_name), self.codeplug(device_id))
        todo = [c for c in changes if c["op"] != "unsupported"]
        res = self.stage_changes(device_id, todo)
        res["not_applied"] = [c for c in changes if c["op"] == "unsupported"]
        return res

    def stage_spec(self, device_id: str, path: str) -> dict:
        """Stage a YAML/JSON spec (same shape as a profile: contacts, digital_channels,
        analog_channels, zones) against a device: entries are upserted by name."""
        text = Path(path).expanduser().read_text()
        if path.endswith((".yaml", ".yml")):
            import yaml
            spec = yaml.safe_load(text)
        else:
            spec = json.loads(text)
        validate_profile_shape(spec)
        changes = profile_to_changes(spec, self.codeplug(device_id))
        res = self.stage_changes(device_id, [c for c in changes if c["op"] != "unsupported"])
        res["not_applied"] = [c for c in changes if c["op"] == "unsupported"]
        return res

    def build_changes(self, device_id: str, plan: dict) -> list[dict]:
        """The changes a build plan (mcp_cps.build) makes on this radio: the profile part upserted by name, then
        the device's own values (radio name, DMR ID), then the validated settings. Model must match the radio."""
        cp = self.codeplug(device_id)
        short = lambda m: next((x for x in ("HP785", "HM785") if str(m).upper().startswith(x)), str(m))
        if plan.get("model") and cp.model and short(plan["model"]) != short(cp.model):
            raise ValueError(f"plan is for a {plan['model']}, {device_id} is a {cp.model}")
        prof = {k: plan[k] for k in ("contacts", "digital_channels", "analog_channels", "zones", "scan_lists", "roam_lists")
                if plan.get(k)}
        changes = profile_to_changes(prof, cp)
        # what the radio's own layer leaves out (mcp_cps build 'remove'): taken off the radio by name; a contact only
        # when no channel on the radio transmits to it
        rm, have = plan.get("remove") or {}, cp.to_dict()
        for sec in ("zones", "scan_lists"):
            names = {x["name"] for x in have.get(sec) or []}
            changes += [{"op": "remove", "section": sec, "name": n} for n in rm.get(sec) or [] if n in names]
        tx = {c.get("tx_contact") for c in have.get("digital_channels") or []} | {
            c.get("tx_contact") for c in plan.get("digital_channels") or []}
        names = {x["name"] for x in have.get("contacts") or []}
        changes += [{"op": "remove", "section": "contacts", "name": n} for n in rm.get("contacts") or []
                    if n in names and n not in tx]
        cur = cp.to_dict().get("general", {})
        gen = {k: v for k, v in (plan.get("general") or {}).items() if str(cur.get(k)) != str(v)}
        if gen:
            changes.append({"op": "set", "section": "general", "fields": gen})
        from . import settings as S
        for s in plan.get("settings") or []:
            f = S.find(s["key"], S.model_of(cp))
            if not f.writable:
                continue                         # the build already left it out; a hand-edited plan cannot add it
            if S.read(cp, f) != s["value"]:
                changes.append({"op": "set", "section": "settings", "key": s["key"], "value": s["value"]})
        return changes

    def stage_build(self, device_id: str, path: str) -> dict:
        """Stage a build plan file (build/<radio>.plan.yaml) against one radio: diff, then approve and commit."""
        import yaml
        plan = yaml.safe_load(Path(path).expanduser().read_text(encoding="utf-8")) or {}
        changes = self.build_changes(device_id, plan)
        res = self.stage_changes(device_id, [c for c in changes if c["op"] != "unsupported"])
        res["not_applied"] = [c for c in changes if c["op"] == "unsupported"]
        return res

    def compliance(self, device_id: str, profile_name: str) -> dict:
        changes = profile_to_changes(self.get_profile(profile_name), self.codeplug(device_id))
        return {"device": device_id, "profile": profile_name, "compliant": not changes, "missing_or_different": changes}

    # ------------------------------------------------------------ state
    def _state_file(self) -> Path:
        return self.data / "devices.json"

    def _save_state(self):
        self._state_file().write_text(json.dumps({k: v.public() for k, v in self.devices.items() if v.connection["kind"] != "file"}))

    def _load_state(self):
        if self._state_file().exists():
            for k, v in json.loads(self._state_file().read_text()).items():
                v.pop("freshness", None)
                v["status"] = "cached"
                self.devices[k] = Device(**v)


def full_diff(a: Codeplug, b: Codeplug) -> list[dict]:
    """diff() (channels, contacts, zones, scan lists) plus what it does not cover: the radio's own values
    ('general': name, DMR ID) and every decoded setting. What the radio would really get, nothing that is only
    written differently (a scan list by index or by name)."""
    from . import settings as S
    out = diff(a, b)
    ga, gb = a.to_dict().get("general", {}), b.to_dict().get("general", {})
    for k in sorted(ga.keys() | gb.keys()):
        if ga.get(k) != gb.get(k):
            out.append({"section": "general", "name": k, "change": "modified", "field": k, "old": ga.get(k), "new": gb.get(k)})
    if a.to_plain() != b.to_plain():
        for f in S.fields(S.model_of(a)):
            if not f.decoded:
                continue
            try:
                va, vb = S.read(a, f), S.read(b, f)
            except (KeyError, IndexError):
                continue
            if va != vb:
                out.append({"section": "settings", "name": f.label, "key": f.key, "change": "modified",
                            "field": "value", "old": va, "new": vb})
    return out


def changes_diff(cp: Codeplug, changes: list[dict]) -> list[dict]:
    """What these changes really do to this codeplug (full_diff of before and after); nothing is staged."""
    after = Codeplug(cp.to_plain())
    for ch in changes:
        apply_change(after, ch)
    return full_diff(cp, after)


# ------------------------------------------------------------------ change application
SECTIONS = {"digital_channels": (E.DIGITAL_CHANNELS, E.DigitalChannel), "analog_channels": (E.ANALOG_CHANNELS, E.AnalogChannel),
            "contacts": (E.CONTACTS, E.Contact)}


def _find(cp: Codeplug, section: str, name: str | None, index: int | None) -> int:
    if index is not None:
        return index
    lst = getattr(cp, section)()
    names = [x[0].name if isinstance(x, tuple) else x.name for x in lst]
    if names.count(name) != 1:
        raise KeyError(f"{section}: {names.count(name)} entries named {name!r}")
    return names.index(name)


def _resolve_member(cp: Codeplug, m: str) -> E.ChannelRef:
    if m == "<selected>":
        return E.ChannelRef("selected", None)
    kind, _, name = m.partition(":")
    lst = cp.digital_channels() if kind == "digital" else cp.analog_channels()
    idx = [c.name for c in lst].index(name)
    return E.ChannelRef(kind, idx)


def apply_change(cp: Codeplug, ch: dict) -> None:
    op, sec = ch["op"], ch["section"]
    fields = dict(ch.get("fields", {}))
    if sec == "digital_channels" and isinstance(fields.get("tx_contact"), str):
        fields["tx_contact"] = [c.name for c in cp.contacts()].index(fields["tx_contact"])
    if sec == "digital_channels" and isinstance(fields.get("rx_group"), str):
        fields["rx_group"] = [g["name"] for g in cp.rx_groups()].index(fields["rx_group"]) + 1
    if sec == "digital_channels" and fields.get("rx_group", 0) is None:
        fields["rx_group"] = 0
    if sec in ("digital_channels", "analog_channels") and isinstance(fields.get("scan_list"), str):
        fields["scan_list"] = [s.name for s, _ in cp.scan_lists()].index(fields["scan_list"])
    if sec == "general":
        if "radio_name" in fields:
            cp.set_radio_name(fields["radio_name"])
        if "radio_id" in fields:
            cp.set_radio_id(int(fields["radio_id"]))
        return
    if sec == "settings":                 # catalogue fields from the CPS page sweeps (hytera_sdk.settings)
        from . import settings as S
        if op != "set":
            raise ValueError("settings: only 'set'")
        f = S.find(ch["key"], S.model_of(cp))
        S.write(cp, f, ch["value"], ch.get("entry"))
        return
    if sec == "quick_texts":
        if op != "set":
            raise ValueError("quick texts: only 'set' of an existing entry (add/remove not verified yet)")
        cp.set_quick_text(int(ch["index"]), fields["text"])
        return
    if sec == "rx_groups":
        names = [c.name for c in cp.contacts()]
        if op == "add":
            cp.add_rx_group(fields["name"], [names.index(m) for m in fields.get("members", [])],
                            ch.get("template_index", 0))
            return
        i = [g["name"] for g in cp.rx_groups()].index(ch["name"])
        if op == "remove":
            cp.remove_rx_group(i)
            return
        cp.set_rx_group_members(i, [names.index(m) for m in fields["members"]])
        return
    if sec in SECTIONS:
        rtype, _cls = SECTIONS[sec]
        if op == "set":
            i = _find(cp, sec, ch.get("name"), ch.get("index"))
            obj = E.with_changes(getattr(cp, sec)()[i], **fields)
            {"digital_channels": cp.set_digital_channel, "analog_channels": cp.set_analog_channel,
             "contacts": cp.set_contact}[sec](i, obj)
        elif op == "add":
            {"digital_channels": cp.add_digital_channel, "analog_channels": cp.add_analog_channel,
             "contacts": cp.add_contact}[sec](ch.get("template_index", 0), **fields)
        elif op == "remove":
            i = _find(cp, sec, ch.get("name"), ch.get("index"))
            if sec == "contacts":
                cp.remove_contact(i)
            else:
                cp.remove_channel("digital" if sec == "digital_channels" else "analog", i,
                                  force_from_lists=bool(ch.get("also_from_zones")))
        else:
            raise ValueError(f"unknown op {op}")
    elif sec == "scan_lists" and op == "add":
        n = cp.add_scan_list(fields["name"], [_resolve_member(cp, m) for m in fields.get("members", [])], ch.get("template_index", 0))
        if fields.get("priority"):
            cp.set_scan_priority(n, [None if p is None else _resolve_member(cp, p) for p in fields["priority"]])
    elif sec == "scan_lists" and op == "remove":
        cp.remove_scan_list(_find(cp, "scan_lists", ch.get("name"), ch.get("index")))
    elif sec == "scan_lists" and op == "set":
        i = _find(cp, "scan_lists", ch.get("name"), ch.get("index"))
        members = [_resolve_member(cp, m) for m in fields["members"]] if "members" in fields else None
        if members is not None:                      # a priority channel leaving the list is cleared first
            keep = [p if p is None or p.kind == "selected" or p in members else None for p in cp.scan_priority(i)]
            if keep != cp.scan_priority(i):
                cp.set_scan_priority(i, keep)
        cp.set_scan_list(i, fields.get("name"), members)
        if "priority" in fields:
            cp.set_scan_priority(i, [None if p is None else _resolve_member(cp, p) for p in fields["priority"]])
    elif sec == "roam_lists" and op in ("add", "set"):
        names = [c.name for c in cp.digital_channels()]
        members = None
        if "members" in fields:
            members = [None if m == "<selected>" else names.index(m.partition(":")[2]) for m in fields["members"]]
        keys = {k: fields[k] for k in ROAM_KEYS if k in fields}
        if op == "add":
            base = cp.roam_lists()[ch.get("template_index", 0)][0]
            cp.add_roam_list(E.with_changes(base, name=fields["name"], **keys), members, ch.get("template_index", 0))
        else:
            i = _find(cp, "roam_lists", ch.get("name"), ch.get("index"))
            r = cp.roam_lists()[i][0]
            new_r = E.with_changes(r, **({"name": fields["name"]} if "name" in fields else {}), **keys)
            cp.set_roam_list(i, new_r if new_r != r else None, members)
    elif sec == "channel_roam" and op == "set":
        i = [c.name for c in cp.digital_channels()].index(ch["name"])
        rl = fields.get("roam_list")
        idx = None if rl is None else [r.name for r, _ in cp.roam_lists()].index(rl)
        cp.set_channel_roam(i, idx, bool(fields.get("auto_start_roam", True)))
    elif sec == "zones" and op == "add":
        cp.add_zone(fields["name"], [_resolve_member(cp, m) for m in fields.get("members", [])], ch.get("template_index", 0))
    elif sec == "zones" and op == "remove":
        cp.remove_zone(_find(cp, "zones", ch.get("name"), ch.get("index")))
    elif sec == "zones":
        i = _find(cp, "zones", ch.get("name"), ch.get("index"))
        z, _cl = cp.zones()[i]
        members = [_resolve_member(cp, m) for m in fields["members"]] if "members" in fields else None
        cp.set_zone(i, E.with_changes(z, name=fields["name"]) if "name" in fields else None, members)
    else:
        raise ValueError(f"section {sec} not editable yet")


def _check_unreferenced(cp: Codeplug, sec: str, i: int):
    kind = "digital" if sec == "digital_channels" else "analog"
    for z, cl in cp.zones() + cp.scan_lists():
        if any(m.kind == kind and m.index == i for m in cl.members):
            raise ValueError(f"channel is used in {z.name!r}; remove it there first")
        if any(m.kind == kind and m.index is not None and m.index > i for m in cl.members):
            raise ValueError("removing a channel before others still referenced by index is not supported yet")
    if kind == "digital":                     # roam lists point at digital channels by position: never leave them dangling
        for r, m in cp.roam_lists():
            if any(x is not None and x >= i for x in m.members):
                raise ValueError(f"digital channel {i} (or a later one) is in roam list {r.name!r}; "
                                 "take it out of the roam list first")


def validate_profile_shape(p: dict):
    allowed = {"contacts", "digital_channels", "analog_channels", "zones", "model", "scan_lists", "network",
               "rx_groups", "general", "quick_texts", "roam_lists"}  # general/network/model are per device: never applied from a profile
    bad = set(p) - allowed
    if bad:
        raise ValueError(f"unknown profile sections {bad}")


ROAM_KEYS = ("rssi_threshold_dbm", "rssi_offset_db", "interval_s", "active_site_roam", "return_to_selected_ch",
             "follow_all_master_site_config", "roaming_stay")
DEVICE_SPECIFIC = {"power", "scan_list", "rx_group", "roam_list"}  # index-valued or per-device  # kept per device unless the profile says otherwise explicitly


def profile_to_changes(profile: dict, cp: Codeplug) -> list[dict]:
    """Semantic upsert by name: missing entries are added, differing shared fields set.

    Device-specific values (DEVICE_SPECIFIC, and anything not in the profile) are preserved.
    References are by name and re-resolved on the target (contacts before channels before zones).
    """
    cur = cp.to_dict()
    out = []
    for sec in ("contacts", "digital_channels", "analog_channels"):
        have = {e["name"]: e for e in cur[sec]}
        for e in profile.get(sec, []):
            fields = {k: v for k, v in e.items() if k not in ("name", "kind", "unverified") and k not in DEVICE_SPECIFIC}
            if e["name"] not in have:
                out.append({"op": "add", "section": sec, "fields": {"name": e["name"], **fields}})
            else:
                diffs = {k: v for k, v in fields.items() if have[e["name"]].get(k) != v}
                if diffs:
                    out.append({"op": "set", "section": sec, "name": e["name"], "fields": diffs})
    groups = {g["name"]: g for g in cur.get("rx_groups", [])}
    for g in profile.get("rx_groups", []):
        if g["name"] not in groups:
            out.append({"op": "unsupported", "section": "rx_groups", "name": g["name"], "note": "adding RX groups not implemented yet"})
        elif groups[g["name"]]["members"] != g["members"]:
            out.append({"op": "set", "section": "rx_groups", "name": g["name"], "fields": {"members": g["members"]}})
    zones = {z["name"]: z for z in cur["zones"]}
    for z in profile.get("zones", []):
        if z["name"] not in zones:
            out.append({"op": "add", "section": "zones", "fields": {"name": z["name"], "members": z["members"]}})
        elif zones[z["name"]]["members"] != z["members"]:
            out.append({"op": "set", "section": "zones", "name": z["name"], "fields": {"members": z["members"]}})
    slists = {s["name"]: s for s in cur.get("scan_lists", [])}
    for s in profile.get("scan_lists", []):
        # priority channels 1 and 2 ("<selected>" or "digital:NAME"/"analog:NAME"): set only when the profile names them
        prio = [p or None for p in (list(s["priority"]) + [None, None])[:2]] if "priority" in s else None
        if s["name"] not in slists:
            f = {"name": s["name"], "members": s["members"]}
            if prio and any(prio):
                f["priority"] = prio
            out.append({"op": "add", "section": "scan_lists", "fields": f})
        else:
            f = {}
            if slists[s["name"]]["members"] != s["members"]:
                f["members"] = s["members"]
            if prio is not None and (slists[s["name"]].get("priority") or [None, None]) != prio:
                f["priority"] = prio
            if f:
                out.append({"op": "set", "section": "scan_lists", "name": s["name"], "fields": f})
    # roam lists (members '<selected>' + 'digital:NAME'), by name; a member channel then points at its list
    rlists = {r["name"]: r for r in cur.get("roam_lists", [])}
    # a radio list the profile does not name, and no channel uses, is reused (renamed) before a list is added:
    # every Hytera image carries the CPS's default 'Roam List 1'
    used = {c.get("roam_list") for c in cur["digital_channels"]}
    named = {r["name"] for r in profile.get("roam_lists", [])}
    spare = [r["name"] for r in cur.get("roam_lists", []) if r["name"] not in named and r["name"] not in used]
    roam_of = {}
    for r in profile.get("roam_lists", []):
        want = {k: r[k] for k in ROAM_KEYS if k in r}
        mem = list(r.get("members") or [])
        have = rlists.get(r["name"])
        if have is None and spare:
            old = spare.pop(0)
            out.append({"op": "set", "section": "roam_lists", "name": old,
                        "fields": {"name": r["name"], **want, "members": mem}})
        elif have is None:
            out.append({"op": "add", "section": "roam_lists", "fields": {"name": r["name"], **want, "members": mem}})
        else:
            hm = ["<selected>" if m == "<selected>" else f"digital:{m}" for m in have["members"]]
            diff = {k: v for k, v in want.items() if have.get(k) != v}
            if hm != mem:
                diff["members"] = mem
            if diff:
                out.append({"op": "set", "section": "roam_lists", "name": r["name"], "fields": diff})
        for m in mem:
            if m != "<selected>":
                roam_of[m.partition(":")[2]] = (r["name"], bool(r.get("auto_start_roam", True)))
    # quick texts are positional: set the existing ones that differ; more than the radio holds -> 'add',
    # which apply_change refuses until adding is verified
    have_qt = cur.get("quick_texts", [])
    for i, text in enumerate(profile.get("quick_texts", [])):
        if i < len(have_qt):
            if have_qt[i] != text:
                out.append({"op": "set", "section": "quick_texts", "index": i, "fields": {"text": text}})
        else:
            out.append({"op": "add", "section": "quick_texts", "fields": {"text": text}})
    # each channel's own scan list, set AFTER the lists exist; by name (resolved in apply_change)
    final_lists = {s["name"] for s in cur.get("scan_lists", [])} | {s["name"] for s in profile.get("scan_lists", [])}
    cur_sl = {sec: {e["name"]: e.get("scan_list") for e in cur[sec]} for sec in ("digital_channels", "analog_channels")}
    for sec in ("digital_channels", "analog_channels"):
        for e in profile.get(sec, []):
            want = e.get("scan_list")
            if sec == "digital_channels" and e["name"] in roam_of:
                continue                                   # a channel holds one list: its roam list wins
            if isinstance(want, str) and want in final_lists and cur_sl[sec].get(e["name"]) != want:
                out.append({"op": "set", "section": sec, "name": e["name"], "fields": {"scan_list": want}})
    cur_d = {e["name"]: e for e in cur["digital_channels"]}
    for name, (rl, auto) in roam_of.items():
        c = cur_d.get(name, {})
        u = c.get("unverified") or {}
        if c.get("roam_list") != rl or u.get("auto_start_roam") != auto or not u.get("ip_multi_site_connect"):
            out.append({"op": "set", "section": "channel_roam", "name": name,
                        "fields": {"roam_list": rl, "auto_start_roam": auto}})
    return out
