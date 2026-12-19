# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The serial families, in the order a cable is probed: WaveX first (framed: another radio ignores it), then the
UV-5R Mini (its ident string)."""
from __future__ import annotations

from . import uv5rmini, wavex

FAMILIES = (wavex, uv5rmini)


def get(family: str):
    for f in FAMILIES:
        if f.FAMILY == family:
            return f
    raise KeyError(family)


def by_model(model: str | None):
    for f in FAMILIES:
        if model and str(model).upper().startswith(f.MODEL.upper()):
            return f
    return None


MODELS = tuple(f.MODEL for f in FAMILIES)


def fields(model: str) -> list:
    f = by_model(model)
    return list(f.FIELDS) if f else []
