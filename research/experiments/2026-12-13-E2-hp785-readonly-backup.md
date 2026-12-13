# E2: HP785 read-only codeplug backup over USB (first hardware contact)

- **Date/host:** 2026-12-13, the host Mac. The owner connected the HP785 by USB, closed Chrome (which had the device open), and approved a read-only backup.
- **Lease:** none; no radio was declared as a shared resource. The owner gave the go-ahead directly.
- **Tool:** `research/scripts/hp785_backup.py` (read path of an earlier proof of concept), with a transport guard that refuses 0x01C8 and any 0x01C5 mode other than 0x00. Before sending, all 10 distinct request frames were compared to the CPS read capture (`hytera-protocol.json`): **byte-identical**.
- **Outputs (git-ignored):** `research/corpus/backups/HP785-…-20261213-141205/` and `…-141254/` (packed.bin, plain.bin, frames.log, meta.json). They contain the serial number and key tables: **never commit or publish**.

## Results (V)

1. USB: 238B:0A11, interface 2, OUT 0x01 / IN 0x81.
2. Session: connect → 0x0205 → connect → 0x0203 → 0x01C5(00) → 0x0201 → 0x01D3 → 62 × 0x01C7 (1500 B) → 0x01C6. All replies passed **both HRNP and RCP checksums** (the PoC rejects mismatches), **including 0x81C5**. The 4 failures in the public HP780 capture (E1) are therefore probably capture artefacts (H).
3. Model (0x0203): `HP785-000G0000-MB00DC-Uv-0-G`.
4. Packed image: 92,693 bytes, SHA-256 27bd2abb…be86. Header 5D, dictionary 0x1000, plain 4,584,421, packed 92,693 (= length).
5. **Two consecutive backups are byte-identical** (same SHA-256): the read is deterministic.
6. Full LZMA decode: 4,584,421 bytes = header size. Starts `16 01 'RCDB'`; model string at 0x3C.
7. Radio left programming mode normally (0x01C6 acknowledged) after both sessions.

## H-series format answers (V on this image)

- **Record layout = HYRPS layout:** 22-byte header + payload + capacity × 6-byte mapping table. 306 records found by header structure (const 0x20 at +6, length+0x16 at +18). **303 of 305** inter-record gaps equal capacity × 6 exactly. Exceptions: after type 0x001 at 0xDC (26 extra bytes) and after type 0x255 at 0x45E07C (1,826 extra bytes): unexplained.
- **No 0x38E index:** u32 at 0x38E = 0. Records start at 0xDC.
- **u32 at +10 is not a constant magic.** HP785 values: 0x43B9F2 (282 records) and 0x43BB02 (24 records); the HP780 had 0x010DEF72. Both HP785 values point into zero-filled space. The 0x43BB02 group includes 0x76, 0x82 and 0xA6, the records the CPS fetches with 0x01CE (H: a class tag).
- **Consequence:** an earlier proof of concept:records()` finds **0** records on the HP785 because it keys on 0x010DEF72. Scan by structure instead.
- Record types range 0x001–0x38B; type 0x258 appears twice; unk1 (top 4 bits of the capacity field) is 0 or 8.

## CPS template comparison (V): see the CPS inventory finding

All 305 HP785 record types occur in `radiodata.bin`. 223 HP785 payloads occur in it verbatim (factory defaults); about 69 hold radio-specific configuration.
