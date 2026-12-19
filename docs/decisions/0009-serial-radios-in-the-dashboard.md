# 0009 Radios on a serial cable in the dashboard: Baofeng DM-32 (WaveX) and UV-5R Mini

Status: asked for by the owner (2026-12-18: every supported radio must be able to appear in the dashboard).
Builds on 0007 (write path) and 0008 (tabs and setting levels); nothing there changes for the Hytera radios.

## Problem

The DM-32 and the UV-5R Mini were programmed with one-off scripts (`build/dm32_build.py`, `build/uv5rmini_build.py`)
outside the dashboard: no status, no diff, no versions, no undo. They hang on a USB serial cable, they have no serial
number the cable gives, and their memory is one image, not a list of records the radio edits one at a time.

## Decision

- New package `baofeng_sdk`: the serial link (`link.py`), one codec per family (`wavex.py` DM-32, `uv5rmini.py`
  UV-5R Mini) with read, decode, build and write, simulators (`sim.py`) and `SerialService` (`service.py`), which has
  the same interface as the Hytera service (devices, read, codeplug, backups, stage, preview, approve, commit).
- `mcp_cps.radios.Radios` puts both services behind one: device ids `cable:` / `serial:` go to the serial service,
  everything else to the Hytera service. The dashboard and the MCP server use it unchanged.
- A cable is shown as "Cable cu.usbserial-…" until the owner reads it; the radio on it then becomes `serial:dm-32` or
  `serial:uv-5r-mini`. The fingerprint is the model (H: the cable gives no serial number), so one radio per model.
  A cable belongs to the radio read on it last; the other one shows offline with "Read again".
- Writing (only when the owner holds the button, as in 0007): fresh read and backup; stop when the model or firmware
  text changed; stop when the radio changed since the shown diff (settings bytes and channel area); build again on the
  fresh image; the diff must be the approved one; write only the blocks/sectors that differ (DM-32 header sector
  last, settings by copy-and-check); wait; read back and check. Calibration and other radio-own data are never
  written. Undo puts a backup's writable regions back onto a fresh read.
- Building uses the 0008 layers. New capabilities in `mcp_cps.build`: several bands, modes, all contacts, keep the
  channel order, other modes (YSF, D-Star, dPMR) kept, and a `layout` in the radio file for radios without zones
  (the Mini: blocks of channel numbers per zone list). Adopting a Mini records its own numbering as layout, so it is up
  to date right after.
- Settings: per family a small field table with levels (2 shown, 3 writable, 4 written and checked on a radio);
  concepts (time format, backlight, keypad/power-on tone, LED, GPS) map to the DM-32 and Mini fields.

## Checks

- V: `tests/test_baofeng.py` (9) and `tests/test_webapp_serial.py` (3): read, build, write, undo, refused sector,
  swapped radio, empty cable, changed-since-diff refused; dashboard cable → read → adopt → up to date → model setting →
  write → versions → undo. Browser scenario `serial_flow` (38 steps). Full suite 269 passed, 3 skipped.
- V: `build/regress_0009.py` on a copy of the owner folder: the new drivers build images byte-identical to the old
  scripts for both radios.
