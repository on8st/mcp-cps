# mcp-dmr

An [MCP](https://modelcontextprotocol.io/) server, Python SDK and read-only web dashboard to read, compare and safely program **DMR radios** from macOS or Linux, without Windows and without the vendor CPS. The first supported family is the **Hytera H-series** (verified on the **HP785**; HM785 prepared). More radios are welcome: see *Contributing*.

> **Status: experimental.** Reading and writing work on a real HP785 (one verbatim restore and one channel rename, both verified by read-back). Many fields are decoded; others are kept byte-for-byte but not yet editable. Use at your own risk and **always keep the backup the tool makes before every write.**

> **Not affiliated with Hytera or any other vendor.** Vendor and model names identify compatible equipment only. This repository contains **no vendor software, firmware, CPS files or codeplugs**. The formats were worked out for interoperability: from the radio's own replies, public research (see `NOTICE`) and the files of a legally installed CPS, which are never redistributed.

## What works

| Area | Status |
|---|---|
| USB link (HRNP + RCP), identify, full read | ✅ HP785 (VID 0x238B, PID 0x0A11) |
| Packed image (LZMA) unpack and repack; the radio accepts our encoder | ✅ |
| Lossless model: unknown bytes are never touched; no-op re-encode is byte-identical | ✅ tested on a real image |
| Digital/analog channels: name, rx/tx, power, colour code, timeslot (incl. pseudo-trunk), TX contact, RX group, CTCSS | ✅ read/write |
| Contacts, zones (members, add/remove), scan lists (members), RX groups (members), radio name, DMR radio ID | ✅ |
| Band limits per radio variant (validation refuses out-of-band frequencies) | ✅ |
| TOT, admit, VOX, squelch, compander, … | 👀 read-only, marked `unverified` |
| DCS, channel spacing, roaming, buttons, messages | ⬜ not yet decoded (bytes preserved) |
| HM785 | 🔶 offline (CPS default data) only; hardware not yet tested |
| Ethernet (HRNP over UDP) | 🔶 implemented, untested |

## Safety model

Nothing is written to a radio without all of these:
1. `stage_changes`: semantic diff plus validation (references, capacities, band limits, record consistency);
2. a **human** approves the diff (`approve_changes`);
3. an exact confirm phrase (`commit_changes`);
4. a **fresh backup**, a check that the radio did not change meanwhile, a rebase of the approved changes onto that backup, the write, then **read-back verification**.

Radio-owned regions (as listed by the CPS itself) are never overwritten. A write that was cut off is reported, never silently retried. Backups are kept in `~/.local/share/hytera-mcp` (mode 0700) and are never overwritten.

## Install

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest            # synthetic tests; no radio needed
```

macOS needs libusb (`brew install libusb`). No kernel driver is needed: the radio's programming interface is vendor-class. Close any browser tab using WebUSB on the radio.

## Use with an MCP client

`.mcp.json` registers the server `hytera-configuration` (stdio). Tools include `list_devices`, `read_configuration`, `list_channels`, `list_zones`, `list_contacts`, `list_rx_groups`, `compare_devices`, `stage_changes`, `preview_diff`, `approve_changes`, `commit_changes`, `stage_restore`, `create_profile`, `stage_profile_application`, `describe_radio` (fingerprint) and `dashboard_start`. CLI: `mcp-dmr serve | fingerprint | backup`. See `docs/architecture/mcp-tools.md`.

## Documentation

- `docs/protocols/h-series-codeplug.md`: link protocol, image format, record directory, entity layouts (V = verified, H = hypothesis).
- `research/experiments/`: the evidence (E1–E7), including the first writes to a real radio.
- `research/findings/`: source audit of HYRPS, CPS file analysis, licences.

## Contributing

Support for more models and more fields is very welcome. Start with **`mcp-dmr fingerprint --usb`**: it prints a privacy-safe structural fingerprint of your radio (no names, frequencies, IDs or keys) to paste into a *New radio* issue. Then see:
- [`CONTRIBUTING.md`](CONTRIBUTING.md): how to contribute fingerprints, field evidence and code;
- [`docs/adding-a-radio.md`](docs/adding-a-radio.md): the recipe used for the HP785;
- [`AGENTS.md`](AGENTS.md): rules for AI coding agents (also worth a read for humans: the safety rules live there).

**Never share a codeplug, backup, serial number or radio ID.**

## Licence

GPL-3.0-or-later. See `LICENSE` and `NOTICE`.
