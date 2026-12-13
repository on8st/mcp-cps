# E4: H-series field layouts · E5: volatile state in the codeplug (2026-12-13)

## E4: fields (V on the owner's HP785; values not recorded here)

Method: the HYRPS legacy layout as a candidate, checked against the radio's readable values (channel names and frequencies, known repeater shifts, tones, talkgroup IDs) and their internal consistency.
- Common channel fields hold unchanged (name, kind, power, rx/tx Hz).
- Timeslot value 2 = pseudo-trunk on the H-series: the channels named "PT" all have it (legacy HYRPS: 3).
- **TX contact = contact slot + 1, not list position.** By slot, every TS1 channel → TG 206, every TS2 channel → TG 2061, every PT channel → Parrot. By list position the result is inconsistent.
- **Zone and scan members = list position + 1.** By slot, a zone "Spare" would contain a repeater channel.
- CTCSS: u16, bits 14-15 kind (1 = CTCSS), bits 0-11 in 0.1 Hz (131.8 and 88.5 Hz observed). DCS is not yet observed.
- Contacts (0x2C0): HYRPS contact layout at the same offsets (name +4, call type +36, ID +40).
- Channel lists (0x023 and 0x04D): HYRPS ChannelPointerSection; sizes 14 + 0x800 + 256×6 = 3,598 and 14 + 0x80 + 32×6 = 334 match the element sizes exactly.
- Network (H): 0x054 +0 IPv4 (192.168.10.1); 0x31F (HM only) +4/+8/+12 IP/gateway/netmask.
- SDK no-op re-encode of every channel, contact and zone: byte-identical (test `test_real_hp785_lossless`).

## E5: the radio changes its own codeplug

A third read via the MCP server (14:37, after the radio was used) gave packed 92,695 bytes (vs 92,693). Plain diff: **1 byte**, record 0x05D (1 × 100 B), element byte 1: 0 → 4. The semantic diff is empty. Consequence (D): commit rebases approved changes onto a fresh backup and only tolerates changes in `VOLATILE_RECORDS`.

## CPS data versions (B10, V)

HP785/HM785 appear only in the 3.3.01.008 default data. The older bundled sets (D2.0–D3.3.02) contain the previous H-series generation. The HP700 layout in D3.3.02.002 matches HP705 exactly (305/305 records with the same capacity and element size). D2.0 differs in 10 records; contacts grew from 1,024 to 2,047. Mobile templates have 3 extra records: 0x078, 0x07B, 0x31F.
