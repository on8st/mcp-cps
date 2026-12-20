# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Web dashboard (decision 0007). Off by default; started and stopped through MCP; binds to this machine only.

It works on the user's private configuration folder (decision 0005): one configuration for every radio with
exceptions per radio, a status per radio, writing by holding one button (bound to the diff on screen), undo,
versions, the check for new radios, repeaters on a map. The page is web/; the logic is webapp.py; this module is
the HTTP part: GET serves the page and /api/..., POST takes JSON for /api/... only, with the per-run token in the
X-Token header, addressed to the dashboard's own host.
"""
from __future__ import annotations

import html
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mcp_cps.configstore import ConfigError, ConfigStore

_server: ThreadingHTTPServer | None = None
_thread: threading.Thread | None = None
_cfg: ConfigStore | None = None
_token: str = ""
_app = None
_keep = None
WEB = Path(__file__).with_name("web")
STATIC = {"/web/app.js": "application/javascript", "/web/app.css": "text/css", "/web/logo.svg": "image/svg+xml"}
MAX_BODY = 8 * 1024 * 1024          # a radio file sent from the Backup tab (base64)


def _api_get(svc, path: str, q: dict):
    def one(k):
        return q.get(k, [""])[0]
    if path == "/api/version":
        return _app.version()
    if path == "/api/state":
        return _app.state()
    if path == "/api/devices":
        return [d.public() for d in svc.devices.values()]
    if path == "/api/radio":
        return _app.radio(one("r"))
    if path == "/api/hierarchy":
        return _app.hierarchy()
    if path == "/api/level":
        return _app.level(one("l"))
    if path == "/api/program":
        return _app.program(one("r"))
    if path == "/api/own":
        return _app.own_channels()
    if path == "/api/lists":
        return _app.repeater_lists()
    if path == "/api/versions":
        return _app.versions(one("r"))
    if path == "/api/job":
        return _app.job(one("id"))
    if path == "/api/fingerprint":
        return _app.fingerprint(one("id"))
    if path == "/api/zones":
        return _app.zones_matrix()
    if path == "/api/scanlists":
        return _app.scan_lists()
    if path == "/api/contacts":
        return _app.contacts_view()
    if path == "/api/differences":
        return _app.differences(one("r"))
    if path == "/api/backup":
        return _app.backup_view()
    if path == "/api/repeaters":
        from mcp_cps.repeaters import api
        modes = tuple(m for m in (one("modes") or "DMR,FM").upper().split(",") if m)
        return api.find(one("near"), float(one("radius") or 30), modes, country=one("country") or None,
                        sources_spec=one("sources") or None)
    raise KeyError(path)


def _api_post(path: str, b: dict):
    a = _app
    if path == "/api/alive":
        return {**_keep.beat(str(b.get("page", ""))[:40], bool(b.get("visible", True))), "job": a.current_job() is not None}
    if path == "/api/keep_open":
        return _keep.set(bool(b.get("on")), "turned off in the page")
    if path == "/api/channel":
        return a.save_channel(b["radio"], b["channel"], b.get("scope", "all"), b.get("old_name"), b.get("file"))
    if path == "/api/channel/delete":
        a.delete_channel(b["name"], b["file"])
        return {"deleted": b["name"]}
    if path == "/api/zone":
        if b.get("template"):
            return a.save_zone_in(b["template"], b["zone"], b.get("old_name"))
        return a.save_zone(b["radio"], b["zone"], b.get("scope", "all"), b.get("old_name"))
    if path == "/api/zone/delete":
        if b.get("template"):
            a.delete_zone_in(b["template"], b["name"])
        else:
            a.delete_zone(b["radio"], b["name"])
        return {"deleted": b["name"]}
    if path == "/api/setting":
        if b.get("level"):
            return a.save_level_setting(b["level"], b["key"], b.get("value"))
        a.save_setting(b["radio"], b["key"], b["value"], b.get("scope", "here"))
        return {"saved": b["key"]}
    if path == "/api/identity":
        return a.save_identity(b["radio"], b.get("radio_name"), b.get("radio_id"))
    if path == "/api/set/delete":
        return a.delete_set(b["template"])
    if path == "/api/set/rename":
        return a.rename_set(b["template"], b["name"])
    if path == "/api/layer":
        return a.set_layer(b["radio"], b["template"], bool(b.get("on")))
    if path == "/api/contact":
        return a.save_contact(b["contact"], b.get("old_name"), b.get("file") or "talkgroups")
    if path == "/api/contact/delete":
        a.delete_contact(b["name"], b["file"])
        return {"deleted": b["name"]}
    if path == "/api/radio/rename":
        return a.rename_radio(b["radio"], b["new"])
    if path == "/api/radio/delete":
        return a.delete_radio(b["radio"])
    if path == "/api/setting/reset":
        a.reset_setting(b["radio"], b["label"])
        return {"reset": b["label"]}
    if path == "/api/undo":
        return a.undo_edit()
    if path == "/api/stage":
        return a.stage(b["radio"])
    if path == "/api/restore":
        return a.stage_restore(b["radio"], b.get("path"))
    if path == "/api/write":
        return a.write(b["radio"], b["write_key"])
    if path == "/api/adopt":
        return a.adopt(b["device_id"], b["name"])
    if path == "/api/fix":
        return a.fix(b["kind"], b)
    if path == "/api/repeaters/add":
        return a.add_repeater(b["repeater"], b.get("zone"), b.get("list") or "repeaters-eigen")
    if path == "/api/zone/on":
        return a.set_zone_on(b["zone"], b["radio"], bool(b["on"]))
    if path == "/api/scanlist":
        return a.save_scan_list(b["template"], b["scan"], b.get("old_name"))
    if path == "/api/scanlist/delete":
        a.delete_scan_list(b["template"], b["name"])
        return {"ok": True}
    if path == "/api/scanlist/on":
        return a.set_scan_on(b["name"], b["radio"], bool(b["on"]))
    if path == "/api/contact/every":
        return a.set_contact_every(b["name"], bool(b["on"]))
    if path == "/api/contact/on":
        return a.set_contact_on(b["name"], b["radio"], bool(b["on"]))
    if path == "/api/keep_radio":
        return a.keep_radio_value(b["radio"], b["key"])
    if path == "/api/config/restore":
        return a.restore_config(b["kind"], b["name"], b["stamp"])
    if path == "/api/radiofile":
        import base64
        return a.load_radio_file(b["name"], base64.b64decode(b["data"], validate=True))
    raise KeyError(path)


def _guard(fn):
    """(code, json) of a call; errors are shown in the page, never crash the server."""
    try:
        return 200, fn()
    except KeyError as e:
        return 400, {"error": f"missing or unknown: {e}"}
    except ConfigError as e:
        return 400, {"error": str(e)}
    except Exception as e:  # a radio error, a busy device
        return 400, {"error": f"{type(e).__name__}: {e}"}


def _index() -> str:
    page = (WEB / "index.html").read_text(encoding="utf-8")
    return page.replace("__TOKEN__", _token).replace("__FOLDER__", html.escape(_cfg.root.name))


def _handler(svc):
    class H(BaseHTTPRequestHandler):
        def _send(self, code: int, ctype: str, body: str):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; img-src 'self' data:")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code: int, obj):
            self._send(code, "application/json", json.dumps(obj, default=str))

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/":
                self._send(200, "text/html; charset=utf-8", _index())
            elif u.path in STATIC:
                self._send(200, STATIC[u.path], (WEB / u.path.rsplit("/", 1)[1]).read_text(encoding="utf-8"))
            elif u.path == "/api/backup/file":
                q = parse_qs(u.query)
                if not secrets.compare_digest(q.get("token", [""])[0], _token):
                    self.send_error(403, "bad token")
                    return
                code, res = _guard(lambda: _app.backup_file(q.get("path", [""])[0]))
                if code != 200:
                    self._json(code, res)
                    return
                name, data = res
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="%s"' % name.replace('"', ""))
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
            elif u.path.startswith("/api/"):
                self._json(*_guard(lambda: _api_get(svc, u.path, parse_qs(u.query))))
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            h, p = self.server.server_address[:2]
            if self.headers.get("Host") not in (f"{h}:{p}", f"localhost:{p}"):
                self.send_error(403, "wrong host")
                return
            path = urlparse(self.path).path
            if not path.startswith("/api/"):
                self.send_error(404, "not found")
                return
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                self.send_error(415, "json only")
                return
            if path == "/api/bye":          # sent by navigator.sendBeacon on close: no headers, the token is in the body
                n = min(int(self.headers.get("Content-Length") or 0), 1024)
                try:
                    b = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                except ValueError:
                    b = {}
                if not secrets.compare_digest(str(b.get("token", "")), _token):
                    self.send_error(403, "bad token")
                    return
                _keep.bye(str(b.get("page", ""))[:40])
                self._json(200, {"ok": True})
                return
            if not secrets.compare_digest(self.headers.get("X-Token") or "", _token):
                self.send_error(403, "bad token")
                return
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                self.send_error(413, "too large")
                return
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except ValueError:
                self._json(400, {"error": "not JSON"})
                return
            self._json(*_guard(lambda: _api_post(path, body)))

        def do_PUT(self):
            self.send_error(405, "use the page")

        do_DELETE = do_PATCH = do_PUT

        def log_message(self, *a):
            pass
    return H


def start(svc, port: int = 8785, host: str = "127.0.0.1", config_dir: str | None = None, open_page: bool = False,
          keep_open: bool = False, opener=None) -> dict:
    """config_dir: the user's private configuration folder (make one with `mcp-cps init-config DIR`).
    open_page: open it in the default browser; keep_open: open it again when it is closed by accident (keepopen.py)."""
    global _server, _thread, _cfg, _token, _app, _keep
    if _server is not None:
        return status()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("the dashboard binds to this machine only")
    if not config_dir:
        raise ConfigError("give your configuration folder (config_dir); make one with: mcp-cps init-config DIR")
    from hytera_mcp.webapp import App
    from mcp_cps.radios import Radios
    if not isinstance(svc, Radios):
        svc = Radios(svc)                  # the Hytera service plus the serial cable (decision 0009)
    _cfg = ConfigStore(config_dir)
    _app = App(svc, _cfg)
    _token = secrets.token_urlsafe(24)
    _server = ThreadingHTTPServer((host, port), _handler(svc))
    _thread = threading.Thread(target=_server.serve_forever, daemon=True)
    _thread.start()
    from hytera_mcp.keepopen import KeepOpen
    url = status()["url"]
    _keep = KeepOpen(url, **({"opener": opener} if opener else {}))
    _keep.set(keep_open)
    _keep.start()
    if open_page:
        _keep.opener(url)
    return status()


def status() -> dict:
    if _server is None:
        return {"running": False}
    h, p = _server.server_address[:2]
    return {"running": True, "url": f"http://{h}:{p}/", "folder": str(_cfg.root),
            **({"keep_open": _keep.on} if _keep is not None else {})}


def stop() -> dict:
    global _server, _thread, _cfg, _token, _app, _keep
    if _keep is not None:
        _keep.stop()
        _keep = None
    if _server is not None:
        _server.shutdown()
        _server.server_close()
        _server = _thread = None
    _cfg, _token, _app = None, "", None
    return {"running": False}
