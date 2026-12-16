# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Read-only web dashboard. Off by default; started and stopped through MCP; binds to 127.0.0.1.

Serves only GET. Shows devices (with freshness: live/cached/stale/unavailable/offline-file),
channels, contacts, zones, diffs between devices, and profile compliance. No edit actions.
"""
from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_server: ThreadingHTTPServer | None = None
_thread: threading.Thread | None = None

CSS = """body{font:14px system-ui,sans-serif;margin:24px;color:#1b1b1b;background:#fafafa}
h1{font-size:20px}h2{font-size:16px;margin-top:28px}table{border-collapse:collapse;margin:8px 0;background:#fff}
td,th{border:1px solid #ddd;padding:4px 8px;text-align:left}th{background:#f0f0f0}
.b{display:inline-block;padding:1px 6px;border-radius:8px;font-size:12px}
.live{background:#d9f2dd}.cached{background:#e6eefc}.stale{background:#fff2cc}.unavailable,.not-read{background:#f8d7da}
.offline-file{background:#eee}a{color:#0b5cad}@media(prefers-color-scheme:dark){body{background:#161616;color:#e6e6e6}
table{background:#202020}th{background:#2a2a2a}td,th{border-color:#3a3a3a}.live{background:#1f4d2a}.cached{background:#22385e}
.stale{background:#5a4a12}.unavailable,.not-read{background:#5c1f25}.offline-file{background:#333}a{color:#7fb3ff}}"""


def _table(rows: list[dict], cols: list[str]) -> str:
    if not rows:
        return "<p>none</p>"
    h = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(r.get(c, '')))}</td>" for c in cols) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{body}</table>"


def _mhz(rows):
    return [{**r, "rx_hz": f"{r['rx_hz'] / 1e6:.5f}", "tx_hz": f"{r['tx_hz'] / 1e6:.5f}"} for r in rows]


def _page(svc, path: str, q: dict) -> tuple[int, str, str]:
    if path == "/api/devices":
        return 200, "application/json", json.dumps([d.public() for d in svc.devices.values()])
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Hytera configuration (read-only)</title><style>{CSS}</style></head><body>",
           "<h1>Hytera configuration — read-only</h1><p><a href='/'>devices</a></p>"]
    if path == "/":
        out.append("<h2>Devices</h2>")
        rows = []
        for d in svc.devices.values():
            p = d.public()
            rows.append(p)
        if rows:
            out.append("<table><tr><th>device</th><th>model</th><th>state</th><th>last backup</th><th>error</th></tr>")
            for p in rows:
                did = html.escape(p["id"])
                out.append(f"<tr><td><a href='/device?id={did}'>{did}</a></td><td>{html.escape(str(p['model']))}</td>"
                           f"<td><span class='b {p['freshness']}'>{p['freshness']}</span></td>"
                           f"<td>{html.escape(str(p['last_backup']))}</td><td>{html.escape(str(p['error'] or ''))}</td></tr>")
            out.append("</table>")
            ids = list(svc.codeplugs)
            if len(ids) >= 2:
                out.append("<h2>Compare</h2>" + "".join(
                    f"<p><a href='/diff?a={html.escape(a)}&b={html.escape(b)}'>{html.escape(a)} ↔ {html.escape(b)}</a></p>"
                    for i, a in enumerate(ids) for b in ids[i + 1:]))
        else:
            out.append("<p>No devices known. Use the MCP tool list_devices.</p>")
        profs = svc.list_profiles()
        if profs and svc.codeplugs:
            out.append("<h2>Profile compliance</h2><table><tr><th>profile</th><th>device</th><th>compliant</th><th>differences</th></tr>")
            for pr in profs:
                for did in svc.codeplugs:
                    c = svc.compliance(did, pr)
                    out.append(f"<tr><td>{html.escape(pr)}</td><td>{html.escape(did)}</td><td>{'yes' if c['compliant'] else 'no'}</td>"
                               f"<td>{len(c['missing_or_different'])}</td></tr>")
            out.append("</table>")
    elif path == "/device":
        did = q.get("id", [""])[0]
        try:
            cp = svc.codeplug(did)
        except KeyError as e:
            return 404, "text/html", f"<p>{html.escape(str(e))}</p>"
        d = cp.to_dict()
        p = svc._device(did).public()
        out.append(f"<h2>{html.escape(did)} — {html.escape(d['model'])} <span class='b {p['freshness']}'>{p['freshness']}</span></h2>")
        caps = cp.capabilities()
        g, n = d.get("general", {}), d.get("network", {})
        band = caps.get("band_mhz")
        out.append("<h2>Radio</h2>" + _table([
            {"item": "radio name", "value": g.get("radio_name")}, {"item": "DMR radio ID", "value": g.get("radio_id")},
            {"item": "band", "value": f"{band[0]:g}–{band[1]:g} MHz" if band else "?"},
            {"item": "last CPS programming (unverified)", "value": g.get("last_cps_programming")},
            {"item": "radio IP (unverified)", "value": n.get("radio_ip")}, {"item": "netmask (unverified)", "value": n.get("netmask")},
            *([{"item": "Ethernet (unverified)", "value": f"{n['ethernet']['ip']} gw {n['ethernet']['gateway']}"}] if n.get("ethernet") else []),
        ], ["item", "value"]))
        out.append("<h2>Capacity</h2>" + _table([{"item": k, **(v or {})} for k, v in caps.items() if isinstance(v, dict)], ["item", "in_use", "capacity", "element_size"]))
        def flat(rows):
            return [{**r, **{f"~{k}": v for k, v in r.get("unverified", {}).items()}} for r in rows]
        out.append("<h2>Digital channels</h2>" + _table(flat(_mhz(d["digital_channels"])),
                   ["name", "rx_hz", "tx_hz", "colour_code", "timeslot", "tx_contact", "rx_group", "power", "tot_s",
                    "tx_admit", "rssi_threshold_dbm", "~vox"]))
        out.append("<h2>Analog channels</h2>" + _table(flat(_mhz(d["analog_channels"])),
                   ["name", "rx_hz", "tx_hz", "rx_tone", "tx_tone", "power", "rx_squelch_mode", "monitor_squelch_mode",
                    "carrier_squelch_level", "tot_s", "tx_admit"]))
        out.append("<p><small>Columns starting with ~ are provisional (unverified) readings.</small></p>")
        out.append("<h2>Contacts</h2>" + _table(d["contacts"], ["name", "call_type", "dmr_id"]))
        out.append("<h2>Zones</h2>" + _table([{"name": z["name"], "members": ", ".join(z["members"])} for z in d["zones"]], ["name", "members"]))
        out.append("<h2>RX groups</h2>" + _table([{"name": z["name"], "members": ", ".join(z["members"])} for z in d.get("rx_groups", [])], ["name", "members"]))
        out.append("<h2>Scan lists</h2>" + _table([{"name": z["name"], "members": ", ".join(z["members"])} for z in d["scan_lists"]], ["name", "members"]))
        issues = [i.__dict__ for i in cp.validate()]
        out.append("<h2>Validation</h2>" + _table(issues, ["severity", "where", "message"]))
    elif path == "/diff":
        from hytera_sdk.codeplug import diff
        a, b = q.get("a", [""])[0], q.get("b", [""])[0]
        try:
            rows = diff(svc.codeplug(a), svc.codeplug(b))
        except KeyError as e:
            return 404, "text/html", f"<p>{html.escape(str(e))}</p>"
        out.append(f"<h2>Differences {html.escape(a)} → {html.escape(b)}</h2>" + _table(rows, ["section", "name", "change", "field", "old", "new"]))
    else:
        return 404, "text/html", "<p>not found</p>"
    out.append("</body></html>")
    return 200, "text/html; charset=utf-8", "".join(out)


def _handler(svc):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlparse(self.path)
            try:
                code, ctype, body = _page(svc, u.path, parse_qs(u.query))
            except Exception as e:  # never crash the server
                code, ctype, body = 500, "text/plain", f"error: {e}"
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            self.send_error(405, "read-only dashboard")

        do_PUT = do_DELETE = do_PATCH = do_POST

        def log_message(self, *a):
            pass
    return H


def start(svc, port: int = 8785, host: str = "127.0.0.1") -> dict:
    global _server, _thread
    if _server is not None:
        return status()
    _server = ThreadingHTTPServer((host, port), _handler(svc))
    _thread = threading.Thread(target=_server.serve_forever, daemon=True)
    _thread.start()
    return status()


def status() -> dict:
    if _server is None:
        return {"running": False}
    h, p = _server.server_address[:2]
    return {"running": True, "url": f"http://{h}:{p}/"}


def stop() -> dict:
    global _server, _thread
    if _server is not None:
        _server.shutdown()
        _server.server_close()
        _server = _thread = None
    return {"running": False}
