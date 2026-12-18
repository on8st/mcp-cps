# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""ON0 register (FM, Belgium): on-air outputs with access tone, antenna height and postcode."""
from __future__ import annotations

from .. import sources as S
from ..registry import Query, Source, register


def run(q: Query):
    if not q.wants("FM"):
        return [], []
    return S.parse_on0(q.fetch(S.ON0_API))


SOURCE = register(Source(
    name="on0", modes=["FM"], coverage=["BE"], priority=80, run=run,
    credit=S.SOURCES["on0"]["credit"], terms="public API without a key"))
