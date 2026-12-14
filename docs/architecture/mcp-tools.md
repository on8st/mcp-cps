# MCP tools (schema version 0.1)

Server: `hytera-mcp` (stdio). Data directory: `$HYTERA_MCP_DATA` or `~/.local/share/hytera-mcp` (mode 0700; backups 0600).
Register in Claude Code: `.mcp.json` in this repo (server `hytera-configuration`).

| Group | Tool | Touches radio |
|---|---|---|
| Support | `list_drivers` (vendors, families, models, level), `get_support_matrix` (operations and fields in 4 layers; see `docs/support-matrix.md`), `describe_radio` (privacy-safe fingerprint) | no |
| Discovery | `list_devices`, `add_network_device`, `get_device_info` | no (USB enumeration only) |
| Readout | `read_configuration` (read session + backup), `get_device_capabilities`, `list_channels`, `list_contacts`, `list_zones`, `get_network_settings`, `list_backups` | read only `read_configuration` |
| Offline | `import_codeplug`, `export_codeplug`, `stage_changes`, `validate_changes`, `preview_diff`, `compare_devices` | no |
| Profiles | `create_profile`, `get_profile`, `list_profiles`, `validate_profile`, `preview_profile_application`, `stage_profile_application` | no |
| Writes | `approve_changes`, `commit_changes`, `verify_configuration` | `commit_changes` writes; `verify_configuration` reads |
| Dashboard | `dashboard_start`, `dashboard_status`, `dashboard_stop` | no |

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
