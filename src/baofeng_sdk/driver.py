# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""mcp-cps drivers for the serial-cable radios: WaveX on the Baofeng DM-32, and the Baofeng UV-5R Mini.

Reading and writing go through baofeng_sdk.service.SerialService (the cable is probed; nothing here opens it)."""
from __future__ import annotations

from mcp_cps.drivers import DriverInfo, ModelSupport

from . import uv5rmini, wavex
from .common import MAGIC, RadioImage

_OPS = {"identify": "verified", "read_codeplug": "verified", "write_codeplug": "verified", "readback_verify": "verified",
        "verbatim_restore": "implemented", "fingerprint": "out-of-scope", "firmware": "out-of-scope"}


class _SerialDriver:
    def __init__(self, mod, info: DriverInfo, notes: dict):
        self.mod, self.info, self._notes = mod, info, notes

    def list_usb(self) -> list[dict]:
        return []                                   # a USB-serial cable: found by the serial service, not by USB id

    def claims_image(self, raw: bytes) -> bool:
        if not raw.startswith(MAGIC):
            return False
        try:
            return RadioImage.from_bytes(raw).family == self.mod.FAMILY
        except (ValueError, KeyError):
            return False

    def load_image(self, raw: bytes) -> RadioImage:
        return RadioImage.from_bytes(raw)

    def read_usb(self, dev: dict):
        raise NotImplementedError("serial radios are read through the serial service (the dashboard, or read_configuration)")

    def fingerprint(self, codeplug, full_model=None, usb=None) -> dict:
        d = codeplug.to_dict()
        return {"schema": "mcp-cps/fingerprint/2", "driver": self.info.id, "vendor": self.info.vendor,
                "family": self.info.family, "model": codeplug.model,
                "parts": {k: len(v) for k, v in codeplug.parts.items()},
                "counts": {k: len(v) for k, v in d.items() if isinstance(v, list)}}

    def support(self) -> dict:
        m = self.mod
        return {"schema": "mcp-cps/support/1", "driver": self.info.id,
                "platform": {"operations": {k: {"status": v, **({"note": self._notes[k]} if k in self._notes else {})}
                                            for k, v in _OPS.items()}},
                "models": {m.MODEL: {"level": "write", "operations": {}}},
                "shared": {"channels": {"operations": {"write": "verified"},
                                        "fields": {"name": {"status": "write"}, "frequencies": {"status": "write"},
                                                   "tones": {"status": "write"}, "power": {"status": "write"}}},
                           "settings": {"fields": {f.label: {"status": "write" if f.writable else "read"}
                                                   for f in m.FIELDS}}},
                "device_specific": {"calibration": {"fields": {"own data": {"status": "radio-owned"}}}}}


WAVEX = _SerialDriver(wavex, DriverInfo(
    id="wavex-dm32", vendor="Baofeng (WaveX firmware)", family="DM-32 WaveX", package="baofeng_sdk",
    protocol="framed serial (AB CD), 115200 8N1; channel area of 48 sectors + settings block",
    models=(ModelSupport("DM-32", "write", "WaveX 1.6 on the owner's radio: channel area and settings written, "
                                           "read back identical (2026-12-17/18)"),)),
    {"firmware": "WaveX is installed by its own tool; mcp-cps never touches firmware"})

MINI = _SerialDriver(uv5rmini, DriverInfo(
    id="baofeng-uv17pro", vendor="Baofeng", family="UV-17Pro protocol", package="baofeng_sdk",
    protocol="serial, 115200 8N1, XOR-ed 64-byte blocks (as CHIRP's baofeng_uv17Pro)",
    models=(ModelSupport("UV-5R Mini", "write", "three channel writes and one settings write read back identical "
                                                "(2026-12-17)"),)),
    {})
