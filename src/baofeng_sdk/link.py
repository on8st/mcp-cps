# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The serial programming cable: open a port at 115200 8N1 (raw), write, read with a timeout. No pyserial needed.

A Link is anything with write(bytes), read(n, timeout) -> bytes (may be shorter), flush_input() and close(). The
simulators in baofeng_sdk.sim are Links too, so every protocol can be tested without a radio.
"""
from __future__ import annotations

import glob
import os
import select
import sys
import time

# USB-serial cables seen with these radios (CH340 / CH341, FTDI, Prolific, CP210x), per operating system.
PORT_GLOBS = {
    "darwin": ["/dev/cu.usbserial*", "/dev/cu.wchusbserial*"],
    "linux": ["/dev/ttyUSB*", "/dev/ttyACM*"],
}


def list_ports() -> list[str]:
    pats = PORT_GLOBS.get(sys.platform, PORT_GLOBS["linux"])
    return sorted({p for pat in pats for p in glob.glob(pat)})


class LinkError(IOError):
    pass


class SerialLink:
    def __init__(self, path: str, baud: int = 115200):
        import termios
        self._t = termios
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError as e:
            raise LinkError(f"{path}: {e.strerror}") from None
        a = termios.tcgetattr(self.fd)
        a[0] = 0
        a[1] = 0
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        a[3] = 0
        speed = getattr(termios, f"B{baud}")
        a[4] = a[5] = speed
        a[6][termios.VMIN] = 0
        a[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def write(self, data: bytes) -> None:
        while data:                                  # non-blocking: a 1 KB frame may go out in pieces
            try:
                n = os.write(self.fd, data)
            except BlockingIOError:
                n = 0
            data = data[n:]
            if data:
                select.select([], [self.fd], [], 0.5)
        self._t.tcdrain(self.fd)

    def read(self, n: int, timeout: float = 2.0) -> bytes:
        buf = b""
        t0 = time.time()
        while len(buf) < n and time.time() - t0 < timeout:
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if r:
                try:
                    buf += os.read(self.fd, n - len(buf))
                except BlockingIOError:
                    pass
        return buf

    def flush_input(self) -> None:
        self._t.tcflush(self.fd, self._t.TCIFLUSH)

    def close(self) -> None:
        try:
            os.close(self.fd)
        except OSError:
            pass
