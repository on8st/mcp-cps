# Licences of upstream sources, and search for a complete codeplug image

Date 2026-12-12. Commits as in `research/manifests/upstream-repos.tsv`.

## Licences (V, from each repo's LICENSE)

| Repo | Licence | Consequence (D, pending the project licence choice) |
|---|---|---|
| hyrps | MIT | Code and structures may be reused with attribution. |
| ok-dmrlib | **AGPL-3.0** | Reference only. Copying code makes the project AGPL. |
| dmr-kaitai | **AGPL-3.0** | Reference only, including its `.ksy` files (HRNP, HDAP, RCP, HSTRP, RRS, LP, TMP under `okdmr/kaitai/hytera/`). |
| hytera-arm64-driver | **GPL-3.0** | Reference only. Facts about the protocol (opcodes, layouts) are usable; the code is not. |
| DMR-Codeplugs | none stated | Use for analysis only; do not redistribute the file. |

**Open (H):** whether `an earlier private proof of concept poc/` copies code from ok-dmrlib (AGPL). This must be checked before any PoC code moves into this repo.

ok-dmrlib's Hytera coverage (V, file list): HRNP, HDAP, HSTRP, RCP, RRS, LP, TMP, radio IP, IPSC, an `hrnp_client` tool, and tests. It covers DMR operational protocols over IP. **No codeplug or CPS programming opcodes** were seen in the file names; to be confirmed by grepping for 0x01C5–0x01C8.

## Complete-image search

| Source | What it is | Full image? |
|---|---|---|
| `hytera-arm64-driver/protocol/usb-write.pcap` | HP780 CPS write session | No. Every 0x01C8 frame is cut to 227 bytes (E1). |
| `hytera-arm64-driver/protocol/hytera-protocol.json` | HP780 CPS **read** session, 72 out + 72 in frames | No. All 72 requests are complete, but only 8 of 72 responses are; the 64 × 0x81C7 data responses are truncated. |
| `DMR-Codeplugs/Hytera/03FEB2019_fw9_ROAMING_06.rcdx` | CPS-saved codeplug, MD785 (legacy mobile), 1,727,500 bytes | See below. |

### The .rcdx file (V, measured)

- Header: UTF-16LE `HYTERARCDB` at 0; ASCII model `MD78000G000000L0` at 0x29; UTF-16LE firmware `A9.00.04.405.iM` at 0x64.
- Size 0x1A5C0C = HYRPS `CPS_MEM_MAX_SZ` (0x1A5B00) + **0x10C**. **H:** a 268-byte file header followed by an image the size of radio memory.
- **No** HYRPS section header (u32 0x20 at +6 with length+0x16 at +18) occurs anywhere in the file. Entropy is 4.8–6.9 bits/byte per eighth of the file: neither plaintext tables nor compressed data. No UTF-16 strings after 0x64, although this is a repeater codeplug full of channel names.
- **Conclusion:** the CPS file body is **obfuscated or encrypted**. It is not the radio memory format.
- **Not pursued:** reversing this obfuscation may count as circumventing a vendor protection (brief §3.3). It also bears on brief §8 (CPS default files may be protected the same way). This needs an owner decision.

## Update 2026-12-13

- ok-dmrlib RCP opcodes (`okdmr/dmrlib/hytera/pdu/radio_control_protocol.py`) contain **none** of the CPS programming opcodes 0x01C5–0x01C8, 0x01D3, 0x0203 or 0x0205. The nearest is 0x00CC OverTheAirProgramming (line 111). **V.** OK-DMR is relevant only to the later HDAP/Ethernet route.
- A complete H-series image now exists: our own HP785 backup (E2), plus 10 CPS template images (CPS inventory).
