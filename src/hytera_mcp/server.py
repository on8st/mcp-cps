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
mcp = MCPServer("hytera-configuration", version=SCHEMA_VERSION,
                instructions="Manage Hytera HP785/HM785 configuration. Read freely. Never call approve_changes "
                             "unless the human explicitly approved the shown diff in this conversation.")
_svc: Service | None = None


def svc() -> Service:
    global _svc
    if _svc is None:
        _svc = Service(os.environ.get("HYTERA_MCP_DATA"))
    return _svc


# ---------------------------------------------------------------- discovery and readout
@mcp.tool()
def list_drivers() -> list[dict]:
    """Supported vendors and radio families (drivers), with USB IDs and per-model support level
    (planned < fingerprint < read < write). Opens nothing."""
    from mcp_dmr.drivers import catalogue
    return catalogue()


@mcp.tool()
def get_support_matrix(model: str | None = None) -> dict:
    """What works, per vendor family and radio model, in four layers: platform operations, radio types,
    shared configuration fields and device-specific fields. Field status: write, read, unverified,
    preserved, hidden, radio-owned. Check this before promising the user a change. Opens nothing."""
    from mcp_dmr.support import matrix
    return matrix(model)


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
def list_rx_groups(device_id: str) -> list[dict]:
    """RX group lists with their member contacts."""
    return svc().codeplug(device_id).to_dict()["rx_groups"]


@mcp.tool()
def get_general_settings(device_id: str) -> dict:
    """General settings decoded so far (radio name)."""
    return svc().codeplug(device_id).to_dict()["general"]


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
    "section": "digital_channels"|"analog_channels"|"contacts"|"zones"|"rx_groups"|"general",
    "name": <entry name>,
    "fields": {...}}. Returns a token, the semantic diff and validation issues."""
    return svc().stage_changes(device_id, changes)


@mcp.tool()
def stage_from_file(device_id: str, path: str) -> dict:
    """Stage a YAML/JSON codeplug spec (as written by export_codeplug format=yaml/json, or a
    hand-written subset) against a device. Entries are matched by name and upserted."""
    return svc().stage_spec(device_id, path)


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
def dashboard_start(port: int = 8785) -> dict:
    """Start the read-only web dashboard on 127.0.0.1. Returns its URL."""
    return dashboard.start(svc(), port)


@mcp.tool()
def dashboard_status() -> dict:
    """Is the dashboard running, and where."""
    return dashboard.status()


@mcp.tool()
def dashboard_stop() -> dict:
    """Stop the dashboard."""
    return dashboard.stop()


def main():
    mcp.run("stdio")


if __name__ == "__main__":
    main()
