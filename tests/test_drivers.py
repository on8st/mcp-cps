# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Driver registry: identification and loading, no hardware."""
import json

from hytera_sdk.codeplug import Codeplug
from mcp_dmr import drivers
from tests.fixtures import synth


def test_builtin_hytera_driver_is_registered():
    ids = [d.info.id for d in drivers.drivers()]
    assert "hytera-h" in ids
    cat = {c["id"]: c for c in drivers.catalogue()}
    h = cat["hytera-h"]
    assert h["vendor"] == "Hytera" and h["family"] == "H-series"
    assert {"vid": "0x238B", "pid": "0x0A11"} in h["usb_ids"]
    assert {m["model"]: m["level"] for m in h["models"]}["HP785"] == "write"
    assert all(m["level"] in drivers.LEVELS for c in cat.values() for m in c["models"])
    json.dumps(cat)


def test_for_usb():
    assert drivers.for_usb(0x238B, 0x0A11).info.id == "hytera-h"
    assert drivers.for_usb(0x1234, 0x5678) is None


def test_for_image_plain_packed_and_unknown():
    plain = synth.build()
    packed = Codeplug(plain).to_packed()
    for raw in (plain, packed):
        d = drivers.for_image(raw)
        assert d is not None and d.info.id == "hytera-h"
        assert d.load_image(raw).model == Codeplug(plain).model
    assert drivers.for_image(b"\x00" * 64) is None
    assert drivers.for_image(b"\x5d" + b"\xff" * 40) is None


def test_fingerprint_names_its_driver():
    d = drivers.get("hytera-h")
    fp = d.fingerprint(d.load_image(synth.build()))
    assert fp["schema"] == "mcp-dmr/fingerprint/2"
    assert (fp["driver"], fp["vendor"], fp["family"]) == ("hytera-h", "Hytera", "H-series")


def test_register_rejects_non_driver_and_accepts_a_second_vendor():
    import pytest
    with pytest.raises(TypeError):
        drivers.register(object())

    class Fake:
        info = drivers.DriverInfo(id="example-x", vendor="Example", family="X", package="example_x",
                                  protocol="none", usb_ids=((0x1234, None),),
                                  models=(drivers.ModelSupport("X1", "planned"),))
        def list_usb(self): return []
        def claims_image(self, raw): return raw[:4] == b"EXMP"
        def load_image(self, raw): return raw
        def read_usb(self, dev): raise NotImplementedError
        def fingerprint(self, cp, full_model=None, usb=None): return {"driver": "example-x"}
        def support(self): return {"schema": "mcp-dmr/support/1", "platform": {"operations": {}}, "models": {}}

    try:
        drivers.register(Fake())
        assert drivers.for_usb(0x1234, 0x9999).info.id == "example-x"
        assert drivers.for_image(b"EXMP....").info.id == "example-x"
        assert drivers.for_image(synth.build()).info.id == "hytera-h"
    finally:
        drivers.drivers(reload=True)
    assert "example-x" not in [d.info.id for d in drivers.drivers()]
