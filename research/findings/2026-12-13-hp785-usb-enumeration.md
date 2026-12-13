# HP785 on USB: passive enumeration (2026-12-13, the host Mac)

Method: ioreg and a libusb descriptor read (pyusb 1.3.1). **No interface claimed and no HRNP/RCP frame sent.**

- VID **0x238B**, PID **0x0A11**, product "DMR Radio", vendor "Hytera Communications", bcdUSB 2.00, bcdDevice 0x0000, device class 2 (composite; macOS attaches AppleUSBCDCCompositeDevice), 1 configuration.
- Exposed: **interface 2**, class FF/FF/FF, with bulk **EP 0x01 OUT** and **0x81 IN** (64-byte packets) and interrupt **EP 0x82 IN** (8 bytes).
- **Resolves the endpoint conflict:** this matches the HP780 capture (interface 2, EP 0x01/0x81). HYRPS's (0x0A11, EP 4) entry does not apply to the HP785 (V). The same PID covers HP780 and HP785.
- Google Chrome had two `AppleUSBHostDeviceUserClient` connections open on the device at enumeration time. Close Chrome (or the WebUSB page) before claiming the interface.
- Model ID string not yet read (needs RCP 0x0205).
