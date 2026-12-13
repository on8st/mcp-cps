# E7: first real edit on the HP785 with our own LZMA encoder (PLAN E4), 2026-12-13

- **Approval:** owner, in chat: "ok voor E4".
- **Change:** digital channel "Spare3 d" → "Spare3 x" (name only), through stage → approve → commit (fresh backup, unchanged check, rebase, write with our liblzma stream, read back).

## What happened (V)
1. Attempt 15:08: backup ✔, unchanged check ✔, rebase ✔, then 62 × 0x01C8 accepted. The **radio showed "Writing…" and "Programming complete"** (reported by the owner) and **reset at once**, so 0x01C6 (leave) got no reply.
2. **Software defect:** that missing reply was treated as an error before writing, and a second write session was attempted. It failed at "connect" (radio still resetting), so **no second write happened**. The commit was reported as failed with "connect refused".
3. Read at 15:10: the channel is "Spare3 x". Semantic diff (expected image vs radio) is **empty**; the only byte differences are 3 bytes in the radio-maintained record 0x05B. Directory 301/301, no validation errors.

## Conclusions
- **The HP785 accepts a codeplug packed by our own LZMA encoder** (stream differs from the CPS's). E14 (CPS-compatible encoder) is not needed.
- After a write the HP785 resets instead of answering 0x01C6. **Fix:** `WriteUnconfirmedError` (all blocks accepted, no leave reply) means the write is done: never retried, followed by the read-back. Test `test_write_then_reset_is_success_not_retry`.
- Earlier resets (E6 attempt 1, 15:08 retry) are probably the same behaviour after a write or an interrupted session.
