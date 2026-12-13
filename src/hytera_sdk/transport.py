# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""Transports that move one HRNP frame to a radio and return one frame.

UsbTransport: vendor interface (class FF) of VID 0x238B via libusb (pyusb). HP785: PID 0x0A11,
    interface 2, bulk OUT 0x01 / IN 0x81 (verified E2). No kernel driver claims it on macOS.
UdpTransport: HRNP over UDP for the HM785 Ethernet port (UNTESTED: PLAN D3).
"""
from __future__ import annotations

import os
import socket
from typing import Protocol

from .protocol import Frame, frame_length

HYTERA_VID = 0x238B
KNOWN_PIDS = {0x0A11: "HP7xx (HP780/HP785)", 0x0A12: "legacy", 0x0A21: "unknown (HYRPS list; HM785?)"}


class TransportError(IOError):
    pass


class Transport(Protocol):
    def xfer(self, frame: Frame, timeout: float = 4.0) -> Frame: ...
    def close(self) -> None: ...
    def describe(self) -> str: ...


def _backend():
    import usb.backend.libusb1 as b
    for cand in (os.environ.get("HYTERA_LIBUSB"), "/opt/homebrew/lib/libusb-1.0.dylib",
                 "/usr/local/lib/libusb-1.0.dylib", None):
        be = b.get_backend(find_library=(lambda _x, c=cand: c) if cand else None)
        if be is not None:
            return be
    raise TransportError("libusb not found (set HYTERA_LIBUSB to libusb-1.0.dylib)")


def list_usb() -> list[dict]:
    """Enumerate Hytera USB devices without opening or claiming them."""
    import usb.core
    out = []
    for d in usb.core.find(find_all=True, idVendor=HYTERA_VID, backend=_backend()):
        eps = []
        for cfg in d:
            for intf in cfg:
                eps.append({"interface": intf.bInterfaceNumber, "class": intf.bInterfaceClass,
                            "endpoints": [f"0x{e.bEndpointAddress:02x}" for e in intf]})
        out.append({"vid": d.idVendor, "pid": d.idProduct, "bus": d.bus, "address": d.address,
                    "port_path": ".".join(map(str, d.port_numbers or [])), "kind": KNOWN_PIDS.get(d.idProduct, "unknown"),
                    "interfaces": eps})
    return out


def wait_present(pid: int | None = None, port_path: str | None = None, timeout: float = 90.0) -> bool:
    """Poll USB until a matching radio is enumerated (it re-enumerates after a reset)."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        try:
            if any((pid is None or d["pid"] == pid) and (port_path is None or d["port_path"] == port_path) for d in list_usb()):
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


class UsbTransport:
    def __init__(self, pid: int | None = None, bus: int | None = None, address: int | None = None,
                 port_path: str | None = None):
        import usb.core
        import usb.util
        self._usb = usb
        def match(d):
            pp = ".".join(map(str, d.port_numbers or []))
            return ((pid is None or d.idProduct == pid) and (bus is None or d.bus == bus)
                    and (address is None or d.address == address) and (port_path is None or pp == port_path))
        devs = [d for d in usb.core.find(find_all=True, idVendor=HYTERA_VID, backend=_backend()) if match(d)]
        if not devs:
            raise TransportError("no matching Hytera USB device (VID 0x238B)")
        if len(devs) > 1:
            raise TransportError("several Hytera USB devices match; give bus and address")
        self.dev = dev = devs[0]
        self.intf = self.ep_out = self.ep_in = None
        for intf in dev.get_active_configuration():
            bulk = [e for e in intf if usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK]
            outs = [e for e in bulk if usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT]
            ins = [e for e in bulk if usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN]
            if outs and ins:
                self.intf, self.ep_out, self.ep_in = intf, outs[0], ins[0]
                break
        if self.intf is None:
            raise TransportError("device has no bulk IN/OUT interface")
        try:
            usb.util.claim_interface(dev, self.intf)
        except usb.core.USBError as e:
            raise TransportError(f"cannot claim interface {self.intf.bInterfaceNumber} "
                                 f"(another program, e.g. a browser, may hold the radio): {e}") from e

    def describe(self) -> str:
        d = self.dev
        return (f"USB {d.idVendor:04x}:{d.idProduct:04x} bus {d.bus} addr {d.address} iface {self.intf.bInterfaceNumber} "
                f"OUT 0x{self.ep_out.bEndpointAddress:02x} IN 0x{self.ep_in.bEndpointAddress:02x}")

    def xfer(self, frame: Frame, timeout: float = 4.0) -> Frame:
        ms = int(timeout * 1000)
        self.ep_out.write(frame.pack(), ms)
        buf = bytearray()
        while True:
            try:
                buf += bytes(self.ep_in.read(4096, ms))
            except self._usb.core.USBTimeoutError as e:
                raise TransportError("radio did not answer (timeout)") from e
            n = frame_length(buf)
            if n is not None and len(buf) >= n:
                return Frame.unpack(bytes(buf[:n]))

    def close(self) -> None:
        self._usb.util.release_interface(self.dev, self.intf)
        self._usb.util.dispose_resources(self.dev)


class UdpTransport:
    def __init__(self, host: str, port: int, local_port: int = 0):
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", local_port))

    def describe(self) -> str:
        return f"UDP {self.addr[0]}:{self.addr[1]}"

    def xfer(self, frame: Frame, timeout: float = 4.0) -> Frame:
        self.sock.settimeout(timeout)
        self.sock.sendto(frame.pack(), self.addr)
        try:
            reply, _ = self.sock.recvfrom(65535)
        except socket.timeout as e:
            raise TransportError("radio did not answer (timeout)") from e
        return Frame.unpack(reply)

    def close(self) -> None:
        self.sock.close()
