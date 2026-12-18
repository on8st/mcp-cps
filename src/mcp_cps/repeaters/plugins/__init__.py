# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Built-in repeater sources. Each module registers one `Source` (see registry.py). To add one: a module with a
`parse_*` on the source's own format (tested on fictional data) and a `run(query)`, imported here.
mcp-cps ships the code only: the lists themselves are fetched by the user, from the source, when asked."""
from . import brandmeister, hearham, on0, openrepeater, radioid, repeaterbook, rsgb  # noqa: F401
