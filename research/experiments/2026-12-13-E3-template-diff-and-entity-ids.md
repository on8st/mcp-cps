# E3: CPS template reconstruction, diff with the HP785, first entity IDs

Inputs: CPS 3.3.01.008 EU5 `default data/radiodata.bin`; HP785 backup from E2. Done offline; no radio contact.

## radiodata.bin container (V)

- `u16 n_base (10) | u16 n_variant (4304)`.
- Base table: n_base × 64 bytes = model ID (UTF-16LE, 56 bytes) + u32 offset + u32 size.
- Variant table: n_variant × 120 bytes = base model ID (56) + variant model ID (56) + u32 offset + u32 size. The tables end exactly at 0x7E404, the first base offset.
- Base image = a 0xD3-byte `HYTERARCDB` wrapper (UTF-16; same opening as the `.rcdx` file) + a plain RCDB image.
- Variant blob = n × 5 bytes `u32 offset | u8 value`: single-byte patches, **offsets relative to the wrapper start**. The blobs lie contiguously from 0x0270F60E to the end of the file.
- **HP785 → base HP705-00000000-M0000C-U1-0-F (all 1,244 variants). HM785 → base HM655-00000000-0000DC-U1-H-A (all 862).**
- Variant `HP785-000G0000-MB00DC-Uv-0-G` = 305 patches (1,525 bytes). Base + patches gives model `HP785-000G0000-MB00DC-Uv-0-` at 0x3C; plain length 4,584,421 = the radio's length exactly.

## Template vs radio (V)

- 4,372 bytes differ, spread over 294 records. In most records only 2 header bytes differ: the +10 field (0x43BB02/0x43A572 in the template, 0x43B9F2/0x43BB02 on the radio). That is not configuration content.
- Main content differences: 0x0F5, 0x026, 0x258, 0x027, 0x2C0, 0x230, 0x0AD, 0x001, 0x023, 0x2BD, …

## Entity IDs (V by readable names in the owner's backup; names not recorded here)

| Type | Element | In use | Content | Legacy HYRPS ID |
|---|---|---|---|---|
| 0x026 | 120 B | 12 | digital channels (name UTF-16 at +0) | 0x26 digital ✔ |
| 0x027 | 100 B | 8 | analog channels (name at +0) | 0x27 analog ✔ |
| 0x024 | 40 B | 4 | zones (name at +0) | 0x24 zone ✔ |
| 0x023 | 3,598 B | 4 | zone channel lists (H) | 0x23 ✔ |
| 0x06D | 56 B | 3 | scan lists (name at +0) | 0x6D scan ✔ |
| 0x04D | 334 B | 3 | scan channel lists (H) | 0x4D ✔ |
| 0x2C0 | 160 B | 14 | contacts/talkgroups (name after a 2-byte prefix) | (0x2A legacy) |

**Conclusion:** the section IDs for channels, zones and scan lists are the same in the legacy and H-series generations. Element sizes differ (digital 74 → 120, analog 68 → 100), so field layouts must be remapped. Contacts moved to 0x2C0.
