# MCP tools (schema version 0.1)

Server: `mcp-dmr-server` (stdio; `hytera-mcp` still works). Data directory: `$MCP_DMR_DATA` (or the older `$HYTERA_MCP_DATA`), else `~/.local/share/mcp-dmr`; an existing `~/.local/share/hytera-mcp` keeps being used (mode 0700; backups 0600).
Register in Claude Code: `.mcp.json` in this repo (server `mcp-dmr`).

| Group | Tool | Touches radio |
|---|---|---|
| Support | `list_drivers` (vendors, families, models, level), `get_support_matrix` (operations and fields in 4 layers; see `docs/support-matrix.md`), `describe_radio` (privacy-safe fingerprint) | no |
| Repeaters | `find_repeaters` (live lookup near a locator), `import_repeaters` (profile with channels + zones per province; see `docs/repeaters.md`) | no (writes a profile file in the user's folder) |
| Discovery | `list_devices`, `add_network_device`, `get_device_info` | no (USB enumeration only) |
| Readout | `read_configuration` (read session + backup), `get_device_capabilities`, `list_channels`, `list_contacts`, `list_zones`, `get_network_settings`, `list_backups` | read only `read_configuration` |
| Offline | `import_codeplug`, `export_codeplug`, `stage_changes`, `validate_changes`, `preview_diff`, `compare_devices` | no |
| Profiles | `create_profile`, `get_profile`, `list_profiles`, `validate_profile`, `preview_profile_application`, `stage_profile_application` | no |
| Writes | `approve_changes`, `commit_changes`, `verify_configuration` | `commit_changes` writes; `verify_configuration` reads |
| Dashboard | `dashboard_start`, `dashboard_status`, `dashboard_stop` | no |

## Channel fields that can be written (2026-12-15)

Verified with the CPS oracle (V) or on the radio; ranges from the CPS help. Enum values are the CPS
export labels; a value the CPS never showed is refused. Every field is written only when it changes.
`docs/support-matrix.md` is the authoritative list.

| Field | Digital | Analog | Values |
|---|---|---|---|
| `name`, `rx_hz`, `tx_hz`, `power`, `rx_only` | ✓ | ✓ | |
| `colour_code`, `timeslot`, `tx_contact`, `scan_list` | ✓ | `scan_list` | CC 0..15; timeslot 1, 2, pseudo-trunk |
| `rx_tone`, `tx_tone` | | ✓ | `None`, CTCSS `"88.5"` (60.0..260.0), DCS `"D023N"` / `"D023I"` (standard codes) |
| `tot_s` | ✓ | ✓ | 0 (infinite) or 15..495 step 5 |
| `tot_pre_alert_s` | ✓ | ✓ | 0..10 |
| `tot_rekey_s` / `tot_reset_s` | ✓ | ✓ | 0..60 / 0..255 |
| `tx_admit` | ✓ | ✓ | Always Allow, Channel Free, Color Code Free (digital); CTCSS/CDCSS Correct / Incorrect (analog) |
| `rssi_threshold_dbm` | ✓ | | -124..-80 |
| `rx_squelch_mode` | | ✓ | Carrier, CTCSS/CDCSS, Optional Signaling, CTCSS/CDCSS and/or Optional Signaling |
| `monitor_squelch_mode` | | ✓ | Carrier, CTCSS/CDCSS, Squelch Off |
| `carrier_squelch_level` | | ✓ | Open, Normal, Tight |
| `auto_reset_time_s`, `call_answer_time_s` | | ✓ | 1..255 |

Derived bytes the SDK keeps in step like the CPS: the digital repeater flag (+57 bit6, +59) and the
analog asymmetry flags (+66 bit7, +67 bit3: RX ≠ TX in frequency or tone). Staging refuses an edit
that changes any record the SDK does not write.

## Quick texts

`list_quick_texts(device_id)` returns the quick text messages (record 0x02C: up to 25, each up to 256
characters). Change an existing one with
`{"op": "set", "section": "quick_texts", "index": 0, "fields": {"text": "QRV via ON0XQ"}}`.
Adding or removing quick texts is refused until a structural oracle test shows whether the count has
companion records. Profiles may carry a `quick_texts` list (positional).

## Change format (`stage_changes`)

```json
[{"op": "set", "section": "digital_channels", "name": "RPT A TS1", "fields": {"colour_code": 1, "power": "high"}},
 {"op": "add", "section": "contacts", "fields": {"name": "TG 91", "dmr_id": 91, "call_type": "group"}},
 {"op": "add", "section": "digital_channels", "template_index": 0, "fields": {"name": "WW", "rx_hz": 438100000, "tx_hz": 430500000, "tx_contact": "TG 91"}},
 {"op": "set", "section": "zones", "name": "QTH", "fields": {"members": ["analog:Hotspot", "digital:WW"]}},
 {"op": "remove", "section": "contacts", "name": "Call1"}]
```

Sections: `digital_channels`, `analog_channels`, `contacts`, `zones` (rename, members), `rx_groups` (members), `general` (radio_name, radio_id). New entries copy every unknown byte from a template entry. Only fields the support matrix marks `write` can change; changing a decoded but unverified field (e.g. `scan_list`, `rx_group` on a channel) is refused.

## Write sequence (enforced)

1. `stage_changes` → token, semantic diff, validation.
2. The human reviews the diff. Only then `approve_changes(token, approved_by)` → confirm phrase `WRITE <device> <token>`.
3. `commit_changes(token, phrase)`:
   - fresh backup;
   - unchanged check (only volatile records such as 0x05D may have changed);
   - rebase of the approved changes onto the fresh image (the diff must equal the approved diff);
   - write (single-use authorization bound to image hash and radio);
   - read back and compare hashes. Each step is reported; the sequence stops at the first failure.

Profiles: semantic upsert by name; `power`, `scan_list`, `rx_group` and everything not in the profile stay per device; contact references are resolved by name on each target. Every device is staged, approved and committed separately; there is no cross-device atomicity.
