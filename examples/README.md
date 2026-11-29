# Examples

Run examples from the repository root with `python -m examples.<name>`.

| Example | Purpose | Hardware/network |
| --- | --- | --- |
| `esp2_serial_bus` | Connect to FAM14/FGW14-USB over serial and issue a discovery request | ESP2 serial gateway |
| `esp2_tcp_gateway` | Connect to an ESP2-over-TCP gateway | ESP2 TCP gateway |
| `esp3_tcp_gateway` | Receive native ESP3 radio telegrams over TCP | ESP3 TCP gateway |
| `discover_lan_gateways` | Passively discover LAN gateway endpoints via mDNS | LAN + `discovery` extra |
| `decode_eep` | Decode one captured ESP2 telegram with a selected EEP | Offline |
| `esp3_decode_stream` | Decode hexadecimal ESP3 stream chunks from stdin | Offline |
| `esp3_usb_stream` | Read native ESP3 frames from USB without transmitting | ESP3 USB + `serial` extra |
| `ute_authorization` | Exercise fail-closed UTE authorization and replay protection | Offline |
| `eltakotool.py record` | Record received ESP2 telegrams to versioned JSON | Serial/CoAP transport |
| `eltakotool.py replay` | Inspect a JSON recording without hardware | Offline |

Hardware examples never assume a device address or perform a destructive
operation. Review addresses, gateway type and EEP configuration before using
them in an installation.
