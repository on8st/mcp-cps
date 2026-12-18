# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Support matrix: which operations and fields work, per vendor family and radio model.

Each driver ships a matrix (for the Hytera H-series: hytera_sdk/support.yaml) in four layers:
platform (the family), models (radio types), shared configuration and device-specific values.
This module merges them, computes the effective status per model and renders JSON or Markdown.
docs/support-matrix.md is generated from it (`mcp-cps support --format md`).
"""
from __future__ import annotations

import copy

from . import drivers as _drivers

SCHEMA = "mcp-cps/support/1"
FIELD_STATUS = ("hidden", "radio-owned", "preserved", "unverified", "read", "write")
EDIT_ORDER = ("preserved", "unverified", "read", "write")  # a model's level caps fields along this order
OP_STATUS = ("out-of-scope", "planned", "implemented", "verified")
LEVEL_CAP = {"planned": "preserved", "fingerprint": "preserved", "read": "read", "write": "write"}
LAYERS = ("shared", "device_specific")

ICON = {"write": "✅ write", "read": "👁 read", "unverified": "🔶 unverified", "preserved": "▫ preserved",
        "hidden": "🔒 hidden", "radio-owned": "📻 radio-owned", "verified": "✅ verified",
        "implemented": "🧪 implemented", "planned": "⬜ planned", "out-of-scope": "⛔ out of scope"}


def effective(status: str, level: str) -> str:
    """A field's status on a model at support `level`: never above what the model allows."""
    if status not in EDIT_ORDER:
        return status  # hidden / radio-owned do not depend on the model
    cap = LEVEL_CAP[level]
    return status if EDIT_ORDER.index(status) <= EDIT_ORDER.index(cap) else cap


def validate(m: dict) -> list[str]:
    """Structural check of one driver matrix. Returns problems (empty = fine)."""
    out = []
    if m.get("schema") != SCHEMA:
        out.append(f"schema must be {SCHEMA}")
    for name, op in m.get("platform", {}).get("operations", {}).items():
        if op.get("status") not in OP_STATUS:
            out.append(f"platform.{name}: bad status {op.get('status')}")
    for model, spec in m.get("models", {}).items():
        if spec.get("level") not in _drivers.LEVELS:
            out.append(f"models.{model}: bad level {spec.get('level')}")
        for op, st in spec.get("operations", {}).items():
            if st not in OP_STATUS:
                out.append(f"models.{model}.{op}: bad status {st}")
    for layer in LAYERS:
        for sec, spec in m.get(layer, {}).items():
            for op, st in spec.get("operations", {}).items():
                if st not in OP_STATUS:
                    out.append(f"{layer}.{sec}.{op}: bad status {st}")
            for f, fs in spec.get("fields", {}).items():
                if fs.get("status") not in FIELD_STATUS:
                    out.append(f"{layer}.{sec}.{f}: bad status {fs.get('status')}")
                if fs.get("profile", "copy") not in ("copy", "per-device"):
                    out.append(f"{layer}.{sec}.{f}: bad profile {fs.get('profile')}")
    return out


def matrix(model: str | None = None) -> dict:
    """All drivers' matrices, with the effective status per model added to every field."""
    out = {"schema": SCHEMA, "drivers": []}
    for d in _drivers.drivers():
        m = copy.deepcopy(d.support())
        info = d.info
        m.update(vendor=info.vendor, family=info.family, driver=info.id)
        models = {k: v for k, v in m.get("models", {}).items() if model is None or k.upper() == model.upper()}
        if model is not None and not models:
            continue
        m["models"] = models
        for layer in LAYERS:
            for sec in m.get(layer, {}).values():
                for fs in sec.get("fields", {}).values():
                    fs.setdefault("profile", "copy" if layer == "shared" else "per-device")
                    fs["per_model"] = {k: effective(fs["status"], v["level"]) for k, v in models.items()}
        out["drivers"].append(m)
    from .repeaters.registry import REGISTRY, all_sources
    all_sources(None)
    out["repeater_sources"] = {k: v.describe() for k, v in sorted(REGISTRY.items())}
    return out


def _cell(s: str) -> str:
    return ICON.get(s, s)


def _esc(s) -> str:
    return str(s or "").replace("|", "\\|")


def to_markdown(mx: dict | None = None) -> str:
    mx = mx or matrix()
    L = ["# Support matrix", "",
         "Generated from each driver's matrix by `mcp-cps support --format md`; do not edit by hand. "
         "Machine-readable: `mcp-cps support` (JSON) or the MCP tool `get_support_matrix`.", "",
         "Four layers: **1 platform** (the vendor family's protocol and format), **2 radio type** (model), "
         "**3 shared configuration** (copied between radios by profiles, unless *per-device*), "
         "**4 device-specific** (unique to one physical radio, never copied).", "",
         "Fields: ✅ write = layout verified, editable (hardware evidence where listed) · 👁 read = shown, not editable · 🔶 unverified = decoded from a "
         "hypothesis, read-only · ▫ preserved = not decoded, bytes kept · 🔒 hidden = never shown · "
         "📻 radio-owned = maintained by the radio, never overwritten.  ",
         "Operations: ✅ verified on hardware · 🧪 implemented (synthetic tests only) · ⬜ planned · ⛔ out of scope.",
         ""]
    for m in mx["drivers"]:
        models = list(m["models"])
        L += [f"## {m['vendor']} {m['family']} (driver `{m['driver']}`)", "", "### 1. Platform", "",
              "| Operation | Status | Evidence | Note |", "|---|---|---|---|"]
        for k, op in m["platform"]["operations"].items():
            L.append(f"| {k} | {_cell(op['status'])} | {_esc(op.get('evidence'))} | {_esc(op.get('note'))} |")
        ops = sorted({o for v in m["models"].values() for o in v.get("operations", {})})
        L += ["", "### 2. Radio types", "",
              "| Model | Level | USB PID | " + " | ".join(ops) + " | Note |",
              "|---|---|---|" + "---|" * len(ops) + "---|"]
        for k, v in m["models"].items():
            L.append(f"| {k} | {v['level']} | {_esc(v.get('usb_pid'))} | "
                     + " | ".join(_cell(v.get("operations", {}).get(o, "—")) for o in ops)
                     + f" | {_esc(v.get('note'))} |")
        for n, layer, title in ((3, "shared", "Shared configuration"), (4, "device_specific", "Device-specific")):
            L += ["", f"### {n}. {title}", ""]
            for sec, spec in m.get(layer, {}).items():
                opstr = ", ".join(f"{o} {_cell(s)}" for o, s in spec.get("operations", {}).items()) or "—"
                L += [f"**{sec}** (record {_esc(spec.get('record'))}). Operations: {opstr}", "",
                      "| Field | " + " | ".join(models) + " | Profile | Note |",
                      "|---|" + "---|" * len(models) + "---|---|"]
                for f, fs in spec.get("fields", {}).items():
                    note = "; ".join(x for x in (fs.get("note"), f"evidence {fs['evidence']}" if fs.get("evidence") else None) if x)
                    L.append(f"| {f} | " + " | ".join(_cell(fs["per_model"][mo]) for mo in models)
                             + f" | {fs['profile']} | {_esc(note)} |")
                L.append("")
    if mx.get("repeater_sources"):
        L += ["## Repeater sources (vendor-neutral)", "",
              "Used by `find_repeaters` / `import_repeaters` (see `docs/repeaters.md`). Status: 🧪 implemented.", "",
              "| Source | Modes | Coverage | Priority | Key | Credit | Terms |", "|---|---|---|---|---|---|---|"]
        for k, v in mx["repeater_sources"].items():
            cov = "world-wide" if v["coverage"] == "world" else ", ".join(v["coverage"])
            L.append(f"| {k} | {', '.join(v['modes'])} | {_esc(cov)} | {v['priority']} | {v.get('key') or '—'} | "
                     f"{_esc(v['credit'])} | {_esc(v.get('terms'))} |")
        L.append("")
    return "\n".join(L).rstrip() + "\n"
