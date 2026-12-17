# Contributing to mcp-cps

This document is about **contribute mode**: extending what mcp-cps can do. If you only want to configure your own radios, that is *program mode*: see the README and [Your radios, your data](docs/your-data.md).

## The goal

**Characterise the complete codeplug of every radio model**, so that this MCP server, and the people who use it, can program DMR radios quickly and safely: say what you want ("add the repeaters of my province", "turn VOX on for all radios"), see the exact change, approve it, done.

Two different kinds of work serve that goal; you can contribute to either:

| Track | What it produces | You need |
|---|---|---|
| **A. Mapping** (knowledge) | What every byte of a model's codeplug means, and proof that it does | A radio of that model, or its programming software (CPS); patience |
| **B. Programming** (use) | MCP tools, profiles and data sources that turn that knowledge into quick, safe radio programming | Python; ideas about what radio users need |

Track A is the foundation: a field that is not mapped and validated cannot be written. Track B decides what users can do with it.

Where things stand today, per kind of information and per model: [What we know about the codeplug](docs/codeplug-knowledge.md).

## Rule one: protect your data

Your codeplug backup contains your **serial number, radio ID and encryption keys**. Never attach a `.packed` file, a plain image or a CPS file to an issue or pull request. Share only:
- the output of `mcp-cps fingerprint` (or the MCP tool `describe_radio`): structure only, it refuses to output anything that came from your channels or contacts;
- field evidence: record type, offset, size, old and new value of the one setting you changed;
- hashes of files, never the files.

## Field status and evidence

Every part of a codeplug has a status, per **field, model and operation** (read or write): the same field can be validated on one model and not yet on another. The MCP only writes what is validated.

| Status | Meaning | What the MCP may do |
|---|---|---|
| **0 unknown** | bytes without a known meaning | nothing: kept byte for byte |
| **1 located** | the record or region is known, not the meaning | nothing: kept byte for byte |
| **2 decoded** | place and format known from one source (e.g. a page sweep) | read and show, marked "not validated" |
| **3 CPS-validated** | the SDK wrote it; the CPS opened the file, showed the expected value on the expected control, re-saved it, and the logical difference was exactly the intended change | write, with a note "not yet confirmed on a radio" |
| **4 radio-verified** | written to a radio, read back, identical | write |

**A status is computed from evidence, never typed in.** A contribution that raises a status brings the evidence; a test checks it against the field catalogue, and the support matrix and the SDK's write permissions are generated from it.

Evidence is machine-checkable, reproducible and free of private data (hashes and model variants, never a codeplug, serial number or radio ID). One small file per claim:

| Level | Evidence | Contents |
|---|---|---|
| 2 decoded | **sweep evidence** | the value table the CPS wrote (control -> record, offset, bytes); CPS version; model variant; commit of the tool that produced it |
| 3 CPS-validated | **CPS-validation evidence** | the change the SDK made (field, value); hash of our file; hash of the file the CPS re-saved; the logical difference (only this field differs, with the expected value); what the CPS showed on the control; CPS version; date |
| 4 radio-verified | **radio evidence** | model, variant and firmware version (no serial); hashes of the backup before and after; the change; read-back verified; the records the radio maintains itself |

Level 3 can be reproduced by anyone with the CPS: a reviewer runs the same check on their own installation and must get the same logical difference. Level 4 needs a radio, by its owner's decision.

> Status: levels 0-4 exist. Level 3 ran for the lists (a staged repeater import, accepted and shown as intended by the CPS); for the ~800 settings it is next. The field catalogue is `src/hytera_sdk/fields_conventional.tsv`, hardware experiments are in `research/experiments`. The evidence files and the status computation are being built.

## Track A: mapping a codeplug

You can add a radio model, a Hytera one or another brand's, without touching anyone's radio but your own. Each level is useful on its own.

| Layer | What it is |
|---|---|
| **Sources** (where the truth is) | the radio itself; the vendor's programming software (CPS) and its templates |
| **Tools** (how to consult a source) | read a radio; read CPS templates; drive the CPS and capture what it saves |
| **Checks** (how a claim becomes verified) | the CPS opens and re-saves our file unchanged; the radio accepts a write and reads back the same |

### Level 1: fingerprint a radio (works today)

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/mcp-cps fingerprint --usb        # reads the radio (read-only) and prints the fingerprint
# or, from a backup you already have:
.venv/bin/mcp-cps fingerprint my-radio.packed
```

Open a **"New radio / fingerprint"** issue and paste the output, plus: model, firmware version (radio menu), CPS version, cable used, and whether reading worked. It tells us whether your model shares a layout with a known one.

### Level 2: compare templates

Read the templates from your own CPS installation (never redistributed) and list the records your model has that a known model lacks, and the reverse. *Not ready yet: this is a script, not an `mcp-cps` command.*

### Level 3: page sweep (CPS, no radio)

The sweep tools change each control on each CPS screen, let the CPS save, and record which bytes changed. Result: a field catalogue for your model, with the value table of every setting. This is how the HP785's ~800 clean fields were mapped. *Not ready yet: the capture tools are built for one setup and are not published; they need a guide.*

### Level 4: CPS validation

Let the CPS open and re-save a file our SDK produced, and read back what it shows. Equal content moves a field from "decoded" to "CPS-validated". *Done for the lists; for the settings next.*

### Level 5: radio check (field evidence)

1. `mcp-cps backup --out before/` (read-only).
2. In the vendor CPS, change **one** setting on **one** spare channel and write it to the radio.
3. `mcp-cps backup --out after/`.
4. Compare: `python -c "from hytera_sdk.codeplug import Codeplug, byte_diff; ..."` (see `docs/adding-a-radio.md` §4), or ask your AI agent to do it under `AGENTS.md`.
5. Open a **"Field evidence"** issue: setting name, old and new value in the CPS, record type, offset, bytes before and after. Do not paste whole records.

Checking many settings at once (an agent writing them for you): keep batches small (about 20 settings, one category), leave hardware, boot, display and vocoder settings out, and undo each batch to the backup taken **before the first write attempt**, not to one a retry took later. Compare the result with your own reference configuration before you call the radio restored. See `AGENTS.md`, safety rules 6 and 7.

### Level 6: a new brand

A driver behind the same interface (read, write, read-back verification, a `support.yaml`) and a field catalogue in the same format: see `docs/adding-a-radio.md` §8. The page-sweep method carries over to any CPS that saves to a file.

## Track B: programming radios through the MCP

Every write goes through the same chain, whatever the tool: **stage -> diff -> approve -> write -> read back**. Nothing reaches a radio without the owner's explicit approval of the shown diff.

| Kind | Examples | Starting point |
|---|---|---|
| **A tool** | compare two radios, copy settings to a fleet, explain a setting | `docs/architecture/mcp-tools.md`, `src/hytera_mcp/server.py` |
| **A profile** | a reusable, vendor-neutral set of settings (a club's channels, a fleet's defaults) | `mcp-cps init-config` |
| **A data source** | repeater directories of another country or network | `docs/repeaters.md`, `src/mcp_cps/repeaters/sources.py` |
| **A validator rule** | a check that blocks a change the radio or the CPS would reject | `Codeplug.validate` |
| **A setting made writable** | a field track A mapped and validated | `src/hytera_sdk/settings.py`, the field catalogue |

## Code rules (both tracks)

- Read `AGENTS.md` (also for humans: it holds the safety rules) and `docs/protocols/h-series-codeplug.md`.
- Tests: `.venv/bin/pytest`. Add tests on synthetic data (`tests/fixtures/synth.py`), never real images, never a radio.
- Unknown bytes must survive untouched; a no-op re-encode must be byte-identical.
- A tool writes only what the support matrix marks as writable; new fields start read-only and become writable with evidence.
- Profiles are vendor-neutral where they can be: a profile says "VOX on", the driver knows the bytes.
- Anything that writes to a radio must go through `service.commit` (backup, check, rebase, write, read-back).
- Personal data (callsigns, IDs, your own frequencies) stays in your own folder, never in the repository.
- Every change in support goes into the driver's `support.yaml` and the generated [support matrix](docs/support-matrix.md) (`mcp-cps support --format md > docs/support-matrix.md`).
- Commits: small and descriptive. Licence: GPL-3.0-or-later; by contributing you agree to licence your work under it.

## Not accepted

Firmware tools, bypassing passwords, licences or encryption, vendor binaries or CPS files, real codeplugs or anyone's personal radio configuration.
