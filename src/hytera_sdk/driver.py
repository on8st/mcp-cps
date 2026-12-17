# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""mcp-cps driver for the Hytera H-series (HRNP + RCP over USB/UDP, LZMA-packed RCDB codeplug)."""
from __future__ import annotations

from mcp_cps.drivers import DriverInfo, ModelSupport

from .image import PLAIN_MAGIC
from .transport import HYTERA_VID, KNOWN_PIDS

INFO = DriverInfo(
    id="hytera-h",
    vendor="Hytera",
    family="H-series",
    package="hytera_sdk",
    protocol="HRNP + RCP (USB vendor interface, or UDP); LZMA-packed RCDB image",
    usb_ids=tuple((HYTERA_VID, pid) for pid in sorted(KNOWN_PIDS)),
    models=(
        ModelSupport("HP785", "write", "verified on hardware: read, verbatim restore, channel rename"),
        ModelSupport("HM785", "read", "offline only (CPS default data); hardware not yet tested"),
    ),
)


class HyteraHDriver:
    info = INFO

    def list_usb(self) -> list[dict]:
        from .transport import list_usb
        return list_usb()

    def claims_image(self, raw: bytes) -> bool:
        if raw[:6] == PLAIN_MAGIC:
            return True
        if raw[:1] == b"\x5d" and len(raw) > 13:
            from .image import unpack
            return unpack(raw)[:6] == PLAIN_MAGIC
        return False

    def load_image(self, raw: bytes):
        from .codeplug import Codeplug
        return Codeplug.from_packed(raw) if raw[:1] == b"\x5d" else Codeplug(raw)

    def read_usb(self, dev: dict):
        from .codeplug import Codeplug
        from .session import Session
        from .transport import UsbTransport
        t = UsbTransport(pid=dev["pid"], bus=dev["bus"], address=dev["address"])
        try:
            info, blob = Session(t).read_packed()
        finally:
            t.close()
        return info.model, blob, Codeplug.from_packed(blob)

    def fingerprint(self, codeplug, full_model=None, usb=None) -> dict:
        from .fingerprint import fingerprint
        return fingerprint(codeplug, full_model, usb)

    def support(self) -> dict:
        import yaml
        from importlib.resources import files
        return yaml.safe_load(files("hytera_sdk").joinpath("support.yaml").read_text(encoding="utf-8"))


DRIVER = HyteraHDriver()
