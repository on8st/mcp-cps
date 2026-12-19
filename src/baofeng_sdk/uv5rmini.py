# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Baofeng UV-5R Mini: cable protocol, image layout, channel build.

Protocol and layout as CHIRP's baofeng_uv17Pro.UV5RMini (GPL-3.0; pinned in research/manifests/upstream-repos.tsv),
checked on the owner's radio 2026-12-17 (three writes, read-back byte-identical):
- 115200 8N1. Ident "PROGRAMCOLORPROU" -> 06, then three magics (F, M, SEND...); the second answer names the model.
- 'R' addr_hi addr_lo 0x40 reads a block (answer: 4 header bytes + 64 data bytes); 'W' + header + 64 bytes writes one
  (answer 06). Data is XOR-ed with "CO 7" (bytes 00, FF, the key and its complement stay as they are).
- Image 0x8240 bytes = radio 0x0000-0x8040, 0x9000-0x9040 (settings), 0xA000-0xA1C0.
- Channels: 999 records of 32 bytes from 0x0000; a free record starts with FF.

Only the channel blocks (0x0000-0x7D00) and the settings block (0x9000) are ever written; the rest (VFO, the
radio's own data at 0xA000) stays as the radio has it.
"""
from __future__ import annotations

import fnmatch
import time

from .common import Field, Issue, RadioImage, enum, short_name

FAMILY = "baofeng-uv17pro"
MODEL = "UV-5R Mini"
IDENT = b"PROGRAMCOLORPROU"
MAGICS = [(b"\x46", 16), (b"\x4d", 15),
          (b"\x53\x45\x4E\x44\x21\x05\x0D\x01\x01\x01\x04\x11\x08\x05\x0D\x0D\x01\x11\x0F\x09\x12\x09\x10\x04\x00", 1)]
MODEL_ANSWER = b"5RMINI"
STARTS, SIZES, BLOCK = (0x0000, 0x9000, 0xA000), (0x8040, 0x0040, 0x01C0), 0x40
SIZE = sum(SIZES)
SYM = b"CO 7"
NCH, REC, NAME_LEN = 999, 32, 12
SETTINGS_AT = 0x8040                     # image offset of radio 0x9000
WRITE_BLOCKS = tuple(range(0, 0x7D00, BLOCK)) + (SETTINGS_AT,)
SETTLE_S = 8.0                           # the radio needs a pause between sessions (seen 2026-12-17)

CAPS = {"bands_mhz": [[136, 174], [400, 480]], "modes": ["fm"], "analog_channels": {"capacity": NCH},
        "name_length": NAME_LEN, "zones": None}

DCS = (23, 25, 26, 31, 32, 36, 43, 47, 51, 53, 54, 65, 71, 72, 73, 74, 114, 115, 116, 122, 125, 131, 132, 134, 143,
       145, 152, 155, 156, 162, 165, 172, 174, 205, 212, 223, 225, 226, 243, 244, 245, 246, 251, 252, 255, 261, 263,
       265, 266, 271, 274, 306, 311, 315, 325, 331, 332, 343, 346, 351, 356, 364, 365, 371, 411, 412, 413, 423, 431,
       432, 445, 446, 452, 454, 455, 462, 464, 465, 466, 503, 506, 516, 523, 526, 532, 546, 565, 606, 612, 624, 627,
       631, 632, 654, 662, 664, 703, 712, 723, 731, 732, 734, 743, 754)

_P = "Settings"
_S = "CHIRP baofeng_uv17Pro settings_obj"
FIELDS = [
    Field(MODEL, _P, 1, "Squelch", "image", SETTINGS_AT + 0, "enum", 2, enum(["Off", "1", "2", "3", "4", "5"]), source=_S),
    Field(MODEL, _P, 2, "Save Mode", "image", SETTINGS_AT + 1, "bit", 4, source=_S + "; written 2026-12-17"),
    Field(MODEL, _P, 3, "Backlight", "image", SETTINGS_AT + 3, "enum", 2,
          enum(["Always On", "5 sec", "10 sec", "15 sec", "20 sec"]), source=_S),
    Field(MODEL, _P, 4, "TOT", "image", SETTINGS_AT + 5, "enum", 4,
          enum(["Off"] + [f"{x} sec" for x in range(15, 195, 15)]), source=_S + "; written 2026-12-17"),
    Field(MODEL, _P, 5, "Beep", "image", SETTINGS_AT + 6, "bit", 2, source=_S),
]


# ------------------------------------------------------------------ protocol
def crypt(buf: bytes) -> bytes:
    out = bytearray()
    for i, b in enumerate(buf):
        k = SYM[i % 4]
        out.append(b ^ k if (k != 32 and b not in (0, 255) and b != k and b != (k ^ 255)) else b)
    return bytes(out)


def _session(link) -> list[bytes] | None:
    link.flush_input()
    link.write(IDENT)
    if link.read(1, 2.0) != b"\x06":
        return None
    info = []
    for m, n in MAGICS:
        link.write(m)
        info.append(link.read(n, 2.0))
    return info


def _model_text(info: list[bytes]) -> str | None:
    a = info[1] if len(info) > 1 else b""
    if not a.startswith(MODEL_ANSWER):
        return None
    return f"{MODEL} ({a.decode('ascii', 'replace').strip()})"


def _addr(off: int) -> int:
    at = 0
    for start, size in zip(STARTS, SIZES):
        if off < at + size:
            return start + off - at
        at += size
    raise ValueError(off)


def read(link) -> RadioImage | None:
    """Ident, then the whole image. None when no UV-5R Mini answers."""
    info = _session(link)
    if info is None:
        return None
    model = _model_text(info)
    if model is None:
        raise IOError(f"a radio answered the UV-5R Mini ident with another model ({info[1].hex() if len(info) > 1 else ''})")
    data = bytearray()
    for start, size in zip(STARTS, SIZES):
        for addr in range(start, start + size, BLOCK):
            link.write(b"R" + addr.to_bytes(2, "big") + bytes([BLOCK]))
            d = link.read(BLOCK + 4, 2.0)
            if len(d) != BLOCK + 4:
                raise IOError(f"read failed at 0x{addr:04X}")
            data += crypt(d[4:])
    return RadioImage(FAMILY, model, {"image": bytes(data)})


def blocks_to_write(fresh: RadioImage, target: RadioImage) -> list[int]:
    a, b = fresh.parts["image"], target.parts["image"]
    return [o for o in WRITE_BLOCKS if a[o:o + BLOCK] != b[o:o + BLOCK]]


def write(link, fresh: RadioImage, target: RadioImage) -> list[int]:
    """Write the blocks that differ (one session). Returns the image offsets written; raises on a missing ack."""
    todo = blocks_to_write(fresh, target)
    if not todo:
        return []
    info = _session(link)
    if info is None or _model_text(info) is None:
        raise IOError("the UV-5R Mini did not answer the write session")
    img = target.parts["image"]
    done = []
    for o in todo:
        link.write(b"W" + _addr(o).to_bytes(2, "big") + bytes([BLOCK]) + crypt(img[o:o + BLOCK]))
        ack = link.read(1, 2.0)
        if ack != b"\x06":
            raise IOError(f"no ack at 0x{_addr(o):04X} after {len(done)} blocks")
        done.append(o)
    return done


def write_regions(img: RadioImage) -> bytes:
    """The bytes a write may change: compared before writing (the radio must not have changed there)."""
    b = img.parts["image"]
    return b[0:0x7D00] + b[SETTINGS_AT:SETTINGS_AT + BLOCK]


def settings_moved(base: RadioImage, fresh: RadioImage, target: RadioImage) -> list[int]:
    return []                            # the settings block is part of write_regions: compared whole


def with_regions(base: RadioImage, src: RadioImage) -> RadioImage:
    """base, with the writable regions taken from src (a restore never touches the rest)."""
    b, s = bytearray(base.parts["image"]), src.parts["image"]
    b[0:0x7D00] = s[0:0x7D00]
    b[SETTINGS_AT:SETTINGS_AT + BLOCK] = s[SETTINGS_AT:SETTINGS_AT + BLOCK]
    return RadioImage(FAMILY, base.model, {"image": bytes(b)})


# ------------------------------------------------------------------ records
def _lbcd(hz: int) -> bytes:
    v = hz // 10
    return bytes(int(f"{(v // 100 ** i) % 100:02d}", 16) for i in range(4))


def _unlbcd(b: bytes) -> int:
    return int("".join("%02x" % x for x in reversed(b))) * 10


def tone_code(t) -> int:
    if not t:
        return 0
    t = str(t).strip()
    if t[0] in "Dd":
        i = DCS.index(int(t[1:4])) + 1
        return i + 0x69 if t.upper().endswith("I") else i
    return int(round(float(t) * 10))


def tone_text(v: int) -> str | None:
    if v in (0, 0xFFFF):
        return None
    if v >= 0x0258:
        return "%.1f" % (v / 10)
    inv = v > 0x69
    i = (v - 0x6A) if inv else v - 1
    return "D%03d%s" % (DCS[i], "I" if inv else "N") if 0 <= i < len(DCS) else "0x%04X" % v


def record(c: dict, name: str) -> bytes:
    r = bytearray(REC)
    r[0:4] = _lbcd(int(c["rx_hz"]))
    r[4:8] = b"\xff" * 4 if c.get("rx_only") else _lbcd(int(c.get("tx_hz") or c["rx_hz"]))
    r[8:10] = tone_code(c.get("rx_tone")).to_bytes(2, "little")
    r[10:12] = tone_code(c.get("tx_tone")).to_bytes(2, "little")
    r[14] = 1 if str(c.get("power", "")).lower() == "low" else 0
    r[15] = 0x40 | (0 if c.get("skip") else 0x04)        # 0x40 narrow (12.5 kHz), 0x04 in the scan
    r[16:20] = b"\xff" * 4
    nb = name.encode("ascii", "replace")[:NAME_LEN]
    r[20:32] = nb + b"\xff" * (NAME_LEN - len(nb))
    return bytes(r)


def decode(img: RadioImage) -> dict:
    b = img.parts["image"]
    chans, seen = [], set()
    for i in range(NCH):
        r = b[REC * i: REC * i + REC]
        if r[0] == 0xFF:
            continue
        name = r[20:32].split(b"\x00")[0].split(b"\xff")[0].decode("latin1").strip() or f"CH{i + 1}"
        if name in seen:
            name = f"{name} #{i + 1}"
        seen.add(name)
        try:
            rx = _unlbcd(r[0:4])
            tx = None if r[4:8] in (b"\xff" * 4, b"\x00" * 4) else _unlbcd(r[4:8])
        except ValueError:
            rx, tx = None, None
        chans.append({"name": name, "slot": i + 1, "rx_hz": rx, "tx_hz": tx if tx is not None else rx,
                      **({"rx_only": True} if tx is None else {}),
                      "rx_tone": tone_text(int.from_bytes(r[8:10], "little")),
                      "tx_tone": tone_text(int.from_bytes(r[10:12], "little")),
                      "power": "low" if r[14] & 3 == 1 else "high", "narrow": bool(r[15] & 0x40),
                      **({} if r[15] & 0x04 else {"skip": True})})
    return {"analog_channels": chans}


def validate(img: RadioImage) -> list[Issue]:
    if len(img.parts.get("image", b"")) != SIZE:
        return [Issue("error", "image", f"image is {len(img.parts.get('image', b''))} bytes, not {SIZE}")]
    return []


def layout_of(img: RadioImage) -> list[dict]:
    """The radio's own channel numbering as a layout (for adopting a radio: building it then changes nothing):
    one block per run of consecutive channel numbers."""
    out: list[dict] = []
    for c in decode(img)["analog_channels"]:
        if out and out[-1]["first"] + len(out[-1]["channels"]) == c["slot"]:
            out[-1]["channels"].append(c["name"])
        else:
            out.append({"first": c["slot"], "channels": [c["name"]]})
    return out


# ------------------------------------------------------------------ build
def _default_layout(zones: list[dict]) -> list[dict]:
    """No layout in the radio file: each zone gets a block from the next round ten, the rest after them."""
    return [{"zones": [z["name"]], "label": z["name"]} for z in zones] + [{"rest": True, "label": "other channels"}]


def build(plan: dict, base: RadioImage) -> tuple[RadioImage, list[dict]]:
    """The image the plan gives on this radio: every channel record rebuilt from the plan, laid out in blocks
    (the radio has no zones: the plan's zones become numbered blocks, as `layout:` in the radio file says), the
    catalogue settings applied; everything else from base. -> (image, left out)."""
    left: list[dict] = []
    by = {c["name"]: c for c in plan.get("analog_channels") or []}
    for c in plan.get("digital_channels") or []:
        left.append({"what": "channel", "name": c["name"], "why": f"mode dmr not on the {MODEL}"})
    zmem = {z["name"]: [m.split(":", 1)[-1] for m in z.get("members") or []] for z in plan.get("zones") or []}
    layout = plan.get("layout") or _default_layout(plan.get("zones") or [])
    slots: dict[int, tuple[str, str]] = {}
    placed: set[str] = set()
    nxt = 1
    for blk in layout:
        label = blk.get("label") or ", ".join(blk.get("zones") or []) or "block"
        if blk.get("rest"):
            names = list(by)
        else:
            names = [n for z in blk.get("zones") or [] for n in zmem.get(z, [])] + list(blk.get("channels") or [])
        excl = blk.get("exclude") or []
        names = [n for n in names if not any(fnmatch.fnmatchcase(n, p) for p in excl)]
        first = int(blk["first"]) if blk.get("first") else (1 if nxt == 1 else ((nxt - 2) // 10 + 1) * 10 + 1)
        last = int(blk.get("last") or NCH)
        n = first
        for x in names:
            if x in placed or x not in by:
                continue
            while n in slots and n <= last:
                n += 1
            if n > last:
                left.append({"what": "channel", "name": x, "why": f"block {label} full ({first}-{last})"})
                continue
            slots[n] = (x, label)
            placed.add(x)
            n += 1
        nxt = max(nxt, n)
    for x in by:
        if x not in placed:
            left.append({"what": "channel", "name": x, "why": f"in no block of the {MODEL} layout"})
    img = bytearray(base.parts["image"])
    img[0:NCH * REC] = b"\xff" * (NCH * REC)
    used: set[str] = set()
    for nr in sorted(slots):
        x, _label = slots[nr]
        img[(nr - 1) * REC: nr * REC] = record(by[x], short_name(x, NAME_LEN, used))
    parts = {"image": img}
    by_key = {f.key: f for f in FIELDS}
    for s in plan.get("settings") or []:
        f = by_key.get(s["key"])
        if f is None or not f.writable:
            continue
        f.write(parts, s["value"])
    return RadioImage(FAMILY, base.model, {"image": bytes(img)}), left
