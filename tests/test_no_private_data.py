# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Guard: no radio image (plain RCDB or LZMA-packed) may ever be part of the repository."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", "research", "backups"}  # research/corpus: git-ignored


def _files():
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
        names = [n for n in out.decode().split("\0") if n]
        if names:
            return [ROOT / n for n in names]
    except (OSError, subprocess.CalledProcessError):
        pass
    return [p for p in ROOT.rglob("*") if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP)]


def test_no_codeplug_images_in_repo():
    bad = []
    for p in _files():
        if not p.is_file():
            continue
        head = p.open("rb").read(16)
        if head.startswith(b"\x16\x01RCDB") or head.startswith(b"HYTERARCDB") or \
                (head[:1] == b"\x5d" and head[1:5] == b"\x00\x10\x00\x00"):
            bad.append(str(p.relative_to(ROOT)))
        if p.suffix in (".packed", ".plain", ".img", ".rdt"):
            bad.append(str(p.relative_to(ROOT)))
    assert not bad, f"radio images must never be committed: {bad}"
