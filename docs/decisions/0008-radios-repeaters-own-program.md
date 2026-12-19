# 0008 Four tabs and settings on four levels: Radios, Repeaters, Own channels, Program

Status: accepted by the owner (2026-12-18, "Ja"). Replaces the tab layout of 0007 (Radios / Repeaters / Versions);
the write path of 0007 (status per radio, one-time key, hold to write, read-back check, undo) is unchanged.

## Problem

In 0007 the Radios tab mixed three things: what belongs to the radio itself (keys, sound, display, time), the
channels and zones the owner makes, and the public repeater information. Settings could only be shared by "all
radios" or set per radio; a setting that should hold for every HP785, or for "the radios in the car", had to be
repeated. Raw CPS settings also differ per model, so "all radios" could not hold them at all.

## Decision

**Four tabs.**

- **Radios**: only what is the radio's own, never channels or zones. A side tree with four levels: *All radios*,
  *Groups* (made by the owner, any radios), *Models*, *Radios*. **The more specific level wins:**
  all → group → model → this radio. On a radio each setting shows where its value comes from (from: all, group x,
  model, own, or "as on the radio" when no level names it: unmanaged settings stay as they are on the radio).
  A change on a radio asks where it goes: this radio, one of its groups, its model, or (a concept) all radios;
  when a more specific level keeps its own value the page says so. "Back to inherited" drops the radio's own value.
- **Concepts** for "All radios" and mixed groups: ten settings every radio knows (time zone, time and date format,
  backlight, keypad tone, power-on tone/volume/message, LED, GPS), stored as `common:` in a layer and turned per
  model into its own CPS field. A concept a model has no field for is listed under "not applicable on this model";
  a value it does not take is left out with the reason. Raw CPS settings only on a level of one model (a model, a
  group of one model, a radio).
- **Repeaters**: the public lists (search, map) and the owner's corrections over them. Adding a repeater puts it in
  a repeater list (default `repeaters-eigen`), not on a radio; the list is switched on per radio in Program.
- **Own channels**: the owner's channels (grouped by file; "for all radios" or "only radio x"), zones (in the layer
  they belong to) and talkgroups.
- **Program**: per radio, everything brought together: the fixed settings layers (all, groups, model, this radio),
  check boxes for repeater lists and channel sets, what the radio will hold, what is left out or not applicable,
  the difference, hold to write, undo, and the versions (backups). "Hold to write all radios" when several have
  changes.

**Layers in the folder** (a radio's `templates:` list, merged in order, later wins), in a fixed order the dashboard
keeps: `alle-radios`, `groep-<name>`…, `model-<model>`, the content layers (repeater lists, channel sets, in the
owner's order), `<radio>-eigen`. Roles follow from the name. Templates written by hand keep working.

## Consequences

- The settings a radio was adopted with are no longer copied into its template (unmanaged settings stay on the
  radio); existing settings-only templates are moved to `model-<model>` (history kept).
- Raw settings on "All radios" are refused (models differ); concepts are the shared language.
- Browser scenarios cover the four tabs, the levels, the chooser, groups, the repeater list flow and Program
  (desktop, phone width, Dutch).
