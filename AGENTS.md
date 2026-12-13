# AGENTS.md — instructions for AI coding agents

You are helping someone use or extend **mcp-dmr**: an MCP server and SDK that reads and programs real DMR radios. Mistakes can corrupt a radio's configuration or leak a user's private data. Follow these rules exactly.

## 1. Hard safety rules (never break these)

1. **Never write to a radio without all of:** a fresh backup, a staged change with a semantic diff, validation without errors, **explicit approval by the human for that exact diff**, and read-back verification. Use only the built-in chain: `stage_changes` → `approve_changes` → `commit_changes`. Do not call `Session.write_packed` or send RCP 0x01C8 yourself, and never bypass `GuardedTransport`.
2. **"Go ahead" is not approval of a diff.** Show the diff, ask for approval of that diff, then call `approve_changes` with the person's name.
3. **No firmware operations, ever.** No bootloader or firmware mode, no flashing, no bypassing signatures, passwords, licences (HASP) or encryption.
4. **Reading is safe; writing is not.** When unsure, read again instead of writing. If a write is interrupted after blocks were sent, do not retry: read back and report.
5. **Never retry a write automatically**, and never "fix" a failed write by writing a different image without new approval.

## 2. Privacy rules

- A backup (`*.packed`) or plain image contains the radio's **serial number, radio ID and key tables**. Never commit it, paste it, upload it or put it in an issue or prompt.
- To share information about a radio, use **`describe_radio`** (MCP) or **`mcp-dmr fingerprint`** (CLI). It outputs structure only and refuses to run if any text from the codeplug would leak.
- When documenting a field, record **record type, offset, size and encoding**, never the user's actual channel names, frequencies, IDs or contacts.
- `research/corpus/` and `backups/` are git-ignored. Keep it that way.

## 3. Map of the code

| Path | What |
|---|---|
| `src/hytera_sdk/protocol.py` | HRNP + RCP framing, checksums, opcodes |
| `src/hytera_sdk/transport.py` | USB (pyusb/libusb), UDP |
| `src/hytera_sdk/session.py` | read/write sessions; write is guarded and needs a one-time authorization |
| `src/hytera_sdk/image.py` | packed (LZMA) ↔ plain image |
| `src/hytera_sdk/records.py` | typed records (22-byte header, payload, slot mapping), record directory |
| `src/hytera_sdk/entities.py` | field layouts per entity; `unverified` provisional fields |
| `src/hytera_sdk/codeplug.py` | semantic model, lossless edits, validation, diff |
| `src/hytera_sdk/service.py` | devices, backups, staging, approval, commit (backup → check → rebase → write → read back), profiles |
| `src/hytera_sdk/fingerprint.py` | privacy-safe structure fingerprint |
| `src/hytera_mcp/server.py` | MCP tools · `dashboard.py` read-only dashboard · `cli.py` `mcp-dmr` command |
| `docs/protocols/h-series-codeplug.md` | the format, with V/H labels |
| `research/experiments/` | evidence (E1–E7) |

Run tests with `.venv/bin/pytest`. Tests use synthetic images (`tests/fixtures/synth.py`) and a fake radio (`tests/mocks/fakeradio.py`); never add real images to the repo.

## 4. Evidence discipline

- Label every claim **V** (verified, with an experiment or test) or **H** (hypothesis).
- A field becomes **editable only when it is verified**: one controlled change in the vendor CPS, read before and after, and the diff touches only the expected bytes. Until then it stays read-only under `unverified`.
- Never change bytes you do not understand. The SDK edits by patching known fields into the original element bytes; keep it that way. A no-op re-encode must stay byte-identical (`test_noop_reencode_is_byte_identical`).
- Keep companion records in step (e.g. 0x0AD per channel, 0x0AC/0x09E per zone on the H-series) and keep `validate()` strict.

## 5. Recipes

**Help a user get started:** install (README) → `list_devices` → `read_configuration` (read-only, makes a backup) → `list_channels`, `list_zones` → offer `dashboard_start`.

**Add a field** (see `docs/adding-a-radio.md` §4): ask the user for one CPS change on a spare channel; read before and after; locate the bytes; add decode/encode in `entities.py` with a test on synthetic data; document it in `docs/protocols/`; only then make it editable.

**Add a radio model or family** (see `docs/adding-a-radio.md`): fingerprint first; compare with known structures; read-only support first; writing only after a verbatim restore test (`stage_restore`) succeeds on that model.

## 6. Contribution etiquette

GPL-3.0-or-later. Small PRs with tests and evidence. No vendor binaries, CPS files or codeplugs in PRs or issues. Not affiliated with any radio vendor.
