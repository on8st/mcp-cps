# E1 — HP780 write capture: framing check and partial codeplug decode

- **Date:** 2026-12-12
- **Input:** `hytera-arm64-driver/protocol/usb-write.pcap` @ `5fecb4dd700469a07cc27b817677f5ad2a3626ca`, 119,320 bytes; SHA-256 in `research/manifests/files-hytera-arm64-driver.sha256`. Third-party capture of the official CPS writing to an HP780 (H-series).
- **Script:** `research/scripts/pcap_extract_codeplug.py` (checksum functions and pcap reader); the analyses below are inline runs of those functions.
- **Outputs:** none kept. The decoded prefix includes the radio's model and serial header and is not stored.

## Results (verified by running)

1. pcap link type 220 (usbmon mmapped, 64-byte header). 879 records, of which 414 carry HRNP frames.
2. **Capture is truncated.** The largest record is 320 bytes. All 63 0x01C8 write frames keep only 227 of their 1,500 data bytes (the last block holds 1,009). **The full packed image cannot be rebuilt from this capture**, so the full-image pipeline in `pcap_extract_codeplug.py` fails on this input by design (it requires contiguous blocks).
3. Checksums on the 261 complete frames: HRNP 257 ok / 4 bad; RCP 249 ok / 4 bad. The 4 failures are radio→host responses: 0x81C5 (seq 0x0002, 0x0008, 0x0043; 208 bytes; RCP length 0xBD) and 0x81C7 (seq 0x0016; 113 bytes). Declared lengths match the received lengths. **Open:** a different checksum rule for these responses, or a capture artefact.
4. Block 0 header: `5d 00100000 94c74400 396f0100` → LZMA props 0x5D, dictionary 0x1000, plain size 0x44C794 (4,507,540), packed size 94,009. These differ from the earlier session's 0x44CF93 / 95,604, which presumably come from a different capture or codeplug.
5. LZMA (FORMAT_ALONE, header rebuilt with the plain size) decodes the 214-byte LZMA stream prefix of block 0 (227 captured bytes minus the 13-byte header) into 380 plain bytes without error. The plain image starts `16 01 'RCDB'`. **Confirms the earlier session's LZMA claim, for the first 380 bytes only.**
6. Model string at **0x3C** = `HP780-T00C00P0-MB000C-Uv-0-` (27 bytes): same offset and length as HYRPS `codeplug/mod.rs:197-200`.
7. First typed record at **0xDC**: `0100 0100 0100 20000000 72ef0d01 50030000 66030000` → type 0x0001, capacity 1, unk1 0, in_use 1, const 0x20, unk2 0x010DEF72, byte_size 848, 848+0x16. **HYRPS `SectionHeader::load` (section.rs:40-49) parses it with both assertions holding.**

## Not established

- Whether the 0x38E section-index pointer exists on H-series. The image has records before 0x38E, and only 380 bytes were decoded, so this could not be tested.
- Whether every H-series record carries unk2 = 0x010DEF72. Legacy radios vary this field per section. If H-series does too, the earlier session's magic-scan decoder (an earlier proof of concept:95-108`) would silently skip records.
- Whether mapping tables (capacity × 6 bytes) follow each H-series payload.

All three need a complete image: from a full read of the radio (requires hardware and a lease), from an untruncated capture, or from a CPS default file.
