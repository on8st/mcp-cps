# Hytera H-series codeplug and programming link (HP785 verified)

Status 2026-12-13. **V** = verified on the owner's HP785 (or the CPS 3.3.01.008 data); **H** = hypothesis.
Code: `src/hytera_sdk/`. Evidence: `research/experiments/E1–E5`.

## 1. Transport

| Item | Value | |
|---|---|---|
| USB | VID 0x238B, PID 0x0A11 (HP785, HP780), interface 2 class FF, bulk OUT 0x01 / IN 0x81, interrupt 0x82 | V |
| HRNP header | `7E type 00 flags src dst seq(BE16) len(BE16) csum(LE16)`; type 00 ctrl / 01 req / 04 res; flags FE connect / FD accept / 00 | V |
| HRNP checksum | ones' complement of folded LE16 word sum, field zeroed, odd byte padded | V |
| RCP | `02 op(LE16) len(LE16) payload csum 03`, csum = (~Σ(op..payload) + 0x33) & 0xFF; reply op = op \| 0x8000 | V |
| Ethernet (HM785) | HRNP over UDP | H, untested |

## 2. Sessions

Read (V): connect → 0x0205(00) → connect → 0x0203(00) → 0x01C5(00 + 16×00) → 0x0201(12) → 0x01D3(9×00) → 0x01C7 × ⌈size/1500⌉ (`00 00 00 01 00 00` + addr u32 + len u16) → 0x01C6(00).
Write (from HP780 capture, H on HP785): 0x01C5(02) → 0x01D3(`01` + packed u32 + plain u32) → 0x01C8 blocks of 1500 → 0x01C6. The CPS also sends 0x0C01, 0x01CE and plain reads (mode 0x0C) before writing; whether these are needed is open (PLAN E5).

## 3. Packed image

`5D | dict u32 (0x1000) | plain size u32 | packed size u32 | LZMA stream` (V). Plain HP785 image: 4,584,421 bytes. Two reads of an unchanged radio are byte-identical (V). Our encoder (liblzma, lc3 lp0 pb2, dict 4 KiB) decodes back exactly but differs from the CPS stream (closest setting matches the first 4,771 bytes) (V); whether the radio accepts it is open (PLAN E4).

## 4. Plain image

- `16 01 'RCDB'` at 0; model string (27 ASCII) at 0x3C; the full variant ID (28 chars, e.g. `…-Uv-0-G`) only comes from RCP 0x0203 (V).
- Records from 0xDC to the end: header 22 B `type u16 | cap:12 unk1:4 | in_use u16 | 0x20 | tag u32 | size u32 | size+0x16`, then `size` bytes (cap × element), then cap × 6-byte mapping `slot u16, offset u32` (V; 303/305 gaps exact). The tag is not constant (HP785: 0x43B9F2/0x43BB02; HP780: 0x010DEF72) (V). There is no index at 0x38E (V).
- Entry *i* (< in_use) is the element in slot `mapping[i].slot` (V).
- **Record directory (V):** after the last data record, a table of `u16 type, u32 offset` (offset relative to record 0x002), entry count u16 at +8 of the 26 bytes after record 0x001 (HP785: 301, HM785 template: 304). It matches all listed records on the radio and on the templates. A small second table at the end of the image covers 0x05B/0x064. The SDK never moves records and checks the directory before writing.
- **Volatile record 0x05D:** the radio changes it during normal use (byte 1, 0 → 4 between reads) (V, E5).

## 5. Entities

| Record | Element | Content | Fields (offsets in element) | |
|---|---|---|---|---|
| 0x026 | 120 | digital channel | name +0 (16×UTF-16), kind +32 (0), +33 bit0 rx-only / bit2 low power, rx +36 u32 Hz, tx +40, colour code +49 bits0-3, TX contact +50 u16 (**contact slot**+1), rx group +52, scan list +56 (+1, with +58 bits4-5 = 0x10), repeater +57 bit6 & +59, timeslot +58 bits0-1 (0 TS1, 1 TS2, **2 pseudo-trunk**) | V (scan/rx group semantics H) |
| 0x027 | 100 | analog channel | common as above (kind 1); rx tone +44, tx tone +46: u16, bits14-15 kind (1 CTCSS), bits0-11 0.1 Hz; scan list +65 (1-based) | V (DCS H) |
| 0x2C0 | 160 | contact | name +4, call type +36 (00 private, 01 group, 11 all-call), DMR ID +40 u32 | V |
| 0x024 | 40 | zone | name +0 | V |
| 0x023 | 3598 | zone members | channel list: `u16 unk, u16 cap (256), u16 n, u32 data_sz (0x800), u32 map_off` + data + cap×6 mapping; pointer 4 B `u16 index+1 (list position; 0xFFFF selected), u8 0 digital/1 analog, u8 flags` | V |
| 0x06D | 56 | scan list | name +0 | V |
| 0x04D | 334 | scan members | channel list, cap 32, data 0x80; first entry "selected" | V |
| 0x054 | — | radio IP | +0 IPv4 (CPS default 192.168.10.1; HP785 same) | H |
| 0x31F | 612 | Ethernet (HM only) | +4 IP, +8 gateway, +12 netmask (default 192.168.1.100 / .1 / 255.255.255.0) | H |

The same record IDs and element sizes appear in every H-series template since CPS data D2.0 (HP700, HM650, HM780 … HP705) (V). The legacy PD/MD/X1p (HYRPS) IDs for channels, zones and scan lists are the same; element sizes differ.

## 6. CPS default data (`radiodata.bin`)

See `src/hytera_sdk/radiodata.py`. HP785 = HP705 base + per-variant byte patches; HM785 = HM655 base + patches (V). HP785/HM785 appear only in the 3.3.01.008 default data, not in the 37 older bundled data versions (V).
