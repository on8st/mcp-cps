# 0001 — Language and architecture

- Date: 2026-12-13 · Status: accepted (can be revisited)

## Decision

Python 3.11+ for the SDK, the MCP server and the dashboard. MCP Python SDK pinned to `mcp>=2.3,<3` (API `mcp.server.MCPServer`); MCP protocol version as negotiated (tested 2025-06-18). USB via pyusb + libusb. No Rust for now.

## Reasons

- The whole read/decode/encode path runs in well under a second on a 4.5 MB image (record scan ~0 s, LZMA pack 0.04 s), so Rust buys nothing yet.
- One language for SDK, MCP and tests; the prior PoC was Python.
- Licences: the SDK is original code. HYRPS (MIT) informed the record and channel layouts, with attribution. No code from ok-dmrlib / dmr-kaitai (AGPL) or hytera-arm64-driver (GPL) is included.

## Structure

`hytera_sdk` (usable without MCP): protocol, transport, session, image, records, entities, codeplug, radiodata, service. `hytera_mcp`: server (tools), dashboard (read-only, 127.0.0.1, off by default). See `docs/architecture/mcp-tools.md`.

## Consequences

Rust stays an option for a later port of the codec if another client needs it. The project licence is still to be chosen by the owner (MIT/Apache are compatible with everything used).
