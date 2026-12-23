# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""MCP server for Hytera H-series radios (HP785, HM785): read, compare, stage, and - with
explicit human approval - write configuration. Built on the hytera_sdk Service.

Run: python -m hytera_mcp.server   (stdio)
Tool schemas version: 0.1 (see docs/architecture/mcp-tools.md).
Write safety: stage_changes -> preview (diff + validation) -> approve_changes (human, names the
approver) -> commit_changes (exact confirm phrase) -> fresh backup, unchanged check, write,
read-back verify. No other tool sends a write opcode.
"""
from __future__ import annotations

import os

from mcp.server import MCPServer

from hytera_sdk.service import Service

from . import dashboard

SCHEMA_VERSION = "0.1"
mcp = MCPServer("mcp-cps", version=SCHEMA_VERSION,
                instructions="Program DMR radios (today the Hytera HP785/HM785). Read freely. Never call approve_changes "
                             "unless the human explicitly approved the shown diff in this conversation.")
_svc: Service | None = None


def svc() -> Service:
    global _svc
    if _svc is None:
        _svc = Service()
    return _svc


# ---------------------------------------------------------------- discovery and readout
@mcp.tool()
def list_drivers() -> list[dict]:
    """Supported vendors and radio families (drivers), with USB IDs and per-model support level
    (planned < fingerprint < read < write). Opens nothing."""
    from mcp_cps.drivers import catalogue
    return catalogue()


@mcp.tool()
def get_support_matrix(model: str | None = None) -> dict:
    """What works, per vendor family and radio model, in four layers: platform operations, radio types,
    shared configuration fields and device-specific fields. Field status: write, read, unverified,
    preserved, hidden, radio-owned. Check this before promising the user a change. Opens nothing."""
    from mcp_cps.support import matrix
    return matrix(model)


@mcp.tool()
def find_repeaters(near: str, radius_km: float = 30, modes: str = "DMR,FM", max_age_days: float = 30,
                   radio: str = "portable", country: str = "", sources: str = "") -> dict:
    """Live lookup of repeaters around a place (Maidenhead locator like 'JO20ex', or 'lat,lon').
    country: ISO code(s) like 'BE' or 'BE,NL' (default BE). sources: names, comma-separated (default: the
    country's list, e.g. Brandmeister + ON0 for Belgium, Brandmeister + RSGB for the UK, Brandmeister + RadioID
    + HearHam elsewhere; plus OpenRepeater / RepeaterBook when the user set their key; plus the user's own
    sources). The same repeater from several sources is merged. Includes distance and an estimated range.
    See list_repeater_sources. Stores nothing and touches no radio."""
    from mcp_cps.repeaters import api
    return api.find(near, radius_km, tuple(m.strip().upper() for m in modes.split(",")), max_age_days=max_age_days,
                    radio=radio, country=country or None, sources_spec=sources or None)


@mcp.tool()
def list_repeater_sources(country: str = "") -> dict:
    """The repeater sources (built-in and the user's own), their coverage, priority, credit and terms, whether
    a needed key is set, and the known countries. No network."""
    from mcp_cps.repeaters import api
    return api.describe(country or None)


@mcp.tool()
def import_repeaters(device_id: str, out_path: str, rule: str = "coverage", radio: str = "portable",
                     margin_km: float = 0.0, border_km: float = 25.0, modes: str = "DMR,FM",
                     max_age_days: float = 30, overwrite: bool = False, country: str = "", sources: str = "",
                     zones: str = "", near: str = "") -> dict:
    """Build a profile YAML with repeater channels and one zone per area, for this device: its band, free
    capacity and existing channels (matched on frequency, never duplicated) are taken into account.
    country / sources: as find_repeaters. zones: 'regions' (Belgian provinces; a country needs a region file),
    'rings' (distance rings around near), 'locator' (one zone per Maidenhead square), 'single'; default regions
    when available, else rings when near is given, else locator. rule 'coverage': a repeater also joins
    neighbouring areas its estimated range reaches; rule 'border': every repeater within border_km of the area.
    out_path must be in the user's own folder (not the mcp-cps checkout). Writes no radio: next step is
    stage_from_file(device_id, out_path)."""
    from mcp_cps.repeaters import api
    cp = svc().codeplug(device_id)
    b = cp.band_limits()
    plan = api.plan(tuple(m.strip().upper() for m in modes.split(",")), country or None, sources or None,
                    zones or None, near or None, max_age_days, existing=cp.to_dict(),
                    band_hz=(b[0], b[1]) if b else None, rule=rule, radio=radio, margin_km=margin_km,
                    border_km=border_km, zones_capacity=cp.capabilities()["zones"]["capacity"])
    out = api.write_profile(plan, out_path, overwrite=overwrite)
    return {"profile": str(out), "report": plan["report"], "meta": plan["meta"],
            "next": f"stage_from_file('{device_id}', '{out}') then show the diff and ask for approval"}


@mcp.tool()
def list_devices() -> list[dict]:
    """Enumerate connected Hytera radios (USB) plus known network and offline devices. Opens nothing."""
    return svc().discover()


@mcp.tool()
def add_network_device(host: str, port: int = 30001) -> dict:
    """Register a radio reachable over Ethernet (HRNP/UDP; experimental, untested on hardware)."""
    return svc().add_network_device(host, port)


@mcp.tool()
def read_configuration(device_id: str) -> dict:
    """Read the radio's codeplug (read-only programming session) and store a backup."""
    dev = svc().read_device(device_id)
    return {"device": dev, "summary": svc().codeplug(device_id).capabilities()}


@mcp.tool()
def get_device_info(device_id: str) -> dict:
    """Identity, connection, freshness (live/cached/stale/unavailable) and last backup of a device."""
    return svc()._device(device_id).public()


@mcp.tool()
def get_device_capabilities(device_id: str) -> dict:
    """Model and capacities (channels, zones, contacts, scan lists) from the last read."""
    return svc().codeplug(device_id).capabilities()


@mcp.tool()
def list_channels(device_id: str) -> dict:
    """Digital and analog channels of the last read codeplug."""
    d = svc().codeplug(device_id).to_dict()
    return {"digital": d["digital_channels"], "analog": d["analog_channels"]}


@mcp.tool()
def list_contacts(device_id: str) -> list[dict]:
    """Contacts / talkgroups."""
    return svc().codeplug(device_id).to_dict()["contacts"]


@mcp.tool()
def list_zones(device_id: str) -> list[dict]:
    """Zones with their member channels (and scan lists under 'scan_lists' via export)."""
    return svc().codeplug(device_id).to_dict()["zones"]


@mcp.tool()
def list_roam_lists(device_id: str) -> list[dict]:
    """Roam lists (conventional roaming): RSSI threshold, offset, interval, flags and member channels. Confirmed by the
    vendor CPS (2026-12-18); a build writes them (members get IP Site Connect and Auto Start Roam)."""
    return svc().codeplug(device_id).to_dict()["roam_lists"]


@mcp.tool()
def list_rx_groups(device_id: str) -> list[dict]:
    """RX group lists with their member contacts."""
    return svc().codeplug(device_id).to_dict()["rx_groups"]


@mcp.tool()
def list_quick_texts(device_id: str) -> list[str]:
    """Quick text messages (record 0x02C, up to 25, each up to 256 characters), in radio order.
    Change one with stage_changes: {"op": "set", "section": "quick_texts", "index": i, "fields": {"text": "..."}}."""
    return svc().codeplug(device_id).quick_texts()


@mcp.tool()
def get_general_settings(device_id: str) -> dict:
    """General settings decoded so far (radio name)."""
    return svc().codeplug(device_id).to_dict()["general"]


@mcp.tool()
def list_settings(device_id: str, page: str | None = None) -> list[dict]:
    """Every field the CPS page sweeps mapped (conventional mode), with its current value: key ('page#control'),
    page, CPS label, value (choice label / true-false / raw hex), record, offset, whether it is writable, and the
    choices the CPS itself wrote. Optional page filter (suffix, e.g. 'Common/Setting').
    Change one with stage_changes: {"op": "set", "section": "settings", "key": "<key>", "value": <choice or bool>}
    (list records such as channels: add "entry": i)."""
    from hytera_sdk import settings as S
    return S.settings(svc().codeplug(device_id), page)


@mcp.tool()
def get_network_settings(device_id: str) -> dict:
    """Radio IP and (HM-series) Ethernet IP/gateway/netmask. Field locations are unverified hypotheses."""
    return svc().codeplug(device_id).to_dict()["network"]


@mcp.tool()
def describe_radio(device_id: str) -> dict:
    """Privacy-safe structural fingerprint (model, version, record types/sizes/counts, band, coverage
    of known fields). Contains no names, frequencies, IDs or keys: safe to paste into a GitHub issue."""
    from hytera_sdk.fingerprint import fingerprint
    dev = svc()._device(device_id)
    return fingerprint(svc().codeplug(device_id), dev.model)


@mcp.tool()
def list_backups(device_id: str | None = None) -> list[dict]:
    """Stored backups (path, hash, time)."""
    return svc().backups(device_id)


# ---------------------------------------------------------------- offline management
@mcp.tool()
def import_codeplug(path: str, name: str | None = None) -> dict:
    """Load a packed (.packed, as read from a radio) or plain RCDB image as an offline device."""
    return svc().import_codeplug(path, name)


@mcp.tool()
def export_codeplug(device_id: str, path: str, format: str = "json") -> dict:
    """Write the codeplug to a file: json or yaml (readable), packed or plain (binary)."""
    return svc().export_codeplug(device_id, path, format)


@mcp.tool()
def stage_changes(device_id: str, changes: list[dict]) -> dict:
    """Stage edits without touching the radio. Each change: {"op": "set"|"add"|"remove",
    "section": "digital_channels"|"analog_channels"|"contacts"|"zones"|"rx_groups"|"general"|"settings",
    "name": <entry name>,
    "fields": {...}}. Returns a token, the semantic diff and validation issues."""
    return svc().stage_changes(device_id, changes)


@mcp.tool()
def stage_from_file(device_id: str, path: str) -> dict:
    """Stage a YAML/JSON codeplug spec (as written by export_codeplug format=yaml/json, or a
    hand-written subset) against a device. Entries are matched by name and upserted."""
    return svc().stage_spec(device_id, path)


@mcp.tool()
def stage_build(device_id: str, path: str) -> dict:
    """Stage a build plan (build/<radio>.plan.yaml from `mcp-cps build` or the dashboard) against one radio:
    channels, zones, scan lists by name, the radio's name and DMR ID, and only CPS-validated settings.
    Returns a token and the diff; nothing is written until approve_changes and commit_changes."""
    return svc().stage_build(device_id, path)


@mcp.tool()
def validate_changes(token: str) -> list[dict]:
    """Validation issues of a staged change."""
    return svc().preview(token)["issues"]


@mcp.tool()
def preview_diff(token: str) -> dict:
    """Full preview of a staged change: diff, issues, hashes."""
    return svc().preview(token)


@mcp.tool()
def compare_devices(device_a: str, device_b: str) -> list[dict]:
    """Semantic diff between the codeplugs of two devices (or offline files)."""
    from hytera_sdk.codeplug import diff
    return diff(svc().codeplug(device_a), svc().codeplug(device_b))


# ---------------------------------------------------------------- shared profiles
@mcp.tool()
def create_profile(name: str, from_device: str, channels: list[str] | None = None,
                   zones: list[str] | None = None, contacts: list[str] | None = None) -> dict:
    """Create a shared profile from (a selection of) a device's contacts, channels and zones."""
    return svc().profile_from_device(from_device, name, channels, zones, contacts)


@mcp.tool()
def get_profile(name: str) -> dict:
    """Show a shared profile."""
    return svc().get_profile(name)


@mcp.tool()
def list_profiles() -> list[str]:
    """Names of stored shared profiles."""
    return svc().list_profiles()


@mcp.tool()
def validate_profile(name: str, device_id: str) -> dict:
    """Is the device compliant with the profile? Lists what is missing or different."""
    return svc().compliance(device_id, name)


@mcp.tool()
def preview_profile_application(name: str, device_id: str) -> dict:
    """What applying the profile would change on this device (no staging)."""
    return svc().compliance(device_id, name)


@mcp.tool()
def stage_profile_application(name: str, device_id: str) -> dict:
    """Stage applying a profile to one device (semantic upsert by name; device-specific values kept)."""
    return svc().stage_profile(device_id, name)


# ---------------------------------------------------------------- controlled writes
@mcp.tool()
def stage_restore(device_id: str, backup_path: str) -> dict:
    """Stage writing a stored backup of THIS radio back verbatim (first write test, PLAN E3).
    Still needs approve_changes + commit_changes."""
    return svc().stage_restore(device_id, backup_path)


@mcp.tool()
def approve_changes(token: str, approved_by: str) -> dict:
    """Record that a HUMAN reviewed and approved this staged diff. Only call after the human said so
    explicitly. Returns the confirm phrase for commit_changes."""
    return svc().approve(token, approved_by)


@mcp.tool()
def commit_changes(token: str, confirm_phrase: str) -> dict:
    """Write an approved change: fresh backup, unchanged check, write, read-back verification.
    Reports each step; stops at the first failure."""
    return svc().commit(token, confirm_phrase)


@mcp.tool()
def verify_configuration(device_id: str, expected_sha256: str) -> dict:
    """Read the radio again and compare the plain image hash with an expected one."""
    svc().read_device(device_id)
    got = svc().codeplug(device_id).sha256()
    return {"device": device_id, "expected": expected_sha256, "actual": got, "match": got == expected_sha256}


# ---------------------------------------------------------------- dashboard
@mcp.tool()
def dashboard_start(config_dir: str, port: int = 8785, open_page: bool = True, keep_open: bool = True) -> dict:
    """Start the web dashboard on 127.0.0.1. Returns its URL. config_dir is the path of the user's private
    configuration folder (my-radios; make one with `mcp-cps init-config DIR`). The dashboard is the user's everyday tool (decision 0007): one
    configuration for every radio, a status per radio, and writing when the human holds the write button on the
    page. An agent never writes through the dashboard: give the human the URL. open_page opens it in the user's
    browser; keep_open opens it again when it is closed by accident (the user turns that off top right)."""
    return dashboard.start(svc(), port, config_dir=config_dir, open_page=open_page, keep_open=keep_open)


@mcp.tool()
def dashboard_status() -> dict:
    """Is the dashboard running, and where."""
    return dashboard.status()


@mcp.tool()
def dashboard_stop() -> dict:
    """Stop the dashboard."""
    return dashboard.stop()


def main(argv=None):
    """stdio by default. `--http` serves MCP over streamable HTTP at http://HOST:PORT/mcp instead, so other
    machines can call the tools; `--host 0.0.0.0` opens it to the local network (no login: the owner's choice)."""
    import argparse
    ap = argparse.ArgumentParser(prog="mcp-cps-server")
    ap.add_argument("--http", action="store_true", help="serve over streamable HTTP instead of stdio")
    ap.add_argument("--host", default="127.0.0.1", help="address to bind with --http (0.0.0.0: every interface)")
    ap.add_argument("--port", type=int, default=8790, help="port with --http (default 8790)")
    a = ap.parse_args(argv)
    if not a.http:
        mcp.run("stdio")
        return
    # stateless + JSON: no session id to carry between requests, so simple clients work too
    mcp.run("streamable-http", host=a.host, port=a.port, stateless_http=True, json_response=True)


if __name__ == "__main__":
    main()
