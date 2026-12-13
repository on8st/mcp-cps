# Adding a radio model (or a whole family)

How the HP785 support was built, as a repeatable recipe. Work strictly read-only until step 6.

## 1. Can we talk to it?

- USB: `mcp-dmr fingerprint --usb`, or list USB devices (Hytera VID 0x238B). Note the PID and the interface/endpoints (`hytera_sdk.transport.list_usb()`).
- The H-series uses HRNP + RCP: connect → 0x0205 → 0x0203 → 0x01C5(mode 0) → 0x0201 → 0x01D3 → 0x01C7 blocks → 0x01C6. Other vendors need their own `protocol`, `transport` and `session` modules. Keep the guarded-write design.

## 2. Fingerprint and compare

`mcp-dmr fingerprint` lists every record with type, capacity, element size and count, and checks the known entity layouts (`known_entities`). If they all say `match`, the model probably works for reading already. A different size means the layout changed: decode it before enabling it.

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

A PR with code, synthetic tests, docs and experiment notes. **No real images**, CPS files or personal values.
