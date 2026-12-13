# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""CPS default data (radiodata.bin): base images + per-variant byte patches.

Container (verified on CPS 3.3.01.008 EU5, E3):
    u16 n_base | u16 n_variant
    n_base    x 64 B : model ID UTF-16LE (56) | u32 offset | u32 size
    n_variant x 120 B: base ID (56) | variant ID (56) | u32 offset | u32 size
    base image = 0xD3-byte 'HYTERARCDB' wrapper + plain RCDB image
    variant blob = n x (u32 offset from wrapper start | u8 value)
The file is Hytera's; it is read from the user's own CPS install and never redistributed.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from .image import PLAIN_MAGIC


@dataclass(frozen=True)
class Entry:
    base: str
    model: str
    offset: int
    size: int


class RadioData:
    def __init__(self, data: bytes):
        self.data = data
        nb, nv = struct.unpack_from("<HH", data, 0)
        self.bases: dict[str, Entry] = {}
        for k in range(nb):
            e = data[4 + 64 * k:4 + 64 * (k + 1)]
            name = e[:56].decode("utf-16-le").rstrip("\0")
            off, size = struct.unpack_from("<II", e, 56)
            self.bases[name] = Entry(name, name, off, size)
        v0 = 4 + 64 * nb
        self.variants: dict[str, Entry] = {}
        for k in range(nv):
            e = data[v0 + 120 * k:v0 + 120 * (k + 1)]
            base = e[:56].decode("utf-16-le").rstrip("\0")
            model = e[56:112].decode("utf-16-le").rstrip("\0")
            off, size = struct.unpack_from("<II", e, 112)
            self.variants[model] = Entry(base, model, off, size)

    @classmethod
    def load(cls, path: str | Path) -> "RadioData":
        return cls(Path(path).read_bytes())

    def models(self, prefix: str = "") -> list[str]:
        return sorted(m for m in self.variants if m.startswith(prefix))

    def find(self, model: str) -> str:
        """Exact variant ID, or the variant whose ID starts with the 27-char model string of an image."""
        if model in self.variants:
            return model
        hits = [m for m in self.variants if m.startswith(model)]
        if len(hits) == 1:
            return hits[0]
        raise KeyError(f"{len(hits)} variants match {model!r}")

    def plain(self, model: str) -> bytes:
        """Default plain RCDB image for a variant (base + patches, wrapper removed)."""
        v = self.variants[self.find(model)]
        b = self.bases[v.base]
        w = bytearray(self.data[b.offset:b.offset + b.size])
        blob = self.data[v.offset:v.offset + v.size]
        if len(blob) % 5:
            raise ValueError("variant blob is not a multiple of 5 bytes")
        for i in range(0, len(blob), 5):
            a, val = struct.unpack_from("<IB", blob, i)
            w[a] = val
        start = w.find(PLAIN_MAGIC)
        if start < 0:
            raise ValueError("no RCDB image in base")
        return bytes(w[start:])
