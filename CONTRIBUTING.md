# Contributing to mcp-dmr

This document is about **contribute mode**: extending what mcp-dmr can do. If you only want to configure your own radios, that is *program mode*: see the README and [Your radios, your data](docs/your-data.md).

Thanks for helping! Useful contributions, from easiest to hardest:

1. **Fingerprint your radio.** Even an unsupported one, so we can see how far it is from working.
2. **Field evidence.** Map one CPS setting to bytes using the recipe below.
3. **Code:** decoders, MCP tools, the dashboard, tests, a new radio family or a **new vendor** (see `docs/adding-a-radio.md` §8).

Every change in support goes into the driver's `support.yaml` and the generated [support matrix](docs/support-matrix.md) (`mcp-dmr support --format md > docs/support-matrix.md`).

## Rule one: protect your data

Your codeplug backup contains your **serial number, radio ID and encryption keys**. Never attach a `.packed` file, a plain image or a CPS file to an issue or pull request. Share only:
- the output of `mcp-dmr fingerprint` (or the MCP tool `describe_radio`): structure only, it refuses to output anything that came from your channels or contacts;
- field evidence: record type, offset, size, old and new value of the one setting you changed.

## 1. Fingerprint a radio

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/mcp-dmr fingerprint --usb        # reads the radio (read-only) and prints the fingerprint
# or, from a backup you already have:
.venv/bin/mcp-dmr fingerprint my-radio.packed
```

Open a **"New radio / fingerprint"** issue and paste the output, plus: model, firmware version (radio menu), CPS version, cable used, and whether reading worked.

## 2. Contribute field evidence

1. `mcp-dmr backup --out before/` (read-only).
2. In the vendor CPS, change **one** setting on **one** spare channel and write it to the radio.
3. `mcp-dmr backup --out after/`.
4. Compare: `python -c "from hytera_sdk.codeplug import Codeplug, byte_diff; ..."` (see `docs/adding-a-radio.md` §4), or ask your AI agent to do it under `AGENTS.md`.
5. Open a **"Field evidence"** issue: setting name, old and new value in the CPS, record type, offset, bytes before and after. Do not paste whole records.

## 3. Code contributions

- Read `AGENTS.md` (also for humans: it holds the safety rules) and `docs/protocols/h-series-codeplug.md`.
- Tests: `.venv/bin/pytest`. Add tests on synthetic data (`tests/fixtures/synth.py`), never real images.
- Unknown bytes must survive untouched; a no-op re-encode must be byte-identical.
- New fields start read-only under `unverified` and become editable with evidence.
- Anything that writes to a radio must go through `service.commit` (backup, check, rebase, write, read-back).
- Commits: small and descriptive. Licence: GPL-3.0-or-later; by contributing you agree to licence your work under it.

## Not accepted

Firmware tools, bypassing passwords, licences or encryption, vendor binaries or CPS files, real codeplugs or anyone's personal radio configuration.
