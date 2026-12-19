# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Settings every radio knows, as concepts rather than bytes (decision 0008).

A concept ("time zone", "keypad tone") is set once for all radios or for a group of radios of different models; each
driver maps it to its own CPS field. A radio whose model has no field for a concept shows it as "not applicable":
that is not an error. Raw CPS settings stay per model (a byte of one model means nothing on another).

Templates hold concepts under `common:` (`common: {time_zone: GMT+1:00}`), raw settings under `settings:`.
"""
from __future__ import annotations

from functools import lru_cache

# id -> labels and the CPS name per model ("*" = every Hytera model in the catalogue; another family names its own
# field). "values" translates a value where a model words it otherwise. Only fields at level 3+ are written;
# lower ones are shown and left out, as any setting.
CONCEPTS: dict[str, dict] = {
    "time_zone": {"en": "Time zone", "nl": "Tijdzone", "cps": {"*": "Common/Setting/Time Zone"}},
    "time_format": {"en": "Time format", "nl": "Tijdformaat",
                    "cps": {"*": "Common/RTC/Time Format", "DM-32": "Settings/Display/Clock"},
                    "values": {"DM-32": {"12 Hour": "12 h", "24 Hour": "24 h"}}},
    "date_format": {"en": "Date format", "nl": "Datumformaat", "cps": {"*": "Common/RTC/Date Format"}},
    "backlight": {"en": "Backlight", "nl": "Achtergrondverlichting",
                  "cps": {"*": "Common/Setting/Backlight", "DM-32": "Settings/Display/Backlight",
                          "UV-5R Mini": "Settings/Backlight"}},
    "keypad_tone": {"en": "Keypad tone", "nl": "Toetstoon",
                    "cps": {"*": "Common/UI Setting/Conventional/Keypad Tone", "UV-5R Mini": "Settings/Beep"}},
    "power_on_tone": {"en": "Power-on tone", "nl": "Opstarttoon",
                      "cps": {"*": "Common/UI Setting/Conventional/Power On Tone",
                              "DM-32": "Settings/Sound/Start-up sound"}},
    "power_on_volume": {"en": "Power-on volume", "nl": "Volume bij opstarten",
                        "cps": {"*": "Common/UI Setting/UI Setting/Power On Volume"}},
    "power_on_message": {"en": "Power-on message", "nl": "Welkomstbericht",
                         "cps": {"*": "Conventional/General Setting/Setting/Power on Message Type"}},
    "led": {"en": "LED indicator", "nl": "LED-indicator",
            "cps": {"*": "Common/UI Setting/UI Setting/LED", "DM-32": "Settings/Display/LED"},
            # the Hytera LED is one check box; the DM-32 words it as a choice (Off, RX / TX, RX/TX + blink, All)
            "values": {m: {"Off": "off", "RX / TX": "on", "RX/TX + blink": "on", "All": "on"}
                       for m in ("HP785", "HM785")}},
    "gps": {"en": "GPS", "nl": "GPS",
            "cps": {"*": "Conventional/General Setting/Accessories/GPSGenerator_", "DM-32": "Settings/GPS/GPS"}},
}


def field(concept: str, model: str):
    """The catalogue field of this concept on this model, or None (not applicable)."""
    from .build import find_setting
    c = CONCEPTS.get(concept)
    if not c:
        raise KeyError(f"no concept {concept!r}")
    from .build import HYTERA
    name = c["cps"].get(model) or (c["cps"].get("*") if model in HYTERA else None)
    if not name:
        return None
    try:
        f = find_setting(name, model)
    except KeyError:
        return None
    return f if f.model == model else None


@lru_cache(maxsize=None)
def by_key(model: str) -> dict:
    """{catalogue key: concept id} for one model."""
    return {f.key: cid for cid in CONCEPTS if (f := field(cid, model)) is not None}


def options(f) -> list[str]:
    return ["on", "off"] if f.encoding == "bit" else list(f.table or {})


def check(concept: str, model: str, value) -> str | None:
    """None when this value can go to this model, else why not (the radio keeps its value)."""
    f = field(concept, model)
    if f is None:
        return "not applicable"
    value = translate(concept, model, value)
    if f.encoding != "bit" and f.table and str(value) not in f.table:
        return f"{value!r} is not a value of this model ({', '.join(list(f.table)[:6])}…)"
    return None


def to_settings(common: dict | None, model: str) -> tuple[dict, list[dict]]:
    """({cps name: value}, [{concept, why}]) for one layer's `common:` on one model."""
    from .build import cps_name
    out, skipped = {}, []
    for cid, value in (common or {}).items():
        try:
            why = check(cid, model, value)
        except KeyError as e:
            skipped.append({"concept": cid, "why": str(e).strip('"')})
            continue
        if why:
            skipped.append({"concept": cid, "why": why})
            continue
        out[cps_name(field(cid, model))] = translate(cid, model, value)
    return out, skipped


def translate(concept: str, model: str, value):
    """The value as this model words it ('24 Hour' is '24 h' on a DM-32)."""
    return (CONCEPTS.get(concept, {}).get("values", {}).get(model) or {}).get(str(value), value)


def describe(models: list[str], nl: bool = False) -> list[dict]:
    """Every concept with its label, the values it takes and, per model, the field (or not applicable)."""
    rows = []
    for cid, c in CONCEPTS.items():
        per, opts = {}, []
        for m in models:
            f = field(cid, m)
            per[m] = None if f is None else {"level": f.level, "writable": f.writable}
            for o in options(f) if f else []:
                if o not in opts:
                    opts.append(o)
        rows.append({"id": cid, "label": c["nl" if nl else "en"], "label_en": c["en"], "label_nl": c["nl"],
                     "options": opts, "models": per})
    return rows
