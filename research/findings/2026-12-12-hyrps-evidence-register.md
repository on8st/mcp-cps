# HYRPS source audit — evidence register

- **Date:** 2026-12-12
- **Source:** https://github.com/yl3im/hyrps @ `0c804b5ad8af1a550b9d5f3304d62589b4dc0b7b` (commit date 2022-09-07)
- **Snapshot:** full `git clone` into `research/sources/hyrps/` (git-ignored); 62 tracked files, 5,105 lines of Rust in `src/`.
- **File hashes:** `research/manifests/files-hyrps.sha256`
- **License:** MIT, "Copyright 2022 Matthew Leach" (`LICENSE`). Reuse of code or structure definitions is permitted with attribution.
- **Method:** static reading of the source. The Rust toolchain is **not installed** on this machine, so HYRPS was **not built and its tests were not run**.

Labels: **V** = verified in source (path:line given) · **V-H** = verified in source *and* observed on H-series data · **R** = reported, not verified · **H** = hypothesis · **D** = engineering decision.

All paths are relative to `src/`.

## 1. Brief §6 findings, re-verified

| # | Reported finding | Result | Evidence |
|---|---|---|---|
| 1 | Section headers are 22 bytes | **V-H** | `codeplug/section.rs:40-49`: u16 type, u16 (capacity:12 \| unk1:4), u16 in_use, u32 const 0x20 (asserted), u32 unk2, u32 byte_size, u32 byte_size+0x16 (asserted) = 22 bytes. The same layout parses an HP780 record (experiment E1). |
| 2 | Mapping records are 6 bytes | **V** | `codeplug/section.rs:76-80`: u16 idx + u32 offset. `capacity` mappings follow the payload (`:101-103`). |
| 3 | Numeric fields little-endian | **V**, with one exception | Codeplug: `LittleEndian` everywhere in `codeplug/`. **Exception:** the HRNP transport header uses big-endian seq and length (`radio/cps_mode/packet/layer1/mod.rs:80-83`); the HRNP checksum is LE. |
| 4 | Memory = sections + payloads + mapping tables | **V** | `codeplug/section.rs:93-111, 139-153`. The section list starts at the address in the u32 at **0x38E**; it runs until that end address (`:140-150`). |
| 5 | Offline dissection named `Disect` | **V** | `main.rs:78-87` (CLI `disect`), `main.rs:236-256`. Writes the in-use elements per section after the mapping is applied. |
| 6 | Common read/write/seek device abstraction | **V** | `cp_device.rs:7-11`: `trait CPDevice: Read + Seek + Write`, implemented for `File` and `Radio<CPSMode>`. `Radio<T: ProgMode>` implements Read/Write/Seek (`radio/mod.rs:128-176`). |
| 7 | USB via `rusb`/libusb | **V** | `Cargo.toml` `rusb = "0.9"`; `radio/mod.rs:4, 26-81`. |
| 8 | Model-specific offsets and memory sizes | **Partly. Corrected.** | There is **no per-model memory map**. One global `CPS_MEM_MAX_SZ = 0x1A5B00` (`radio/mod.rs:22`). The model is read as a 27-byte string at 0x3C (`codeplug/mod.rs:195-205`); portable vs mobile is decided by `model.starts_with('m')` (`:207-213`). Section IDs are fixed constants, not per model. |
| 9 | Analog and digital channel parsing | **V** | Digital: section 0x26 (`codeplug/digital_channel/mod.rs:307`). Analog: section 0x27 (`codeplug/analog_channel/mod.rs:238`). |
| 10 | Contact and zone parsing | **V** | Contacts 0x2A (`codeplug/contact/mod.rs:78`). Zones 0x24 (`codeplug/zone.rs:82`) plus zone channel list 0x23 (`codeplug/zone_list.rs:42`). |
| 11 | Scan and roaming list support | **V** | Scan 0x6D (`codeplug/scan/mod.rs:77`) + list 0x4D (`codeplug/scan_list.rs:51`). Roam 0x7A (`codeplug/roam/mod.rs:96`) + list 0x79 (`codeplug/roam/list.rs:51`). |
| 12 | List definitions and channel references stored separately | **V** | `CodeplugSectionWithChanList { data, channels }` (`codeplug/mod.rs:36-70`). Element counts must match (`:54-64`). Channel reference = 4 bytes: u16 1-based index (0xFFFF = "selected channel"), u8 target (0 digital, 1 analog), u8 flags (`codeplug/channel_pointer/pointer.rs:36-72`). |
| 13 | Some sections rewritten including padding and mapping tables | **V** | `codeplug/mod.rs:101-144`: payload is rebuilt, zero-padded to `byte_size`, and the mapping table is **regenerated as an identity map** (`get_mapping`, `section.rs:113-118`). The original mapping order is lost. |
| 14 | Central validation omits roaming lists | **V** | `Codeplug::verify` (`codeplug/mod.rs:243-249`) checks contacts, analog, digital, scan and zones; **not `roam_list`**. `write_codeplug` does write roam lists (`:238-240`). |
| 15 | Firmware-related mode gives codeplug memory access | **V** | `radio/firmware_mode/mod.rs`: separate USB ID **0x8765:0x1234**, EP 0x01 (`:74-76`). Opens with AccessMemory 0x10FB and expects status 0x5E (`layer2/mod.rs:22-36`). Reads and writes memory type 0x03 = Codeplug in 128-byte chunks (`mod.rs:78-126`). Memory type 0x00 = "CPU" exists but is unused (`layer2/mod.rs:11-14`). **No firmware image upload or flashing exists in HYRPS.** |

Module tree ("thirteen modules"): `codeplug/mod.rs:22-34` declares exactly **13** submodules: analog_channel, channel_common, channel_pointer, contact, cp_data, digital_channel, disp_tabular, roam, scan, scan_list, section, zone, zone_list. **V**

## 2. WP1 — Core and architecture

- Entry point: `main.rs:286-306`. CLI (clap 3) subcommands (`main.rs:38-104`): `dump-cp-memory`, `write-cp-memory`, `fw-dump-cp-memory`, `fw-write-cp-memory`, `print-sections`, `print-codeplug`, `disect`, `verify`, `write-custom-codeplug`. **V**
- Dependencies (`Cargo.toml`): byteorder 1.4.3, num_enum 0.5.7, rusb 0.9, clap 3.0, anyhow 1.0, indicatif 0.17, comfy-table 5.0, itertools 0.10. Dev: proptest 1.0, proptest-derive 0.3. **V**
- Editing a codeplug means recompiling with your own `custom_cp.rs::mutate_cp` (README; `main.rs:269-284`). **V**
- Tested models (README only): PD785G, X1p, MD785. **R**. No source evidence.

## 3. WP2 — Device abstraction

- USB enumeration matches (VID, PID, endpoint number) tuples; `assert_eq!(num_configurations, 1)`; interface chosen by endpoint number; then `reset()`, `set_active_configuration`, `claim_interface` (`radio/mod.rs:25-97`). **V**
- **CPS mode USB IDs** (`radio/cps_mode/mod.rs:115-120`): VID **0x238B**, PIDs **0x0A11 (EP 4), 0x0A12 (EP 2), 0x0A21 (EP 4)**. **V**
  - **Conflict to resolve on hardware:** the earlier an earlier proof of concept session reports HP780 = PID 0x0A11 on interface 2 with **EP 0x01/0x81**, taken from the HP780 capture. HYRPS uses EP 4 for 0x0A11. **H:** the same PID is used on both legacy and H-series radios, with different endpoint layouts.
  - PID 0x0A21 is in HYRPS's list. The earlier session's guess "HM785 = 0x0A21" remains **H** until the radio is enumerated.
- Addressing is flat: `pos` is a byte address into a 0x1A5B00-byte space (`radio/mod.rs:22, 100-121`). CPS chunk = 0x100 bytes (`cps_mode/mod.rs:122-124`). FW chunk = 128 bytes. **V**
- File-backed and radio-backed sources share `get_source`/`get_sink` (`cp_device.rs:13-34`). **V**
- **Defects (V):**
  - D-1 `cp_device.rs:31`: `get_sink(None)` opens the radio in **`OpenMode::Read`**. `write-custom-codeplug` without an output file then sends 0x01C8 writes inside a read-mode session (`main.rs:279-283`).
  - D-2 `radio/mod.rs:151-153`: `SeekFrom::Current(n<0)` computes `pos -= n as usize`, which wraps instead of moving backwards.
  - D-3 `radio/mod.rs:158`: `SeekFrom::End(n)` subtracts n (positive n should move forward).
  - D-5 `codeplug/channel_pointer/pointer.rs:107-108`: `verify` checks `Analog(i)` against `digi_chans` instead of `ana_chans`, so analog references are validated against the wrong list (checked by hand 2026-12-13).
  - D-6 `codeplug/scan/mod.rs:57`: `store` writes 11 fixed bytes (`00 00 05 00 00 00 05 08 06 14 06`) that `load` never reads, so radio values there are overwritten.
  - D-4 `Drop` panics or unwraps on any failure to leave programming mode (`cps_mode/mod.rs:181-186`, `firmware_mode/mod.rs:129`).

## 4. WP3 — Codeplug engine

- Layout and header: see §1 rows 1–4, 13. `unk2` (u32 at +10) varies per section on legacy radios (README sample: 0xDAAF12, 0xE2A962). **V** (README) / **R** (values not reproduced).
- Element size = `byte_size / capacity`, asserted to divide exactly (`section.rs:124-128`). Element *i* is found through `mappings[i].idx` as a chunk index (`section.rs:130-137`); the mapping's `offset` field is **ignored on read**. **V**
- Strings: 16 × UTF-16LE code units, NUL-terminated or full length (`cp_data.rs:57-84`). **V**
- Checksums: **no codeplug-level checksum** is computed or updated anywhere in HYRPS. Writes go straight to memory addresses. **V** (absence in source). **H:** legacy flat codeplug memory has no integrity field, or the radio does not check it.
- Lossless round trip: **not guaranteed.** Reasons: identity mapping regeneration (row 13); flags byte of channel pointers forced to 0 (`channel_pointer/pointer.rs:68`); unparsed sections are left as they are, which is good, but parsed sections are rebuilt only from typed fields. **V**
- Capacity quirk: `insert` asserts `elements_in_use < capacity` after increment, so only capacity−1 elements fit (`codeplug/mod.rs:81-83`); `write` asserts `buf.len() < byte_size` (`:119`). **V**

## 5. WP4 — Configuration entities

| Entity | Section | Source |
|---|---|---|
| Digital channel | 0x26 | `codeplug/digital_channel/mod.rs:130, 307` |
| Analog channel | 0x27 | `codeplug/analog_channel/mod.rs:62, 238` |
| Contact | 0x2A | `codeplug/contact/mod.rs:40, 78` |
| Zone / zone channel list | 0x24 / 0x23 | `codeplug/zone.rs:40, 82`; `codeplug/zone_list.rs:19, 42` |
| Scan / scan channel list | 0x6D / 0x4D | `codeplug/scan/mod.rs:29, 77`; `codeplug/scan_list.rs:20, 51` |
| Roam / roam channel list | 0x7A / 0x79 | `codeplug/roam/mod.rs:31, 96`; `codeplug/roam/list.rs:21, 51` |

Not covered by HYRPS: talkgroups as their own entity (only contacts), RX group lists, general settings, network settings. **V** (absence). Per-field layouts: `2026-12-13-hyrps-entity-layouts.md` (written by a subagent; claims D-5 and D-6 checked by hand).

**H (strong caution):** these section IDs are legacy (PD/MD/X1p). The HP780 image (E1) starts with record type 0x0001; the earlier session saw IDs such as 0x0255 and 0x0259. The ID space on H-series radios is likely different.

## 6. WP5A — CPS communication

- HRNP L1 (`radio/cps_mode/packet/layer1/mod.rs`): 0x7E, command (0x00 Connect, 0x01 Req, 0x04 Res), 0x00, flags (0xFE connect, 0xFD connect-ack, 0x00), src, dst (0x20 host, 0x10 radio), u16 BE seq, u16 BE total length, u16 LE checksum = ones' complement of the 16-bit LE word sum with fold (`:120-136`). Header length 12. Received checksum **not checked** (`:102`). **V**
- RCP L2 (`radio/common/mod.rs:28-68`): 0x02, u16 LE opcode, u16 LE length, payload, csum = `(~sum(bytes[1..]) + 0x33) & 0xFF`, 0x03. Received checksum **not checked** (`:61`). **V**
- Opcodes (`cps_mode/packet/layer2/mod.rs:103-116`): 0x01C5 enter programming mode (payload: mode + 16 zero bytes; mode 0x00 read, 0x02 write), 0x01C6 leave, 0x01C7 read, 0x01C8 write (payload prefix `00 00 00 01 00 00` + u32 addr + u16 len), 0x0203 get string (0x00 radio ID, 0x12, 0x09). Responses = opcode | 0x8000. **V**
- Session: Connect → 0x01C5(mode) → 0x01C7/0x01C8 per 0x100 bytes → 0x01C6 (`cps_mode/mod.rs:79-187`). One frame per bulk transfer, 4 s timeout, 1024-byte receive buffer. **V**
- **Cross-generation (V-H):** the same L1, L2, checksums and opcodes 0x01C5–0x01C8 appear in the HP780 capture (experiment E1). Of 414 frames, 261 are complete. 257 pass the HRNP checksum and 249 of 253 RCP messages pass the RCP checksum. **4 radio responses fail both** (3 × 0x81C5, 1 × 0x81C7); the cause is open (see E1). 153 frames are truncated by the capture and could not be checked. The **payload semantics differ**. On HP780, mode 0x00/0x02 carries an **LZMA-packed image** in 1500-byte blocks, not flat memory in 0x100 chunks. HP780 also uses opcodes that HYRPS lacks: 0x01CE, 0x01D3, 0x0201, 0x0205, 0x0C01.

## 7. WP5B — Firmware communication

- Only the "firmware mode" memory access described in §1 row 15. No firmware package handling, no version query, no signature handling, no recovery logic. **V** (absence)
- FW L1 framing lives in `radio/firmware_mode/packet/layer1/mod.rs`. Not yet transcribed. **Next step.**

## 8. WP6 — Testing and validation

- 14 source files contain `proptest!` or `#[test]`. They are serialize→deserialize property tests of individual structs (`tests/mod.rs:5-20` `check_serde`), plus one known-checksum test (`layer1/mod.rs:166-194`). **V**
- **No binary fixtures, no captured frames, no full-image round-trip tests, no hardware evidence** in the repository. **V** (absence)
- Test defect: `packet_l1_known_crc` does not clear `buf` between cases (`layer1/mod.rs:168-193`), so the second case checks a buffer that still holds the first. **V**
- Tests not executed here (no Rust toolchain).

## 9. Applicability to HP785 / HM785

- **Reusable (V-H on HP780):** HRNP/RCP framing and checksums, opcodes 0x01C5–0x01C8, the 22-byte record header, the model string at 0x3C.
- **Not reusable as is:** flat-memory addressing and `CPS_MEM_MAX_SZ`, the 0x38E section index (H-series records start at 0xDC in E1), the legacy section IDs and entity layouts, firmware mode.
- **D:** use HYRPS as an MIT-licensed structural reference for the section/record model and the transport framing. Do not port its entity parsers before an H-series image has been mapped.
