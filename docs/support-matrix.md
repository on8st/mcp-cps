# Support matrix

Generated from each driver's matrix by `mcp-cps support --format md`; do not edit by hand. Machine-readable: `mcp-cps support` (JSON) or the MCP tool `get_support_matrix`.

Four layers: **1 platform** (the vendor family's protocol and format), **2 radio type** (model), **3 shared configuration** (copied between radios by profiles, unless *per-device*), **4 device-specific** (unique to one physical radio, never copied).

Fields: ✅ write = layout verified, editable (hardware evidence where listed) · 👁 read = shown, not editable · 🔶 unverified = decoded from a hypothesis, read-only · ▫ preserved = not decoded, bytes kept · 🔒 hidden = never shown · 📻 radio-owned = maintained by the radio, never overwritten.  
Operations: ✅ verified on hardware · 🧪 implemented (synthetic tests only) · ⬜ planned · ⛔ out of scope.

## Hytera H-series (driver `hytera-h`)

### 1. Platform

| Operation | Status | Evidence | Note |
|---|---|---|---|
| usb_link | ✅ verified | E2 | USB vendor interface (VID 0x238B), libusb; no kernel driver |
| udp_link | 🧪 implemented |  | HRNP over UDP (Ethernet / USB network); untested on hardware |
| identify | ✅ verified | E2 | model string and full variant id |
| read_codeplug | ✅ verified | E2 | full image, read-only session |
| packed_codec | ✅ verified | E7 | LZMA unpack/repack; the radio accepts our encoder |
| lossless_edit | ✅ verified | E7 | unknown bytes untouched; no-op re-encode is byte-identical |
| write_codeplug | ✅ verified | E6, E7 | only through stage -> approve -> commit |
| verbatim_restore | ✅ verified | E6 | restore a backup, keeping radio-owned regions |
| readback_verify | ✅ verified | E6, E7 |  |
| companion_records | 🧪 implemented |  | kept in step when adding/removing channels and zones; awaits CPS round 0 |
| band_validation | 🧪 implemented |  | frequencies outside the variant's band are refused |
| fingerprint | ✅ verified |  | privacy-safe structure only |
| cps_templates | 🧪 implemented |  | reads radiodata.bin from your own CPS install; never redistributed |
| firmware | ⛔ out of scope |  | no firmware, bootloader, licence or encryption operations, ever |

### 2. Radio types

| Model | Level | USB PID | read | restore | write | Note |
|---|---|---|---|---|---|---|
| HP785 | write | 0x0A11 | ✅ verified | ✅ verified | ✅ verified | resets after 'Programming complete' and never answers 'leave programming mode' (handled) |
| HM785 | read | 0x0A21? | 🧪 implemented | ⬜ planned | ⬜ planned | offline only (CPS default data); hardware not yet tested |

### 3. Shared configuration

**digital_channels** (record 0x026). Operations: list ✅ verified, set ✅ verified, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| priority_interrupt_encode | ✅ write | 👁 read | copy | V: +49 bit5; evidence formsweep 8d |
| priority_interrupt_decode | ✅ write | 👁 read | copy | V: +49 bit6; evidence formsweep 8d |
| emergency_alarm_indication | ✅ write | 👁 read | copy | V: +55 bit0; evidence formsweep 8d |
| emergency_call_indication | ✅ write | 👁 read | copy | V: +55 bit2; evidence formsweep 8d |
| auto_start_scan | 🔶 unverified | 🔶 unverified | copy |  |
| vox | 🔶 unverified | 🔶 unverified | copy |  |
| in_call_tx_admit | ✅ write | 👁 read | copy | V: +65 0 Always Allow / 1 Follow TX Admit / 3 Color Code Free; 2 Priority Interrupt read only (refused by the CPS on the test channel); evidence pagesweep 1 (2026-12-16) |
| emergency_system | 🔶 unverified | 🔶 unverified | copy |  |
| name | ✅ write | 👁 read | copy | evidence E7 |
| rx_hz | ✅ write | 👁 read | copy |  |
| tx_hz | ✅ write | 👁 read | copy |  |
| power | ✅ write | 👁 read | per-device |  |
| rx_only | ✅ write | 👁 read | copy |  |
| colour_code | ✅ write | 👁 read | copy | V: +49 bits0-3; evidence oracle batch 2 |
| timeslot | ✅ write | 👁 read | copy | V: +58 bits0-1 = Slot Operation (0 Slot 1, 1 Slot 2, 2 Pseudo Trunk; 3 invalid). Pseudo Trunk confirmed on the CPS form by the acceptance test v2; evidence formsweep 8d |
| tx_contact | ✅ write | 👁 read | copy | contact slot + 1; evidence E7 |
| repeater | ✅ write | 👁 read | copy | derived: +57 bit6 and +59 set when rx != tx (V: the CPS recomputes the same on load) |
| rx_group | 👁 read | 👁 read | per-device | index semantics not verified |
| scan_list | ✅ write | 👁 read | per-device | V: +56 = list position + 1 (0 = none), +58 bit4 set = active (bit5 no effect). The 12-14 rule was inverted (file names swapped); fixed 2026-12-15; evidence formsweep 8d scanroam + re-read of the 2026-12-14 CPS edits |
| tx_admit | ✅ write | 👁 read | copy | V: +44 whole byte, Always Allow / Channel Free / Color Code Free; evidence oracle batch 2/3/5 |
| talk_around | ✅ write | 👁 read | copy | V: +57 bit1; evidence oracle batch 5 |
| tot_s | ✅ write | 👁 read | copy | V: +45 u8 x 5 s, 0 = infinite; 15..495 s (CPS help); evidence oracle v4 2026-12-15 |
| tot_pre_alert_s | ✅ write | 👁 read | copy | V: +46 u8 seconds; 0..10 (CPS help); evidence oracle v4 2026-12-15 |
| rssi_threshold_dbm | ✅ write | 👁 read | copy | V: +74 u8, -value dBm; -124..-80 (CPS help); evidence oracle v4 2026-12-15 |
| tot_rekey_s | ✅ write | 👁 read | copy | V: +47 u8 s; 0..60 (CPS help); evidence oracle batch 2 |
| tot_reset_s | ✅ write | 👁 read | copy | V: +48 u8 s; 0..255 (CPS help); evidence oracle batch 2 |
| priority_interrupt | 🔶 unverified | 🔶 unverified | copy |  |
| auto_start_roam | ▫ preserved | ▫ preserved | copy | V (CPS-PC roam check 2026-12-18): +58 bit2; set only through a roam list (roam_list) |
| ip_multi_site_connect | ▫ preserved | ▫ preserved | copy | V (CPS-PC roam check 2026-12-18): +57 bit5; set on roam list members (the CPS requires it), never cleared |
| roam_list | ✅ write | 👁 read | copy | V: +56 position+1 with +58 bit5 (bit4 = scan list; one or the other); evidence CPS-PC roam check 2026-12-18 |
| option_board | 🔶 unverified | 🔶 unverified | copy |  |
| privacy_and_roaming | ▫ preserved | ▫ preserved | copy | encryption key reference, roaming list |

**analog_channels** (record 0x027). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| emergency_alarm_indication | ✅ write | 👁 read | copy | V: +64 bit0; evidence formsweep 8a |
| emergency_call_indication | ✅ write | 👁 read | copy | V: +64 bit2; evidence formsweep 8a |
| auto_start_scan | 🔶 unverified | 🔶 unverified | copy |  |
| whisper | ✅ write | 👁 read | copy | V: +66 bit2; evidence formsweep 8a |
| beat_shift | ✅ write | 👁 read | copy | V: +66 bit3; evidence formsweep 8a |
| voice_emphasis | ✅ write | 👁 read | copy | V: +66 bit4 (Emp De-emp); evidence formsweep 8a |
| compandor | ✅ write | 👁 read | copy | V: +66 bit5; evidence formsweep 8a |
| scrambler | ✅ write | 👁 read | copy | V: +66 bit6; evidence formsweep 8a |
| flat_audio | ✅ write | 👁 read | copy | V: +67 bit2; evidence formsweep 8a |
| vox | 🔶 unverified | 🔶 unverified | copy |  |
| repeater_mode | ✅ write | 👁 read | copy | V: +68 Repeater Mode / Repeater Base Mode; evidence formsweep 8a |
| tx_to_rx_delay_s | ✅ write | 👁 read | copy | V: +75 u8 x 0.1 s; evidence formsweep 8a |
| channel_spacing_khz | ✅ write | 👁 read | copy | V: +33 bits3-4, 12.5 / 20 / 25; evidence oracle batch 7 |
| talk_around | ✅ write | 👁 read | copy | V: +66 bit1; evidence oracle batch 7 |
| tail_revert | ✅ write | 👁 read | copy | V: CTCSS Tail Revert, +69 bit3; evidence oracle batch 7 |
| tail_revert_option | ✅ write | 👁 read | copy | V: +67 bit1, 180 (set) / 120; evidence oracle batch 7 |
| name | ✅ write | 👁 read | copy |  |
| rx_hz | ✅ write | 👁 read | copy | with tx_hz and tones: also sets the derived flags +66 bit7 / +67 bit3 (RX != TX frequency or tone), like the CPS |
| tx_hz | ✅ write | 👁 read | copy |  |
| power | ✅ write | 👁 read | per-device |  |
| rx_only | ✅ write | 👁 read | copy |  |
| ctcss | ✅ write | 👁 read | copy | rx_tone / tx_tone, 60.0-260.0 Hz |
| dcs | ✅ write | 👁 read | copy | V: tone word bits14-15 = 2 normal / 3 inverted, code in octal (D023N = 0x8013); RX and TX; standard codes only; evidence oracle batch 2/3 |
| scan_list | ✅ write | 👁 read | per-device | V: +65 u8 1-based, 0=none; evidence 2026-12-14 |
| rx_squelch_mode | ✅ write | 👁 read | copy | V: +48, 0 Carrier .. 4 CTCSS/CDCSS or Optional Signaling; evidence oracle batch 2/3 |
| monitor_squelch_mode | ✅ write | 👁 read | copy | V: +49, Carrier / CTCSS/CDCSS / Squelch Off; evidence oracle batch 2/3 |
| carrier_squelch_level | ✅ write | 👁 read | copy | V: +52, Open / Normal / Tight; evidence oracle batch 2/3 |
| tx_admit | ✅ write | 👁 read | copy | V: +53, 0..3; evidence oracle batch 2/3 |
| auto_reset_time_s | ✅ write | 👁 read | copy | V: +59 u8 s; 1..255 (CPS help); evidence oracle batch 3 |
| call_answer_time_s | ✅ write | 👁 read | copy | V: +60 u8 s; 1..255 (CPS help); evidence oracle batch 3 |
| channel_change_squelch_mode | ✅ write | 👁 read | copy | V: +50, RX Squelch Mode / Monitor Squelch Mode; evidence oracle batch 4 |
| auto_reset_mode | ✅ write | 👁 read | copy | V: +58, 0 Disable / 1 Carrier Override / 2 Carrier Independent / 3 Manual Override; evidence oracle batch 4; pagesweep-all |
| rssi_threshold_dbm | ✅ write | 👁 read | copy | V: +74 u8, -value dBm; -124..-80 (CPS help); evidence oracle batch 4 |
| tot_s | ✅ write | 👁 read | copy | V: +54 u8 x 5 s, 0 = infinite; evidence oracle v4 2026-12-15 |
| tot_pre_alert_s | ✅ write | 👁 read | copy | V: +55 u8 s; 0..10 (CPS help); evidence oracle batch 2 |
| tot_rekey_s | ✅ write | 👁 read | copy | V: +56 u8 s; 0..60 (CPS help); evidence oracle batch 2 |
| tot_reset_s | ✅ write | 👁 read | copy | V: +57 u8 s; 0..255 (CPS help); evidence oracle batch 2 |
| emergency_system | 🔶 unverified | 🔶 unverified | copy |  |
| emphasis_compander_scrambler | 🔶 unverified | 🔶 unverified | copy |  |
| channel_spacing | ▫ preserved | ▫ preserved | copy | 12.5/25 kHz not located yet |

**contacts** (record 0x2C0). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | ✅ write | 👁 read | copy |  |
| call_type | ✅ write | 👁 read | copy | private, group, all-call; CAUTION (oracle batch 6): the CPS also changes +37 on a call-type change (meaning unknown, H), the SDK does not yet |
| list_links | ▫ preserved | ▫ preserved | copy | V: +0/+2 = previous/next slot (circular, entry order); maintained automatically: rebuilt by the SDK after add/remove; evidence E2 14/14 + oracle batch 6 |
| dmr_id | ✅ write | 👁 read | copy |  |

**zones** (record 0x024 + 0x023). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | ✅ write | 👁 read | copy |  |
| members | ✅ write | 👁 read | copy | channels, in order |

**scan_lists** (record 0x06D + 0x04D). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | ✅ write | 👁 read | copy | scan lists have no count-companion (V, template vs E2) |
| members | ✅ write | 👁 read | copy | channels, in order; same codec as zones, cap 32 |

**roam_lists** (record 0x07A + 0x079). Operations: list 🧪 implemented, set 🧪 implemented, add 🧪 implemented, remove ⬜ planned

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | ✅ write | 👁 read | copy | +0, 16 UTF-16 units (V: CPS roam check 2026-12-18, HP785 + HM785); evidence CPS-PC roam check 2026-12-18 |
| rssi_threshold_dbm | ✅ write | 👁 read | copy | +32 u8 = -dBm, CPS default 108 (V: spin -108 -> -107 = 6c -> 6b); evidence CPS-PC roam check 2026-12-18 |
| rssi_offset_db | ✅ write | 👁 read | copy | +37 u8, default 5 (V); evidence CPS-PC roam check 2026-12-18 |
| interval_s | ✅ write | 👁 read | copy | +38 u8, default 15 (V); evidence CPS-PC roam check 2026-12-18 |
| active_site_roam | ✅ write | 👁 read | copy | +36 bit1 (V); bit0 = Off Hook Suspends (hidden in the CPS), kept; evidence CPS-PC roam check 2026-12-18 |
| return_to_selected_ch | ✅ write | 👁 read | copy | +36 bit2 (V); evidence CPS-PC roam check 2026-12-18 |
| follow_all_master_site_config | ✅ write | 👁 read | copy | +36 bit3 (V); evidence CPS-PC roam check 2026-12-18 |
| roaming_stay | ✅ write | 👁 read | copy | +36 bit4 (V); off disables offset and interval in the CPS; evidence CPS-PC roam check 2026-12-18 |
| members | ✅ write | 👁 read | copy | 0x079: <Selected> (FFFF) first, then digital channel position + 1 (V: HM785, 3 channels). Add: H that no record besides 0x07A/0x079 counts lists (only in_use changed in the check); builds reuse the default Roam List 1. The CPS offers a channel only when its IP Site Connect (+57 bit5) is on; evidence CPS-PC roam check 2026-12-18 |

**rx_groups** (record 0x06C + 0x02B). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | 👁 read | 👁 read | copy |  |
| members | ✅ write | 👁 read | copy | contacts |

**quick_texts** (record 0x02C). Operations: list ✅ verified, set 🧪 implemented, add ⬜ planned, remove ⬜ planned

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| text | ✅ write | 👁 read | copy | UTF-16, up to 256 characters, max 25 texts; add/remove wait for a structural oracle test; evidence E2 + CPS templates; CPS help |

**other** (record many). Operations: —

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| buttons_menus_messages_alarms | ▫ preserved | ▫ preserved | copy |  |
| encryption_keys | 🔒 hidden | 🔒 hidden | copy | never shown, exported or put in a fingerprint |


### 4. Device-specific

**general** (record 0x002, 0x028). Operations: list ✅ verified, set 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| radio_name | ✅ write | 👁 read | per-device |  |
| radio_id | ✅ write | 👁 read | per-device | DMR radio ID |

**network** (record 0x054). Operations: list 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| radio_ip | 👁 read | 👁 read | per-device |  |
| peer_ip | 👁 read | 👁 read | per-device | H: PC side of the USB network |
| netmask | 👁 read | 👁 read | per-device |  |

**identity** (record image header). Operations: —

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| serial_number | 🔒 hidden | 🔒 hidden | per-device |  |
| band_limits | 👁 read | 👁 read | per-device | from the variant; used for validation |
| last_cps_programming | 📻 radio-owned | 📻 radio-owned | per-device | timestamp and counters the CPS lists as radio-owned |

## Baofeng (WaveX firmware) DM-32 WaveX (driver `wavex-dm32`)

### 1. Platform

| Operation | Status | Evidence | Note |
|---|---|---|---|
| identify | ✅ verified |  |  |
| read_codeplug | ✅ verified |  |  |
| write_codeplug | ✅ verified |  |  |
| readback_verify | ✅ verified |  |  |
| verbatim_restore | 🧪 implemented |  |  |
| fingerprint | ⛔ out of scope |  |  |
| firmware | ⛔ out of scope |  | WaveX is installed by its own tool; mcp-cps never touches firmware |

### 2. Radio types

| Model | Level | USB PID |  | Note |
|---|---|---|---|
| DM-32 | write |  |  |  |

### 3. Shared configuration

**channels** (record ). Operations: write ✅ verified

| Field | DM-32 | Profile | Note |
|---|---|---|---|
| name | ✅ write | copy |  |
| frequencies | ✅ write | copy |  |
| tones | ✅ write | copy |  |
| power | ✅ write | copy |  |

**settings** (record ). Operations: —

| Field | DM-32 | Profile | Note |
|---|---|---|---|
| Squelch | ✅ write | copy |  |
| TX limit | ✅ write | copy |  |
| Busy lock | ✅ write | copy |  |
| Roger | ✅ write | copy |  |
| Backlight | ✅ write | copy |  |
| LED | ✅ write | copy |  |
| Clock | ✅ write | copy |  |
| GPS | ✅ write | copy |  |
| Start-up sound | ✅ write | copy |  |
| End beep | ✅ write | copy |  |
| Battery saver | ✅ write | copy |  |
| Auto off | ✅ write | copy |  |
| Roaming | ✅ write | copy |  |
| Roam below | ✅ write | copy |  |
| Roam after | ✅ write | copy |  |
| RX AGC | ✅ write | copy |  |
| Call freq | ✅ write | copy |  |
| SK2 key | ✅ write | copy |  |
| SK1 key | ✅ write | copy |  |
| SK1 hold | ✅ write | copy |  |
| SK2 hold | ✅ write | copy |  |
| P1 hold | ✅ write | copy |  |
| P2 hold | ✅ write | copy |  |


### 4. Device-specific

**calibration** (record ). Operations: —

| Field | DM-32 | Profile | Note |
|---|---|---|---|
| own data | 📻 radio-owned | per-device |  |

## Baofeng UV-17Pro protocol (driver `baofeng-uv17pro`)

### 1. Platform

| Operation | Status | Evidence | Note |
|---|---|---|---|
| identify | ✅ verified |  |  |
| read_codeplug | ✅ verified |  |  |
| write_codeplug | ✅ verified |  |  |
| readback_verify | ✅ verified |  |  |
| verbatim_restore | 🧪 implemented |  |  |
| fingerprint | ⛔ out of scope |  |  |
| firmware | ⛔ out of scope |  |  |

### 2. Radio types

| Model | Level | USB PID |  | Note |
|---|---|---|---|
| UV-5R Mini | write |  |  |  |

### 3. Shared configuration

**channels** (record ). Operations: write ✅ verified

| Field | UV-5R Mini | Profile | Note |
|---|---|---|---|
| name | ✅ write | copy |  |
| frequencies | ✅ write | copy |  |
| tones | ✅ write | copy |  |
| power | ✅ write | copy |  |

**settings** (record ). Operations: —

| Field | UV-5R Mini | Profile | Note |
|---|---|---|---|
| Squelch | 👁 read | copy |  |
| Save Mode | ✅ write | copy |  |
| Backlight | 👁 read | copy |  |
| TOT | ✅ write | copy |  |
| Beep | 👁 read | copy |  |


### 4. Device-specific

**calibration** (record ). Operations: —

| Field | UV-5R Mini | Profile | Note |
|---|---|---|---|
| own data | 📻 radio-owned | per-device |  |

## Repeater sources (vendor-neutral)

Used by `find_repeaters` / `import_repeaters` (see `docs/repeaters.md`). Status: 🧪 implemented.

| Source | Modes | Coverage | Priority | Key | Credit | Terms |
|---|---|---|---|---|---|---|
| brandmeister | DMR | world-wide | 70 | — | Brandmeister network (api.brandmeister.network): colour code, last seen, static talkgroups | public API without a key; no published terms found |
| hearham | FM, DMR, YSF, DSTAR | world-wide | 30 | — | HearHam live repeater listing (hearham.com): community-maintained, world-wide | public JSON API; free to use in applications (hearham.com/repeaters) |
| on0 | FM, YSF, DSTAR | BE | 80 | — | ON0 register (on0.be, by ON6URE, hosted by RF.Guru): public data, approximate locations | public API without a key |
| openrepeater | FM, DMR, YSF, DSTAR | world-wide | 50 | openrepeater | Open Repeater (openrepeater.org): own data CC0 | your own free API key, 30 requests a day; partner data (IRTS) is not in the API |
| radioid | DMR | world-wide | 40 | — | RadioID.net repeater list (radioid.net): DMR repeaters of every network, talkgroups per timeslot | public file without a key; no coordinates (joined with another source) |
| repeaterbook | FM, DMR, YSF, DSTAR | world-wide | 60 | repeaterbook | Data courtesy of RepeaterBook.com | only with a token RepeaterBook issued to you, for the use it approved; personal use; not cached |
| rsgb | FM, DMR, YSF, DSTAR | GB | 80 | — | RSGB ETCC repeater list (ukrepeater.net, api-beta.rsgb.online): the UK coordinator's data | public beta API without a key |
