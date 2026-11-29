# Dependencies, alternatives and license overview

The package core is implemented with the Python standard library. A minimal
installation can parse ESP2/ESP3, decode EEPs, use UTE authorization,
transactions, replay and diagnostics without third-party packages.

## Optional dependencies

| Extra / package | Why it is needed | Can it be avoided? | License in current metadata |
| --- | --- | --- | --- |
| `serial`: `pyserial`, `pyserial-asyncio` | Serial ports and the async serial worker for FAM14/USB adapters. | Yes for offline parsing, virtual buses, TCP and CoAP. Physical serial needs these packages or an application-owned transport adapter. | BSD |
| `coap`: `aiocoap` | CoAP transport for gateways exposing the raw CoAP endpoint. | Yes: use serial, ESP2-over-TCP, or implement the small async `BusInterface` contract. | MIT (verify installed metadata) |
| `discovery`: `zeroconf` | Passive mDNS discovery for supported LAN gateway families. | Yes: configure host/port manually or use another discovery mechanism. | LGPL-2.1-or-later (verify installed metadata) |
| `eltakotool`: `PyYAML` | YAML device/bus configuration used by legacy CLI/device helpers. | Yes: use protocol modules directly with Python objects/JSON. | MIT |
| `eltakotool`: `pyxdg` | XDG directories for CLI configuration/cache locations. | Yes: pass explicit paths or replace the CLI launcher. | LGPL-2 (PyPI metadata) |

The exact accepted version constraints are authoritative in [`setup.py`](../setup.py).
`requirements.txt` is a development convenience file and currently installs
all optional groups plus test/build tools; it is not the minimal runtime set.

## Development-only packages

`pytest` runs the test suite. `build` creates source/wheel distributions and
`twine` validates their metadata. `setuptools>=61` is the PEP 517 build-system
requirement. These are not runtime dependencies.

## SBOM and update procedure

[`SBOM.spdx.json`](SBOM.spdx.json) is the current SPDX 2.3 inventory. It lists
all dependencies declared in `setup.py`, their constraints, and installed
versions/licenses when available. Missing optional packages remain listed with
`NOASSERTION (not installed)` rather than disappearing from the inventory.

Regenerate it from the repository root after changing dependency declarations
or the development environment:

```sh
python3 tools/generate_sbom.py
```

The generator uses only the standard library. License fields come from package
metadata and should be reviewed against upstream licenses before redistribution.
The project itself is licensed under LGPL-3.0-or-later; see
[`LICENSE-GPL-3.0`](../LICENSE-GPL-3.0).
