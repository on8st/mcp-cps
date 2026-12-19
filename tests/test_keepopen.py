# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Keep the dashboard open (decision 0007): the rules, on a fake clock, and over HTTP."""
import json
import urllib.request

import pytest

from hytera_mcp.keepopen import GRACE_S, HIDDEN_S, MEANT_S, VISIBLE_S, KeepOpen


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(on=True):
    c, opened = Clock(), []
    k = KeepOpen("http://127.0.0.1:8785/", opener=opened.append, clock=c)
    k.set(on)
    return k, c, opened


def test_only_this_machine():
    with pytest.raises(ValueError):
        KeepOpen("http://example.org/")


def test_close_reopens_after_the_grace_and_a_reload_does_not():
    k, c, opened = make()
    k.beat("p1", True)
    k.bye("p1")                       # a reload: bye, then the new page says hello
    c.t += 1
    k.beat("p2", True)
    c.t += 10
    assert k.tick() is None and opened == []
    k.bye("p2")                       # closed
    c.t += GRACE_S - 1
    assert k.tick() is None
    c.t += 2
    assert k.tick() == "reopened" and opened == ["http://127.0.0.1:8785/?reopened=1"]


def test_off_does_nothing():
    k, c, opened = make(on=False)
    k.beat("p", True)
    k.bye("p")
    c.t += 60
    assert k.tick() is None and opened == []


def test_heartbeat_timeouts_visible_and_hidden():
    k, c, opened = make()
    k.beat("v", True)
    c.t += VISIBLE_S + 1
    assert k.tick() == "reopened"
    k2, c2, opened2 = make()
    k2.beat("h", False)               # a background tab beats rarely
    c2.t += VISIBLE_S + 1
    assert k2.tick() is None
    c2.t += HIDDEN_S
    assert k2.tick() == "reopened"


def test_closed_again_right_after_a_reopen_means_it():
    k, c, opened = make()
    k.beat("p", True)
    k.bye("p")
    c.t += GRACE_S + 1
    assert k.tick() == "reopened"
    c.t += 2
    k.beat("p2", True)                # the reopened page shows up
    c.t += 5
    k.bye("p2")                       # and is closed again at once
    c.t += GRACE_S + 1
    assert k.tick().startswith("off") and not k.on and len(opened) == 1
    assert "right after" in k.status()["off_reason"]


def test_at_most_three_reopens_then_off():
    k, c, opened = make()
    for i in range(3):
        k.beat(f"p{i}", True)
        c.t += MEANT_S + 5            # each time used for a while, then closed
        k.bye(f"p{i}")
        c.t += GRACE_S + 1
        assert k.tick() == "reopened"
    k.beat("p9", True)
    c.t += MEANT_S + 5
    k.bye("p9")
    c.t += GRACE_S + 1
    assert k.tick().startswith("off") and len(opened) == 3


def test_a_reopen_that_never_shows_is_not_retried_at_once():
    k, c, opened = make()
    k.beat("p", True)
    k.bye("p")
    c.t += GRACE_S + 1
    assert k.tick() == "reopened"
    c.t += 30                          # no page yet (browser slow)
    assert k.tick() is None and len(opened) == 1
    c.t += 40
    assert k.tick() == "reopened" and len(opened) == 2


def _post(url, path, body, token, ctype="application/json", header=True):
    r = urllib.request.Request(url.rstrip("/") + path, data=json.dumps(body).encode(), method="POST")
    r.add_header("Content-Type", ctype)
    if header:
        r.add_header("X-Token", token)
    return json.loads(urllib.request.urlopen(r).read())


def test_http_alive_bye_and_switch(env, tmp_path):  # noqa: F811
    from hytera_mcp import dashboard
    s, _ = env
    s.discover = lambda: []
    (tmp_path / "cfg").mkdir()
    opened = []
    st = dashboard.start(s, 0, config_dir=str(tmp_path / "cfg"), keep_open=True, open_page=True, opener=opened.append)
    try:
        url, tok = st["url"], dashboard._token
        assert opened == [url] and st["keep_open"] is True
        assert _post(url, "/api/alive", {"page": "a", "visible": True}, tok)["keep_open"] is True
        with pytest.raises(urllib.error.HTTPError) as e:       # bye without the token in the body
            _post(url, "/api/bye", {"page": "a"}, "", header=False)
        assert e.value.code == 403
        assert _post(url, "/api/bye", {"page": "a", "token": tok}, "", header=False) == {"ok": True}
        assert dashboard._keep.status()["pages"] == 0
        assert _post(url, "/api/keep_open", {"on": False}, tok)["keep_open"] is False
    finally:
        dashboard.stop()


from tests.test_service_mcp import env  # noqa: E402,F401  (fixture)
