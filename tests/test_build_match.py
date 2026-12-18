from mcp_cps.build import _match


def test_single_key_rules_unchanged():
    ch = {"name": "A", "file": "x", "tags": ["t"], "mode": "fm"}
    assert _match(ch, {"name": "A"}) and _match(ch, {"file": "x"}) and _match(ch, {"tags": ["t", "u"]})
    assert not _match(ch, {"mode": "dmr"}) and not _match(ch, {})


def test_all_keys_must_hold():
    imported = {"name": "ON0XW", "file": "repeaters-be", "mode": "fm"}
    own = {"name": "ON0XW", "file": "repeaters-eigen", "mode": "fm"}
    rule = {"file": "repeaters-be", "name": "ON0XW"}
    assert _match(imported, rule) and not _match(own, rule)
