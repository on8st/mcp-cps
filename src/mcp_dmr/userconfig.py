# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Scaffold for a user's own, private configuration folder ("my-radios").

mcp-dmr holds code and format knowledge only. A user's radios (channels, contacts, IDs, backups)
belong in their own private folder or repository, never in an mcp-dmr checkout or fork.
All example values below are fictional.
"""
from __future__ import annotations

from pathlib import Path

GITIGNORE = """\
# Raw radio images contain the serial number, radio ID and key tables: never commit them.
*.packed
*.plain
*.img
*.rdt
backups/
.DS_Store
"""

README = """\
# my-radios (private)

My own radio configuration, managed with mcp-dmr. **Keep this repository private.**

- `profiles/`: shared configuration (layer 3): channels, contacts, zones, RX groups.
  The same profile can go to several radios. Apply with the MCP tool `stage_from_file`
  (or `stage_profile_application`), check the diff, approve, commit.
- `devices/`: one file per physical radio (layer 4): radio name, DMR radio ID, which profiles.
  These values are never copied between radios; change them with `stage_changes` (section `general`).
- Backups (`*.packed`) stay in mcp-dmr's data folder (`~/.local/share/hytera-mcp`) and are git-ignored
  here. If you want them in git, encrypt them first (for example with `age`).

Start from your radio: `export_codeplug <device> profiles/<name>.yaml yaml`, then edit and stage.
Contacts hold other people's names and DMR IDs: treat them as personal data.
"""

PROFILE = """\
# Example profile (fictional values). Same shape as `export_codeplug ... yaml`.
# Entries are upserted by name; anything not listed here stays as it is on the radio.
contacts:
  - {name: Example TG, call_type: group, dmr_id: 99}
digital_channels:
  - {name: Example DMR, rx_hz: 433450000, tx_hz: 433450000, colour_code: 1, timeslot: 1, tx_contact: Example TG}
analog_channels:
  - {name: Example FM, rx_hz: 145500000, tx_hz: 145500000, rx_tone: null, tx_tone: "88.5"}
zones:
  - {name: Example zone, members: ["digital:Example DMR", "analog:Example FM"]}
"""

DEVICE = """\
# One physical radio (fictional values). Device-specific: never copied to another radio.
model: HP785
radio_name: EXAMPLE-1
radio_id: 1234567          # your own DMR radio ID
profiles: [example]
"""

FILES = {".gitignore": GITIGNORE, "README.md": README, "profiles/example.yaml": PROFILE,
         "devices/example.yaml": DEVICE}


def _inside_mcp_dmr(p: Path) -> Path | None:
    for d in [p, *p.parents]:
        if (d / "src" / "mcp_dmr").is_dir() or (d / "src" / "hytera_sdk").is_dir():
            return d
    return None


def init_config(target: Path) -> list[Path]:
    target = target.expanduser().resolve()
    repo = _inside_mcp_dmr(target)
    if repo is not None:
        raise SystemExit(f"refused: {target} is inside the mcp-dmr checkout {repo}; "
                         "your configuration must live outside it")
    existing = [target / r for r in FILES if (target / r).exists()]
    if existing:
        raise SystemExit(f"refused: would overwrite {', '.join(map(str, existing))}")
    made = []
    for rel, text in FILES.items():
        p = target / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        made.append(p)
    return made
