# hyrps entity layouts (legacy Hytera codeplug + firmware-mode framing)

- Date: 2026-12-13
- Source: github.com/yl3im/hyrps @ `0c804b5ad8af1a550b9d5f3304d62589b4dc0b7b` (MIT), local clone `research/sources/hyrps`
- **These are LEGACY layouts (PD785/MD785/X1p). H-series (HP785) section IDs differ (e.g. HP785 record types range 0x001–0x38B); do not assume any offset below applies to HP785 without independent evidence.**
- Confidence: **V** = read directly from code; **H** = inferred (units, meaning, derived values). All paths are relative to `src/`. All multi-byte integers are little-endian (`byteorder::LittleEndian`) unless stated.
- "assert" below means a Rust `assert_eq!` on load: a mismatching byte **panics** (it is not a recoverable error).

## 0. Common building blocks

### 0.1 String (`cp_data.rs:57-84`) — 32 bytes

| Off | Hex | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 32 | u16[16] LE | UTF-16 code units | Load: truncates at first 0x0000 unit; invalid UTF-16 -> InvalidData error. Store: >16 units -> error; pads with 0x0000 to 16 units (no terminator required when exactly 16). | `codeplug/cp_data.rs:58-67`, `:70-82` | V |

### 0.2 Section container (`section.rs`) — context for element extraction

Section table: u32 LE `end_addr` at file offset 0x38E; sections are read back-to-back from 0x392 until `end_addr` (`codeplug/section.rs:139-153`). Model string: 27 bytes at 0x3C (`codeplug/mod.rs:195-205`); model starting with `m` => Mobile (`mod.rs:207-213`).

Section header (22 bytes = 0x16):

| Off | Hex | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 2 | u16 LE | section_type | e.g. 0x26, 0x27 ... | `codeplug/section.rs:41` | V |
| 2 | 0x02 | 2 | u16 LE | cap_field | bits 0-11 = capacity; bits 12-15 = unk1 | `section.rs:42-44` | V |
| 4 | 0x04 | 2 | u16 LE | elements_in_use | | `section.rs:45` | V |
| 6 | 0x06 | 4 | u32 LE | const | assert == 0x00000020 | `section.rs:46` | V |
| 10 | 0x0A | 4 | u32 LE | unk2 | | `section.rs:47` | V |
| 14 | 0x0E | 4 | u32 LE | byte_size | size of data area | `section.rs:48` | V |
| 18 | 0x12 | 4 | u32 LE | byte_size + 0x16 | assert | `section.rs:49` | V |

Followed by `byte_size` data bytes, then `capacity` x SectionMappings (6 bytes: u16 LE idx, u32 LE offset) (`section.rs:76-80`, `:97-103`).

Element extraction: element size = `byte_size / capacity` (asserted exact) (`section.rs:124-128`); element *n* (n < elements_in_use) is data chunk number `mappings[n].idx` — the mapping's `offset` field is **ignored** on load (`section.rs:130-137`, `cp_data.rs:43-48`). Each entity's `load` reads only a prefix of the chunk; any trailing bytes are ignored.

Section write asymmetries (`codeplug/mod.rs:101-144`): objects are packed sequentially in list order (original chunk order discarded); each stored object is zero-padded (with a printed WARNING) if its length != element size (note: an object *longer* than element size is also "resized", i.e. truncated); data area zero-filled to byte_size; mappings rewritten as identity `idx=i, offset=i*elem_sz` for all `capacity` slots (`section.rs:113-118`). Header `unk1`/`unk2` round-trip.

### 0.3 ChannelCommon (`channel_common/mod.rs`) — 44 bytes (shared prefix of 0x26/0x27)

| Off | Hex | Size | Type | Field | Enum / bits | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 32 | String | name | §0.1 | `codeplug/channel_common/mod.rs:37` | V |
| 32 | 0x20 | 1 | u8 | chan_type | 0 = Digital (`Digial`), 1 = Analog; other -> error | `channel_common/mod.rs:39`, `channel_common/channel_type.rs:17-25` | V |
| 33 | 0x21 | 1 | u8 bitfield | b1 | bit0 rx_only; bit2 power_level (0 = High, 1 = Low); other bits dropped | `channel_common/mod.rs:41-43`, `channel_common/power_level.rs:11-18` | V |
| 34 | 0x22 | 2 | u16 LE | const | assert == 0 | `channel_common/mod.rs:45` | V |
| 36 | 0x24 | 4 | u32 LE | rx_freq | Hz (display divides by 1e6 -> MHz) | `channel_common/mod.rs:47`, `:85` | V (unit H) |
| 40 | 0x28 | 4 | u32 LE | tx_freq | Hz | `channel_common/mod.rs:48` | V (unit H) |

Store: `rx_only | power_level<<2` at 33 (`channel_common/mod.rs:65`); bits 1, 3-7 of byte 33 written 0 (load drops them). Field order on disk is rx then tx (struct/display order differs: TX first).

## 1. Digital channel — section 0x26 (`digital_channel/mod.rs:305-308`) — load consumes **74 bytes (0x4A)**

| Off | Hex | Size | Type | Field | Enum / bits | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 44 | ChannelCommon | common | §0.3; chan_type asserted Digital (non-test builds) | `codeplug/digital_channel/mod.rs:131-137` | V |
| 44 | 0x2C | 1 | u8 | tx_admit | `v & 3`: 0 Always, 1 Channel(free), 2 ColourCode; 3 -> error; bits 2-7 dropped | `digital_channel/mod.rs:139`, `digital_channel/tx_admit.rs:15-28` | V |
| 45 | 0x2D | 1 | u8 | tx_timeout | units not stated | `digital_channel/mod.rs:141` | V |
| 46 | 0x2E | 1 | u8 | tx_timeout_prealert | | `:142` | V |
| 47 | 0x2F | 1 | u8 | tx_timeout_rekey | | `:143` | V |
| 48 | 0x30 | 1 | u8 | tx_timeout_reset | | `:144` | V |
| 49 | 0x31 | 1 | u8 bitfield | b2 | bits0-3 colour_code; bit5 priority_interrupt_encode; bit6 priority_interrupt_decode; bits 4,7 dropped | `:146-150` | V |
| 50 | 0x32 | 2 | u16 LE | tx_contact_idx | 0 = none; else (contact idx + 1), resolved via contact section `rev_map(idx-1)` | `:152`, `:73-82` | V |
| 52 | 0x34 | 2 | u16 LE | rx_group_list_idx | | `:153` | V |
| 54 | 0x36 | 2 | u16 LE | emergency_system_idx | | `:154` | V |
| 56 | 0x38 | 1 | u8 | slrl_idx | scan/roam list index + 1 (type in byte 58 bits4-5) | `:155`, `:180-185` | V |
| 57 | 0x39 | 1 | u8 bitfield | b2' | bit0 auto_start_scan; bit5 ip_multi_site_connect; bit6 assert == (rx_freq != tx_freq) [direct/repeater]; bit7 assert == 1; bits 1-4 dropped | `:157-170` | V |
| 58 | 0x3A | 1 | u8 bitfield | b3 | bits0-1 timeslot (0 Slot1, 1 Slot2, 3 PseudoTrunk; 2 -> **panic**); bit2 auto_start_roam; bits4-5 slrl_type (0x00 None, 0x10 ScanList, 0x20 RoamList, 0x30 -> error); bit6 vox; bit7 has_option_board; bit3 dropped | `:172-185`, `digital_channel/timeslot.rs:12-21` | V |
| 59 | 0x3B | 1 | u8 | direct_or_repeater | assert == (rx_freq != tx_freq ? 1 : 0) | `:187-194` | V |
| 60 | 0x3C | 2 | u16 LE | const | assert == 0 | `:195` | V |
| 62 | 0x3E | 1 | u8 | unknown | read and **discarded**; author comment: usually 0xFF, seen 75 and 0 | `:197-204` | V |
| 63 | 0x3F | 2 | u16 LE | loc_rev_channel_idx | (unaligned) | `:206` | V |
| 65 | 0x41 | 2 | u16 LE | const | assert == 1 | `:208` | V |
| 67 | 0x43 | 2 | u16 LE | phone_system_idx | | `:210` | V |
| 69 | 0x45 | 1 | u8 | pseudo_trunk_tx | | `:211` | V |
| 70 | 0x46 | 2 | u16 LE | const | assert == 0 | `:213` | V |
| 72 | 0x48 | 2 | u16 LE | rrs_revert_ch | 0 = ChSelf, 0xFFFF = None, other = Idx(v) (raw, no -1) | `:215`, `digital_channel/rrs_revert_ch.rs:20-28` | V |

Load/store asymmetries (`digital_channel/mod.rs:244-302`):
- Byte 62: load discards; store writes **0x00** (`:288`) — the observed 0xFF default is lost on round-trip.
- Byte 57: bits 6/7 are recomputed on store (`0x80 | dor<<6`, `:270-274`); byte 59 recomputed from freqs (`:284`); bits 1-4 of 57, bit3 of 58, bits 4/7 of 49, bits 2-7 of 44, written 0.
- Constants at 60, 65, 70 forced to 0 / 1 / 0.
- slrl: SLRLPointer::None writes idx 0 and type 0 (`:25-41`). Loading slrl_idx == 0 with a nonzero type underflows `slrl_idx - 1` (H: panic in debug, wrap in release).

## 2. Analog channel — section 0x27 (`analog_channel/mod.rs:236-239`) — load consumes **68 bytes (0x44)**

| Off | Hex | Size | Type | Field | Enum / bits | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 44 | ChannelCommon | common | §0.3; chan_type asserted Analog (non-test) | `codeplug/analog_channel/mod.rs:63-69` | V |
| 44 | 0x2C | 2 | Ctcss | rx_ctcss | see Ctcss table | `:71` | V |
| 46 | 0x2E | 2 | Ctcss | tx_ctcss | | `:72` | V |
| 48 | 0x30 | 1 | u8 | rx_sql_mode | 0 Carrier, 1 CtcssCdcss, 2 OptSignaling, 3 CtcssCdcssAndOptSig, 4 CtcssCdcssOrOptSig | `:74`, `analog_channel/sql_mode.rs:8-14` | V |
| 49 | 0x31 | 1 | u8 | mon_sql_mode | same enum | `:76` | V |
| 50 | 0x32 | 1 | u8 | channel_change_sql_mode | 0 RxSQLMode, 1 MonitorSqlMode | `:78-79`, `analog_channel/channel_change_sql_mode.rs:9-12` | V |
| 51 | 0x33 | 1 | u8 | const | assert == 0 | `:81` | V |
| 52 | 0x34 | 1 | u8 | carrier_sql_level | 0 Open, 1 Normal, 2 Tight | `:83-84`, `analog_channel/carrier_sql_level.rs:9-13` | V |
| 53 | 0x35 | 1 | u8 | tx_admit | 0 Always, 1 ChannelFree, 2 CTCSSCorrect, 3 CTCSSIncorrect (exact match, no masking) | `:86`, `analog_channel/tx_admit.rs:8-13` | V |
| 54 | 0x36 | 1 | u8 | tx_timeout | | `:88` | V |
| 55 | 0x37 | 1 | u8 | tot_prealert | | `:89` | V |
| 56 | 0x38 | 1 | u8 | tot_rekey | | `:90` | V |
| 57 | 0x39 | 1 | u8 | tot_reset | | `:91` | V |
| 58 | 0x3A | 1 | u8 | auto_reset_mode | 0 Disable, 1 CarrierOverride, 2 CarrierIndependent, 3 ManualOverride | `:93`, `analog_channel/auto_reset_mode.rs:9-14` | V |
| 59 | 0x3B | 1 | u8 | auto_reset_time | | `:95` | V |
| 60 | 0x3C | 1 | u8 | const | assert == 10 (0x0A) | `:97` | V |
| 61 | 0x3D | 1 | u8 | signalling_type | 0 None, 1 TwoTone | `:99`, `analog_channel/signalling_type.rs:8-11` | V |
| 62 | 0x3E | 1 | u8 | const | assert == 0 | `:101` | V |
| 63 | 0x3F | 1 | u8 | emergency.idx | | `:103`, `analog_channel/emergency.rs:19` | V |
| 64 | 0x40 | 1 | u8 bitfield | emergency flags | bit0 alarm_indication; bit1 alarm_ack; bit2 call_indication; bits 3-7 dropped | `analog_channel/emergency.rs:21-25` | V |
| 65 | 0x41 | 1 | u8 | scan_list_idx | (raw; +1 convention not stated for analog) | `:105` | V (semantics H) |
| 66 | 0x42 | 1 | u8 bitfield | b1 | bit0 auto_start_scan; bit4 emph_de_emph; bit5 compandor; bit6 scrambler; bits 1-3,7 dropped | `:107-112` | V |
| 67 | 0x43 | 1 | u8 bitfield | vox byte | bit7 vox; bits 0-6 dropped | `:114` | V |

Ctcss sub-struct (2 bytes) (`analog_channel/ctcss.rs:28-52`):

| Off | Size | Field | Bits | Ref | C |
|---|---|---|---|---|---|
| +0 | 1 | freq low byte | freq bits 0-7 | `ctcss.rs:30` | V |
| +1 | 1 | freq hi / kind | bits0-3 = freq bits 8-11; bits 6-7 = kind (0 None, 1 Ctcss, 2 Cdcss, 3 CdcssInvert); bits 4-5 dropped | `ctcss.rs:31-36`, `:13-18` | V |

`freq` is a 12-bit raw value; its encoding (0.1 Hz, BCD, or DCS code) is not stated in code — **ambiguous**. `analog_channel/ctcss_tail_revert_phase.rs:12-19` defines a flag on bit 0x20 (0 = 120°, 1 = 180°) but it is **never used** by any load (grep finds no caller); which byte it belongs to is unknown (H: possibly Ctcss byte +1 bit5, which load drops).

Load/store asymmetries: constants at 51/60/62 forced to 0/10/0; all "dropped" bits above written 0; Ctcss store writes `freq >> 8` unmasked into byte +1 (`ctcss.rs:44-46`), so a freq > 0xFFF would corrupt bits 4-7 (kind) on store.

## 3. Contact — section 0x2A (`contact/mod.rs:76-80`) — load consumes **48 bytes (0x30)**

| Off | Hex | Size | Type | Field | Enum / bits | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 2 | u16 LE | unk1 | meaning unknown; round-trips | `codeplug/contact/mod.rs:41` | V |
| 2 | 0x02 | 2 | u16 LE | unk2 | meaning unknown; round-trips | `:42` | V |
| 4 | 0x04 | 32 | String | name | §0.1 | `:43` | V |
| 36 | 0x24 | 1 | u8 | call_type | 0x00 Private, 0x01 Group, 0x11 Ignore; other -> error | `:44`, `contact/call_type.rs:8-27` | V |
| 37 | 0x25 | 1 | u8 | is_ref | nonzero = true; stored as 0/1 | `:45`, `:67` | V |
| 38 | 0x26 | 2 | u16 LE | const | assert == 0 | `:46` | V |
| 40 | 0x28 | 4 | u32 LE | id | DMR ID (H: 24-bit value in 32-bit field) | `:47` | V (range H) |
| 44 | 0x2C | 4 | u32 LE | const | assert == 0 | `:48` | V |

Asymmetry: `is_ref` non-0/1 values normalised to 1 on store. Otherwise symmetric (`:60-73`).

## 4. Zone — section 0x24 (`zone.rs:80-84`) — load consumes **40 bytes (0x28)**

| Off | Hex | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 32 | String | name | §0.1 | `codeplug/zone.rs:41` | V |
| 32 | 0x20 | 2 | u16 LE | no_channels | | `zone.rs:42` | V |
| 34 | 0x22 | 6 | u8[6] | pointer_data | opaque, round-trips verbatim | `zone.rs:43-45`, `:59-61` | V |
| 34 | 0x22 | 4 | ChannelPointer | (first channel) | H: `Zone::new` writes channels[0] then channels[1] (4 B each) and truncates to 6 B, so bytes 34-37 = 1st pointer, 38-39 = idx of 2nd pointer | `zone.rs:22-36` | H |

`Zone::new` indexes `channels[1]` — panics for zones with < 2 channels (`zone.rs:27`).

## 5. Zone list — section 0x23 (`zone_list.rs:40-43`) — ChannelPointerSection of ChannelPointer (4 B)

Uses §7.4 with T = ChannelPointer. Store uses data_sz **0x800** (`zone_list.rs:12`, `:32`) => capacity 0x200; load does **not** assert data_sz (scan/roam lists do). Load consumes 14 + data_sz + 6·no_channels bytes.

## 6. Scan — section 0x6D (`scan/mod.rs:75-79`) — load consumes **38 bytes (0x26)**; store writes **49 bytes**

| Off | Hex | Size | Type | Field | Enum / bits | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 32 | String | name | §0.1 | `codeplug/scan/mod.rs:30` | V |
| 32 | 0x20 | 2 | u16 LE bitfield | flags | bits0-1 scan_type (0 Normal, 1 Vote, 2 DigitalChannel, 3 -> error); bits2-3 ctcss_mode (0 Disabled, 1 NonPriorityChannel, 2 PriorityChannel, 3 PriorityAndNonPriorityChannel); bits6-7 tx_mode (0 Selected, 1 LastActive, 2 Designated, 3 -> error); bits 4-5, 8-15 dropped | `scan/mod.rs:31-35`, `scan/scan_type.rs:15-25`, `scan/ctcss_scan_mode.rs:16-27`, `scan/tx_mode.rs:15-25` | V |
| 34 | 0x22 | 4 | ChannelPointer | designated_tx_channel | §7.1 | `scan/mod.rs:37` | V |
| 38 | 0x26 | 11 | u8[11] | (store only) | store writes constant `00 00 05 00 00 00 05 08 06 14 06`; load never reads these bytes; meaning unknown | `scan/mod.rs:57` | V (meaning unknown) |

Asymmetries: bytes 38-48 overwritten with fixed constants on store regardless of original content (H: these are likely real scan parameters, e.g. timers, that get reset to defaults); flags bits 4-5, 8-15 written 0; pointer flags byte written 0.

## 7. Channel pointers (`channel_pointer/`)

### 7.1 ChannelPointer (`channel_pointer/pointer.rs`) — 4 bytes (`RawPointer::sz() = 0x04`, `pointer.rs:93-96`)

| Off | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|
| 0 | 2 | u16 LE | idx | 0xFFFF = Selected; else channel index + 1 | `codeplug/channel_pointer/pointer.rs:38`, `:42-44` | V |
| 2 | 1 | u8 | target | 0 = Digital (section 0x26), 1 = Analog (0x27); other -> error (checked only when idx != 0xFFFF) | `pointer.rs:39`, `:46-50` | V |
| 3 | 1 | u8 | _flags | read and discarded; store writes 0 | `pointer.rs:40`, `:68` | V |

Asymmetries: flags byte forced to 0; Selected stores target 0 (`:60-64`). idx == 0 with valid target underflows `idx - 1` (H: panic in debug). `verify()` for Analog checks `digi_chans` instead of `ana_chans` (`pointer.rs:107-111`) — apparent bug.

### 7.2 DigiChannelPointer (`channel_pointer/digi_chan_pointer.rs`) — 2 bytes (`sz() = 0x2`, `:74-77`)

| Off | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|
| 0 | 2 | u16 LE | idx | 0xFFFF = Selected; else digital channel index + 1 | `codeplug/channel_pointer/digi_chan_pointer.rs:39-45`, `:48-54` | V |

Symmetric (except idx 0 underflow on load, H).

### 7.3 RawPointer trait (`channel_pointer/raw_pointer.rs:3-7`)

`sz()` (fixed slot size used to compute capacity and mapping offsets on store) + `verify()`. V.

### 7.4 ChannelPointerSection (`channel_pointer/section.rs`) — element of 0x23 / 0x4D / 0x79

Header (14 bytes = 0x0E, `section.rs:50-52`):

| Off | Hex | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 2 | u16 LE | unk1 | | `codeplug/channel_pointer/section.rs:24` | V |
| 2 | 0x02 | 2 | u16 LE | capacity | max pointers = data_sz / sz | `:25`, `:100` | V |
| 4 | 0x04 | 2 | u16 LE | no_channels | | `:27` | V |
| 6 | 0x06 | 4 | u32 LE | data_sz | | `:28` | V |
| 10 | 0x0A | 4 | u32 LE | mappings_offset | store: data_sz + 0x0E (i.e. offset of mappings from element start) | `:29`, `:103` | V |
| 14 | 0x0E | data_sz | u8[] | data | packed pointers (T::sz each) | `:65-68` | V |
| 14+data_sz | — | 6·no_channels | SectionMappings[] | mappings | u16 LE idx, u32 LE offset (byte offset into data) | `:70-74`, `codeplug/section.rs:76-80` | V |

Load: mappings start immediately after data (stored `mappings_offset` is **not used** on load); pointer *i* = `T::load` at `data[mappings[i].offset]`; mapping `idx` ignored (`section.rs:83-95`).
Store (`from_channels`, `:97-133`): unk1 forced 0; capacity and mappings_offset recomputed; pointers re-packed contiguously with mappings `idx=i, offset=i*sz`; data zero-filled to data_sz; only no_channels mappings written. Original unk1, mapping idx values and any non-contiguous layout are lost. Errors if no_channels > capacity.

## 8. Scan list — section 0x4D (`scan_list.rs:49-52`)

ChannelPointerSection of ChannelPointer (4 B); data_sz asserted == **0x80** on load (`scan_list.rs:17`, `:23`) => capacity 0x20 (32 incl. Selected). Element consumed: 14 + 128 + 6·n bytes. Convention: entry 0 must be `Selected` (verify, `:54-57`; `new` prepends it, `:40-46`).

## 9. Roam — section 0x7A (`roam/mod.rs:94-98`) — load consumes **40 bytes (0x28)**

| Off | Hex | Size | Type | Field | Enum / bits | Ref | C |
|---|---|---|---|---|---|---|---|
| 0 | 0x00 | 32 | String | name | §0.1 | `codeplug/roam/mod.rs:32` | V |
| 32 | 0x20 | 1 | u8 | rssi_threshold | displayed as negative dBm (`-{v}`); default 108 | `:33`, `:126`, `:83` | V (unit H) |
| 33 | 0x21 | 3 | u8[3] | padding | assert == 00 00 00 | `:35-37`, `:28` | V |
| 36 | 0x24 | 1 | u8 bitfield | flags | bit1 active_site_roam; bit2 return_to_selected_ch; bit3 follow_all_master_site_config; bit4 stay; bits 0,5-7 dropped | `:39`, `:50-53` | V |
| 37 | 0x25 | 1 | u8 | rssi_offset | dB (heading) ; default 5 | `:40`, `:105` | V |
| 38 | 0x26 | 1 | u8 | interval_time | seconds (heading); default 15 | `:41`, `:106` | V |
| 39 | 0x27 | 1 | u8 | const | assert == 0 | `:43` | V |

Asymmetry: flags bits 0, 5-7 written 0 (`:63-68`). Otherwise symmetric.

## 10. Roam list — section 0x79 (`roam/list.rs:49-52`)

ChannelPointerSection of **DigiChannelPointer** (2 B); data_sz asserted == **0x40** (`roam/list.rs:18`, `:25`) => capacity 0x20. Element consumed: 14 + 64 + 6·n bytes. Entry 0 must be Selected (`:54-57`).

## 11. Firmware-mode transport (`radio/firmware_mode/`)

USB: VID 0x8765, PID 0x1234, endpoint 0x01 (`radio/firmware_mode/mod.rs:74-76`); bulk write then bulk read (1024-byte buffer, 10 s timeout) (`mod.rs:20-50`); codeplug chunk size 128 bytes (`mod.rs:78-80`). V.

### 11.1 Layer 1 (`radio/firmware_mode/packet/layer1/mod.rs`)

| Off | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|
| 0 | 2 | u16 LE | total_len | len(L2 bytes) + 4 (`HDR_LEN = 4`) | `layer1/mod.rs:15`, `:28` | V |
| 2 | 2 | u16 LE | crc | see algorithm | `:29`, `:75-79` | V |
| 4 | n | bytes | L2 frame | §11.2 | `:30` | V |

Checksum (`layer1/mod.rs:52-68`), over the packed **L2 bytes only** (L1 header excluded, but its length is seeded):
```
x(v)  = (~v) & 0xFFFF
n     = x(len(L2) + 4)
n    += x(u16_le(L2[2i], L2[2i+1]))   for each full 16-bit word
if len odd: n += x(last_byte << 8)    (trailing byte placed in HIGH byte)
crc   = n & 0xFFFF                     (no end-around carry, no final complement)
```
Test vectors (`:91-96`): [] -> 65531 (0xFFFB); DE AD BE EF -> 25177; DE AD BE EF AD -> 46423; `02 18 02 02 00 FB 10 0B 03` -> 56537 (0xDCD9). V.
Unpack (`:35-50`): crc read but **not verified**; L2 parsed from `data[4..]` (total_len only checked for != 4; < 4 underflows, H panic). V.

### 11.2 Layer 2 frame (generic `radio/common/mod.rs:19-69`)

| Off | Size | Type | Field | Notes | Ref | C |
|---|---|---|---|---|---|---|
| 0 | 1 | u8 | STX | 0x02 (asserted on unpack) | `radio/common/mod.rs:35`, `:53` | V |
| 1 | 2 | u16 LE | id (opcode) | §11.3 | `:37`, `:55` | V |
| 3 | 2 | u16 LE | payload_len | | `:39`, `:57` | V |
| 5 | n | bytes | payload | | `:40`, `:59` | V |
| 5+n | 1 | u8 | checksum | `((~Σ bytes[1..5+n]) + 0x33) & 0xFF` (sum over id, len, payload) | `:42-44` | V |
| 6+n | 1 | u8 | ETX | 0x03 (asserted on unpack) | `:45`, `:63` | V |

L2 checksum not verified on unpack (`:61`). Worked example (H, computed from code and consistent with L1 test vector): EnableAccess request L2 = `02 18 02 02 00 FB 10 0B 03`; full L1 frame = `0D 00 D9 DC 02 18 02 02 00 FB 10 0B 03`.

### 11.3 Layer 2 payloads (`radio/firmware_mode/packet/layer2/mod.rs`)

Opcodes (`layer2/mod.rs:195-217`): response = request | 0x8000.

| ID | Name | Payload layout (LE) | Ref | C |
|---|---|---|---|---|
| 0x0218 | AccessMemoryRequest | u16 access: 0x10FB EnableAccess, 0x0000 DisableAccess (`DisableAcess`) | `layer2/mod.rs:31-36`, `:71-86` | V |
| 0x8218 | AccessMemoryResponse | u8 status: 0x5E = Success, anything else = Fail | `:16-29`, `:88-94` | V |
| 0x01C2 | ReadMemoryRequest | u8 mem, u32 addr, u16 len (7 B) | `:96-115` | V |
| 0x81C2 | ReadMemoryResponse | u8 status, u8 mem, u32 addr, u16 len, u8[len] data | `:117-143` | V |
| 0x01C3 | WriteMemoryRequest | u8 mem, u32 addr, u16 len, u8[len] data | `:145-169` | V |
| 0x81C3 | WriteMemoryResponse | u8 status, u8 mem, u32 addr, u16 len (8 B) | `:171-192` | V |

`mem` (FwMemory, `:9-14`): 0x00 CPU, 0x03 Codeplug; other -> error. Codeplug read/write expect status 0 and echo of addr/len/mem (`firmware_mode/mod.rs:91-97`, `:115-121`); access response must be 0x5E (`mod.rs:64-67`). Session: AccessMemory(Enable) on open, AccessMemory(Disable) on drop (`mod.rs:61-72`, `:128-137`).
Notes: packing AccessMemoryResponse is unsupported (`:226`); unpacking 0x0218 yields a Request (used only for symmetry/tests). `layer2/read_mem.rs` (9 lines) is a truncated, unreferenced stub (`FwReadMemoryReq {mem, addr, len: usize}` followed by a bare `impl`); it is not declared as a module in `layer2/mod.rs` and is not compiled. V.
