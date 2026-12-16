# 0003 — Scan-list writing: design (not built yet)

Status: **partially built** (2026-12-14). BUILT & tested: the channel→scan-list field is
writable for both channel types (Phase B, verified), and `set_scan_list` edits an existing
list's name + members (Phase A, no count change). Also BUILT: `add_scan_list`/`remove_scan_list` — a local template-vs-E2 comparison proved scan
lists have NO count-companion (`research/findings/2026-12-14-scan-lists-have-no-companion.md`),
so creation only appends the 0x06D+0x04D entries. The repeater import now creates one scan list
per province (end-to-end staged against E2: 3→14 lists, companion counts consistent, directory
OK, no validation errors). DONE: the import now points each channel at its home-province list automatically
(profile carries the list by name; apply_change resolves name -> index after the lists exist).
Scope: make scan lists writable so the repeater import can apply its scan plan
(`report.scan_lists_not_applied` today). Scan-list design confirmed by the owner:
one scan list per province = own-province repeaters first, then reachable neighbours,
capped at 32 (nearest first); this mirrors the province zone. See [[repeaters]] docs.

Tags: V verified by reading the E2 HP785 backup via the SDK; H hypothesis; D decision.

## Records (V, from the E2 backup)
| Role | Type | in_use | cap | entry size | Codec |
|---|---|---|---|---|---|
| Scan list (name + settings) | 0x06D | 3 | 64 | 56 B | `ScanList` (= `Zone`; models **name only** today) |
| Scan list members | 0x04D | 3 | 64 | 334 B | `ChannelList`, **identical codec to zones' 0x023**; per-list member cap **32** |

- The member-list codec (`E.ChannelList`) is the **same verified code** zones already write
  (0x023). `codeplug.remove_entry` already iterates `(ZONE_LISTS, SCAN_MEMBERS)`. So writing
  scan-list **members** reuses a path proven for zones — low risk.
- Scan-list **capacity**: 64 lists; 32 members per list (matches the CPS help: Scan List 1–64
  portable/mobile, ≤32 members). The HP785 repeater (not our case) would be 1 list / 17 analog.

## Phase A — name + members (well-founded, mirrors zones)
Add to `Codeplug`, mirroring `add_zone` / `set_zone` / `remove_zone`:
- `add_scan_list(name, members, template_index=0)`: copy a template 0x06D entry (keeps all
  unknown/settings bytes), set name; copy a template 0x04D entry, set members; append both in
  step; handle the companion (see open point) and the record directory (via `append_entry`,
  as zones do).
- `set_scan_list(i, name?, members?)`: like `set_zone`.
- `remove_scan_list(i)`: remove 0x06D + 0x04D entries + companion.
- Wire `profile_to_changes` + `SECTIONS` + `stage_spec` for section `scan_lists`, and drop the
  `scan_lists_not_applied` block in `repeaters/plan.py` once this lands.

**Open before Phase A ships (must verify, V):**
1. **Companion record?** Records whose count tracks scan lists (candidates from the backup):
   0x106 (56 B), 0x2BA (92 B), 0x2BB (92 B). Zones keep companions (0x0AC, 0x09E) and
   `validate()` enforces the counts. Check whether any of these is a scan-list companion that
   must grow/shrink with 0x06D; if so, extend `_companion_*` + `_companion_counts`. If none,
   document that scan lists have no companion.
2. **Priority channels.** A scan list has Priority Channel 1/2 that index into its own members
   (CPS help). Copy-from-template preserves them, but `set`/`remove` of members must clamp or
   clear a priority index that falls outside the new member set, or the CPS/radio may reject it.
3. **Directory growth** behaves as for zones (confirm `directory_check()` stays `ok` after add).

## Phase B — the channel→scan-list association (digital PINNED; analog pending)

### Digital channel 0x026 — VERIFIED (V, 2026-12-14, CPS-PC edit + E2 cross-check)
CPS-PC set digital ch1 Scan List None→QTH and isolated exactly one changed data block
(image 0x20A3B0; rec B authoritative). The changed bytes land on OUR predicted offsets:
- payload **+56** (gate-dependent): **scan-list index, 0-BASED** (QTH at tree position 1 → 0x00).
- payload **+58** bits 4–5: **gate**, polarity INVERTED from our old guess —
  **0x10 set = NONE/disabled; 0x00 = a list is active**. (Low bits 0–1 are the timeslot.)
- payload +50 also bumps a per-record counter (fyi, not the scan field).

Corrected read: `active = (gate & 0x30) == 0x00; list = byte56 (0-based) if active else None`.
E2 confirms: only channel 4 (gate 0x00, byte56 0x00) has a list (index 0); all others gate
0x10/0x11/0x12 (bit 0x10 set) = none. **Our current SDK decode is BACKWARDS** (it treats
0x10-set as "has list" and reads 1-based), so it mislabels every channel. Fix needed:

```
# entities.DigitalChannel.decode — current (WRONG):
slrl = b[56] - 1 if (b[58] & 0x30) == 0x10 and b[56] else None
# corrected (V):
slrl = b[56] if (b[58] & 0x30) == 0x00 else None   # 0-based; 0x10-set = none
```
Encode must set bits 4–5 of +58 to 0x00 and byte56 = index when assigning, or set bit 0x10
(and the CPS leaves byte56 as-is) when clearing. Caveat: bits 4–5 may also encode Roam List
(the field is "Scan List/Roam List"); we have scan(0x00) and none(0x10) examples only —
treat 0x20/0x30 as not-a-scan-list until seen.

### Analog channel 0x027 +65 — VERIFIED (V, 2026-12-14, CPS-PC edit + E2)
Single byte at payload **+65**, **1-BASED**, 0 = none, 1 = first list. **No gate byte**
(unlike digital). CPS-PC pinned it (QTH→None changes only image 0x229BAB = payload+65). Our
existing decode `b[65]-1 if b[65] else None` was already correct. E2 confirms: analog channels
map byte 1→QTH, 2→Car, 3→Repeaters, 0→none. Stays READ_ONLY only because the write path isn't
built yet (not for lack of evidence).

### Digital vs analog summary (both V)
| Type | Record | Offset | Encoding | Gate |
|---|---|---|---|---|
| Digital | 0x026 | payload +56 | 0-based index | +58 bits4-5: 0x00 active, 0x10 none |
| Analog | 0x027 | payload +65 | 1-based (0=none) | none |

Roam-list selector (digital +58 bits4-5 = 0x20/0x30?) is untested; we don't write roam lists.

**Once applied:** flip `READ_ONLY` off for digital `scan_list`, update the support matrix
(0x026/0x027 rows) from 👁 to ✅, and let the import set each channel's own scan list = its
home province. Validation range-check must use the corrected 0-based + gate semantics.

## Phase C — individual scan-list settings (later, optional)
Scan Type, CTCSS/CDCSS Scan Mode, Scan TX Mode, Designated Tx, Hang Time, Talkback, Vote
params, etc. (CPS help, section 08_Scan). Offsets unknown; the CPS Export Conventional data
(CPS-PC path C) or the field series will give them. Until then `ScanList` keeps copy-from-
template semantics (these bytes are preserved, not editable).

## Why this split
Phase A reuses the verified zone/`ChannelList` machinery → safe to build and test against the
E2 backup. Phase B writes a byte whose position is still a hypothesis → building it now risks
corrupting a channel, so it waits for evidence. This keeps the project's V/R/H discipline.

Relates to [[STATUS]]; [[2026-12-14-hp785-cps-field-inventory]] (CH D1 Scan List control id);
CPS-PC path C (CPS Export/Import) will likely pin Phase B and C offsets.
