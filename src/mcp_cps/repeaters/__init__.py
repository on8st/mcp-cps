# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Repeater directories -> channels and zones (vendor-neutral, layer 3: shared configuration).

Sources: Brandmeister (DMR, worldwide: colour code, last seen, static talkgroups) and ON0 (FM, Belgium).
Output: a profile in the existing profile shape, written to the user's private folder and applied
through the normal stage -> diff -> approve -> commit chain. Nothing here talks to a radio.
"""
