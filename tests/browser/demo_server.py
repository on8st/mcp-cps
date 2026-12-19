# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 on8st
"""The dashboard on two fake radios and a throwaway configuration folder, for the browser tests and for a look.
No real radio, no owner data: fictional repeaters (ON0X..., no network), and with --cps=<radiodata.bin> the fake
radios carry the CPS factory images (every setting record; read from your own CPS install, never redistributed).
Keep open writes its reopens to <workdir>/reopens.log instead of opening a browser.
With --serial: a simulated DM-32 (WaveX) and a UV-5R Mini on two serial cables (decision 0009).
Usage: python tests/browser/demo_server.py <workdir outside the checkout> <port> [--fresh] [--keep] [--cps=FILE] [--serial]"""
import shutil
import sys
import time
from pathlib import Path

sys.path[:0] = ["src", "."]
from hytera_sdk import image as I  # noqa: E402
from hytera_sdk.service import Device, Service  # noqa: E402
from tests.fixtures import synth  # noqa: E402
from tests.mocks.fakeradio import FakeRadio  # noqa: E402

work, port = Path(sys.argv[1]), int(sys.argv[2])
if "--fresh" in sys.argv and work.exists():
    for sub in ("data", "my-radios"):
        shutil.rmtree(work / sub, ignore_errors=True)
work.mkdir(parents=True, exist_ok=True)
CPS = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--cps=")), None)
if CPS:   # the CPS factory images (from the user's own CPS install; local only, never committed): all settings records
    from hytera_sdk.radiodata import RadioData
    rd = RadioData.load(CPS)
    hp, hm = rd.plain("HP785-00000000-M0000C-U1-0-G"), rd.plain("HM785-00000000-00000C-U1-H-F")
    radios = {("usb", 1, 1): FakeRadio(I.pack(hp), "HP785-00000000-M0000C-U1-0-G", b"SN-HP"),
              ("udp", "10.0.0.5", 30001): FakeRadio(I.pack(hm), "HM785-00000000-00000C-U1-H-F", b"SN-HM")}
else:
    radios = {("usb", 1, 1): FakeRadio(I.pack(synth.build("HP785-000G0000-MB00DC-Uv-0-")), "HP785-000G0000-MB00DC-Uv-0-G", b"SN-HP"),
              ("udp", "10.0.0.5", 30001): FakeRadio(I.pack(synth.build("HM785-000G0000-MB00DC-Uv-0-", n_extra=5)),
                                                     "HM785-000G0000-MB00DC-Uv-0-A", b"SN-HM")}


def factory(conn):
    return radios[(conn["kind"], conn.get("bus", conn.get("host")), conn.get("address", conn.get("port")))]


s = Service(work / "data", transport_factory=factory)
s.devices.clear()
s.devices["usb:1-1"] = Device("usb:1-1", {"kind": "usb", "bus": 1, "address": 1})
s.add_network_device("10.0.0.5", 30001)
s.discover = lambda: []
s.read_device("usb:1-1")
cfg = work / "my-radios"
cfg.mkdir(exist_ok=True)
from hytera_mcp import dashboard  # noqa: E402
from hytera_sdk import settings as SS  # noqa: E402
from mcp_cps import build as B  # noqa: E402
from mcp_cps.configstore import ConfigStore  # noqa: E402
from mcp_cps.repeaters import api  # noqa: E402

st = ConfigStore(cfg)
if "portable" not in st.files("devices"):
    B.template_from_codeplug(st, s.codeplug("usb:1-1"), "portable-radio", "portable", source="demo")
    t = st.load("templates", "portable-radio")              # decision 0008: the settings live in the model layer
    st.save("templates", "model-hp785", {"comment": "every HP785", "common": {}, "settings": t.pop("settings", {})})
    st.save("templates", "portable-radio", t)
    st.bind("portable", s._device("usb:1-1").radio_id, s.codeplug("usb:1-1").model)
    st.upsert_contact("talkgroups", {"name": "TG 9", "call_type": "group", "dmr_id": 9})

FICTIONAL = [  # invented callsigns and places (ON0X...), plausible frequencies
    {"callsign": "ON0XA", "mode": "DMR", "output_hz": 439112500, "input_hz": 431512500, "lat": 51.05, "lon": 4.40,
     "town": "Demo-Noord", "colour_code": 1, "talkgroups": {"1": [206]}, "source": "demo"},
    {"callsign": "ON0XB", "mode": "FM", "output_hz": 145662500, "input_hz": 145062500, "lat": 50.90, "lon": 4.60,
     "town": "Demo-Oost", "ctcss_access": "79.7", "source": "demo"},
    {"callsign": "ON0XC", "mode": "DMR", "output_hz": 438412500, "input_hz": 430812500, "lat": 50.80, "lon": 4.20,
     "town": "Demo-Zuid", "colour_code": 1, "source": "demo"},
    {"callsign": "ON0XD", "mode": "FM", "output_hz": 438662500, "input_hz": 431062500, "lat": 51.20, "lon": 4.00,
     "town": "Demo-West", "ctcss_access": "131.8", "source": "demo"},
]


def fake_find(near, radius_km=30, modes=("DMR", "FM"), **kw):
    from mcp_cps.repeaters import geo
    lat, lon = geo.parse_location(near)
    out = []
    for r in FICTIONAL:
        d = geo.km(lat, lon, r["lat"], r["lon"])
        if d <= radius_km and r["mode"] in modes:
            out.append({**r, "distance_km": round(d, 1), "area": "Demo"})
    out.sort(key=lambda x: x["distance_km"])
    return {"near": near, "radius_km": radius_km, "count": len(out), "repeaters": out, "countries": ["BE"],
            "sources": {"demo": "fictional demo data"}, "terms": {}}


api.find = fake_find
from baofeng_sdk.service import SerialService  # noqa: E402
from mcp_cps.radios import Radios  # noqa: E402
svc = Radios(s, SerialService(work / "data", ports=lambda: []))     # the demo never looks at real serial ports
if "--serial" in sys.argv:   # decision 0009: a DM-32 (adopted as dm32) and a cable with a UV-5R Mini nobody read yet
    from baofeng_sdk.sim import MiniSim, WavexSim
    from hytera_mcp.webapp import App
    from tests.test_baofeng import dm32_plan
    sims = {"/dev/cu.usbserial-DEMO1": WavexSim(), "/dev/cu.usbserial-DEMO2": MiniSim()}
    serial = SerialService(work / "data", link_factory=lambda p: sims[p], ports=lambda: list(sims))
    svc = Radios(s, serial)
    if "dm32" not in st.files("devices"):
        serial.discover()
        did = serial.read_device("cable:cu.usbserial-DEMO1")["id"]
        res = serial._stage(did, serial.target(did, dm32_plan())[0], dm32_plan())
        serial.commit(res["token"], serial.approve(res["token"], "demo")["confirm_phrase"])
        App(svc, st).adopt(did, "dm32")
log = work / "reopens.log"
print(dashboard.start(svc, port, config_dir=str(cfg), keep_open="--keep" in sys.argv,
                      opener=lambda url: log.open("a").write(f"{time.time():.0f} {url}\n")), flush=True)
while True:
    time.sleep(3600)
