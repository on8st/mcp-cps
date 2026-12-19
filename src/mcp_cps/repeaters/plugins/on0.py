# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""ON0 register (Belgium): on-air FM, C4FM (YSF) and D-Star outputs with access tone, antenna height and postcode."""
from __future__ import annotations

from .. import sources as S
from ..registry import Query, Source, register


def run(q: Query):
    modes = tuple(m for m in ("FM", "YSF", "DSTAR") if q.wants(m))
    if not modes:
        return [], []
    return S.parse_on0(q.fetch(S.ON0_API), modes)


SOURCE = register(Source(
    name="on0", modes=["FM", "YSF", "DSTAR"], coverage=["BE"], priority=80, run=run,
    credit=S.SOURCES["on0"]["credit"], terms="public API without a key"))
