# Receive quality: which settings matter

Crackle on a strong, clean signal is rarely the radio's sensitivity. On the radios below, receive audio is shaped by a
handful of settings: noise suppression, squelch, AGC and, on cheap handhelds, battery saving. This page lists them per
radio, what each one does and a sensible starting point. These are starting points from practice, not vendor
recommendations; change one thing at a time and listen.

Where a setting can be written through mcp-dmr, its status (see `CONTRIBUTING.md`, "Field status and evidence") is
given. Only status 3 and 4 are written; the rest you set in the radio's menu or the vendor CPS.

## Hytera HP785 / HM785

| Setting (CPS page) | What it does | Starting point | Status |
|---|---|---|---|
| Analog Noise Suppression (Common / UI Setting) | filters hiss on FM receive | on | 3 |
| Digital Noise Suppression RX (Common / UI Setting) | filters background noise in received DMR audio | on | 3 |
| Noise Cancellation (Common / Setting) | suppresses background noise around the microphone on transmit (helps the other station) | on | 3 |
| Carrier Squelch Level (Analog Channel, per channel) | how strong an FM carrier must be before the speaker opens: Normal or Tight | Normal; Tight only on a channel with local interference | per channel |
| Squelch Tight Level, Increase Squelch Threshold (Common / Setting) | the thresholds behind "Tight" | leave at default | 3 |
| Tx Time-out Time (per channel) | the longest transmission before the radio stops | 180 s on repeater and simplex channels | per channel |

On DMR, crackle with a strong signal is usually the other side: a hotspot with a frequency offset or a high bit error
rate (BER), not the radio. Check the hotspot's BER (below 1 %) and its RX offset first.

## WaveX DM-32 (open firmware for the Baofeng DM-32)

Set in the radio's Settings menu. mcp-dmr does not write these.

| Menu item | What it does | Starting point |
|---|---|---|
| Squelch (0-9) | the radio-wide squelch; a channel can carry its own (0 = follow the radio) | 3-4; a high value (7-9) drops weak repeaters |
| RX AGC (DMR & digital) | levels quiet and loud digital stations | Auto |
| RX gain (digital), RX gain (FM) | fixed extra audio gain | 0 dB; raise only if quiet stations stay too soft |
| Freq trim | frequency correction in 0.1 ppm | 0; adjust only if a DMR repeater decodes badly, testing on one known repeater |
| Wide receive | receive outside the amateur bands | off |

Channel bandwidth is per channel: FM repeaters in Belgium are narrow (12.5 kHz).

## Baofeng UV-5R Mini (stock firmware)

Set in the radio's menu or with CHIRP.

| Setting | What it does | Starting point |
|---|---|---|
| Squelch (Off, 1-5) | how strong a signal must be before the speaker opens | 2-3 |
| Save Mode (battery save) | switches the receiver off and on in standby; clips the first moment of a call | off when listening to repeaters |
| Dual standby | watches two channels, each half the time | off |
| Tail Clear, Rpt Tail Clear / Delay | suppress the noise burst at the end of a transmission | on, 500 ms |
| Bandwidth (per channel) | wide or narrow FM | narrow for 12.5 kHz channels |

The UV-5R Mini has no AGC and no noise suppression: squelch and save mode are the settings that matter.
