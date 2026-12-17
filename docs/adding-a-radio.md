# Adding a field, a radio model, a family or a vendor

How the HP785 support was built, as a repeatable recipe (*contribute mode*). Work strictly read-only until step 6.

## 0. Field, model, family or vendor?

| You have | Example | Start at |
|---|---|---|
| a supported model, a field that is not editable yet | channel spacing on the HP785 | §4 |
| a new model in a known family | HP685 in the Hytera H-series | §1, then §2: `known_entities` tells you how close it is |
| a new family of a known vendor | another Hytera series | §1 and a new driver (§8) inside or next to `hytera_sdk` |
| a new vendor | any non-Hytera DMR radio | §8 first, then §1–§7 |

Whatever you add, record it in the driver's `support.yaml` (4 layers: platform, models, shared, device_specific) and regenerate `docs/support-matrix.md`. A model starts at level `planned` or `fingerprint`, reaches `read` once a full read and decode work, and `write` only after §6.

## 1. Can we talk to it?

- USB: `mcp-cps fingerprint --usb`, or list USB devices (Hytera VID 0x238B). Note the PID and the interface/endpoints (`hytera_sdk.transport.list_usb()`).
- The H-series uses HRNP + RCP: connect → 0x0205 → 0x0203 → 0x01C5(mode 0) → 0x0201 → 0x01D3 → 0x01C7 blocks → 0x01C6. Other vendors need their own `protocol`, `transport` and `session` modules. Keep the guarded-write design.

## 2. Fingerprint and compare

`mcp-cps fingerprint` lists every record with type, capacity, element size and count, and checks the known entity layouts (`known_entities`). If they all say `match`, the model probably works for reading already. A different size means the layout changed: decode it before enabling it.

## 3. Use the vendor's default data (if you own the CPS)

Hytera's CPS ships `default data/radiodata.bin`: base images plus per-variant byte patches (`hytera_sdk.radiodata`). Comparing a radio's backup with its variant's template shows which records hold user configuration. Read the CPS files locally; **never commit or redistribute them.**

## 4. Map fields with controlled changes

For each field:
1. backup **before**;
2. change exactly one setting on one spare channel in the CPS and write it to the radio;
3. backup **after**;
4. diff:

```python
from hytera_sdk.codeplug import Codeplug, byte_diff
a = Codeplug.from_packed(open("before.packed", "rb").read())
b = Codeplug.from_packed(open("after.packed", "rb").read())
print(byte_diff(a.to_plain(), b.to_plain(), a.img))   # which records changed
# then inspect the changed element: r = a.img.records[0x026]; r.entry(i) vs b.img.records[0x026].entry(i)
```

Expect noise from radio-maintained records (`VOLATILE_RECORDS` in `service.py`, e.g. 0x05B/0x05D on the HP785).

5. Write decode/encode in `entities.py` (patch into the original bytes), add a synthetic test, document it in `docs/protocols/`, and label it **V** with the experiment.

## 5. Companion records and invariants

When adding entries (channels, zones, …), find which other records grow with them. Compare `in_use` counts across vendor templates and the radio, as `Codeplug._companion_counts()` does for the H-series. Add the rule to `validate()` so an inconsistent image can never be written.

## 6. First writes (only with the owner's explicit approval)

1. **Verbatim restore** of the radio's own backup (`stage_restore`): proves the write path without touching content.
2. **One small edit** (a channel name on a spare channel): proves our encoder and layout.
3. Note radio-specific behaviour (e.g. the HP785 resets after "Programming complete" and never answers "leave programming mode") and handle it in `service.py`.

## 7. Submit

A PR with code, synthetic tests, docs, the updated `support.yaml` and `docs/support-matrix.md`, and experiment notes. **No real images**, CPS files or personal values.

## 8. A new vendor (or family): write a driver

mcp-cps is vendor-neutral at the top (`src/mcp_cps/`) and vendor-specific below. A family is one package plus one `Driver` object:

```
src/<vendor>_sdk/
  protocol.py   transport.py   session.py      # link layer; session has a guarded write (see hytera_sdk.session)
  image.py      codeplug.py    entities.py     # codeplug format, lossless edits, validation
  driver.py     support.yaml                   # the Driver object and the support matrix
```

The `Driver` protocol (`mcp_cps.drivers.Driver`):

| Member | Does |
|---|---|
| `info` | `DriverInfo`: id, vendor, family, package, protocol, USB IDs, models with level |
| `list_usb()` | connected radios of this family; opens nothing |
| `claims_image(raw)` | is this file this family's codeplug format? cheap and safe |
| `load_image(raw)` | parse a backup for read-only use |
| `read_usb(dev)` | read-only session: (model, raw backup, codeplug) |
| `fingerprint(cp, …)` | privacy-safe structure, schema `mcp-cps/fingerprint/2`, with a leak self-check |
| `support()` | the support matrix (`support.yaml`, schema `mcp-cps/support/1`) |

Register it in `mcp_cps.drivers.BUILTIN` (`"<vendor>_sdk.driver:DRIVER"`), or ship it as a separate package with an entry point:

```toml
[project.entry-points."mcp_cps.drivers"]
myvendor = "myvendor_sdk.driver:DRIVER"
```

**Writing is deliberately not part of the driver interface.** A family writes only through its own guarded session (refuses write opcodes without a one-time authorization) driven by the Service approval chain: stage → diff → human approval → fresh backup → write → read-back. Keep that design. Firmware, bootloader, licence and encryption operations are out of scope for every vendor.

The MCP server and Service are still Hytera-specific today; when the second vendor arrives they move behind the registry (see `docs/decisions/0002-driver-registry.md`).
