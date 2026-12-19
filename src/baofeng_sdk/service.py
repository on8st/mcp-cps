# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Devices, backups, staging and guarded writes for radios on a serial cable (decision 0009).

Same shape as hytera_sdk.service.Service, so the dashboard and the MCP tools treat both alike:
discover / read_device / codeplug / backups / stage_build / stage_restore / preview / approve / commit.

A cable is a device ("cable:<port>") until a radio on it is read; the radio then becomes its own device
("serial:<model>") that remembers the port. The same cable may carry another radio later: reading tells.
A write: fresh read (the backup) -> the radio must be the same model and unchanged where the write goes (channel
area; each settings byte to change still holds its old value) -> rebuild on the fresh image -> the diff must equal the
approved one -> write only the blocks that change -> read back -> the written parts must equal the target.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

from . import families as FAM
from .common import RadioImage, diff
from .link import LinkError, SerialLink, list_ports


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


@dataclass
class Device:
    id: str
    connection: dict
    model: str | None = None
    radio_id: str | None = None
    last_read: float | None = None
    last_backup: str | None = None
    status: str = "unknown"
    error: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def public(self) -> dict:
        d = {k: copy.deepcopy(v) for k, v in self.__dict__.items() if k != "lock"}
        d["freshness"] = "not-read" if self.last_read is None else (
            "stale" if time.time() - self.last_read > 3600 else "cached")
        return d


@dataclass
class Staged:
    token: str
    device_id: str
    base_sha256: str
    codeplug: RadioImage
    plan: dict | None
    created: str
    restore_of: str | None = None
    approved_diff: list | None = None
    approved_by: str | None = None


def radio_id(model: str) -> str:
    """These radios give no serial number over the cable: the fingerprint is the model, so one radio per model
    (H: a second radio of the same model is the same radio to the dashboard; a write still checks it first)."""
    fam = FAM.by_model(model.split(" (")[0].replace("WAVEX ", ""))
    short = fam.MODEL if fam else model
    return "bf-" + hashlib.sha256(short.encode()).hexdigest()[:10]


def short(model: str | None) -> str | None:
    if not model:
        return None
    m = str(model).upper()
    if m.startswith("WAVEX DM-32") or m.startswith("DM-32"):
        return "DM-32"
    if m.startswith("UV-5R MINI"):
        return "UV-5R Mini"
    return None


class SerialService:
    def __init__(self, data_dir: str | Path, link_factory: Callable | None = None, ports: Callable | None = None):
        self.data = Path(data_dir)
        (self.data / "serial-backups").mkdir(parents=True, exist_ok=True)
        self.devices: dict[str, Device] = {}
        self.codeplugs: dict[str, RadioImage] = {}
        self.staged: dict[str, Staged] = {}
        self.journal: list[dict] = []
        self._link = link_factory or SerialLink
        self._ports = ports or (lambda: [] if os.environ.get("MCP_CPS_NO_SERIAL") else list_ports())
        self.settle = None if link_factory is None else 0.0    # pause between sessions: the family's own, or none
        self._load_state()

    # ------------------------------------------------------------ devices
    def _state_file(self) -> Path:
        return self.data / "serial-devices.json"

    def _save_state(self):
        self._state_file().write_text(json.dumps({k: v.public() for k, v in self.devices.items()
                                                  if v.connection["kind"] == "serial"}))

    def _load_state(self):
        try:
            for k, v in json.loads(self._state_file().read_text()).items():
                v.pop("freshness", None)
                v["status"] = "unavailable"
                self.devices[k] = Device(**v)
        except (OSError, ValueError, TypeError):
            pass

    def discover(self) -> list[dict]:
        try:
            ports = set(self._ports())
        except Exception as e:
            self.journal.append({"time": now(), "event": "serial-discovery-failed", "error": str(e)})
            ports = set()
        claimed = set()
        owner: dict[str, Device] = {}               # a cable carries one radio: the one read on it last
        for d in self.devices.values():
            if d.connection["kind"] == "serial" and d.connection.get("port") in ports:
                p = d.connection["port"]
                if p not in owner or (d.last_read or 0) > (owner[p].last_read or 0):
                    owner[p] = d
        for d in self.devices.values():
            if d.connection["kind"] == "serial":
                here = owner.get(d.connection.get("port")) is d
                if not d.lock.locked():
                    d.status = "connected" if here else "unavailable"
                if here:
                    claimed.add(d.connection["port"])
        for p in ports:
            cid = "cable:" + Path(p).name
            if cid not in self.devices:
                self.devices[cid] = Device(cid, {"kind": "cable", "port": p})
            self.devices[cid].status = "connected"
            self.devices[cid].connection["claimed"] = p in claimed
        for cid, d in list(self.devices.items()):
            if d.connection["kind"] == "cable" and d.connection["port"] not in ports:
                del self.devices[cid]
        return [d.public() for d in self.devices.values()]

    def _device(self, device_id: str) -> Device:
        if device_id not in self.devices:
            raise KeyError(f"unknown device {device_id}")
        return self.devices[device_id]

    def _pause(self, fam) -> None:
        time.sleep(fam.SETTLE_S if self.settle is None else self.settle)

    # ------------------------------------------------------------ reading
    def _probe(self, port: str, prefer: str | None = None) -> RadioImage:
        """Read whatever radio is on this cable: the family it was last time first, then the others."""
        order = sorted(FAM.FAMILIES, key=lambda f: f.MODEL != prefer)
        errors = []
        for k, fam in enumerate(order):
            if k:
                self._pause(fam)
            link = self._link(port)
            try:
                img = fam.read(link)
            except (IOError, OSError) as e:
                errors.append(f"{fam.MODEL}: {e}")
                img = None
            finally:
                link.close()
            if img is not None:
                return img
        raise LinkError("no radio answered on " + Path(port).name + (f" ({'; '.join(errors)})" if errors else
                        ": radio off, cable not fully in, or a model mcp-cps does not know"))

    def read_device(self, device_id: str) -> dict:
        """Read the radio on this cable (or this radio's cable): the radio's device gets the image and a backup.
        Returns that device (it may be another one than asked: the cable now carries another radio)."""
        dev = self._device(device_id)
        port = dev.connection["port"]
        if not dev.lock.acquire(timeout=1):
            raise LinkError(f"{device_id} is busy")
        try:
            img = self._probe(port, short(dev.model))
        except (LinkError, OSError) as e:
            dev.error = str(e)
            if dev.connection["kind"] == "serial":
                dev.status = "unavailable"
            raise LinkError(str(e)) from None
        finally:
            dev.lock.release()
        model = short(img.model)
        rid = "serial:" + model.lower().replace(" ", "-")
        for other in self.devices.values():                 # the cable now belongs to this radio
            if other.connection["kind"] == "serial" and other.id != rid and other.connection.get("port") == port:
                other.status = "unavailable"
        rdev = self.devices.get(rid) or Device(rid, {"kind": "serial", "port": port, "family": img.family})
        self.devices[rid] = rdev
        rdev.connection["port"] = port
        rdev.model, rdev.radio_id, rdev.last_read, rdev.status, rdev.error = img.model, radio_id(model), time.time(), \
            "connected", None
        rdev.last_backup = str(self._store_backup(rdev, img))
        self.codeplugs[rid] = img
        self.journal.append({"time": now(), "event": "read", "device": rid, "sha256": img.sha256()})
        self._save_state()
        return rdev.public()

    def _store_backup(self, dev: Device, img: RadioImage) -> Path:
        d = self.data / "serial-backups" / dev.id.replace(":", "_")
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        stamp = f"{dt.datetime.now():%Y%m%d-%H%M%S-%f}"
        n = 0
        blob = img.to_bytes()
        while True:
            p = d / f"{stamp}{'-' + str(n) if n else ''}.bfimg"
            try:
                with open(p, "xb") as f:
                    f.write(blob)
                break
            except FileExistsError:
                n += 1
        os.chmod(p, 0o600)
        p.with_suffix(".json").write_text(json.dumps({"device": dev.id, "model": img.model, "radio_id": dev.radio_id,
                                                      "sha256": hashlib.sha256(blob).hexdigest(), "time": now()}))
        return p

    def backups(self, device_id: str | None = None) -> list[dict]:
        out = []
        for j in sorted((self.data / "serial-backups").glob("*/*.json")):
            m = json.loads(j.read_text())
            if device_id is None or m["device"] == device_id:
                out.append({**m, "path": str(j.with_suffix(".bfimg"))})
        return out

    def codeplug(self, device_id: str) -> RadioImage:
        if device_id not in self.codeplugs:
            dev = self._device(device_id)
            if dev.last_backup and Path(dev.last_backup).exists():
                self.codeplugs[device_id] = RadioImage.from_bytes(Path(dev.last_backup).read_bytes())
            else:
                raise KeyError(f"{device_id} has not been read yet")
        return self.codeplugs[device_id]

    # ------------------------------------------------------------ building and staging
    def target(self, device_id: str, plan: dict, base: RadioImage | None = None) -> tuple[RadioImage, list[dict]]:
        base = base or self.codeplug(device_id)
        if plan.get("model") and short(plan["model"]) != short(base.model):
            raise ValueError(f"plan is for a {plan['model']}, {device_id} is a {base.model}")
        return base.codec.build(plan, base)

    def plan_diff(self, device_id: str, plan: dict) -> list[dict]:
        base = self.codeplug(device_id)
        return diff(base, self.target(device_id, plan, base)[0])

    def _stage(self, device_id: str, img: RadioImage, plan: dict | None, restore_of: str | None = None) -> dict:
        token = hashlib.sha256(f"{device_id}{time.time()}{os.urandom(8).hex()}".encode()).hexdigest()[:16]
        self.staged[token] = Staged(token, device_id, self.codeplug(device_id).sha256(), img, plan, now(), restore_of)
        res = self.preview(token)
        if restore_of:
            res["restore_of"] = restore_of
        return res

    def stage_build(self, device_id: str, path: str) -> dict:
        plan = yaml.safe_load(Path(path).expanduser().read_text(encoding="utf-8")) or {}
        img, left = self.target(device_id, plan)
        res = self._stage(device_id, img, plan)
        res["not_applied"] = left
        return res

    def stage_restore(self, device_id: str, backup_path: str) -> dict:
        dev = self._device(device_id)
        meta = Path(backup_path).with_suffix(".json")
        m = json.loads(meta.read_text()) if meta.exists() else {}
        if m.get("radio_id") and dev.radio_id and m["radio_id"] != dev.radio_id:
            raise ValueError("backup belongs to another radio")
        src = RadioImage.from_bytes(Path(backup_path).read_bytes())
        base = self.codeplug(device_id)
        return self._stage(device_id, base.codec.with_regions(base, src), None, restore_of=backup_path)

    def preview(self, token: str) -> dict:
        st = self.staged[token]
        base = self.codeplug(st.device_id)
        issues = [i.__dict__ for i in st.codeplug.validate()]
        return {"token": token, "device": st.device_id, "base_sha256": st.base_sha256,
                "staged_sha256": st.codeplug.sha256(), "diff": diff(base, st.codeplug), "issues": issues,
                "writable": not any(i["severity"] == "error" for i in issues)}

    def approve(self, token: str, approved_by: str) -> dict:
        st = self.staged[token]
        pv = self.preview(token)
        if not pv["writable"]:
            raise ValueError("staged change has validation errors")
        st.approved_diff, st.approved_by = pv["diff"], approved_by
        self.journal.append({"time": now(), "event": "approved", "token": token, "by": approved_by})
        return {"token": token, "confirm_phrase": f"WRITE {st.device_id} {token}", "approved_diff": pv["diff"]}

    def commit(self, token: str, confirm_phrase: str) -> dict:
        st = self.staged[token]
        if st.approved_diff is None:
            raise ValueError("not approved")
        if confirm_phrase != f"WRITE {st.device_id} {token}":
            raise ValueError("confirm phrase does not match")
        dev = self._device(st.device_id)
        base = self.codeplug(st.device_id)
        fam = base.codec
        steps: list[dict] = []
        try:
            fresh = self._read_for_write(dev, fam)
        except (LinkError, OSError) as e:
            return {"ok": False, "steps": [{"step": "backup", "ok": False, "detail": str(e)}]}
        steps.append({"step": "backup", "ok": True, "path": dev.last_backup})
        if short(fresh.model) != short(base.model) or fresh.family != base.family:
            steps.append({"step": "unchanged-check", "ok": False, "detail": f"another radio is on the cable: {fresh.model}"})
            return {"ok": False, "steps": steps}
        if fresh.model != base.model:
            steps.append({"step": "unchanged-check", "ok": False,
                          "detail": f"firmware changed ({base.model} -> {fresh.model}): check it first"})
            return {"ok": False, "steps": steps}
        if fam.write_regions(fresh) != fam.write_regions(base):
            steps.append({"step": "unchanged-check", "ok": False, "detail": "the radio was changed since the diff"})
            return {"ok": False, "steps": steps}
        target = fam.with_regions(fresh, st.codeplug) if st.plan is None else fam.build(st.plan, fresh)[0]
        moved = fam.settings_moved(base, fresh, target)
        if moved:
            steps.append({"step": "unchanged-check", "ok": False, "detail": f"settings changed on the radio at {moved}"})
            return {"ok": False, "steps": steps}
        steps.append({"step": "unchanged-check", "ok": True})
        if diff(fresh, target) != st.approved_diff:
            steps.append({"step": "rebase", "ok": False, "detail": "the diff on the fresh read differs from the approved one"})
            return {"ok": False, "steps": steps}
        steps.append({"step": "rebase", "ok": True})
        link = self._link(dev.connection["port"])
        try:
            done = fam.write(link, fresh, target)
            steps.append({"step": "write", "ok": True, "written": done})
        except (IOError, OSError) as e:
            steps.append({"step": "write", "ok": False, "detail": f"{e}. Restore the backup {dev.last_backup} "
                                                                  "once the radio answers again."})
            self.journal.append({"time": now(), "event": "PARTIAL-WRITE", "device": dev.id, "error": str(e)})
            return {"ok": False, "steps": steps}
        finally:
            link.close()
        self._pause(fam)
        try:
            after = self._read_for_write(dev, fam)
        except (LinkError, OSError) as e:
            steps.append({"step": "read-back-verify", "ok": False, "detail": str(e)})
            return {"ok": False, "steps": steps}
        ok = fam.write_regions(after) == fam.write_regions(target) and not diff(target, after)
        steps.append({"step": "read-back-verify", "ok": ok, **({} if ok else {"unexpected_changes": diff(target, after)})})
        self.journal.append({"time": now(), "event": "restore" if st.plan is None else "commit", "token": token,
                             "ok": ok, "by": st.approved_by})
        del self.staged[token]
        return {"ok": ok, "steps": steps}

    def _read_for_write(self, dev: Device, fam) -> RadioImage:
        link = self._link(dev.connection["port"])
        try:
            img = fam.read(link)
        finally:
            link.close()
        if img is None:
            raise LinkError(f"the {fam.MODEL} did not answer")
        dev.last_read, dev.status = time.time(), "connected"
        dev.last_backup = str(self._store_backup(dev, img))
        self.codeplugs[dev.id] = img
        self._save_state()
        return img
