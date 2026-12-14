# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Support matrix: structure, consistency with the code, and the generated docs."""
from dataclasses import fields as dc_fields
from pathlib import Path

import pytest

from hytera_sdk import entities as E
from hytera_sdk.codeplug import Codeplug
from hytera_sdk.service import apply_change
from mcp_dmr import support
from mcp_dmr.drivers import get
from tests.fixtures import synth

ROOT = Path(__file__).resolve().parents[1]
H = get("hytera-h").support()


def test_matrix_is_well_formed():
    assert support.validate(H) == []
    mx = support.matrix()
    assert [d["driver"] for d in mx["drivers"]] == ["hytera-h"]
    f = mx["drivers"][0]["shared"]["digital_channels"]["fields"]
    assert f["name"]["per_model"] == {"HP785": "write", "HM785": "read"}  # model level caps the field
    assert f["tx_admit"]["per_model"]["HP785"] == "unverified"
    assert support.matrix("hm785")["drivers"][0]["models"].keys() == {"HM785"}
    assert support.matrix("XYZ")["drivers"] == []


def test_effective_caps():
    assert support.effective("write", "write") == "write"
    assert support.effective("write", "read") == "read"
    assert support.effective("unverified", "read") == "unverified"
    assert support.effective("read", "fingerprint") == "preserved"
    assert support.effective("hidden", "planned") == "hidden"


# matrix field name -> dataclass field(s) of the codec
DIGITAL = {f.name for f in dc_fields(E.DigitalChannel)}
ANALOG = {f.name for f in dc_fields(E.AnalogChannel)} | {"ctcss"}
CONTACT = {f.name for f in dc_fields(E.Contact)}


def _status(layer, sec):
    return {k: v["status"] for k, v in H[layer][sec]["fields"].items()}


@pytest.mark.parametrize("sec,known", [("digital_channels", DIGITAL), ("analog_channels", ANALOG), ("contacts", CONTACT)])
def test_write_and_read_fields_exist_in_the_codec(sec, known):
    for f, st in _status("shared", sec).items():
        if st in ("write", "read"):
            assert f in known, f"{sec}.{f} is {st} in support.yaml but not decoded"


def test_codec_read_only_fields_are_not_write_in_matrix():
    d, a = _status("shared", "digital_channels"), _status("shared", "analog_channels")
    assert all(d[f] != "write" for f in E.DigitalChannel.READ_ONLY)
    assert all(a[f] != "write" for f in E.AnalogChannel.READ_ONLY)


def test_unverified_fields_are_refused():
    cp = Codeplug(synth.build())
    with pytest.raises(ValueError, match="read-only"):
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {"scan_list": 3}})
    with pytest.raises(ValueError, match="read-only"):
        apply_change(cp, {"op": "set", "section": "analog_channels", "index": 0, "fields": {"scan_list": 1}})


def test_write_fields_really_change_bytes():
    cp = Codeplug(synth.build())
    cases = {"name": "Renamed", "rx_hz": 433_100_000, "tx_hz": 433_100_000, "colour_code": 7,
             "rx_only": True, "power": E.POWER_LOW if cp.digital_channels()[0].power != E.POWER_LOW else E.POWER_HIGH}
    for f, v in cases.items():
        assert _status("shared", "digital_channels")[f] == "write"
        apply_change(cp, {"op": "set", "section": "digital_channels", "index": 0, "fields": {f: v}})
        assert getattr(cp.digital_channels()[0], f) == v, f


def test_generated_doc_is_current():
    doc = ROOT / "docs" / "support-matrix.md"
    assert doc.read_text(encoding="utf-8") == support.to_markdown(), \
        "regenerate: mcp-dmr support --format md > docs/support-matrix.md"


def test_init_config(tmp_path):
    from mcp_dmr.userconfig import init_config
    made = init_config(tmp_path / "my-radios")
    assert {p.name for p in made} == {".gitignore", "README.md", "example.yaml"}
    assert "*.packed" in (tmp_path / "my-radios" / ".gitignore").read_text()
    with pytest.raises(SystemExit, match="overwrite"):
        init_config(tmp_path / "my-radios")
    with pytest.raises(SystemExit, match="inside the mcp-dmr checkout"):
        init_config(ROOT / "my-radios")


def test_example_profile_is_a_valid_spec(tmp_path):
    import yaml
    from hytera_sdk.service import validate_profile_shape
    from mcp_dmr.userconfig import PROFILE
    validate_profile_shape(yaml.safe_load(PROFILE))
