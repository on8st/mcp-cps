# What we know about the codeplug, and where it comes from

An overview per kind of information: from which source it comes, how it is checked, and how far it is for each
model. Per field details: the field catalogue (`src/hytera_sdk/fields_conventional.tsv`) and the
[support matrix](support-matrix.md). Status levels 0-4 and the evidence behind them: `CONTRIBUTING.md`.

State: 2026-12-16. Labels: V verified, H hypothesis.

## Sources, tools and checks

| Layer | | Hytera H-series |
|---|---|---|
| **Sources** (where the truth is) | the radio | HP785, HM785 |
| | the vendor CPS and its templates | Hytera CPS 3.3.01.008, `radiodata.bin` (2106 HP785/HM785 variants) |
| **Tools** (how a source is consulted) | read and write a radio | USB, HRNP/RCP, LZMA (the `hytera-h` driver) |
| | read CPS templates | `RadioData` (from your own CPS installation, never redistributed) |
| | drive the CPS and capture what it saves | page sweeps and screen scans (private tools, not yet published) |
| **Checks** (how a claim becomes verified) | the CPS as validator | the CPS opens and re-saves our file; `logical_diff` (being built) |
| | the radio | backup, write, read back, `verify_readback` (experiments E6, E7) |

## Knowledge per kind of information

Columns: which source gives it (✓ = main source, · = confirms), then the status per model.

| Kind of information | Radio | CPS templates | CPS screens (sweeps, scans) | CPS as validator | HP785 | HM785 |
|---|---|---|---|---|---|---|
| Link and protocol (HRNP/RCP, USB, 1500-byte blocks), LZMA | ✓ | | | n/a | V, written (E6, E7) | H (same family) |
| Image size | ✓ | ✓ | · | | V 4,584,421 B | V 4,475,127 B |
| Record structure (22-byte header, capacity, slot map) | ✓ | ✓ | · | planned | V | V |
| Capacity and element size per record | ✓ | ✓ | | planned | V | V (4 records differ from the HP785) |
| Which record serves what | · | · | ✓ | | ~88 records named, ~61 % of the bytes | same layout + `0x078`, `0x07B`, `0x31F` (network) |
| Place and format of each setting | · (E7) | | ✓ | planned | ~800 clean settings, 38 text and number fields (decoded) | sweep running |
| Value tables of dropdowns | | | ✓ | planned | ~270 (decoded, with the starting value) | sweep running (other key lists) |
| Labels and screen layout | | | ✓ | n/a | screen export in progress | screen export in progress |
| Lists: channels, contacts, zones, scan and RX group lists | ✓ | ✓ | ✓ | planned | read V; editing a channel V on a radio (E7); adding: decoded | read V |
| References between records (physical slots, companion records) | · | ✓ | ✓ | planned | decoded (H for adding) | as HP785 (H) |
| Side effects and dependent controls | | | ✓ | planned | 134 fields: validator rules, not writable | sweep running |
| Save noise (slot placement, nonce `0x0A6`, header time) | | | ✓ | ✓ | V | H (same family) |
| Records the radio maintains itself (`0x05B`, `0x05D`) | ✓ | | | n/a | V | H |
| Empty storage `0x323` (1.1 MB), `0x2BF` (612 kB) | ✓ | ✓ | · | n/a | V empty everywhere; meaning H (filled by the radio) | V empty |
| Band limits, frequencies, calibration | ✓ | ✓ | · | planned | band limits V; calibration kept untouched | band limits V |
| Encryption keys and passwords | | | place only | n/a | place known, values masked, never written | idem |

## The weakest layer

Most knowledge rests on one source: the CPS screens. The second, independent check is missing for almost all of it:
the **CPS as validator** has not run yet, and the radio has confirmed only the lists and editing a channel. Until a
setting passes one of those two checks it stays at status 2 (decoded): readable, and writable only when the support
matrix allows it.
