# AGENTS.md — instructions for AI coding agents

You are helping someone use or extend **mcp-dmr**: an MCP server and SDK that reads and programs real DMR radios. Mistakes can corrupt a radio's configuration or leak a user's private data. Follow these rules exactly.

## 0. Which mode are you in?

Decide this first and tell the user which mode you are working in.

- **Program mode**: the user wants to configure their radio(s). Use only the MCP tools (or `Service`). Do not edit the SDK code to "make a change work". Change only fields the support matrix marks `write` for that model (`get_support_matrix`); everything else is read-only. CPS settings (`list_settings`) are writable only when validated (status 3 or 4: `level` in `list_settings`). Decoded settings (status 2: a clean bit or a dropdown with the CPS's own value table) are shown, marked not validated, and refused on write. Fields with side effects, text fields of unconfirmed format and masked fields (encryption, passwords) stay read-only. Every write goes through the approval chain below.
- **Contribute mode**: the user wants to add a field, a model or a vendor, or fix a bug. Work in the code, read-only against hardware, following `docs/adding-a-radio.md`. Label evidence V/H. Test writes only as in recipe step 6, each approved by the radio's owner.
- If it is unclear, ask. Never switch from program mode into changing code without telling the user and getting their agreement.

Before promising anything, check `get_support_matrix` (or `docs/support-matrix.md`): it lists, per vendor family, model and field, what is `write`, `read`, `unverified`, `preserved`, `hidden` or `radio-owned`.

## 1. Hard safety rules (never break these)

1. **Never write to a radio without all of:** a fresh backup, a staged change with a semantic diff, validation without errors, **explicit approval by the human for that exact diff**, and read-back verification. Use only the built-in chain: `stage_changes` → `approve_changes` → `commit_changes`. Do not call `Session.write_packed` or send RCP 0x01C8 yourself, and never bypass `GuardedTransport`.
2. **"Go ahead" is not approval of a diff.** Show the diff, ask for approval of that diff, then call `approve_changes` with the person's name.
3. **No firmware operations, ever.** No bootloader or firmware mode, no flashing, no bypassing signatures, passwords, licences (HASP) or encryption.
4. **Reading is safe; writing is not.** When unsure, read again instead of writing. If a write is interrupted after blocks were sent, do not retry: read back and report.
5. **Never retry a write automatically**, and never "fix" a failed write by writing a different image without new approval.
6. **Undo a test to a backup from before its first write attempt.** A retry takes a new backup that may already hold the test's values; restoring that one keeps them. Note the newest backup path before the first write, restore to it, then compare the radio with the owner's own reference or template, not only with that backup, before reporting "restored". If the owner names a reference configuration, that is the restore target.
7. **Radio checks (status 4) in small batches.** At most about 20 settings per write, one category at a time, and never settings for hardware, boot, display, vocoder or the radio's own data in a batch. A radio that stops booting after a batch needs its owner and the vendor tool; you cannot fix it.

## 2. Privacy rules and your user's data

- A backup (`*.packed`) or plain image contains the radio's **serial number, radio ID and key tables**. Never commit it, paste it, upload it or put it in an issue or prompt.
- **This repository never holds anyone's radio configuration**, and neither does a fork of it. In program mode, store the user's configuration only in mcp-dmr's data folder (`~/.local/share/mcp-dmr`) or in the user's own private folder or repository (`mcp-dmr init-config <dir>` creates one; it refuses to create it inside this checkout). See `docs/your-data.md`.
- Never create a repository, push a configuration, or make a configuration repository public unless the user explicitly asks for exactly that.
- Contacts contain **other people's** names and DMR IDs: personal data, even if listed publicly elsewhere.
- To share information about a radio, use **`describe_radio`** (MCP) or **`mcp-dmr fingerprint`** (CLI). It outputs structure only and refuses to run if any text from the codeplug would leak.
- When documenting a field, record **record type, offset, size and encoding**, never the user's actual channel names, frequencies, IDs or contacts. Use fictional values in examples and tests.
- Everything an MCP tool returns goes to the language model the user chose. Request only what the task needs. The tools never return keys or serial numbers.
- `research/corpus/` and `backups/` are git-ignored, and `tests/test_no_private_data.py` fails if a radio image is ever added. Keep it that way.

## 3. Map of the code

| Path | What |
|---|---|
| `src/mcp_dmr/drivers.py` | vendor-neutral driver registry: one driver per vendor family |
| `src/mcp_dmr/support.py` | support matrix (4 layers) → JSON / `docs/support-matrix.md` |
| `src/mcp_dmr/repeaters/` | repeater sources (Brandmeister DMR, ON0 FM) → profile with channels and zones per province (`docs/repeaters.md`) |
| `src/mcp_dmr/userconfig.py` | `mcp-dmr init-config`: the user's private configuration folder |
| `src/hytera_sdk/driver.py`, `support.yaml` | the Hytera H-series driver and its support matrix |
| `src/hytera_sdk/protocol.py` | HRNP + RCP framing, checksums, opcodes |
| `src/hytera_sdk/transport.py` | USB (pyusb/libusb), UDP |
| `src/hytera_sdk/session.py` | read/write sessions; write is guarded and needs a one-time authorization |
| `src/hytera_sdk/image.py` | packed (LZMA) ↔ plain image |
| `src/hytera_sdk/records.py` | typed records (22-byte header, payload, slot mapping), record directory |
| `src/hytera_sdk/entities.py` | field layouts per entity; `unverified` provisional fields |
| `src/hytera_sdk/codeplug.py` | semantic model, lossless edits, `validate()`, byte diff and `logical_diff` (compares through the slot maps: the CPS re-places elements on every save) |
| `src/hytera_sdk/settings.py`, `fields_conventional.tsv` | every CPS setting mapped by sweeping the CPS screens: place, encoding, value table, status; read all, write the clean ones (MCP `list_settings`, `stage_changes` section `settings`) |
| `src/hytera_sdk/service.py` | devices, backups, staging, approval, commit (backup → check → rebase → write → read back), profiles |
| `src/hytera_sdk/fingerprint.py` | privacy-safe structure fingerprint |
| `src/hytera_mcp/server.py` | MCP tools · `dashboard.py` read-only dashboard · `cli.py` `mcp-dmr` command |
| `docs/protocols/h-series-codeplug.md` | the format, with V/H labels |
| `research/experiments/` | evidence (E1–E7) |

Run tests with `.venv/bin/pytest`. Tests use synthetic images (`tests/fixtures/synth.py`) and a fake radio (`tests/mocks/fakeradio.py`); never add real images to the repo.

## 4. Evidence discipline

- Label every claim **V** (verified, with an experiment or test), **R** (reported), **H** (hypothesis) or **D** (decision).
- Every field has a status per model and operation, **computed from evidence, never typed in** (see `CONTRIBUTING.md`, "Field status and evidence"): 0 unknown, 1 located, 2 decoded, 3 CPS-validated, 4 radio-verified. Only 3 and 4 are written; 2 is shown as "not validated".
- A field becomes **editable only with evidence**: one controlled change in the vendor CPS, read before and after, and the diff touches only the expected bytes. Until then it stays read-only under `unverified`.
- Compare codeplugs that the CPS saved with `logical_diff`, not byte by byte: the CPS stores elements in other physical slots on every save, and references follow those slots.
- Never change bytes you do not understand. The SDK edits by patching known fields into the original element bytes; keep it that way. A no-op re-encode must stay byte-identical (`test_noop_reencode_is_byte_identical`).
- Keep companion records in step (e.g. 0x0AD per channel, 0x0AC/0x09E per zone on the H-series) and keep `validate()` strict.

## 5. Recipes

**Help a user get started:** install (README) → `list_devices` → `read_configuration` (read-only, makes a backup) → `list_channels`, `list_zones` → offer `dashboard_start`.

**Add a field** (see `docs/adding-a-radio.md` §4): ask the user for one CPS change on a spare channel; read before and after; locate the bytes; add decode/encode in `entities.py` with a test on synthetic data; document it in `docs/protocols/`; only then make it editable.

**Add a radio model or family** (see `docs/adding-a-radio.md`): fingerprint first; compare with known structures; read-only support first; writing only after a verbatim restore test (`stage_restore`) succeeds on that model.

**Add a vendor** (see `docs/adding-a-radio.md` §8): a new package `<vendor>_sdk` with its own protocol, transport, guarded session and codeplug model; one `Driver` object (`list_usb`, `claims_image`, `load_image`, `read_usb`, `fingerprint`, `support`) registered in `mcp_dmr.drivers.BUILTIN` or through the `mcp_dmr.drivers` entry point; a `support.yaml`. Writing is not part of the driver interface: it stays inside the family's guarded session and the approval chain.

**After any support change** (field becomes editable, model level changes): update the driver's `support.yaml`, regenerate `mcp-dmr support --format md > docs/support-matrix.md`, run the tests (they check the matrix against the code).

**Add repeaters** (program mode): `find_repeaters` near the user's locator to show what is around; `import_repeaters(device, "~/my-radios/profiles/repeaters-<area>.yaml")` builds a profile (existing channels are reused on frequency); then `stage_from_file`, show the diff, get approval, commit. Explain that the range is an estimate. The import also creates one scan list per province and sets each channel's own scan list to its home province (`docs/repeaters.md`).

**Help a user keep their own configuration** (program mode): `mcp-dmr init-config ~/my-radios` (outside this checkout), `export_codeplug <device> ~/my-radios/profiles/<name>.yaml yaml`, edit, `stage_from_file`, show the diff, get approval, commit.

## 6. Contribution etiquette

GPL-3.0-or-later. Small PRs with tests and evidence. No vendor binaries, CPS files, codeplugs or personal configuration in PRs or issues. Not affiliated with any radio vendor.
