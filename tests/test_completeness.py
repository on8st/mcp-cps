"""Completeness harness (plan C5, decision 0004): the validator must not reject what the CPS produces.

Corpus: every HP785/HM785 factory template in the CPS's radiodata.bin plus every local radio backup
(both kept off-repo; skipped when absent). Zero errors AND zero warnings: a warning on a CPS-made
image means a rule is wrong. Every 10th template by default; CORPUS_FULL=1 runs all 2,106.
"""
from __future__ import annotations

import glob
import os
from pathlib import Path

import pytest

from hytera_sdk.codeplug import Codeplug

ROOT = Path(__file__).resolve().parents[1]
RADIODATA = ROOT / "research/corpus/cps/setup-3.3.01.008/default data/radiodata.bin"
BACKUPS = sorted(glob.glob(str(ROOT / "research/corpus/data/backups/*/*.packed")))


@pytest.mark.skipif(not RADIODATA.exists(), reason="CPS radiodata.bin not present (off-repo)")
def test_no_issue_on_any_cps_template():
    from hytera_sdk.radiodata import RadioData
    rd = RadioData.load(RADIODATA)
    models = sorted(m for m in rd.variants if m.startswith(("HP785", "HM785")))
    if not os.environ.get("CORPUS_FULL"):
        models = models[::10]
    bad = {}
    for m in models:
        issues = Codeplug(rd.plain(m)).validate()
        if issues:
            bad[m] = [(i.severity, i.where, i.message) for i in issues][:3]
    assert bad == {}, f"{len(bad)} of {len(models)} CPS templates get issues: {list(bad.items())[:3]}"


@pytest.mark.skipif(not BACKUPS, reason="no radio backups present (off-repo)")
def test_no_issue_on_any_radio_backup():
    bad = {Path(f).name: [(i.severity, i.message) for i in v][:3]
           for f in BACKUPS if (v := Codeplug.from_packed(Path(f).read_bytes()).validate())}
    assert bad == {}


@pytest.mark.skipif(not RADIODATA.exists(), reason="CPS radiodata.bin not present (off-repo)")
def test_backup_check_on_an_hm785_image():
    """plan C7: the readiness check passes on an HM785 image (template as stand-in for a real backup)."""
    import importlib.util
    from hytera_sdk.radiodata import RadioData
    spec = importlib.util.spec_from_file_location("backup_check", ROOT / "tools" / "backup_check.py")
    bc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bc)
    rd = RadioData.load(RADIODATA)
    hm = next(m for m in sorted(rd.variants) if m.startswith("HM785") and "-Uv-" in m)
    r = bc.check(rd.plain(hm), rd)
    assert r["ready_for_writes"] and r["template"].startswith("HM785") and r["writable_layout_mismatch"] == {}
