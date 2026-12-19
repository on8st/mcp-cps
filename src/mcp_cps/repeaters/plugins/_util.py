# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Small conversions shared by the source plugins."""
from __future__ import annotations

import re

NETWORKS = {"bm": "Brandmeister", "brandmeister": "Brandmeister", "dmr-plus": "DMR+", "dmr+": "DMR+",
            "dmrplus": "DMR+", "tgif": "TGIF", "freedmr": "FreeDMR", "dmr-marc": "DMR-MARC", "none": None, "": None}


def num(x) -> float | None:
    try:
        v = float(str(x).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v


def hz_from_mhz(x) -> int | None:
    v = num(x)
    return int(round(v * 1_000_000)) if v and v > 0 else None


def tone(x) -> str | None:
    """A CTCSS tone as '88.5', or None (0, empty, DCS codes and text are not tones)."""
    v = num(x)
    return f"{v:.1f}" if v and 60 <= v <= 260 else None


def colour_code(x) -> int | None:
    if isinstance(x, int):
        return x if 0 <= x <= 15 else None
    m = re.search(r"(?:CC\s*)?(\d{1,2})", str(x or ""), re.I)
    v = int(m.group(1)) if m else None
    return v if v is not None and 0 <= v <= 15 else None


def network(x) -> str | None:
    s = str(x or "").strip()
    return NETWORKS.get(s.lower(), s or None)


MODES = ("FM", "DMR", "YSF", "DSTAR")      # the repeater modes mcp-cps knows (C4FM/Fusion is YSF, DV is D-Star)
ALIASES = {"NFM": "FM", "WFM": "FM", "FM-N": "FM", "ANALOG": "FM", "ANALOGUE": "FM",
           "C4FM": "YSF", "FUSION": "YSF", "SYSTEMFUSION": "YSF", "WIRES-X": "YSF",
           "D-STAR": "DSTAR", "DV": "DSTAR"}


def mode_parts(x) -> set[str]:
    """'YSF/FM ' -> {'YSF', 'FM'}; NFM counts as FM, C4FM as YSF, D-STAR and DV as DSTAR."""
    parts = {p for p in re.split(r"[/ ,+&]+", str(x or "").upper()) if p}
    return parts | {ALIASES[p] for p in parts if p in ALIASES}


def skip(callsign, source, reason, **kw) -> dict:
    return {"callsign": callsign, "source": source, "reason": reason, **kw}
