# Support matrix

Generated from each driver's matrix by `mcp-dmr support --format md`; do not edit by hand. Machine-readable: `mcp-dmr support` (JSON) or the MCP tool `get_support_matrix`.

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
| name | ✅ write | 👁 read | copy | evidence E7 |
| rx_hz | ✅ write | 👁 read | copy |  |
| tx_hz | ✅ write | 👁 read | copy |  |
| power | ✅ write | 👁 read | per-device |  |
| rx_only | ✅ write | 👁 read | copy |  |
| colour_code | ✅ write | 👁 read | copy |  |
| timeslot | ✅ write | 👁 read | copy | 1, 2 or pseudo-trunk |
| tx_contact | ✅ write | 👁 read | copy | contact slot + 1; evidence E7 |
| repeater | ✅ write | 👁 read | copy | derived: set automatically when rx != tx |
| rx_group | 👁 read | 👁 read | per-device | index semantics not verified |
| scan_list | 👁 read | 👁 read | per-device | H |
| tx_admit | 🔶 unverified | 🔶 unverified | copy |  |
| tot | 🔶 unverified | 🔶 unverified | copy | tot_s, tot_pre_alert_s, tot_rekey_s, tot_reset_s |
| priority_interrupt | 🔶 unverified | 🔶 unverified | copy |  |
| emergency_system | 🔶 unverified | 🔶 unverified | copy |  |
| auto_start_scan | 🔶 unverified | 🔶 unverified | copy |  |
| auto_start_roam | 🔶 unverified | 🔶 unverified | copy |  |
| ip_multi_site_connect | 🔶 unverified | 🔶 unverified | copy |  |
| vox | 🔶 unverified | 🔶 unverified | copy |  |
| option_board | 🔶 unverified | 🔶 unverified | copy |  |
| privacy_and_roaming | ▫ preserved | ▫ preserved | copy | encryption key reference, roaming list |

**analog_channels** (record 0x027). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | ✅ write | 👁 read | copy |  |
| rx_hz | ✅ write | 👁 read | copy |  |
| tx_hz | ✅ write | 👁 read | copy |  |
| power | ✅ write | 👁 read | per-device |  |
| rx_only | ✅ write | 👁 read | copy |  |
| ctcss | ✅ write | 👁 read | copy | rx_tone / tx_tone, 60.0-260.0 Hz |
| dcs | 🔶 unverified | 🔶 unverified | copy | decoded as D023N/I; writing refused |
| scan_list | 👁 read | 👁 read | per-device | H: list position |
| squelch | 🔶 unverified | 🔶 unverified | copy | rx/monitor squelch mode, carrier squelch level |
| tx_admit | 🔶 unverified | 🔶 unverified | copy |  |
| tot | 🔶 unverified | 🔶 unverified | copy |  |
| emergency_system | 🔶 unverified | 🔶 unverified | copy |  |
| auto_start_scan | 🔶 unverified | 🔶 unverified | copy |  |
| emphasis_compander_scrambler | 🔶 unverified | 🔶 unverified | copy |  |
| vox | 🔶 unverified | 🔶 unverified | copy |  |
| channel_spacing | ▫ preserved | ▫ preserved | copy | 12.5/25 kHz not located yet |

**contacts** (record 0x2C0). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | ✅ write | 👁 read | copy |  |
| call_type | ✅ write | 👁 read | copy | private, group, all-call |
| dmr_id | ✅ write | 👁 read | copy |  |

**zones** (record 0x024 + 0x023). Operations: list ✅ verified, set 🧪 implemented, add 🧪 implemented, remove 🧪 implemented

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | ✅ write | 👁 read | copy |  |
| members | ✅ write | 👁 read | copy | channels, in order |

**scan_lists** (record 0x06D + 0x04D). Operations: list ✅ verified

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | 👁 read | 👁 read | copy |  |
| members | 👁 read | 👁 read | copy |  |

**rx_groups** (record 0x06C + 0x02B). Operations: list ✅ verified, set 🧪 implemented, add ⬜ planned, remove ⬜ planned

| Field | HP785 | HM785 | Profile | Note |
|---|---|---|---|---|
| name | 👁 read | 👁 read | copy |  |
| members | ✅ write | 👁 read | copy | contacts |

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
