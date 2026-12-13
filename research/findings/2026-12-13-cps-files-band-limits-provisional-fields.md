# CPS file analysis, band limits, provisional fields (2026-12-13, no CPS use, no radio writes)

## 1. CPS files (CPS 3.3.01.008 EU5; read only, nothing executed)

**`config/r*/HP78*|HM78*/WriteAndCloneData_E.usr`** (XML; identical for all HP785/HM785 variants within an archive; r206 and r300 versions differ only in blk 8):
- `<Write>`: regions the CPS never overwrites when writing (V, CPS's own list): plain offsets 15 (1), 66 (1), 148 (6), 268 (2), and **record 0x082 completely** (blk 130).
  - Offset 148 = timestamp u16 year, month, day, hour, minute. On the HP785: 2026-08-11 22:42; our writes do not change it (H: last CPS programming).
  - Offsets 15/66 = one model-string character each.
- `<Clone>`: also per device: **0x002 bytes 0–31 (radio name)**, **0x028 bytes 0–3 (DMR radio ID; HP785 value has the Belgian 206 prefix, template = 1)**, **0x054 bytes 0–12 and 17–19** (radio IP 192.168.10.1, peer 192.168.10.2, netmask), and in r206 also 0x008 (key-like data; not shown).
- SDK: `RADIO_OWNED_*` and `DEVICE_SPECIFIC_FIELDS`; a restore keeps the radio-owned regions from the fresh read (as the CPS does).

**`CPS_VER_DB`** (SQLite): tables `T_PORTABLE_OMAP_MATCH` (457 rows), `T_PORTABLE_C67_D_MATCH`, `T_PD5_MATCH`, `T_REPEATER_*` mapping firmware version → RCDB data version → CPS version. No rows for the HP785's version string `A3.3.20.010` (plain image header), so it is not usable for the HP785 yet (for later: PLAN F).

**`HelpD_EN.chm`** (4,364 files): per-field help with ranges and units. Used for TOT 15–495 s, step 5 s, default 60 s, Infinite; pre-alert 0–10 s; squelch Open/Normal/Tight; CDCSS octal 000–777; TX admit options.

**`english.lng`**: UI labels (S-IDs); no offsets. CPS.exe/DLLs: only RTTI names of block-conversion classes; no record names found yet.

## 2. Band limits (V on 7 band variants of the CPS templates; Uv on the owner's radio)

Record **0x001 +44 / +48 = u32 band low / high (Hz)**: U1 400–470, U2 450–527, U3 350–400, U5 806–941, **Uv 350–470 (HP785 of the owner)**, V1 136–174, U9 400–480 MHz. Validation now uses the radio's own band: an out-of-band frequency is an error and blocks approval.

## 3. Provisional channel fields (H, read-only under `unverified`)

HYRPS legacy offsets; every HP785 value is consistent (TOT 12 → 60 s = CPS default; analogue channels with an RX tone have squelch mode CTCSS/CDCSS and those without have Carrier; HYRPS constant +60 = 10 holds).
- Digital: admit +44, TOT +45 (×5 s), pre-alert/rekey/reset +46/47/48, priority interrupt +49 bits 5/6, emergency +54, auto-start scan +57 bit0, IP multi-site +57 bit5, auto-start roam +58 bit2, VOX +58 bit6, option board +58 bit7.
- Analog: squelch mode +48/+49, carrier level +52, admit +53, TOT +54 …, emergency +63, auto-start scan / emphasis / compander / scrambler +66 bits 0/4/5/6, VOX +67 bit7.
- Not found: analogue channel spacing (12.5/25 kHz) and DCS encoding still need a CPS round.
