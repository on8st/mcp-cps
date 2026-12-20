<p align="center"><img src="docs/assets/logo-animated.svg" width="120" alt="mcp-cps logo"></p>

<h1 align="center">mcp-cps</h1>

<p align="center"><b>One channel list. Every radio.</b><br>An open, AI-driven CPS for radios of any mode, from macOS or Linux.</p>

> *This project grew out of the conviction that digital ham radio is held back by clunky, user-unfriendly CPS software. Out of that conviction, and frustration, it started with one question: can we AI it?*

> **Status: experimental.** Written and read back on real radios. Settings are written only when the vendor CPS confirmed them (level 3) or a radio check did (level 4); everything else is kept byte for byte. Use at your own risk and **always keep the backup the tool makes before every write.**

You keep one list of channels, meant for every mode (this release writes FM and DMR; D-STAR and YSF repeaters are imported and kept for radios that support them; dPMR is on the way). mcp-cps builds what each radio can hold, shows you the exact change, and writes it only after you approve, over USB or Ethernet, without the vendor's Windows software. It is an [MCP](https://modelcontextprotocol.io/) server for your AI assistant, a command line and a Python SDK, with a web dashboard on your own machine: one configuration for all your radios, a status per radio, and a write you start by holding one button. See [docs/dashboard.md](docs/dashboard.md) for a tour with screenshots.

<p align="center"><img src="docs/assets/flow.svg" alt="From channel list to programmed radio: a channel list in five modes is merged with templates, built per radio, shown as a diff you approve after a backup, and written over USB or Ethernet; each radio keeps the modes it supports, and any radio can be read back into a template."></p>

- **What it does.** Reads, compares and programs radios: channels, zones, scan lists, contacts and the settings the vendor software confirmed. Repeaters near you come in live, for any country, as zones per region, distance ring or locator square.
- **Why open.** Every byte it writes is in a public, field-by-field map with its evidence: decoded, confirmed by the vendor software, or checked on a radio. Anyone can review it, and add a radio.
- **Safety first.** Nothing reaches a radio without a diff you approved, a fresh backup, a check that the radio did not change meanwhile, and a read-back afterwards.
- **Where it stands.** The Hytera HP785 is written and verified; the HM785 is prepared. Ethernet is built and waits for its first radio test.

> **Not affiliated with Hytera or any other vendor.** Vendor and model names identify compatible equipment only. This repository contains **no vendor software, firmware, CPS files or codeplugs**. The formats were worked out for interoperability: from the radio's own replies, public research (see `NOTICE`) and the files of a legally installed CPS, which are never redistributed.

## Two ways to use mcp-cps

**1. Program mode: configure your radios.** For operators. Read, compare, back up and change radios that are already supported. You only change fields the [support matrix](docs/support-matrix.md) marks *write*; everything else is preserved byte-for-byte. Every write needs your approval of the exact diff. Your own configuration lives outside this repository: see [Your radios, your data](docs/your-data.md).

**2. Contribute mode: extend what mcp-cps can do.** For contributors and their AI agents. Fingerprint an unsupported radio, map a new field with one controlled CPS change, add a model to a family, or add a whole new vendor. You work read-only, with evidence; the only writes are the test writes in the recipe, each approved by the radio's owner. See *Contributing*.

AI agents: [`AGENTS.md`](AGENTS.md) tells you which mode you are in and what each mode allows.

## Supported radios

| Vendor | Radio | Modes | Link | Level |
|---|---|---|---|---|
| Hytera | HP785 (driver `hytera-h`) | FM, DMR | USB | ✅ read + write, verified on hardware |
| | HM785 (driver `hytera-h`) | FM, DMR | USB, Ethernet | 👁 read (offline, from CPS data); hardware not yet tested |
| Baofeng | DM-32 with WaveX firmware | FM, DMR, D-STAR, YSF, dPMR (receive) | USB serial | 🚧 driver in this repository (`src/baofeng_sdk`): read, diff and write in the dashboard; checked against images written by the earlier scripts |
| Baofeng | UV-5R Mini with Open-UV5R-Mini firmware | FM | USB serial | 🚧 driver in this repository (`src/baofeng_sdk`): read, diff and write in the dashboard; checked against images written by the earlier scripts |

Each vendor family is a **driver** (`src/mcp_cps/drivers.py`); `mcp-cps drivers` or the MCP tool `list_drivers` lists them. Both Baofengs run open firmware, not the factory software. A radio leaves out the channels in modes it cannot do, and the build report says so. Other vendors (for example Motorola, AnyTone, Kenwood or Radioddity) are welcome: see [Adding a radio or vendor](docs/adding-a-radio.md).

**What exactly works** is in the [support matrix](docs/support-matrix.md), in four layers: platform (protocol and format), radio type, shared configuration (channels, contacts, zones…) and device-specific values (radio name, radio ID…). Per field it says *write*, *read*, *unverified*, *preserved*, *hidden* or *radio-owned*. It is generated from a machine-readable source: `mcp-cps support` (JSON) or the MCP tool `get_support_matrix`.

In short, for the HP785: channels (name, frequencies, power, colour code, timeslot incl. pseudo-trunk, TX contact, CTCSS, TOT, admit, scan list), radio name and DMR ID are editable; contacts, zones and scan lists can be added and changed (implemented, tested on synthetic data); plus the CPS settings with level 3 or 4 (534 on the HP785, 503 on the HM785; MCP `list_settings`). The support matrix is the authority per field: where this summary and the matrix differ, the matrix is right.

### Levels of evidence

| Level | Meaning |
|---|---|
| 1 · seen | The control exists in the vendor software; its bytes are not known. |
| 2 · decoded | Its bytes are known from images and public research. Shown, never written. |
| 3 · CPS-confirmed | One controlled change in the vendor software changed exactly those bytes. Writable. |
| 4 · radio-checked | Written to a radio, and the radio did what the setting says. |

## Safety model

Nothing is written to a radio without all of these:
1. `stage_changes`: semantic diff plus validation (references, capacities, band limits, record consistency);
2. a **human** approves the diff (`approve_changes`);
3. an exact confirm phrase (`commit_changes`);
4. a **fresh backup**, a check that the radio did not change meanwhile, a rebase of the approved changes onto that backup, the write, then **read-back verification**.

Radio-owned regions (as listed by the CPS itself) are never overwritten. A write that was cut off is reported, never silently retried. Backups are kept in `~/.local/share/mcp-cps` (mode 0700) and are never overwritten.

## Install

```sh
git clone https://github.com/on8st/mcp-cps.git && cd mcp-cps
pip install -e '.[dev]'
pytest                      # synthetic tests; no radio needed
```

macOS needs libusb (`brew install libusb`). No kernel driver is needed: the radio's programming interface is vendor-class. Close any browser tab using WebUSB on the radio.

## Use with an MCP client

`.mcp.json` registers the server `mcp-cps` (stdio, command `mcp-cps-server`). Tools include `list_drivers`, `get_support_matrix`, `find_repeaters`, `import_repeaters`, `list_repeater_sources`, `list_devices`, `read_configuration`, `list_channels`, `list_zones`, `list_contacts`, `list_rx_groups`, `compare_devices`, `stage_changes`, `preview_diff`, `approve_changes`, `commit_changes`, `stage_restore`, `create_profile`, `stage_profile_application`, `describe_radio` (fingerprint) and `dashboard_start`. CLI: `mcp-cps serve | drivers | support | repeaters | fingerprint | backup | init-config | template | build`. See `docs/architecture/mcp-tools.md`.

## Repeaters near you

`find_repeaters` (or `mcp-cps repeaters find --near JO20ex`) looks up repeaters live, for any country (`--country`). Sources are plugins: **Brandmeister** (colour code, static talkgroups, silent repeaters left out), the Belgian **ON0** register, the UK's **RSGB ETCC**, **RadioID**, **HearHam**, and, with your own key, **Open Repeater** and **RepeaterBook**; add your own CSV or JSON list without code. The same repeater from several sources is merged. No repeater data is shipped: every list is fetched by you from its source. `import_repeaters` turns them into channels and zones per province or region, distance ring or locator square, where a repeater also joins the neighbouring areas its estimated range reaches. Your existing channels are matched on frequency, never duplicated, and nothing is written without the usual diff and approval. See [docs/repeaters.md](docs/repeaters.md).

## Your radios, your data

This repository holds code and format knowledge only, never anyone's radio configuration. Backups, channel lists, contacts, radio IDs and serial numbers stay on your machine (`~/.local/share/mcp-cps`, private) or in **your own private repository**. `mcp-cps init-config ~/my-radios` creates one: profiles (shared configuration) and one file per radio, with backups git-ignored. Details: [docs/your-data.md](docs/your-data.md).

## Documentation

- [`docs/support-matrix.md`](docs/support-matrix.md): what works, per model and field.
- [`docs/repeaters.md`](docs/repeaters.md): repeater sources, zone rules per province, scan lists.
- [`docs/receive-quality.md`](docs/receive-quality.md): the settings that shape receive audio, per radio, with starting points.
- `docs/protocols/h-series-codeplug.md`: link protocol, image format, record directory, entity layouts (V = verified, H = hypothesis).
- `research/experiments/`: the evidence (E1–E7), including the first writes to a real radio.
- `research/findings/`: source audit of HYRPS, CPS file analysis, licences.

## Contributing

Support for more models, fields and vendors is very welcome (this is *contribute mode*). Start with **`mcp-cps fingerprint --usb`**: it prints a privacy-safe structural fingerprint of your radio (no names, frequencies, IDs or keys) to paste into a *New radio* issue. Then see:
- [`CONTRIBUTING.md`](CONTRIBUTING.md): how to contribute fingerprints, field evidence and code;
- [`docs/adding-a-radio.md`](docs/adding-a-radio.md): adding a field, a model or a whole vendor (the recipe used for the HP785);
- [`AGENTS.md`](AGENTS.md): rules for AI coding agents (also worth a read for humans: the safety rules live there).

**Never share a codeplug, backup, serial number or radio ID.**

## Licence

GPL-3.0-or-later. See `LICENSE` and `NOTICE`.
