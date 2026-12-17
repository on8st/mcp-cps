# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Web dashboard. Off by default; started and stopped through MCP; binds to 127.0.0.1.

Without a configuration folder it is read-only: it serves only GET and shows devices (with freshness:
live/cached/stale/unavailable/offline-file), channels, contacts, zones, diffs and profile compliance.

With a configuration folder (decision 0006) it also edits the user's private files: the channel database
(channels/, contacts/), and binds each connected radio to its devices/ file by fingerprint. It can read a
radio (a backup). It never writes to a radio: staging, approval and commit stay in the MCP chain.
Every POST must carry the per-run token from the page and come to the dashboard's own host.
"""
from __future__ import annotations

import html
import json
import secrets

import yaml
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from mcp_dmr.configstore import ConfigError, ConfigStore

_server: ThreadingHTTPServer | None = None
_thread: threading.Thread | None = None
_cfg: ConfigStore | None = None
_token: str = ""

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


EDIT_CSS = """form.i{display:inline;margin:0}input,select,button{font:inherit;padding:3px 6px;margin:2px}
.msg{padding:6px 10px;border-radius:6px;background:#d9f2dd}.err{padding:6px 10px;border-radius:6px;background:#f8d7da}
fieldset{border:1px solid #ccc;border-radius:6px;margin:10px 0;padding:8px 12px}nav a{margin-right:14px}"""


def _e(v) -> str:
    return html.escape(str(v if v is not None else ""))


def _form(action: str, fields: dict, button: str, inline: bool = True) -> str:
    hidden = "".join(f"<input type='hidden' name='{_e(k)}' value='{_e(v)}'>" for k, v in {**fields, "token": _token}.items())
    return f"<form class='{'i' if inline else ''}' method='post' action='{_e(action)}'>{hidden}<button>{_e(button)}</button></form>"


def _devices_html(svc) -> list[str]:
    out = []
    rows = [d.public() for d in svc.devices.values()]
    if not rows:
        return ["<p>No devices known. Use the MCP tool list_devices.</p>"]
    cols = "<th>device</th><th>model</th><th>state</th><th>last backup</th><th>error</th>"
    if _cfg is not None:
        cols += "<th>radio file</th><th>actions</th>"
    out.append(f"<table><tr>{cols}</tr>")
    files = _cfg.files("devices") if _cfg is not None else []
    for p in rows:
        did = _e(p["id"])
        tr = (f"<tr><td><a href='/device?id={did}'>{did}</a></td><td>{_e(p['model'])}</td>"
              f"<td><span class='b {p['freshness']}'>{p['freshness']}</span></td>"
              f"<td>{_e(p['last_backup'])}</td><td>{_e(p['error'] or '')}</td>")
        if _cfg is not None:
            bound = _cfg.device_for(p.get("radio_id"))
            if bound:
                cell = f"<b>{_e(bound)}</b>"
            elif not p.get("radio_id"):
                cell = "<i>read it first</i>"
            else:
                opts = "".join(f"<option>{_e(f)}</option>" for f in files)
                cell = (f"<form class='i' method='post' action='/device/bind'><input type='hidden' name='token' value='{_token}'>"
                        f"<input type='hidden' name='id' value='{did}'>new radio: <select name='file'>{opts}</select>"
                        f"<input name='new' placeholder='or a new file name' size='14'><button>bind</button></form>")
            tr += f"<td>{cell}</td><td>{_form('/device/read', {'id': p['id']}, 'read (backup)')}</td>"
        out.append(tr + "</tr>")
    out.append("</table>")
    return out


def _config_html(q: dict) -> list[str]:
    out = []
    chans, cons = _cfg.channels(), _cfg.contacts()
    edit = q.get("edit", [""])[0]
    cur = {}
    if edit.startswith("ch:"):
        f, n = edit[3:].split(":", 1)
        cur = next((c for c in chans if c["file"] == f and c["name"] == n), {})
    fq, ftag, fmode, ffile = (q.get(k, [""])[0] for k in ("q", "tag", "mode", "file"))
    shown = [c for c in chans if (not fq or fq.lower() in c["name"].lower()) and (not ftag or ftag in (c.get("tags") or []))
             and (not fmode or c.get("mode") == fmode) and (not ffile or c["file"] == ffile)]
    tags = sorted({t for c in chans for t in c.get("tags") or []})
    sel = lambda opts, cur: "<option value=''>all</option>" + "".join(
        f"<option{' selected' if o == cur else ''}>{_e(o)}</option>" for o in opts)
    out.append(f"<h2>Channels ({len(shown)} of {len(chans)})</h2>"
               f"<form method='get' action='/config'>name <input name='q' value='{_e(fq)}' size='12'> "
               f"tag <select name='tag'>{sel(tags, ftag)}</select> mode <select name='mode'>{sel(['dmr', 'fm'], fmode)}</select> "
               f"file <select name='file'>{sel(_cfg.files('channels'), ffile)}</select> <button>filter</button></form>")
    out.append("<table><tr><th>file</th><th>name</th><th>mode</th><th>rx MHz</th><th>tx MHz</th><th>cc</th><th>ts</th>"
               "<th>tx contact</th><th>tones</th><th>tags</th><th></th></tr>")
    for c in shown:
        key = quote(f"ch:{c['file']}:{c['name']}")
        mark = " <span class='b cached' title='your change: kept on the next import'>edited</span>" if c.get("edited") else ""
        out.append(f"<tr><td>{_e(c['file'])}</td><td>{_e(c['name'])}{mark}</td><td>{_e(c.get('mode'))}</td>"
                   f"<td>{c.get('rx_hz', 0) / 1e6:.5f}</td><td>{c.get('tx_hz', 0) / 1e6:.5f}</td>"
                   f"<td>{_e(c.get('colour_code', ''))}</td><td>{_e(c.get('timeslot', ''))}</td><td>{_e(c.get('tx_contact', ''))}</td>"
                   f"<td>{_e(c.get('rx_tone', ''))} {_e(c.get('tx_tone', ''))}</td><td>{_e(', '.join(c.get('tags') or []))}</td>"
                   f"<td><a href='/config?edit={key}#chform'>edit</a> "
                   f"{_form('/config/channel/delete', {'file': c['file'], 'name': c['name']}, 'delete')}</td></tr>")
    out.append("</table>")
    files = _cfg.files("channels") or ["simplex"]
    fopts = "".join(f"<option{' selected' if f == cur.get('file') else ''}>{_e(f)}</option>" for f in files)
    copts = "<option></option>" + "".join(
        f"<option{' selected' if c['name'] == cur.get('tx_contact') else ''}>{_e(c['name'])}</option>" for c in cons)
    mhz = lambda k: f"{cur[k] / 1e6:.5f}" if k in cur else ""
    out.append(f"<fieldset id='chform'><legend>{'change' if cur else 'add'} channel</legend>"
               f"<form method='post' action='/config/channel'><input type='hidden' name='token' value='{_token}'>"
               f"<input type='hidden' name='old_name' value='{_e(cur.get('name', ''))}'>"
               f"file <select name='file'>{fopts}</select> or new <input name='new_file' size='10'><br>"
               f"name <input name='name' maxlength='16' value='{_e(cur.get('name', ''))}' required> "
               f"mode <select name='mode'><option{' selected' if cur.get('mode') == 'dmr' else ''}>dmr</option>"
               f"<option{' selected' if cur.get('mode') == 'fm' else ''}>fm</option></select> "
               f"rx MHz <input name='rx_mhz' size='10' value='{mhz('rx_hz')}' required> "
               f"tx MHz <input name='tx_mhz' size='10' value='{mhz('tx_hz')}' required><br>"
               f"colour code <input name='colour_code' size='3' value='{_e(cur.get('colour_code', 1))}'> "
               f"timeslot <input name='timeslot' size='2' value='{_e(cur.get('timeslot', 1))}'> "
               f"tx contact <select name='tx_contact'>{copts}</select> "
               f"rx tone <input name='rx_tone' size='6' value='{_e(cur.get('rx_tone', ''))}'> "
               f"tx tone <input name='tx_tone' size='6' value='{_e(cur.get('tx_tone', ''))}'> "
               f"tags <input name='tags' size='18' value='{_e(', '.join(cur.get('tags') or []))}'> "
               f"<button>save</button></form></fieldset>")
    out.append(f"<h2>Contacts ({len(cons)})</h2>")
    out.append("<table><tr><th>file</th><th>name</th><th>call type</th><th>DMR ID</th><th></th></tr>")
    for c in cons:
        out.append(f"<tr><td>{_e(c['file'])}</td><td>{_e(c['name'])}</td><td>{_e(c.get('call_type'))}</td>"
                   f"<td>{_e(c.get('dmr_id'))}</td><td>{_form('/config/contact/delete', {'file': c['file'], 'name': c['name']}, 'delete')}</td></tr>")
    out.append("</table>")
    cfiles = "".join(f"<option>{_e(f)}</option>" for f in (_cfg.files("contacts") or ["talkgroups"]))
    out.append(f"<fieldset><legend>add or change contact (same name = change)</legend>"
               f"<form method='post' action='/config/contact'><input type='hidden' name='token' value='{_token}'>"
               f"file <select name='file'>{cfiles}</select> or new <input name='new_file' size='10'> "
               f"name <input name='name' maxlength='16' required> call type <select name='call_type'>"
               f"<option>group</option><option>private</option><option>all-call</option></select> "
               f"DMR ID <input name='dmr_id' size='9' required> <button>save</button></form></fieldset>")
    for t in _cfg.templates():                     # read-only until step 2 (template editor)
        out.append(f"<h2>Template {_e(t['file'])}: {len(t.get('zones') or [])} zones, "
                   f"{len(t.get('scan_lists') or [])} scan lists</h2>")
        if t.get("comment"):
            out.append(f"<p><small>{_e(t['comment'])}</small></p>")
        out.append(_table([{"zone": z["name"], "channels": len(z.get("members") or []),
                            "members": ", ".join(z.get("members") or [])} for z in t.get("zones") or []],
                          ["zone", "channels", "members"]))
        if t.get("scan_lists"):
            out.append(_table([{"scan list": s["name"], "channels": len(s.get("members") or [])}
                               for s in t["scan_lists"]], ["scan list", "channels"]))
    undo = [(k, f) for k in ("channels", "contacts", "templates") for f in _cfg.files(k)]
    if undo:
        out.append("<h2>Undo</h2><p>" + " ".join(_form("/config/undo", {"kind": k, "file": f}, f"undo last change to {k}/{f}")
                                                for k, f in undo) + "</p>")
    return out


TEMPLATE_KEYS = {"extends", "comment", "channels", "contacts", "zones", "scan_lists", "own_scan_list", "settings"}
DEVICE_KEYS = {"model", "radio_name", "radio_id", "templates", "profiles", "settings", "fingerprint", "comment"}
MODELS = ("HP785", "HM785")


def _badge(level: int) -> str:
    """Evidence level of a setting on one model (CONTRIBUTING.md): only 3-4 are written."""
    cls, txt = {4: ("live", "4 radio"), 3: ("live", "3 CPS"), 2: ("stale", "2 decoded"),
                1: ("unavailable", "1 seen")}.get(level, ("offline-file", "-"))
    return f"<span class='b {cls}'>{txt}</span>"


def _settings_rows(settings: dict, own: set | None = None) -> str:
    from mcp_dmr import build as B
    rows = []
    for key, value in (settings or {}).items():
        lv = B.setting_levels(key)
        style = "" if own is None or key in own else " style='opacity:.55'"
        rows.append(f"<tr{style}><td>{_e(B.setting_label(key))}</td><td><code>{_e(key)}</code></td><td>{_e(value)}</td>"
                    + "".join(f"<td>{_badge(lv[m])}</td>" for m in MODELS) + "</tr>")
    if not rows:
        return "<p>no settings</p>"
    return ("<table><tr><th>setting</th><th>key</th><th>value</th>" + "".join(f"<th>{m}</th>" for m in MODELS)
            + "</tr>" + "".join(rows) + "</table>")


def _catalogue_html(sq: str) -> str:
    """Search the settings catalogue; shows the key to put in a template and the level per model."""
    from hytera_sdk import settings as S
    form = (f"<form method='get'><input type='hidden' name='t' value=''>find a setting <input name='sq' value='{_e(sq)}' "
            f"size='20' placeholder='e.g. VOX, TOT, Language'> <button>search</button></form>")
    if not sq:
        return form
    seen, rows = set(), []
    for f in S.fields("HP785") + S.fields("HM785"):
        if f.key in seen or sq.lower() not in (f.label + " " + f.page).lower():
            continue
        seen.add(f.key)
        from mcp_dmr import build as B
        lv = B.setting_levels(f.key)
        vals = ", ".join(f.table) if f.table else ("on/off" if f.encoding == "bit" else f.encoding)
        vals = "on/off" if f.encoding == "bit" else vals
        rows.append(f"<tr><td>{_e(f.page)} / {_e(f.label)}</td><td><code>{_e(B.cps_name(f))}</code></td><td>{_e(vals)[:80]}</td>"
                    + "".join(f"<td>{_badge(lv[m])}</td>" for m in MODELS) + "</tr>")
        if len(rows) >= 60:
            break
    return form + ("<table><tr><th>setting</th><th>name for the template</th><th>values</th>"
                   + "".join(f"<th>{m}</th>" for m in MODELS) + "</tr>" + "".join(rows) + "</table>" if rows else "<p>nothing found</p>")


def _templates_html(q: dict) -> list[str]:
    from mcp_dmr import build as B
    out = ["<h2>Templates</h2><p>What goes on a radio, without naming a radio: channel selection (by tag, file, name or "
           "mode), zones, scan lists, each channel's own scan list, and settings. <code>extends</code> inherits from "
           "another template; <code>base</code> applies to every radio.</p>"]
    names = _cfg.files("templates")
    t = q.get("t", [""])[0] or (names[0] if names else "")
    out.append("<p>" + " ".join(f"<a href='/templates?t={quote(n)}'>{'<b>' + _e(n) + '</b>' if n == t else _e(n)}</a>"
                                for n in names) + "</p>")
    out.append(f"<form method='post' action='/templates/new'><input type='hidden' name='token' value='{_token}'>"
               f"new template <input name='name' size='14' required> extends <select name='extends'><option></option>"
               + "".join(f"<option>{_e(n)}</option>" for n in names) + "</select> <button>create</button></form>")
    if t and t in names:
        raw = (_cfg.root / "templates" / f"{t}.yaml").read_text(encoding="utf-8")
        try:
            res = B.resolve(_cfg, t)
            chans = B.select_channels(_cfg, res)
            prev = (f"<p>With inheritance: <b>{len(chans)}</b> channels selected "
                    f"({sum(1 for c in chans if c['mode'] == 'dmr')} DMR, {sum(1 for c in chans if c['mode'] == 'fm')} FM), "
                    f"{len(res.get('zones') or [])} zones, {len(res.get('scan_lists') or [])} scan lists, "
                    f"{len(res.get('settings') or {})} settings.</p>")
            own = set(_cfg.load("templates", t).get("settings") or {})
            prev += "<h3>Settings (grey = inherited)</h3>" + _settings_rows(res.get("settings") or {}, own)
            prev += "<h3>Zones</h3>" + _table([{"zone": z["name"], "spec": z.get("members") if isinstance(z.get("members"), dict)
                                                else f"{len(z.get('members') or [])} channels"} for z in res.get("zones") or []],
                                              ["zone", "spec"])
        except Exception as e:
            prev = f"<p class='err'>{_e(e)}</p>"
        out.append(f"<h2>{_e(t)}</h2><div style='display:flex;gap:18px;flex-wrap:wrap'><div style='flex:1 1 420px'>"
                   f"<form method='post' action='/templates/save'><input type='hidden' name='token' value='{_token}'>"
                   f"<input type='hidden' name='name' value='{_e(t)}'>"
                   f"<textarea name='yaml' rows='28' style='width:100%;font:13px ui-monospace,monospace'>{_e(raw)}</textarea>"
                   f"<br><button>save</button></form>{_form('/config/undo', {'kind': 'templates', 'file': t}, 'undo last change')}"
                   f"</div><div style='flex:1 1 420px'>{prev}</div></div>")
    out.append("<h2>Settings catalogue</h2>" + _catalogue_html(q.get("sq", [""])[0]))
    out.append("<p><small>Levels: 3 = proven by the CPS, 4 = proven on the radio: only these are written. "
               "2 = decoded but not proven: kept in the template, left out of that model's build.</small></p>")
    return out


def _bound(svc, file: str):
    """(device_id, codeplug) of a connected, read radio bound to devices/<file>.yaml, or (None, None)."""
    for d in svc.devices.values():
        if d.radio_id and _cfg.device_for(d.radio_id) == file:
            try:
                return d.id, svc.codeplug(d.id)
            except Exception:
                return d.id, None
    return None, None


def _radios_html(svc, q: dict) -> list[str]:
    out = ["<h2>Radios (devices/)</h2><p>One file per physical radio: model, its name and DMR ID, which templates, "
           "and its own setting overrides. The fingerprint links the file to the radio itself.</p>"]
    tpls = _cfg.files("templates")
    for d in _cfg.devices():
        f = d["file"]
        did, cp = _bound(svc, f)
        state = f"connected as {_e(did)}" + ("" if cp is not None else " (not read)") if did else "not connected"
        chk = "".join(f"<label><input type='checkbox' name='templates' value='{_e(t)}'"
                      f"{' checked' if t in (d.get('templates') or d.get('profiles') or []) else ''}> {_e(t)}</label> "
                      for t in tpls)
        mopts = "".join(f"<option{' selected' if m == d.get('model') else ''}>{m}</option>" for m in MODELS)
        sets = yaml_dump(d.get("settings") or {})
        out.append(f"<fieldset><legend><b>{_e(f)}</b> — {_e(d.get('model', '?'))}, fingerprint "
                   f"{_e((d.get('fingerprint') or 'none')[:12])}, {state}</legend>"
                   f"<form method='post' action='/radios/save'><input type='hidden' name='token' value='{_token}'>"
                   f"<input type='hidden' name='file' value='{_e(f)}'>model <select name='model'>{mopts}</select> "
                   f"radio name <input name='radio_name' value='{_e(d.get('radio_name', ''))}' size='14'> "
                   f"DMR ID <input name='radio_id' value='{_e(d.get('radio_id', ''))}' size='9'><br>templates: {chk}<br>"
                   f"own setting overrides (key: value)<br><textarea name='settings' rows='3' cols='60'>{_e(sets)}</textarea>"
                   f"<br><button>save</button></form> <a href='/build?device={quote(f)}'>build this radio</a> "
                   f"{_form('/config/undo', {'kind': 'devices', 'file': f}, 'undo')}</fieldset>")
    out.append(f"<form method='post' action='/radios/new'><input type='hidden' name='token' value='{_token}'>"
               f"new radio file <input name='file' size='14' required> model <select name='model'>"
               + "".join(f"<option>{m}</option>" for m in MODELS) + "</select> <button>create</button></form>")
    return out


def yaml_dump(d) -> str:
    import yaml
    return yaml.safe_dump(d, sort_keys=False, allow_unicode=True) if d else ""


def _build_html(svc, q: dict) -> list[str]:
    from mcp_dmr import build as B
    dev = q.get("device", [""])[0]
    files = _cfg.files("devices")
    out = ["<h2>Build</h2><p>" + " ".join(f"<a href='/build?device={quote(f)}'>{'<b>' + _e(f) + '</b>' if f == dev else _e(f)}</a>"
                                          for f in files) + "</p>"]
    if not dev:
        return out + ["<p>Choose a radio.</p>"]
    did, cp = _bound(svc, dev)
    try:
        plan, rep = B.build(_cfg, dev, cp.capabilities() if cp is not None else None)
    except Exception as e:
        return out + [f"<p class='err'>{_e(e)}</p>"]
    c = rep["counts"]
    out.append(f"<p><b>{_e(dev)}</b> ({_e(rep['model'])}): {c['digital_channels']} DMR + {c['analog_channels']} FM channels, "
               f"{c['contacts']} contacts, {c['zones']} zones, {c['scan_lists']} scan lists, {c['settings']} settings.</p>")
    if not rep["checked"]:
        out.append("<p class='err'>Band and capacities not checked: connect this radio, read it, and bind it (devices page).</p>")
    if rep["left_out"]:
        out.append(f"<h3>Left out ({len(rep['left_out'])})</h3>" + _table(rep["left_out"], ["what", "name", "why"]))
    out.append("<h3>Settings</h3>" + _table([{**s, "level": s["level"]} for s in rep["settings"]], ["label", "key", "value", "level"]))
    if did and cp is not None:
        try:
            ch = svc.build_changes(did, plan)
            out.append(f"<h3>Diff against {_e(did)} ({len(ch)} changes)</h3>" + _table(
                [{"op": x["op"], "section": x["section"], "name": x.get("name") or (x.get("fields") or {}).get("name") or x.get("key", ""),
                  "values": json.dumps(x.get("fields") or x.get("value"), ensure_ascii=False)[:120]} for x in ch],
                ["op", "section", "name", "values"]))
        except Exception as e:
            out.append(f"<p class='err'>diff: {_e(e)}</p>")
    out.append(_form("/build/write", {"device": dev}, "ready for approval: write the plan file", inline=False))
    return out


_runs: dict = {}            # token -> {"device": file, "phrase": confirm phrase once approved, "result": commit result}


def _program_html(svc, q: dict) -> list[str]:
    """Program a radio (owner, 2026-12-17): build -> stage (diff) -> the owner approves the diff -> the owner types the
    confirm phrase -> the service writes (fresh backup, unchanged check, write, read back, compare)."""
    files = _cfg.files("devices")
    dev = q.get("device", [""])[0]
    tok = q.get("token", [""])[0]
    out = ["<h2>Program</h2><p>Writes a radio. Every write: a fresh backup first, a check that the radio did not change "
           "since the diff, then the write, then a read-back that must match. You approve the diff, then type the "
           "confirm phrase.</p><p>" + " ".join(f"<a href='/program?device={quote(f)}'>{'<b>' + _e(f) + '</b>' if f == dev else _e(f)}</a>"
                                               for f in files) + "</p>"]
    if not dev:
        return out + ["<p>Choose a radio.</p>"]
    did, cp = _bound(svc, dev)
    if not did:
        return out + ["<p class='err'>This radio is not connected or not bound: connect it, read it and bind it on the devices page.</p>"]
    if cp is None:
        return out + [f"<p class='err'>{_e(did)} is connected but not read yet.</p>" + _form('/device/read', {'id': did}, 'read (backup)')]
    run = _runs.get(tok)
    if not tok or run is None or tok not in svc.staged and not run.get("result"):
        out.append(f"<p><b>{_e(dev)}</b> is connected as {_e(did)} ({_e(cp.model)}).</p>")
        out.append(_form("/program/stage", {"device": dev}, "1. build and show the diff", inline=False))
        bks = svc.backups(did)[-8:]
        if bks:
            out.append("<h3>Or put a backup back (verbatim, same radio only)</h3><table><tr><th>backup</th><th></th></tr>")
            for b in reversed(bks):
                out.append(f"<tr><td>{_e(Path(b['path']).name)}</td><td>{_form('/program/restore', {'device': dev, 'path': b['path']}, 'stage this backup')}</td></tr>")
            out.append("</table>")
        return out
    if run.get("result"):
        r = run["result"]
        out.append(f"<p class='{'msg' if r.get('ok') else 'err'}'>{'Written and verified.' if r.get('ok') else 'NOT completed.'}</p>")
        out.append(_table([{"step": s.get("step"), "ok": s.get("ok"), "detail": json.dumps({k: v for k, v in s.items() if k not in ('step', 'ok')}, ensure_ascii=False)[:200]}
                           for s in r.get("steps", [])], ["step", "ok", "detail"]))
        return out + [f"<p><a href='/program?device={quote(dev)}'>back</a></p>"]
    pv = svc.preview(tok)
    out.append(f"<h3>Diff for {_e(did)} ({len(pv['diff'])} changes)</h3>")
    out.append(_table(pv["diff"], ["section", "name", "change", "field", "old", "new"]))
    if pv["issues"]:
        out.append("<h3>Issues</h3>" + _table(pv["issues"], ["severity", "where", "message"]))
    if not pv["writable"]:
        return out + ["<p class='err'>This change has validation errors and cannot be written.</p>"]
    if not pv["diff"]:
        return out + ["<p class='msg'>Nothing to write: the radio already matches.</p>"]
    if not run.get("phrase"):
        out.append(f"<form method='post' action='/program/approve'><input type='hidden' name='token' value='{_token}'>"
                   f"<input type='hidden' name='run' value='{_e(tok)}'><input type='hidden' name='device' value='{_e(dev)}'>"
                   f"<label><input type='checkbox' name='read' value='yes' required> I have read this diff and want it on "
                   f"this radio</label><br>type the radio's file name to approve: <input name='confirm_name' required size='14'> "
                   f"<button>2. approve</button></form>")
    else:
        out.append(f"<form method='post' action='/program/commit'><input type='hidden' name='token' value='{_token}'>"
                   f"<input type='hidden' name='run' value='{_e(tok)}'><input type='hidden' name='device' value='{_e(dev)}'>"
                   f"<p>Approved. To write, type: <code>{_e(run['phrase'])}</code></p>"
                   f"<input name='phrase' size='40' required autocomplete='off'> <button>3. write to the radio</button>"
                   f"<p><small>Do not disconnect the radio until the result shows. A write takes about a minute.</small></p></form>")
    return out


def _page(svc, path: str, q: dict) -> tuple[int, str, str]:
    if path == "/api/devices":
        return 200, "application/json", json.dumps([d.public() for d in svc.devices.values()])
    mode = "read-only" if _cfg is None else f"editing {_cfg.root.name}"
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>mcp-dmr ({mode})</title>"
           f"<style>{CSS}{EDIT_CSS}</style></head><body>",
           f"<h1>mcp-dmr — {_e(mode)}</h1><nav><a href='/'>devices</a>"
           + ("<a href='/config'>channel database</a><a href='/templates'>templates</a><a href='/radios'>radios</a>"
              "<a href='/build'>build</a><a href='/program'>program</a>" if _cfg is not None else "") + "</nav>"]
    if q.get("msg"):
        out.append(f"<p class='msg'>{_e(q['msg'][0])}</p>")
    if q.get("err"):
        out.append(f"<p class='err'>{_e(q['err'][0])}</p>")
    if path in ("/config", "/templates", "/radios", "/build", "/program") and _cfg is None:
        return 404, "text/html", "<p>no configuration folder: start the dashboard with config_dir</p>"
    if path == "/config":
        out += _config_html(q)
    elif path == "/templates":
        out += _templates_html(q)
    elif path == "/radios":
        out += _radios_html(svc, q)
    elif path == "/build":
        out += _build_html(svc, q)
    elif path == "/program":
        out += _program_html(svc, q)
    elif path == "/":
        out.append("<h2>Devices</h2>")
        out += _devices_html(svc)
        rows = list(svc.devices.values())
        if rows:
            ids = list(svc.codeplugs)
            if len(ids) >= 2:
                out.append("<h2>Compare</h2>" + "".join(
                    f"<p><a href='/diff?a={html.escape(a)}&b={html.escape(b)}'>{html.escape(a)} ↔ {html.escape(b)}</a></p>"
                    for i, a in enumerate(ids) for b in ids[i + 1:]))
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


def _mhz_to_hz(v: str) -> int:
    try:
        return round(float(v.replace(",", ".")) * 1_000_000)
    except ValueError:
        raise ConfigError(f"{v!r} is not a frequency in MHz") from None


def _act(svc, path: str, f: dict) -> tuple[str, str, str]:
    """One form action. Returns (page to go back to, message, error). Never writes to a radio."""
    try:
        if path == "/config/channel":
            file = f.get("new_file") or f.get("file") or "simplex"
            ch = {"name": f.get("name"), "mode": f.get("mode"), "rx_hz": _mhz_to_hz(f.get("rx_mhz", "")),
                  "tx_hz": _mhz_to_hz(f.get("tx_mhz", "")), "colour_code": f.get("colour_code") or 1,
                  "timeslot": f.get("timeslot") or 1, "tx_contact": f.get("tx_contact") or None,
                  "rx_tone": f.get("rx_tone"), "tx_tone": f.get("tx_tone"), "tags": f.get("tags", "")}
            c = _cfg.upsert_channel(file, ch, f.get("old_name") or None)
            return "/config", f"saved channel {c['name']} in channels/{file}.yaml", ""
        if path == "/config/channel/delete":
            _cfg.delete_channel(f["file"], f["name"])
            return "/config", f"deleted channel {f['name']}", ""
        if path == "/config/contact":
            file = f.get("new_file") or f.get("file") or "talkgroups"
            c = _cfg.upsert_contact(file, {"name": f.get("name"), "call_type": f.get("call_type"),
                                           "dmr_id": f.get("dmr_id")}, f.get("name"))
            return "/config", f"saved contact {c['name']} in contacts/{file}.yaml", ""
        if path == "/config/contact/delete":
            _cfg.delete_contact(f["file"], f["name"])
            return "/config", f"deleted contact {f['name']}", ""
        if path == "/config/undo":
            ok = _cfg.undo(f["kind"], f["file"])
            return "/config", (f"undid the last change to {f['kind']}/{f['file']}" if ok else ""), ("" if ok else "nothing to undo")
        if path == "/templates/new":
            name = f.get("name", "")
            if name in _cfg.files("templates"):
                raise ConfigError(f"template {name!r} exists")
            body = {"extends": f["extends"]} if f.get("extends") else {}
            body.update({"channels": {"include": []}, "zones": [], "scan_lists": [], "settings": {}})
            _cfg.save("templates", name, body)
            return f"/templates?t={quote(name)}", f"created template {name}", ""
        if path == "/templates/save":
            name = f["name"]
            data = yaml.safe_load(f.get("yaml") or "") or {}
            if not isinstance(data, dict):
                raise ConfigError("a template is a mapping (key: value)")
            bad = set(data) - TEMPLATE_KEYS
            if bad:
                raise ConfigError(f"unknown keys {sorted(bad)}; allowed: {sorted(TEMPLATE_KEYS)}")
            from mcp_dmr import build as B
            _cfg.save("templates", name, data)
            try:
                B.resolve(_cfg, name)
            except ConfigError as e:
                _cfg.undo("templates", name)
                raise ConfigError(f"not saved: {e}") from None
            return f"/templates?t={quote(name)}", f"saved template {name}", ""
        if path == "/radios/new":
            file = f.get("file", "")
            if file in _cfg.files("devices"):
                raise ConfigError(f"devices/{file}.yaml exists")
            _cfg.save("devices", file, {"model": f.get("model") or "HP785", "templates": []})
            return "/radios", f"created devices/{file}.yaml", ""
        if path == "/radios/save":
            file = f["file"]
            d = _cfg.load("devices", file)
            if f.get("model") in MODELS:
                d["model"] = f["model"]
            for k in ("radio_name", "radio_id"):
                v = (f.get(k) or "").strip()
                if v:
                    if k == "radio_id" and not (v.isdigit() and 1 <= int(v) <= 16_776_415):
                        raise ConfigError("DMR ID must be a number from 1 to 16776415")
                    d[k] = int(v) if k == "radio_id" else v
                else:
                    d.pop(k, None)
            d["templates"] = [t for t in f.get("templates_list", "").split("\n") if t]
            d.pop("profiles", None)
            sets = yaml.safe_load(f.get("settings") or "") or {}
            if not isinstance(sets, dict):
                raise ConfigError("setting overrides: one 'key: value' per line")
            d["settings"] = sets
            _cfg.save("devices", file, d)
            return "/radios", f"saved devices/{file}.yaml", ""
        if path == "/build/write":
            from mcp_dmr import build as B
            dev = f["device"]
            did, cp = _bound(svc, dev)
            plan, rep = B.build(_cfg, dev, cp.capabilities() if cp is not None else None)
            p, _r = B.write(_cfg, dev, plan, rep)
            nxt = f"stage_build {did} {p}" if did else f"connect and bind the radio, then: stage_build <device_id> {p}"
            return f"/build?device={quote(dev)}", f"plan written: {p}. In your MCP client: {nxt}", ""
        if path == "/program/stage":
            from mcp_dmr import build as B
            dev = f["device"]
            did, cp = _bound(svc, dev)
            if not did or cp is None:
                raise ConfigError("connect, read and bind this radio first")
            plan, rep = B.build(_cfg, dev, cp.capabilities())
            p, _r = B.write(_cfg, dev, plan, rep)
            res = svc.stage_build(did, str(p))
            _runs[res["token"]] = {"device": dev}
            return f"/program?device={quote(dev)}&token={res['token']}", f"staged {len(res['diff'])} changes", ""
        if path == "/program/restore":
            dev = f["device"]
            did, _cp = _bound(svc, dev)
            if not did:
                raise ConfigError("connect and bind this radio first")
            if f["path"] not in {b["path"] for b in svc.backups(did)}:
                raise ConfigError("not a backup of this radio")
            res = svc.stage_restore(did, f["path"])
            _runs[res["token"]] = {"device": dev}
            return f"/program?device={quote(dev)}&token={res['token']}", "restore staged", ""
        if path == "/program/approve":
            run, dev = f["run"], f["device"]
            if _runs.get(run, {}).get("device") != dev:
                raise ConfigError("unknown or expired change")
            if f.get("read") != "yes" or f.get("confirm_name") != dev:
                return f"/program?device={quote(dev)}&token={run}", "", "not approved: tick the box and type the radio's file name exactly"
            res = svc.approve(run, f"dashboard owner ({dev})")
            _runs[run]["phrase"] = res["confirm_phrase"]
            return f"/program?device={quote(dev)}&token={run}", "approved", ""
        if path == "/program/commit":
            run, dev = f["run"], f["device"]
            r = _runs.get(run)
            if not r or r.get("device") != dev or not r.get("phrase"):
                raise ConfigError("approve the diff first")
            if f.get("phrase", "").strip() != r["phrase"]:
                return f"/program?device={quote(dev)}&token={run}", "", "the confirm phrase does not match: nothing written"
            r["result"] = svc.commit(run, r["phrase"])
            ok = r["result"].get("ok")
            return f"/program?device={quote(dev)}&token={run}", ("written and verified" if ok else ""), ("" if ok else "the write did not complete: see the steps")
        if path == "/device/read":
            r = svc.read_device(f["id"])
            return "/", f"read {f['id']}: {r.get('model', '')}, backup {r.get('last_backup', '')}", ""
        if path == "/device/bind":
            dev = svc._device(f["id"])
            file = f.get("new") or f.get("file")
            if not file:
                raise ConfigError("choose a radio file or give a new name")
            _cfg.bind(file, dev.radio_id or "", dev.model)
            return "/", f"{f['id']} is now devices/{file}.yaml", ""
        return "/", "", f"unknown action {path}"
    except (ConfigError, KeyError) as e:
        back = "/config" if path.startswith("/config") else "/"
        return back, "", str(e)
    except Exception as e:  # a radio error, a busy device...: shown, never crashes the server
        return "/", "", f"{type(e).__name__}: {e}"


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
            if _cfg is None:
                self.send_error(405, "read-only dashboard")
                return
            h, p = self.server.server_address[:2]
            if self.headers.get("Host") not in (f"{h}:{p}", f"localhost:{p}"):
                self.send_error(403, "wrong host")
                return
            if not (self.headers.get("Content-Type") or "").startswith("application/x-www-form-urlencoded"):
                self.send_error(415, "form posts only")
                return
            n = min(int(self.headers.get("Content-Length") or 0), 65536)
            raw = parse_qs(self.rfile.read(n).decode("utf-8"), keep_blank_values=True)
            form = {k: v[0] for k, v in raw.items()}
            form["templates_list"] = "\n".join(raw.get("templates", []))       # check boxes: several values
            if not secrets.compare_digest(form.get("token", ""), _token):
                self.send_error(403, "bad token")
                return
            back, msg, err = _act(svc, urlparse(self.path).path, form)
            sep = "&" if "?" in back else "?"
            loc = back + (f"{sep}msg={quote(msg)}" if msg else f"{sep}err={quote(err)}")
            self.send_response(303)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_PUT(self):
            self.send_error(405, "use the forms")

        do_DELETE = do_PATCH = do_PUT

        def log_message(self, *a):
            pass
    return H


def start(svc, port: int = 8785, host: str = "127.0.0.1", config_dir: str | None = None) -> dict:
    """config_dir: the user's private configuration folder; given, the dashboard can edit it (decision 0006)."""
    global _server, _thread, _cfg, _token
    if _server is not None:
        return status()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("the dashboard binds to this machine only")
    _cfg = ConfigStore(config_dir) if config_dir else None
    _token = secrets.token_urlsafe(24)
    _server = ThreadingHTTPServer((host, port), _handler(svc))
    _thread = threading.Thread(target=_server.serve_forever, daemon=True)
    _thread.start()
    return status()


def status() -> dict:
    if _server is None:
        return {"running": False}
    h, p = _server.server_address[:2]
    return {"running": True, "url": f"http://{h}:{p}/", "editing": str(_cfg.root) if _cfg is not None else None}


def stop() -> dict:
    global _server, _thread, _cfg, _token
    if _server is not None:
        _server.shutdown()
        _server.server_close()
        _server = _thread = None
    _cfg, _token = None, ""
    return {"running": False}
