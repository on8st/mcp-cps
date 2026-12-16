# 0004 — The codeplug validator as the core deliverable

Decision (owner, 2026-12-14): the project's heart is a **codeplug validator** — one that
checks every field is legal, mutually consistent, and **will be accepted by the radio**. It is
the executable form of "complete codeplug documentation": each verified field is simultaneously
a documentation entry and a validation rule. Writing to a radio is gated behind it.

## Two modes (both required)
1. **Known fields** — check legality (range, enum, encoding) and cross-field consistency.
2. **Unknown bytes** — preserve verbatim and verify they are untouched (the byte-identical
   read-modify-write invariant). This is what makes writing **safe before we understand
   everything**: incomplete knowledge is not unsafe, as long as what we don't model is copied
   through unchanged and proven unchanged. The validator must therefore also answer
   "did this edit touch only the records it claimed to?".

## Three layers of rules
- **Per-field legality**: value in range / in enum / encodable (e.g. colour code 0–15, CTCSS
  60–260 Hz, scan-list index in range, frequency u32 LE Hz).
- **Cross-field / cross-record consistency**: references resolve (zone/scan members, tx_contact,
  rx_group), capacities (records, per-list member cap 32), companion-record counts, scan-list
  priority channels are members, a zone/scan list is non-empty, etc.
- **Image-wide integrity**: the record directory matches the records, record size fields are
  self-consistent, the plain image length equals the model's expected length, and **any header
  checksum/nonce the radio verifies is recomputed** (CPS-PC saw a value at image **0x90** change on
  every save — we must learn whether the radio verifies it before we rely on a write).

## Completeness is falsifiable (how we measure "done")
The CPS and the radio are the ground-truth validators. Completeness is measured, not felt:
- every codeplug the **CPS accepts** (CPS-PC captures) must pass our validator;
- every **radio read-back** after a write must equal what we wrote (the write path already does
  read-back-and-compare);
- a case the radio/CPS accepts but we reject (or vice versa) is a **gap** — a new rule + doc
  entry to add. This gives a concrete backlog instead of a vague "document everything".

A validator proves **legality and acceptance**, not on-air **meaning**. Meaning (what a field
does) comes mostly from the CPS help; acceptance is the hard, safety-critical part, so it is the
validator's focus.

## Gap list

### Have today (`Codeplug.validate()`, V unless noted)
- Companion-record counts (0x0AD channels; 0x0AC/0x09E zones).
- Record directory integrity (`directory_check`).
- References resolve: zone & scan-list members, digital tx_contact, scan_list index, rx-group
  member slots in use.
- Band limits per channel (from record 0x001; else a 136–941 MHz warning).
- Timeslot known (warning); duplicate channel names (warning).
- The byte-identical round-trip holds on real images (safety backstop, tested).

### Missing — image-wide (highest priority for safe writes)
1. ~~Header checksum/nonce at 0x90~~ **RESOLVED (V, 2026-12-14)**: the 0x90 region is a
   **timestamp**, not a checksum — 0x94 modified date, 0x98 modified time, 0x9a creation date,
   0x90/0x9e constants (`research/findings/2026-12-14-image-header-0x90-is-dates.md`). And no
   whole-image content checksum was observed (content edits flip only the timestamp + the edited
   field, never a third checksum block). So a write needs valid records + directory, no checksum
   to recompute. REMAINING: (a) the explicit flip-one-byte-and-reopen test to be 100% sure no
   stored checksum exists (CPS-PC, next CPS session); (b) on write, stamp 0x94 date + 0x98 time to
   "now" (cosmetic correctness; preserve 0x90/0x9a/0x9e).
2. Record size-field self-consistency (the `size` and `size+0x16` header fields): **DONE (V,
   2026-12-15)** in `validate()._record_integrity` (re-reads every record header from the buffer
   and asserts size mirror, size % capacity, in_use <= capacity, bounds). A coverage warning
   (`_coverage`) flags unexplained large gaps. Still open: plain image length == the model's
   expected length (needs a per-model expected length).
3. ~~A pre-write check that an edit changed only the intended records~~ **DONE (V, 2026-12-15)**:
   `Codeplug.touched_records()` / `untouchable_changes()`; staging refuses (error) an edit that changed
   any byte outside the records the SDK writes. The staged Belgian profile touches only allowed records.
4. ~~Stamp 0x94/0x98 on write~~ **NOT APPLICABLE (D, 2026-12-15)**: plain offsets 148–153 (date/time)
   are radio-owned per the CPS's own WriteAndCloneData_E.usr: the CPS never writes them, the radio
   stamps itself. The SDK already copies radio-owned spans from a fresh read before writing
   (`adopt_radio_owned`), which matches the CPS.

### Missing — cross-field / capacity
4. ~~Capacity pre-checks as validator issues~~ **DONE (V, 2026-12-15)**: `validate()._list_capacity`
   errors when a zone / scan / RX-group list's member count exceeds that list element's own
   capacity. (`_record_integrity` also re-asserts record caps image-wide.)
5. Scan-list **priority channels** must be members of that list (ScanList currently models the
   name only; its settings bytes are preserved but not checked).
6. Non-empty where the CPS requires it (≥1 scan list; a scan list ≥1 member; etc. — confirm).
7. A channel's own scan_list vs membership rules (does the CPS require the channel to be a member
   of its own list? confirm).

### Missing — per-field legality for still-unverified fields
8. tx_admit, TOT set, squelch, emergency_system, auto_start_*, emphasis/compander/scrambler, vox,
   channel spacing, DCS — each needs its offset + range/enum pinned (CPS-PC capture series), then a
   legality rule + doc entry. These are the bulk of "to the smallest detail".

### Missing — the completeness harness
9. A test harness that runs `validate()` over a corpus of CPS-accepted codeplugs (CPS-PC captures,
   kept off-repo) and asserts zero false rejects; and a radio read-back comparator for writes.
   This is the metric that tells us when documentation is actually complete.

Relates to [[STATUS]], [[0003-scan-list-write-design]],
[[2026-12-14-cps-capture-methodology-and-first-offset]] (how fields get pinned).
