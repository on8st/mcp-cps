# 0002: Driver registry, support matrix and user data outside the repo

Date: 2026-12-14. Status: accepted.

## Context

mcp-dmr should serve more than one vendor. The first family (Hytera H-series) lives in `hytera_sdk`, and the MCP server, Service and data folder are still named after it. Users and agents also need one place that says exactly what works, and a clear rule for where a user's own radio configuration lives.

## Decision

1. **One driver per vendor family**, behind `mcp_dmr.drivers.Driver`: identification (USB IDs, image signature), read-only loading, read-only USB read, fingerprint, support matrix. Built-in drivers are listed in `BUILTIN`; external packages use the entry point `mcp_dmr.drivers`.
2. **Writing is not in the driver interface.** Each family writes only through its own guarded session, driven by the Service approval chain. A generic `write()` would make it too easy to bypass the chain.
3. **Support matrix per driver** (`support.yaml`, schema `mcp-dmr/support/1`) in four layers: platform, models, shared configuration, device-specific. A model's level caps every field. JSON via CLI/MCP, Markdown generated into `docs/support-matrix.md`; tests check it against the codecs and that the doc is current.
4. **Fields that are decoded but not verified are refused on write** (e.g. `rx_group`, `scan_list` on channels), instead of being silently dropped.
5. **User configuration never lives in this repository.** Working data stays in the data folder; versioned configuration goes into the user's own private folder (`mcp-dmr init-config`). A test fails if a radio image is ever committed.

## Not done yet (deliberately)

The package names `hytera_sdk`/`hytera_mcp` stay. Done 2026-12-17 (owner): the MCP server is called `mcp-dmr` (command `mcp-dmr-server`; `hytera-mcp` kept as an alias) and the data folder defaults to `~/.local/share/mcp-dmr`, while an existing `~/.local/share/hytera-mcp` keeps being used and `HYTERA_MCP_DATA` still works. When a second vendor arrives, Service and the MCP server move behind the registry and are renamed (with a migration of the data folder).
