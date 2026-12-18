# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Brandmeister (DMR, world-wide): the network's own device list per master, with colour code, last seen and the
static talkgroups per timeslot. Masters per country: countries.yaml, else the API's master list."""
from __future__ import annotations

from .. import sources as S
from ..registry import Query, Source, register


def masters(q: Query) -> list[int]:
    c = q.country
    return list(c.bm_masters or []) or [m for mc in c.mcc for m in S.BM_MASTERS.get(mc, [])] \
        or S.bm_masters_for(c.code, q.fetch)


def run(q: Query):
    if not q.wants("DMR"):
        return [], []
    ms = masters(q)
    if not ms:
        return [], [{"source": "brandmeister", "reason": f"no Brandmeister master for {q.country.code}"}]
    return S.brandmeister(tuple(q.country.mcc), q.max_age_days, q.talkgroups, fetch=q.fetch, masters=ms)


SOURCE = register(Source(
    name="brandmeister", modes=["DMR"], priority=70, run=run,
    credit="Brandmeister network (api.brandmeister.network): colour code, last seen, static talkgroups",
    terms="public API without a key; no published terms found"))
