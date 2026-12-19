# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Keep the dashboard open (decision 0007): when the page is closed by accident, open it again.

Every open page sends a heartbeat (every 5 s, also from a background tab) and, when it is closed or reloaded, a last
"bye". When "keep open" is on and no page is alive any more, the dashboard opens its own URL in the default
browser again: 4 s after a bye (a reload says hello again within that), or when heartbeats stop for 20 s (a visible
page) or 150 s (a background tab: browsers slow its timers to about once a minute).

Safeguards: at most 3 reopens in 10 minutes, then keep open turns itself off; closing the page again within 30 s
of a reopen means "I mean it" and turns it off too. Only http://127.0.0.1 URLs of this dashboard are opened.
"""
from __future__ import annotations

import threading
import time
import webbrowser

GRACE_S = 4.0            # after a bye: a reload says hello again within this
VISIBLE_S = 20.0         # heartbeats stopped, page was visible
HIDDEN_S = 150.0         # heartbeats stopped, page was in a background tab
MAX_REOPENS, WINDOW_S = 3, 600.0
MEANT_S = 30.0           # closed again this soon after a reopen: on purpose
FIRST_PAGE_S = 60.0      # a reopen that never shows up is counted, not retried at once


class KeepOpen:
    def __init__(self, url: str, opener=webbrowser.open, clock=time.monotonic):
        if not url.startswith(("http://127.0.0.1:", "http://localhost:", "http://[::1]:")):
            raise ValueError("keep open only opens this machine's dashboard")
        self.url, self.opener, self.clock = url, opener, clock
        self.on = False
        self.pages: dict[str, dict] = {}       # page id -> {"seen": t, "visible": bool}
        self.empty_since: float | None = None  # when the last page said bye (None: by timeout)
        self.reopens: list[float] = []
        self.off_reason = ""
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ from the page
    def set(self, on: bool, reason: str = "") -> dict:
        with self.lock:
            self.on = bool(on)
            self.off_reason = "" if on else reason
            if on:
                self.reopens.clear()
        return self.status()

    def beat(self, page: str, visible: bool) -> dict:
        with self.lock:
            self.pages[page] = {"seen": self.clock(), "visible": bool(visible)}
            self.empty_since = None
            self._seen_since_reopen = True
        return self.status()

    def bye(self, page: str) -> None:
        with self.lock:
            self.pages.pop(page, None)
            if not self._alive():
                self.empty_since = self.clock()

    def status(self) -> dict:
        return {"keep_open": self.on, "off_reason": self.off_reason, "pages": len(self.pages)}

    # ------------------------------------------------------------ the watchdog
    def _alive(self) -> list[str]:
        now = self.clock()
        for pid, p in list(self.pages.items()):
            if now - p["seen"] > (VISIBLE_S if p["visible"] else HIDDEN_S):
                del self.pages[pid]
                if not self.pages and self.empty_since is None:
                    self.empty_since = now - GRACE_S          # timed out: no grace needed
        return list(self.pages)

    def tick(self) -> str | None:
        """One check; returns what it did ('reopened', 'off: ...') or None. Called every second by the thread."""
        with self.lock:
            if not self.on or self._alive() or self.empty_since is None:
                return None
            now = self.clock()
            if now - self.empty_since < GRACE_S:
                return None
            if self.reopens and self.empty_since - self.reopens[-1] < MEANT_S and self._seen_since_reopen:
                self.on, self.off_reason = False, "closed again right after a reopen"
                return "off: " + self.off_reason
            if self.reopens and not self._seen_since_reopen and now - self.reopens[-1] < FIRST_PAGE_S:
                return None                                   # the last reopen has not shown up yet
            self.reopens = [t for t in self.reopens if now - t < WINDOW_S]
            if len(self.reopens) >= MAX_REOPENS:
                self.on, self.off_reason = False, f"reopened {MAX_REOPENS} times in {int(WINDOW_S // 60)} minutes"
                return "off: " + self.off_reason
            self.reopens.append(now)
            self.empty_since = now
            self._seen_since_reopen = False
        try:
            self.opener(self.url + "?reopened=1")
        except Exception:      # no browser: counted as a reopen, so the limit still applies
            pass
        return "reopened"

    _seen_since_reopen = True

    def start(self) -> None:
        def run():
            while not self._stop.wait(1.0):
                self.tick()
        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
