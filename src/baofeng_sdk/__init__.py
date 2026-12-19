# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Radios on a serial programming cable (decision 0009): the Baofeng DM-32 running WaveX and the Baofeng UV-5R Mini.

Both are whole-image radios: the dashboard reads the radio, builds the new image from the templates, shows the
difference, and writes only the blocks that change (channels, and the few settings in the catalogue). Calibration
and anything else the catalogue does not describe is never written.
"""
