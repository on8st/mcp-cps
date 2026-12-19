# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Driver registry: one driver per radio *family* (a vendor's programming protocol + codeplug format).

mcp-cps is meant to support several vendors. Each family lives in its own package (the Hytera
H-series in `hytera_sdk`) and exposes one object that satisfies `Driver`. The registry finds it:

- built-in drivers are listed in `BUILTIN` ("module:attribute");
- external packages can add drivers through the entry-point group `mcp_cps.drivers`.

The registry only *identifies* (USB IDs, image signature) and loads images for read-only use.
Writing always goes through the family's own guarded session and the Service approval chain;
nothing here can write to a radio.
"""
from __future__ import annotations

import importlib
from dataclasses import asdict, dataclass, field
from importlib import metadata
from typing import Any, Protocol, runtime_checkable

BUILTIN = ["hytera_sdk.driver:DRIVER", "baofeng_sdk.driver:WAVEX", "baofeng_sdk.driver:MINI"]
ENTRY_POINT_GROUP = "mcp_cps.drivers"

# Support levels, in order. A model moves up only with evidence (see docs/adding-a-radio.md).
LEVELS = ("planned", "fingerprint", "read", "write")


@dataclass(frozen=True)
class ModelSupport:
    model: str            # e.g. "HP785"
    level: str            # one of LEVELS
    note: str = ""


@dataclass(frozen=True)
class DriverInfo:
    id: str               # stable id, e.g. "hytera-h"
    vendor: str           # e.g. "Hytera"
    family: str           # e.g. "H-series"
    package: str          # Python package holding the code
    protocol: str         # short description of the link protocol
    usb_ids: tuple[tuple[int, int | None], ...] = ()   # (vid, pid); pid None = any
    models: tuple[ModelSupport, ...] = field(default_factory=tuple)

    def public(self) -> dict:
        d = asdict(self)
        d["usb_ids"] = [{"vid": f"0x{v:04X}", "pid": None if p is None else f"0x{p:04X}"} for v, p in self.usb_ids]
        return d


@runtime_checkable
class Driver(Protocol):
    info: DriverInfo

    def list_usb(self) -> list[dict]:
        """Connected radios of this family (opens nothing). Each dict has at least vid, pid, bus, address."""

    def claims_image(self, raw: bytes) -> bool:
        """True if `raw` (packed or plain codeplug bytes) is this family's format. Must be cheap and safe."""

    def load_image(self, raw: bytes) -> Any:
        """Parse `raw` into the family's codeplug object (read-only use)."""

    def read_usb(self, dev: dict) -> tuple[str, bytes, Any]:
        """Read-only session: return (full model string, raw backup bytes, codeplug)."""

    def fingerprint(self, codeplug: Any, full_model: str | None = None, usb: dict | None = None) -> dict:
        """Privacy-safe structural fingerprint (schema mcp-cps/fingerprint/*): no names, IDs or keys."""

    def support(self) -> dict:
        """Support matrix (schema mcp-cps/support/1): platform, models, shared and device-specific layers."""


_cache: list[Driver] | None = None


def _load(spec: str) -> Driver:
    mod, _, attr = spec.partition(":")
    obj = getattr(importlib.import_module(mod), attr)
    if not isinstance(obj, Driver):
        raise TypeError(f"{spec} is not an mcp-cps Driver")
    return obj


def drivers(reload: bool = False) -> list[Driver]:
    global _cache
    if _cache is None or reload:
        found: dict[str, Driver] = {}
        specs = list(BUILTIN)
        try:
            specs += [f"{ep.module}:{ep.attr}" for ep in metadata.entry_points(group=ENTRY_POINT_GROUP)]
        except Exception:
            pass
        for spec in specs:
            d = _load(spec)
            found.setdefault(d.info.id, d)
        _cache = list(found.values())
    return _cache


def register(driver: Driver) -> None:
    """Add a driver at runtime (tests, experiments)."""
    if not isinstance(driver, Driver):
        raise TypeError("not an mcp-cps Driver")
    lst = drivers()
    lst[:] = [d for d in lst if d.info.id != driver.info.id] + [driver]


def get(driver_id: str) -> Driver:
    for d in drivers():
        if d.info.id == driver_id:
            return d
    raise KeyError(f"no driver {driver_id!r}; known: {[d.info.id for d in drivers()]}")


def for_usb(vid: int, pid: int) -> Driver | None:
    for d in drivers():
        if any(v == vid and (p is None or p == pid) for v, p in d.info.usb_ids):
            return d
    return None


def for_image(raw: bytes) -> Driver | None:
    for d in drivers():
        try:
            if d.claims_image(raw):
                return d
        except Exception:
            continue
    return None


def list_usb() -> list[dict]:
    """Connected radios of every registered family, each tagged with its driver id."""
    out = []
    for d in drivers():
        try:
            out += [dict(dev, driver=d.info.id) for dev in d.list_usb()]
        except Exception:  # libusb missing, permissions, ...
            continue
    return out


def catalogue() -> list[dict]:
    return [d.info.public() for d in drivers()]
