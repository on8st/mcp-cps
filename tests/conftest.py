# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Tests never look at the real serial ports: a cable on the test machine may carry a real radio."""
import os

os.environ["MCP_CPS_NO_SERIAL"] = "1"
