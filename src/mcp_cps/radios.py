# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""One door to every radio family's service (decision 0009): the Hytera service (USB / UDP) and the serial-cable
service (baofeng_sdk). The dashboard talks to this; each call goes to the service that owns the device or token.
Anything only the Hytera service has (profiles, exports, the MCP tools' extras) passes straight through."""
from __future__ import annotations

from pathlib import Path


class Radios:
    def __init__(self, hytera, serial=None):
        from baofeng_sdk.service import SerialService
        self.hytera = hytera
        self.serial = serial if serial is not None else SerialService(hytera.data)
        self.data = hytera.data

    def __getattr__(self, name):
        return getattr(self.hytera, name)

    # ------------------------------------------------------------ routing
    def _svc(self, device_id: str):
        return self.serial if str(device_id).startswith(("serial:", "cable:")) else self.hytera

    def _tok(self, token: str):
        return self.serial if token in self.serial.staged else self.hytera

    @property
    def devices(self) -> dict:
        return {**self.hytera.devices, **self.serial.devices}

    @property
    def staged(self) -> dict:
        return {**self.hytera.staged, **self.serial.staged}

    @property
    def journal(self) -> list:
        return self.hytera.journal + self.serial.journal

    # ------------------------------------------------------------ the dashboard's calls
    def discover(self) -> list[dict]:
        return self.hytera.discover() + self.serial.discover()

    def _device(self, device_id: str):
        return self._svc(device_id)._device(device_id)

    def read_device(self, device_id: str) -> dict:
        return self._svc(device_id).read_device(device_id)

    def codeplug(self, device_id: str):
        return self._svc(device_id).codeplug(device_id)

    def backups(self, device_id: str | None = None) -> list[dict]:
        if device_id is None:
            return self.hytera.backups() + self.serial.backups()
        return self._svc(device_id).backups(device_id)

    def stage_build(self, device_id: str, path: str) -> dict:
        return self._svc(device_id).stage_build(device_id, path)

    def stage_restore(self, device_id: str, backup_path: str) -> dict:
        return self._svc(device_id).stage_restore(device_id, backup_path)

    def preview(self, token: str) -> dict:
        return self._tok(token).preview(token)

    def approve(self, token: str, approved_by: str) -> dict:
        return self._tok(token).approve(token, approved_by)

    def commit(self, token: str, confirm_phrase: str) -> dict:
        return self._tok(token).commit(token, confirm_phrase)

    def plan_diff(self, device_id: str, plan: dict) -> list[dict]:
        """What building this plan would change on the radio (nothing is staged)."""
        if self._svc(device_id) is self.serial:
            return self.serial.plan_diff(device_id, plan)
        from hytera_sdk.service import changes_diff
        cp = self.hytera.codeplug(device_id)
        return changes_diff(cp, [c for c in self.hytera.build_changes(device_id, plan) if c["op"] != "unsupported"])

    def changed_since(self, device_id: str, backup_path: str) -> bool:
        """True when the radio now differs from that backup (someone changed it outside the dashboard)."""
        cp = self.codeplug(device_id)
        if self._svc(device_id) is self.serial:
            from baofeng_sdk.common import RadioImage, diff
            return bool(diff(RadioImage.from_bytes(Path(backup_path).read_bytes()), cp))
        from hytera_sdk.codeplug import Codeplug, diff
        return bool(diff(Codeplug.from_packed(Path(backup_path).read_bytes()), cp))

    def family(self, device_id: str) -> str:
        return "serial" if self._svc(device_id) is self.serial else "hytera"
