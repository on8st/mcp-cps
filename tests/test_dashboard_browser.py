# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The dashboard in a real browser: headless Chrome driven over the DevTools protocol (tests/browser/cdp.mjs), real
mouse clicks, holds and keys, against fake radios that carry the CPS factory images (so every setting is there).

Needs Google Chrome (or Chromium), Node 22+ and the CPS's radiodata.bin from your own CPS install, given as
MCP_CPS_RADIODATA (it is Hytera's file: read locally, never redistributed). Skipped when any of them is missing.
Screenshots go to the pytest tmp folder; MCP_CPS_SHOTS=<dir> keeps them.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parent
CHROMES = [os.environ.get("CHROME", ""), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
           shutil.which("google-chrome") or "", shutil.which("chromium") or "", shutil.which("chromium-browser") or ""]
CHROME = next((c for c in CHROMES if c and Path(c).exists()), None)
RADIODATA = os.environ.get("MCP_CPS_RADIODATA") or next(
    (str(p) for p in sorted((ROOT / "research/corpus/cps/cfgx").glob("r*/radiodata.bin"), reverse=True)), None)


def _node_ok() -> bool:
    try:
        v = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=10).stdout
        return int(v.strip().lstrip("v").split(".")[0]) >= 22
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


pytestmark = pytest.mark.skipif(not (CHROME and RADIODATA and Path(RADIODATA).exists() and _node_ok()),
                                reason="needs Chrome, Node 22+ and MCP_CPS_RADIODATA (the CPS's radiodata.bin)")


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(port: int, secs: float = 20):
    end = time.time() + secs
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"nothing on port {port}")


def run(scenario: str, tmp_path: Path, lang: str = "en-US", keep: bool = False, extra: tuple = ()) -> Path:
    out = Path(os.environ.get("MCP_CPS_SHOTS") or tmp_path / "shots") / scenario
    out.mkdir(parents=True, exist_ok=True)
    work = tmp_path / "demo"
    dport, cport = _port(), _port()
    srv = subprocess.Popen([sys.executable, str(HERE / "browser/demo_server.py"), str(work), str(dport), "--fresh",
                            f"--cps={RADIODATA}"] + (["--keep"] if keep else []) + list(extra), cwd=ROOT,
                           stdout=open(out / "server.log", "w"), stderr=subprocess.STDOUT)
    chrome = None
    try:
        _wait(dport)
        steps = (HERE / f"browser/{scenario}.json").read_text().replace("__PORT__", str(dport)).replace("__OUT__", str(out))
        (out / "steps.json").write_text(steps)
        chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp_path / 'profile'}",
                                   "--no-first-run", f"--lang={lang}", f"--accept-lang={lang}", "--window-size=1300,1000",
                                   f"--remote-debugging-port={cport}", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _wait(cport)
        r = subprocess.run(["node", str(HERE / "browser/cdp.mjs"), str(cport), str(out / "steps.json")], cwd=ROOT,
                           capture_output=True, text=True, timeout=300)
        (out / "run.log").write_text(r.stdout + r.stderr)
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
        return work
    finally:
        for p in (chrome, srv):
            if p:
                p.terminate()
                p.wait(10)


def test_radio_tab_open_close_write_and_undo(tmp_path):
    run("radio_flow", tmp_path)


def test_cards_settings_menu_new_radio_versions_repeaters(tmp_path):
    run("cards_flow", tmp_path)


def test_keep_open_reopens_once_and_not_when_off(tmp_path):
    work = run("keep_flow", tmp_path, keep=True)
    lines = (work / "reopens.log").read_text().splitlines()
    assert len(lines) == 1 and lines[0].endswith("?reopened=1"), lines


def test_dutch_and_phone_width(tmp_path):
    run("look_nl", tmp_path, lang="nl")


def test_serial_radios_cable_adopt_settings_write(tmp_path):
    run("serial_flow", tmp_path, extra=("--serial",))


def test_tabs_zones_scan_contacts_backup_read_and_write_from_the_radio(tmp_path):
    run("tabs_flow", tmp_path)
