# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Baofeng DM-32 running the WaveX firmware: cable protocol, channel area, settings.

From wavex-dm32 (GPL-3.0, pinned in research/manifests/upstream-repos.tsv: src/port.c, src/chans.h, src/settings.h,
src/ui.c), checked on the owner's radio 2026-12-17/18 (four channel writes and one settings write, read-back
identical; research/findings/2026-12-17-wavex-dm32-storage-format.md):
- Frame AB CD cmd len(u16 LE) payload sum8(cmd..payload); the answer has cmd | 0x80.
- I identify (name 24, settings size u16, ...); R off len: read the saved settings; O open a copy, W off bytes into
  the copy, C commit (the firmware saves it and updates the check word).
- Channel area 0xF80000-0xFB0000: 48 sectors of 4096; L sector part reads 1024 bytes, H sector part + 1024 bytes
  writes them (header sector 0 last). Sector 0 header + zones, 1-2 zone members, 3.. 40-byte channel records,
  46-47 talk-group names.
WaveX is a firmware for radios that already run it; installing or updating firmware is never done here.
"""
from __future__ import annotations

import struct

from .common import Field, Issue, RadioImage, enum

FAMILY = "wavex-dm32"
MODEL = "DM-32"
IDENT_PREFIX = b"WAVEX DM-32"
SECT, NSECT, PART = 4096, 48, 1024
AREA = NSECT * SECT
RECS_AT, MEMB_AT, RXG_AT, TGN_AT = 3 * SECT, 1 * SECT, 0xC20, 46 * SECT
REC, NAME_LEN = 40, 14
MAXREC = (TGN_AT - RECS_AT) // REC
MAXZONE = 128
SETTINGS_SIZE = 2120
X = 1861                                  # offsetof(saved_t, x)
DMR_ID_AT = 1844                          # saved_t.dmr_id
SETTLE_S = 0.5

MODES = {"fm": 0, "dmr": 1, "ysf": 6, "dstar": 8, "dpmr": 5}
MODE_NAME = {0: "fm", 1: "dmr", 2: "nxdn", 3: "p25", 4: "nxdn", 5: "dpmr", 6: "ysf", 7: "m17", 8: "dstar"}
POWER = {0: "radio", 1: "low", 2: "mid", 3: "high"}

CAPS = {"bands_mhz": [[136, 174], [400, 480]], "modes": ["fm", "dmr", "ysf", "dstar", "dpmr"],
        "digital_channels": {"capacity": MAXREC}, "analog_channels": {"capacity": MAXREC},
        "zones": {"capacity": MAXZONE}, "name_length": NAME_LEN, "contacts": "all", "keep_order": True}

# ui.c SET_* rows in order; slot(i) is where row i is kept in saved_t (ui.c slot()).
ROWS = ("MODE SQ STEP BW OFFS TONE DCS CC TS TG POWER TOT ROGER BUSY MIC LIGHT GPS TZ HOURS VOX DECODE MDC PERMIT PORT "
        "TRUNK ROAM TEXTBG BOOTSND THEME AUTOLOCK PIN DLEVEL APO LATCH CALLCH SCANRES SCANBOOT BTRIM AUTOOFS WIDERX "
        "SHAREPOS SK2 TRIM BRIGHT DIM ENDBEEP SCANALL PRIOW SAVER SLEEP WXALERT TRACK SATALARM TALIAS SK1K SK1L SK2L "
        "P1L P2L WDOG APRSF CBREG ZWX ZOLD LED APATH RTONE RDCS CTCSSM DCSM REGION PAGEALERT PAGERMODE MICD DRXG "
        "ROAMLVL ROAMT").split()


def slot(row: str) -> int:
    i = ROWS.index(row)
    return 4 + i if i < 19 else X + (32 + i if i < 28 else 160 + i if i < 40 else 165 + i if i < 65 else 86 + i)


ONOFF = enum(["Off", "On"])
KEYACT = enum(["Default", "FM radio", "Flashlight", "Monitor", "Scan", "Call app", "S-meter", "VFO / channel",
               "Next zone", "TX power", "Key lock", "Dual watch", "Text app", "GPS", "Weather", "Find channel"])
_S = "wavex-dm32 ui.c settings[] / slot()"
_V = _S + "; written and read back 2026-12-17"


def _f(n, page, label, row, enc, level, table=None, inverted=False, source=_S):
    return Field(MODEL, page, n, label, "settings", slot(row), enc, level, table or {}, inverted=inverted, source=source)


FIELDS = [
    _f(1, "Settings/Radio", "Squelch", "SQ", "enum", 4, enum([str(i) for i in range(10)]), source=_V),
    _f(2, "Settings/Radio", "TX limit", "TOT", "enum", 3, enum(["Off", "30 s", "1 min", "2 min", "3 min", "5 min"])),
    _f(3, "Settings/Radio", "Busy lock", "BUSY", "bit", 3),
    _f(4, "Settings/Radio", "Roger", "ROGER", "enum", 3, enum(["Off", "On", "Long", "Low", "Melody"])),
    _f(5, "Settings/Display", "Backlight", "LIGHT", "enum", 3, enum(["10 s", "30 s", "1 min", "5 min", "Always"])),
    _f(6, "Settings/Display", "LED", "LED", "enum", 3, enum(["Off", "RX / TX", "RX/TX + blink", "All"])),
    _f(7, "Settings/Display", "Clock", "HOURS", "enum", 3, enum(["12 h", "24 h"])),
    _f(8, "Settings/GPS", "GPS", "GPS", "bit", 3),
    _f(9, "Settings/Sound", "Start-up sound", "BOOTSND", "bit", 3, inverted=True),
    _f(10, "Settings/Sound", "End beep", "ENDBEEP", "bit", 3),
    _f(11, "Settings/Power", "Battery saver", "SAVER", "bit", 3),
    _f(12, "Settings/Power", "Auto off", "APO", "enum", 3, enum(["Off", "30 min", "1 h", "2 h", "4 h"])),
    _f(13, "Settings/DMR & digital", "Roaming", "ROAM", "enum", 3, enum(["Off", "On", "Keep TG"])),
    _f(14, "Settings/DMR & digital", "Roam below", "ROAMLVL", "enum", 3,
       enum(["-105 dBm", "-100 dBm", "-95 dBm", "-90 dBm", "-115 dBm", "-110 dBm"])),
    _f(15, "Settings/DMR & digital", "Roam after", "ROAMT", "enum", 3,
       enum(["20 s", "30 s", "1 min", "2 min", "5 s", "10 s"])),
    _f(16, "Settings/DMR & digital", "RX AGC", "DLEVEL", "enum", 4, enum(["Off", "Auto"]), source=_V),
    _f(17, "Settings/DMR & digital", "Call freq", "CALLCH", "enum", 3, enum(["441.000", "446.075", "446.500", "433.450"])),
    _f(18, "Settings/Keys", "SK2 key", "SK2", "enum", 3,
       enum(["FM radio", "Flashlight", "Monitor", "Scan", "Call app", "S-meter", "Roam now"])),
    _f(19, "Settings/Keys", "SK1 key", "SK1K", "enum", 3, KEYACT),
    _f(20, "Settings/Keys", "SK1 hold", "SK1L", "enum", 3, KEYACT),
    _f(21, "Settings/Keys", "SK2 hold", "SK2L", "enum", 3, KEYACT),
    _f(22, "Settings/Keys", "P1 hold", "P1L", "enum", 3, KEYACT),
    _f(23, "Settings/Keys", "P2 hold", "P2L", "enum", 3, KEYACT),
]


# ------------------------------------------------------------------ protocol
def frame(cmd: bytes, payload: bytes = b"") -> bytes:
    body = cmd + struct.pack("<H", len(payload)) + payload
    return b"\xab\xcd" + body + bytes([sum(body) & 0xFF])


def _recv(link, cmd: bytes, timeout: float = 2.0) -> bytes | None:
    buf = b""
    while True:
        while len(buf) < 5:
            got = link.read(5 - len(buf), timeout)
            if not got:
                return None
            buf += got
        i = buf.find(b"\xab\xcd")
        if i != 0:
            buf = buf[i:] if i > 0 else buf[-1:]
            continue
        n = buf[3] | buf[4] << 8
        need = 6 + n - len(buf)
        if need > 0:
            rest = link.read(need, timeout)
            if len(rest) < need:
                return None
            buf += rest
        fr, buf = buf[:6 + n], buf[6 + n:]
        if fr[2] != (cmd[0] | 0x80):
            continue
        if sum(fr[2:5 + n]) & 0xFF != fr[5 + n]:
            raise IOError("WaveX frame checksum")
        return fr[5:5 + n]


def ask(link, cmd: bytes, payload: bytes = b"", tries: int = 3, timeout: float = 2.0) -> bytes | None:
    for _ in range(tries):
        link.write(frame(cmd, payload))
        a = _recv(link, cmd, timeout)
        if a is not None:
            return a
    return None


def identify(link) -> tuple[str, int] | None:
    link.flush_input()
    a = ask(link, b"I", tries=2, timeout=1.0)
    if not a or not a.startswith(IDENT_PREFIX):
        return None
    return a[:24].rstrip(b"\0").decode("ascii", "replace"), a[24] | a[25] << 8


def _read_settings(link, size: int) -> bytes:
    st = b""
    while len(st) < size:
        n = min(512, size - len(st))
        a = ask(link, b"R", struct.pack("<HH", len(st), n))
        if a is None or len(a) != n:
            raise IOError(f"settings read failed at {len(st)}")
        st += a
    return st


def _read_area(link) -> bytes:
    out = bytearray()
    for sc in range(NSECT):
        for part in range(4):
            a = ask(link, b"L", struct.pack("<HB", sc, part))
            if a is None or len(a) != PART:
                raise IOError(f"channel area read failed at sector {sc} part {part}")
            out += a
    return bytes(out)


def read(link) -> RadioImage | None:
    ident = identify(link)
    if ident is None:
        return None
    name, size = ident
    return RadioImage(FAMILY, name, {"settings": _read_settings(link, size), "channels": _read_area(link)})


def setting_bytes(img: RadioImage) -> list[int]:
    """The settings offsets this tool may change: the catalogue fields at level 3+ and the DMR ID."""
    return sorted({f.offset for f in FIELDS if f.writable} | set(range(DMR_ID_AT, DMR_ID_AT + 4)))


def sectors_to_write(fresh: RadioImage, target: RadioImage) -> list[int]:
    a, b = fresh.parts["channels"], target.parts["channels"]
    diff = [s for s in range(NSECT) if a[s * SECT:(s + 1) * SECT] != b[s * SECT:(s + 1) * SECT]]
    return ([s for s in diff if s] + [0]) if diff else []


def write(link, fresh: RadioImage, target: RadioImage) -> dict:
    """Changed sectors (header last), then the changed settings bytes through O / W / C. Raises on a refusal."""
    if identify(link) is None:
        raise IOError("the DM-32 did not answer")
    area = target.parts["channels"]
    done = []
    for s in sectors_to_write(fresh, target):
        for part in range(4):
            off = s * SECT + part * PART
            a = ask(link, b"H", struct.pack("<HB", s, part) + area[off:off + PART], tries=2)
            if not a or a[0] != 1:
                raise IOError(f"sector {s} part {part} refused after sectors {done}")
        done.append(s)
    old, new = fresh.parts["settings"], target.parts["settings"]
    edits = [o for o in setting_bytes(target) if old[o] != new[o]]
    if edits:
        if ask(link, b"O") != b"\x01":
            raise IOError("the settings copy did not open")
        for o in edits:
            if ask(link, b"W", struct.pack("<H", o) + new[o:o + 1]) != b"\x01":
                raise IOError(f"settings byte {o} refused")
        copy = _read_settings(link, len(new))
        bad = [o for o in edits if copy[o] != new[o]]
        if bad:
            raise IOError(f"settings copy wrong at {bad}: not committed")
        if ask(link, b"C") != b"\x01":
            raise IOError("settings commit refused")
    return {"sectors": done, "settings_bytes": edits}


def settings_moved(base: RadioImage, fresh: RadioImage, target: RadioImage) -> list[int]:
    """Settings bytes this write changes that the radio itself changed since the diff (then nothing is written)."""
    b, f, t = base.parts["settings"], fresh.parts["settings"], target.parts["settings"]
    return [o for o in setting_bytes(target) if t[o] != f[o] and f[o] != b[o]]


def write_regions(img: RadioImage) -> bytes:
    """What must not have changed on the radio before a write: the channel area (the settings are checked byte by
    byte, as the radio keeps its live state in the same block)."""
    return img.parts["channels"]


def with_regions(base: RadioImage, src: RadioImage) -> RadioImage:
    st = bytearray(base.parts["settings"])
    for o in setting_bytes(src):
        st[o] = src.parts["settings"][o]
    return RadioImage(FAMILY, base.model, {"settings": bytes(st), "channels": src.parts["channels"]})


# ------------------------------------------------------------------ channel area
def tone_code(t) -> int:
    """'' none; '88.5' CTCSS in 0.1 Hz; 'D023N' / 'D023I' DCS."""
    if not t:
        return 0
    t = str(t).strip()
    if t[0] in "Dd":
        v = 0x8000 | int(t[1:4], 8)
        return v | (0x4000 if t.upper().endswith("I") else 0)
    return int(round(float(t) * 10))


def tone_text(v: int) -> str | None:
    if not v:
        return None
    if v & 0x8000:
        return "D%03o%s" % (v & 0x1FF, "I" if v & 0x4000 else "N")
    return "%.1f" % (v / 10)


def decode(img: RadioImage) -> dict:
    a = img.parts["channels"]
    out: dict = {"digital_channels": [], "analog_channels": [], "other_channels": [], "zones": [], "contacts": []}
    t = a[TGN_AT:TGN_AT + 2 * SECT]
    if t[:4] == b"WXTN":
        n, size = struct.unpack_from("<HH", t, 4)
        tseen = set()
        for i in range(min(n, (2 * SECT - 16) // max(size, 16))):
            e = t[16 + size * i: 16 + size * i + size]
            key = struct.unpack_from("<I", e, 0)[0]
            nm = e[4:16].split(b"\0")[0].decode("latin1")
            label = nm if nm not in tseen else f"{nm} ({key & 0xFFFFFF})"
            tseen.add(label)
            out["contacts"].append({"name": label, "dmr_id": key & 0xFFFFFF, "kind": key >> 24})
    tgname = {c["dmr_id"]: c["name"] for c in out["contacts"] if c["kind"] == 1}
    names: list[str | None] = []
    seen = set()
    if a[:4] == b"WXC1":
        nz, nrec = struct.unpack_from("<HH", a, 4)
        for i in range(min(nrec, MAXREC)):
            r = a[RECS_AT + REC * i: RECS_AT + REC * i + REC]
            rx, tx = struct.unpack_from("<II", r, 14)
            if rx == 0xFFFFFFFF:
                names.append(None)
                continue
            name = r[0:NAME_LEN].split(b"\0")[0].decode("latin1").rstrip() or f"CH{i + 1}"
            if name in seen:
                name = f"{name} #{i + 1}"
            seen.add(name)
            names.append(name)
            mode = MODE_NAME.get(r[27], f"mode {r[27]}")
            e = {"name": name, "mode": mode, "rx_hz": rx, "tx_hz": tx or rx,     # record order: 'reordered'
                 **({"rx_only": True} if not tx else {}),
                 **({"power": POWER[r[26] >> 4 & 3]} if r[26] >> 4 & 3 else {}),     # 0: the radio's own setting
                 **({"skip": True} if r[26] & 0x40 else {})}
            if mode == "fm":
                rt, tt = struct.unpack_from("<HH", r, 22)
                e.update(rx_tone=tone_text(rt), tx_tone=tone_text(tt), wide=bool(r[26] & 1))
                out["analog_channels"].append(e)
            elif mode == "dmr":
                tg = struct.unpack_from("<I", r, 30)[0]
                e.update(colour_code=r[28] & 15, timeslot=2 if r[28] & 0x10 else 1, talkgroup=tg,
                         group_call=bool(r[26] & 2))
                if tgname.get(tg):
                    e["tx_contact"] = tgname[tg]
                out["digital_channels"].append(e)
            else:
                if mode == "ysf":
                    e["dg_id"] = struct.unpack_from("<I", r, 30)[0]
                out["other_channels"].append(e)
        for z in range(min(nz, MAXZONE)):
            e = a[16 + 24 * z: 40 + 24 * z]
            first, cnt = struct.unpack_from("<HH", e, 16)
            mem = [struct.unpack_from("<H", a, MEMB_AT + 2 * k)[0] for k in range(first, first + cnt)]
            out["zones"].append({"name": e[:16].split(b"\0")[0].decode("latin1"),
                                 "members": [names[m] if m < len(names) and names[m] else f"#{m + 1}" for m in mem]})
    st = img.parts.get("settings") or b""
    if len(st) >= DMR_ID_AT + 4:
        out["general"] = {"radio_id": struct.unpack_from("<I", st, DMR_ID_AT)[0]}
    return out


def validate(img: RadioImage) -> list[Issue]:
    out = []
    if len(img.parts.get("channels", b"")) != AREA:
        out.append(Issue("error", "channels", "channel area is not 48 sectors"))
    if len(img.parts.get("settings", b"")) != SETTINGS_SIZE:
        out.append(Issue("error", "settings", f"settings block is {len(img.parts.get('settings', b''))} bytes, "
                                              f"not {SETTINGS_SIZE}: another WaveX layout; writing stays closed"))
    return out


def _record(c: dict, name: str, contacts: dict) -> bytes:
    kind = c.get("mode") or ("dmr" if "colour_code" in c else "fm")
    r = bytearray(REC)
    nb = name.encode("ascii", "replace")[:NAME_LEN]
    r[0:len(nb)] = nb
    tx = 0 if (c.get("rx_only") or kind == "dpmr") else int(c.get("tx_hz") or c["rx_hz"])
    struct.pack_into("<II", r, 14, int(c["rx_hz"]), tx)
    power = {"low": 1, "mid": 2, "high": 3}.get(str(c.get("power", "")).lower(), 0)
    r[27] = MODES[kind]
    flags = power << 4 | (0x40 if c.get("skip") else 0)
    if kind == "dmr":
        ct = contacts.get(c.get("tx_contact"))
        group = 1 if (ct or {}).get("call_type", "group") == "group" else 0
        ts2 = 1 if str(c.get("timeslot")) in ("2", "pseudo-trunk") else 0
        flags |= group << 1
        r[28] = (int(c.get("colour_code", 1)) & 15) | (0x10 if ts2 else 0)
        struct.pack_into("<I", r, 30, int(ct["dmr_id"]) if ct else 0)
    elif kind == "fm":
        struct.pack_into("<HH", r, 22, tone_code(c.get("rx_tone")), tone_code(c.get("tx_tone")))
    elif kind == "ysf":
        struct.pack_into("<I", r, 30, int(c.get("dg_id", 0)))
    r[26] = flags
    return bytes(r)


def build(plan: dict, base: RadioImage) -> tuple[RadioImage, list[dict]]:
    """The channel area the plan gives (records in the plan's channel order, its zones and, as WaveX has no roam
    lists and roams over the DMR repeaters of the zone you are in, each roam list as a zone), the talk-group names
    of every group contact, the catalogue settings and the DMR ID; the rest of the settings from base."""
    left: list[dict] = []
    contacts = {c["name"]: c for c in plan.get("contacts") or []}
    every = {c["name"]: c for k in ("digital_channels", "analog_channels", "other_channels")
             for c in plan.get(k) or []}
    order = [n for n in plan.get("channel_order") or [] if n in every] + \
        [n for n in every if n not in set(plan.get("channel_order") or [])]
    if len(order) > MAXREC:
        for n in order[MAXREC:]:
            left.append({"what": "channel", "name": n, "why": f"channel records full ({MAXREC})"})
        order = order[:MAXREC]
    used: set[str] = set()
    recs, recno, shown = [], {}, {}
    for n in order:
        nm = n[:NAME_LEN].rstrip()
        k = 2
        while nm in used:
            nm = n[:NAME_LEN - 2] + f"~{k}"
            k += 1
        used.add(nm)
        recno[n] = len(recs)
        shown[n] = nm
        recs.append(_record(every[n], nm, contacts))
    zl = [(z["name"], [m.split(":", 1)[-1] for m in z.get("members") or []]) for z in plan.get("zones") or []]
    for rl in plan.get("roam_lists") or []:
        mem = [m.split(":", 1)[-1] for m in rl.get("members") or [] if m != "<selected>"]
        ok = [m for m in mem if m in every and (every[m].get("mode") or "dmr") == "dmr"
              and every[m].get("tx_hz") != every[m].get("rx_hz")]
        if ok:
            zl.append((rl["name"], ok[:32]))
    zones, members = [], []
    for zn, zm in zl:
        m = [recno[x] for x in zm if x in recno]
        if not m:
            left.append({"what": "zone", "name": zn, "why": "none of its channels is on this radio"})
            continue
        if len(zones) >= MAXZONE:
            left.append({"what": "zone", "name": zn, "why": f"zones full ({MAXZONE})"})
            continue
        zones.append((zn[:16], len(members), len(m)))
        members += m
    area = bytearray(b"\xff" * AREA)
    for i, r in enumerate(recs):
        area[RECS_AT + REC * i: RECS_AT + REC * i + REC] = r
    hdr = bytearray(b"\xff" * RECS_AT)
    hdr[0:4] = b"WXC1"
    struct.pack_into("<HH", hdr, 4, len(zones), len(recs))
    hdr[8:16] = bytes(8)
    for i, (n, first, cnt) in enumerate(zones):
        e = bytearray(24)
        nb = n.encode("ascii", "replace")
        e[0:len(nb)] = nb
        struct.pack_into("<HH", e, 16, first, cnt)
        hdr[16 + 24 * i: 40 + 24 * i] = e
    hdr[RXG_AT: RXG_AT + 16 * 56] = bytes(16 * 56)        # 16 empty receive talk-group lists: every group plays
    for i, m in enumerate(members):
        struct.pack_into("<H", hdr, MEMB_AT + 2 * i, m)
    area[0:RECS_AT] = hdr
    names: dict[int, str] = {}
    for c in every.values():
        ct = contacts.get(c.get("tx_contact"))
        if ct and ct.get("dmr_id"):
            names.setdefault(int(ct["dmr_id"]), ct["name"])
    for ct in contacts.values():
        if ct.get("call_type", "group") == "group" and ct.get("dmr_id"):
            names.setdefault(int(ct["dmr_id"]), ct["name"])
    keys = sorted(((1 << 24 | tg), n[:12]) for tg, n in names.items() if tg)
    t = bytearray(b"\xff" * (2 * SECT))
    t[0:4] = b"WXTN"
    struct.pack_into("<HH", t, 4, len(keys), 16)
    t[8:16] = bytes(8)
    for i, (k, n) in enumerate(keys[:(2 * SECT - 16) // 16]):
        e = bytearray(16)
        struct.pack_into("<I", e, 0, k)
        nb = n.encode("ascii", "replace")
        e[4:4 + len(nb)] = nb
        t[16 + 16 * i: 32 + 16 * i] = e
    area[TGN_AT: TGN_AT + 2 * SECT] = t
    st = bytearray(base.parts["settings"])
    parts = {"settings": st}
    by_key = {f.key: f for f in FIELDS}
    for s in plan.get("settings") or []:
        f = by_key.get(s["key"])
        if f is not None and f.writable:
            f.write(parts, s["value"])
    rid = (plan.get("general") or {}).get("radio_id")
    if rid not in (None, "") and len(st) >= DMR_ID_AT + 4:
        struct.pack_into("<I", st, DMR_ID_AT, int(rid))
    return RadioImage(FAMILY, base.model, {"settings": bytes(st), "channels": bytes(area)}), left
