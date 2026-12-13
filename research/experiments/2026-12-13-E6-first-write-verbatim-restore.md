# E6: first write to a real HP785, a verbatim restore (PLAN E3), 2026-12-13

- **Approval:** owner, in chat: "je mag schrijven" (after the explicit E3 question). Journal: `approved_by` recorded.
- **What:** `stage_restore` of the 14:12:05 backup (packed bytes exactly as the radio produced them, not re-encoded) → `approve_changes` → `commit_changes`.

## Attempt 1 (14:47): aborted before writing, nothing written
The pre-write backup read timed out on 0x01C5 (enter programming mode) right after a successful read. Next, the radio was **absent from USB** (re-enumerating, presumably after a reset). It answered normally about 25 s later. Follow-up tests: two read sessions 1 s or 3 s apart both work, and a normal read is not followed by a USB disconnect (60 s observed). So the timeout was sporadic. Software change: read sessions retry after waiting for USB re-enumeration; a write retries only if no write block reached the radio (`PartialWriteError` otherwise, with a restore hint); device IDs are based on the USB port path (`usb:2-1.1`), not the address.

## Attempt 2 (14:51): written, verified
- Steps: backup ✔ (2 read retries: the radio was re-enumerating), write ✔ (62 × 0x01C8 accepted), read-back ✔ semantically.
- Duration 44 s including retries.
- Read-back vs the restored image: **3 bytes differ, all radio-maintained**:
  - 0x05D element byte 1: 0 → 4. The radio sets its running state again (as in E5).
  - **0x05B element 0 bytes 92–93**: 0x9F 0x76 → 0x1E 0xF4. 0x05B holds float values (6.7, 6.0, 0.1, …), probably tuning or calibration data; bytes 92–93 change with every write (H: a checksum or counter kept by the radio).
- Semantic diff (restored radio vs 14:12 backup): **empty**.
- After the write the radio rebooted (USB re-enumeration), as with a CPS write.

## Conclusions (V)
1. The write path (0x01C5 mode 02 → 0x01D3 with sizes → 0x01C8 × n → 0x01C6) works on the HP785 **without** the CPS's preparatory steps (0x0C01, 0x01CE, mode-0x0C reads). This answers PLAN E5 for the verbatim case.
2. Read-back verification must ignore radio-maintained records (`VOLATILE_RECORDS = {0x05D, 0x05B}`) while still reporting them. Implemented: `verify_readback`.
3. Still open: E4, whether the radio accepts a stream from our own LZMA encoder.
