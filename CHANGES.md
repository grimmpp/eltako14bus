# Release Notes
All notable changes to this project will be documented in this file.
This project adheres to [Semantic Versioning](http://semver.org/).

## 2.0.9 — 2026-12-10

- Added an explicit `A5_10_06.encode_priority_command()` API. Thermostat
  priority now has a documented wire-level command path that does not require
  the historical 40 °C constructor default as a sentinel.
- Added range validation for A5-10-06 temperatures with field-specific error
  messages.
- Corrected A5-12 automated-meter DB0 encoding so measurement channel, learn
  flag, data type and divisor occupy their documented non-overlapping bits.
  Added a scaled reading property and validation for all meter fields.
- Added bounded ESP3 transmit queues and machine-readable dropped-message
  transport metrics. Full queues now fail fast with `BufferError` instead of
  blocking a caller or the receive worker.
- Audited the requested `A5-01-03` and `A5-3F-70` additions. They remain
  intentionally unimplemented until a verified wire definition is available:
  current authoritative Eltako material identifies FTF65S with A5-02-05,
  while the issue descriptions alone are insufficient evidence for a new
  profile. No speculative alias was added.

- Normalize optional transport configuration values: passing `None` for the
  ESP2 message delay or ESP3 reconnect timeout now consistently selects the
  documented library default instead of propagating an invalid value to the
  transport loop.
- Applied the behavior consistently to `RS485SerialInterfaceV2`,
  `ESP2TCPSerialInterface`, `ESP3SerialInterface`, `ESP3TCPInterface` and
  `ESP3TCPTransport`.
- Added regression tests covering all affected ESP2 and ESP3 transports.

This change is independent of Home Assistant and preserves the existing
transport constructor APIs.

- Added public EEP `A5-20-01` support for Kieback&Peter MD15-FTL-HE
  bidirectional heating actuators, including valve position, temperature,
  battery, window, obstruction and service diagnostics.
- Added explicit controller telegram encoding for temperature setpoints,
  valve positions, room temperature feedback, summer mode and MD15 service
  flags.
- Added exact MD15 teach-in request/response support (`80 08 0A 87` /
  `80 08 0A F0`) through the library teach-in API.
- Added the MD15 device catalog entry, public profile documentation and
  conformance/negative tests. No Home Assistant-specific workaround was
  added.
- Corrected and completed the existing `A5-20-04` FKS-H profile using the
  official Eltako telegram layout, including DB1 actual temperature, DB0
  status selection, error codes, exact 0..100 valve-position encoding and
  teach-in payload `80 20 45 80`.
- Stored the official Eltako EEP Navigator workbook and added a coverage
  report. The matrix is fully covered except for the proprietary `A5-FF-7F`
  FMP3 direct-control profile; `F2-02-01` is documented as an alias of
  `F6-02-01`.

## 2.0.8 — 2026-12-06

- Stabilized the public EEP capability contract for external integrations:
  encodable profiles now expose deterministic payload lengths, constructor
  parameters, field aliases and JSON-safe default values.
- Added valid encoding defaults for A5-02 temperature variants, A5-38-08
  central commands, H5-3F-7F shutter commands and A5-10-06 controller data.
- Added capability metadata for the affected A5-04, A5-02, F6-05, A5-38 and
  H5 profiles, including valid ranges and command restrictions without
  changing the legacy ESP2 message APIs.
- Added generic consistency tests that instantiate every advertised encodable
  profile from its public defaults and verify its payload length.
- Preserved legacy constructor sentinel values used by existing integrations.

This patch contains no Home Assistant-specific workaround and preserves the
existing ESP2, ESP3 and EEP APIs.

## 2.0.6 — 2026-12-05

- Added the public `A5-3F-7F` FJ62/FJ62NP GFVS profile with documented 4BS
  runtime/command fields, validation, exact teach-in bytes and addressed ESP3
  conversion.
- Added explicit `gfvs_eep` catalog metadata so FJ62 status (`G5`), runtime
  sender (`H5`) and GFVS teach-in/control (`A5`) profiles remain distinct.
- Documented that ELTAKO's FJ62 GFVS telegram is encoded as ORG `0x07`
  (4BS) and transported as ESP3 RADIO_ERP1 RORG `0xA5`; it is not a D2/VLD
  profile and is not aliased to the H5 runtime profile.
- Added exact conformance vectors for seconds and 100-ms runtime modes,
  GFVS learn-mode flags, reserved-bit rejection, malformed payloads, invalid
  addresses and native ESP3 destination handling.
- The full automated suite passes with `388 passed, 2 skipped`; the two skips
  are intentional real-serial-hardware tests and require
  `ELTAKO_SERIAL_HARDWARE_TEST=1`.

This patch contains no Home Assistant-specific workaround and preserves the
existing ESP2, ESP3 and EEP APIs.

## 2.0.7 — 2026-12-06

- Fixed `DefaultEnum.__repr__` so enum values without a custom
  `_value_repr_` use the built-in `repr()` function instead of raising
  `UnboundLocalError`.
- Preserved representation formatting for custom value renderers and enum
  code/description fields. No JSON-specific behavior was introduced.

## 2.0.5 — 2026-12-03

- Added the public `H7-3F-7F` free RGBW/WWKW profile for FRGBW14, FRGBW71L
  and FWWKW71L, including validated 10-bit absolute dimming, relative
  channel masks, native addressed ESP3 conversion and exact teach-in/
  confirmation telegrams.

This patch contains no Home Assistant-specific workaround and preserves the
existing ESP2, ESP3 and EEP APIs.

## 2.0.4 — 2026-12-03

- Added the shared public `ESP3FrameTransport` protocol and canonical
  `ESP3TransportError`/`ESP3CommandError` types for native ESP3 integrations.
- Added explicit raw, semantic and response queue limits to threaded ESP3
  transports; full queues now drop without blocking the I/O reader.
- Serialized threaded ESP3 common-command transactions and added validation
  for command IDs and timeouts.
- Added optional `TransportMetrics` collection to native ESP3 serial/TCP
  interfaces and enriched D2-01 capability metadata with channel ranges,
  reserved values and specification references.
- Corrected D2-01-0D, -0F and -12 capability advertisements so non-metering
  profiles no longer expose measurement commands or fields.

This patch contains no Home Assistant-specific workaround and preserves the
existing ESP2 API.

## 2.0.3 — 2026-12-03

- Added the public `D2_01MeasurementUnit` and `D2_01Measurement` API for validated
  CMD 0x7 measurements in Ws, Wh, kWh, W and kW.
- Added explicit normalized values (energy in Wh, power in W) without silently
  interpreting reserved unit codes.
- Added D2-01 status and measurement query builders with channel validation and
  native ESP3 destination preservation.
- Added D2-01 response length, channel, output and unit validation plus
  machine-readable measurement capabilities for metering and NodOn profiles.

## 2.0.2 — 2026-11-30

- Added native thread-compatible `ESP3SerialInterface` and `ESP3TCPInterface` transports.
- Preserved fragmented-frame parsing, reconnect behavior, response handling and ESP2 callback compatibility.
- Preserved ESP3 RSSI when converting native radio telegrams to legacy ESP2 messages.
- Added native transport coverage for external integrations without an external ESP3 adapter.

## 2.0.1 — 2026-11-30

This patch release stabilizes the external EEP/profile contract introduced
after the initial 2.0.0 release.

- Added the public EEP/profile contract: deterministic canonical registry,
  machine-readable defaults and capabilities, explicit D2-01 command/channel
  validation, and the ESP3-only `VLDMessage.to_esp3_frame()` boundary. Existing
  ESP2 message APIs remain compatible.

## 2.0.0 — 2026-11-30

This is the first stable 2.x release. It promotes the 2.0.0rc1 line and
includes the final ESP3, NodOn and compatibility work completed after the
release candidate.

### Added

- Native ESP3 framing, packet models, RADIO_ERP1 parsing, command/event
  dispatching and reconnectable ESP3-over-TCP transport.
- Native ESP3 frame conversion for existing ESP2 messages through
  ESP3MessageAdapter.convert_esp2_to_esp3_frame(), without importing or
  parsing enocean's EEP.xml.
- Addressed ESP3 VLD transmission through convert_vld_to_esp3() and
  convert_vld_to_esp3_frame(), preserving destination IDs in ESP3 optional
  data.
- EEP D2-01-0E for metering electronic switches and smart plugs, including
  output, status and power/energy commands and responses.
- NodOn-relevant D2-01-0D, D2-01-0F and D2-01-12 profiles with channel and
  no-metering validation.
- Secure teach-in policy boundaries, UTE authorization/audit persistence,
  memory safety profiles, exact device-profile catalog validation and
  diagnostic transport metrics.
- Recording/replay tooling, bounded transport queues, callback-safe reconnect
  requests, LAN discovery, ESP3 USB stream decoding and runnable examples.

### Changed

- Canonical ESP2-over-TCP naming is now esp2_tcp; the old esp2_gateway path
  remains a compatibility re-export.
- D2-00-01 is now standards-correct; the former mislabeled D2-06-01 window
  handle decoder has an explicit migration path.
- The ESP3 adapter defaults to dependency-free native packet objects; legacy
  enocean packet construction is explicitly opt-in.
- Public compatibility, API/deprecation, EEP reference, SBOM and release
  documentation were expanded for the stable 2.x line.

### Fixed

- ESP2/ESP3 framing, classification and resynchronization edge cases.
- Reconnect deadlocks when reconnect is requested from transport callbacks.
- Lossy ESP2 conversion for native VLD receive paths.
- Missing release coverage for H5 subsecond shutter commands (DB0=0x0A) and
  Home Assistant ESP2/ESP3 compatibility contracts.

### Compatibility and known boundaries

- Existing ESP2 message constructors, serialization, EEP.find() identifiers
  and transport defaults remain compatible.
- The library does not import Home Assistant and does not implement
  cryptographic radio authentication or automatic teach-in enrollment.
- home-assistant-eltako must migrate its MGW-LAN path from the separate
  esp2_gateway_adapter to the native ESP3 transport to resolve Issue 204
  end-to-end; this release provides the library-side API and tests for that
  migration.
- Real hardware acceptance evidence for every gateway family remains an
  operational deployment responsibility.

## 2.0.0rc1

- Added the NodOn-relevant D2-01-0F (single-channel) and D2-01-12
  (two-channel) profiles, including channel and no-metering validation.

This release candidate contains the first protocol-focused v2 line. Existing
ESP2 message classes and their established constructors remain available; the
D2 correction below requires the documented migration for callers that used
the old mislabeled decoder.

### Release contents

#### Added

- Added the VLD profile `D2-01-0E` for metering smart plugs and electronic
  switches. The implementation decodes and encodes actuator output commands,
  status queries/responses, and power/energy measurement queries/responses;
  raw command fields remain available for applications that need the complete
  telegram.
- Added an opt-in `UTEAuthorizationPolicy` with sender, manufacturer, EEP and
  channel allow-lists, installation scope, bounded replay protection and
  immutable JSON-serializable audit records. The policy is fail-closed and does
  not enroll devices or perform bus I/O.
- Added versioned, atomic UTE audit persistence and an offline authorization
  example that requires no hardware or optional dependency.
- Added `MemorySafetyProfile` for protected memory rows, write-granularity
  constraints and devices that do not support rollback. Rejected plans and
  unsupported rollback requests fail before bus I/O.
- Added a standard-library SPDX 2.3 SBOM generator and checked-in dependency
  inventory covering optional transports, discovery, CLI and development
  packages.
- Added five reviewed, executable D2-01-0E conformance vectors transcribed from
  the official EEP 2.6.8 command tables, including command round-trip checks.

#### Changed

- Renamed the canonical ESP2-over-TCP transport module to
  `eltakobus.esp2_tcp` so its TCP transfer role is explicit. The former
  `eltakobus.esp2_gateway` module remains as a compatibility re-export.
- Added asynchronous `ESP3TCPTransport` for native ESP3 frames over TCP,
  including incremental framing, CRC validation, reconnect handling and direct
  compatibility with `ESP3Dispatcher`.
- Added runnable examples for ESP2 serial, ESP3-over-TCP, LAN discovery and
  offline EEP decoding, plus an index describing the hardware and dependency
  requirements of every example.
- Exported UTE authorization and memory safety APIs from their explicit modules
  and the package root without changing existing session constructors or
  transport contracts.
- Extended the documentation index, roadmap, roadmap status, refactoring
  checkpoint, UTE session guide, memory-session guide and EEP reference with
  the new safety, authorization, dependency and D2 profile boundaries.
- CI and release workflows now regenerate and structurally validate the SPDX
  SBOM alongside compilation and package checks.
- CI and release workflows now validate the EEP reference and device catalog;
  catalog validation rejects unknown profiles, malformed address counts,
  incomplete PCT14 mappings and duplicate rows.
- Added non-blocking `request_reconnect()` controls for ESP2-over-TCP and
  ESP3-over-TCP. Reconnect requests from transport callbacks no longer join or
  deadlock the worker/reader task.
- Added deterministic bounded-input parser robustness tests covering random
  ESP2/ESP3 stream chunks, retained-error limits, noise recovery and corrupted
  frames.
- Added `eltakotool.py record` and offline `replay` commands using the versioned
  virtual-bus JSON recording format.
- Added optional bounded receive queues to serial, ESP2/TCP and ESP3/TCP
  transports so applications can apply explicit backpressure.
- Added an independently sourced D2-00-01 Message-A vector from EEP 2.6.8.
- Added a fail-closed `SecureTeachInPolicy` boundary for gateway- or
  cryptography-backed proof verification without implementing or simulating a
  cryptographic primitive.
- Added an evidence-backed `MemorySafetyProfileCatalog` for exact device and
  firmware profile selection; unverified or unknown profiles fail closed.
- Added static-quality configuration for Ruff and mypy, deterministic message
  classification fuzz coverage, a protocol benchmark tool, and a documented
  public API/deprecation policy for the stable 2.x line.

#### Tests and compatibility

- Added focused regression coverage for D2-01-0E command bit layouts, status
  decoding, measurement decoding and EEP registry lookup.
- Added UTE authorization tests for allow-lists, replay rejection,
  fail-closed behavior, authorizer failures, package exports and audit
  persistence.
- Added memory-session tests proving protected rows, unaligned writes and
  unsupported rollback are rejected without exchanges on the bus.
- Added secure-proof, profile-catalog and gateway-diagnostics coverage for
  missing/expired proof, verifier failure, evidence requirements and embedded
  transport metrics.
- Existing ESP2/ESP3, UTE, EEP, memory-session and device-registry APIs remain
  backward compatible; secure radio authentication and automatic teach-in
  enrollment remain outside this library-level release.

### Fixed

- Corrected the former `D2-00-01` decoder, which actually implemented the
  `D2-06-01` window-handle and multisensor layout. The sensor decoder is now
  registered as `D2-06-01`; the standards-correct `D2-00-01` decoder supports
  documented room-control-panel messages A through E with corrected byte order.
- Changed FMMS44SB/FMS55SB/FMS55ESB/FMS65ESB catalog defaults to `D2-14-41`
  and exposed their documented NFC-selectable D2 alternatives as extra rows.

### Documentation and tests

- Added device-specific `MemorySafetyProfile` constraints for protected rows,
  write granularity and explicitly unsupported rollback, all rejected before
  destructive I/O. Added versioned atomic persistence for UTE authorization
  audit trails.
- Added CI and release SBOM generation with SPDX 2.3 structural validation.
- Added an opt-in UTE authorization policy with fail-closed sender,
  manufacturer, EEP and channel checks, installation scope, bounded replay
  protection and immutable JSON-serializable audit records. Existing UTE
  session and registry APIs remain compatible; authorization does not enroll
  devices or perform bus I/O.
- Added passive LAN gateway discovery for the `SmartConn`, `EUL` and
  `Virtual-Network-Gateway-Adapter` mDNS services. The optional `discovery`
  extra uses `zeroconf`; imports remain dependency-free until discovery starts.
- Added ESP2/ESP3 tutorials, runnable examples and the `eltakotool.py
  lan_scan` command for JSON or human-readable LAN gateway discovery.
- Added a read-only `examples/esp3_usb_stream.py` example for decoding native
  ESP3 packets directly from a USB serial port without `enocean`.
- Extended passive transport diagnostic snapshots with opt-in cumulative
  `TransportMetrics` data when a transport was explicitly instrumented.
- Made the changelog update an explicit required exit criterion for every
  roadmap iteration, including documentation, test and refactoring rounds.
- Added an explicit JSON-backed `LearnedDeviceRegistry` for accepted UTE
  associations with versioned schema validation and atomic persistence.
- Added `docs/INDEX.md` as the structured documentation entry point with
  recommended reading paths and short descriptions of all guides.
- Aligned the roadmap and UTE documentation with the new opt-in persistence
  boundary: storage is available, while authorization and secure teach-in stay
  explicit application responsibilities.
- Reworked mixed ESP2 message classification to select decoders from validated
  wire-format markers instead of probing every message class with exceptions.
- Refreshed the roadmap and status with post-RC milestones for secure teach-in,
  memory safety, EEP conformance, transport resilience, quality automation and
  explicit backward-compatibility acceptance gates.
- Updated the README with the current release-line capabilities, documentation
  entry point, safety boundaries, testing instructions and release workflow.
- Added a gateway overview covering FAM14, FGW14-USB, FAM-USB, USB300, ESP3,
  LAN, ESP2-over-TCP and CoAP transports, including baud rates, capabilities,
  usage examples and the passive LAN discovery boundary.
- Removed the obsolete `enocean` runtime/development dependency and the unused
  ESP3 extra. Native ESP3 framing, packet models and radio conversion are now
  the supported path. `ESP3MessageAdapter` keeps its public conversion methods
  and packet attributes; applications needing a concrete legacy `enocean`
  packet can opt in with an explicit factory after installing that package.

- Documented the A5-38-08 switching lock semantics directly in the EEP code,
  metadata reference, and regression tests.
- Added A5-38-08 gateway commands for setpoint shift, basic setpoint, control
  variable override, fan-stage selection and common blind/shutter control,
  with backward-compatible encode/decode tests.
- Added a detailed library roadmap covering ESP3, VLD, transactions, teach-in,
  virtual-bus testing, diagnostics and project boundaries.
- Added a persistent roadmap status and hand-off document describing the
  implementation state, validation baseline and continuation procedure.
- Documented recurring refactoring checkpoints as a required part of the
  roadmap implementation methodology.
- Documented the future folder-structure strategy: thematic subpackages may
  be introduced with compatibility-preserving re-export shims for old imports.
- Added a dependency-free declarative VLD field engine with strict encoding,
  scaling, units, enums and explicit reserved/error values.
- Added an incremental ESP3 framing parser with CRC validation, bounded input,
  noise recovery and lossless raw packet sections.
- Added a shared incremental ESP2 frame parser and refactored the ESP2 TCP and
  threaded serial receivers to use it, preserving their public interfaces and
  echo-suppression behavior.
- Added architecture documentation comparing the implementation with the
  independent `kipe/enocean` and `fruggy83/openocean` projects.
- Added native ESP3 semantic packet models and a serialized asynchronous
  dispatcher with response/event/radio separation and diagnostics.
- Added opt-in compatibility schemas for D2-06-01, D2-14-40 and D2-14-41;
  existing EEP classes and result objects remain unchanged.
- Added generic UTE query/response models and an explicit fail-closed teach-in
  session; no automatic enrollment or response is performed by parsing alone.
- Added safe opt-in memory sessions with dry-run, explicit confirmation,
  read-back verification and best-effort rollback.
- Added structured JSON-serializable diagnostics snapshots and a provenance-
  aware offline conformance-vector test framework.
- Added opt-in declarative D2-00-01 schemas for variants A-E without changing
  the existing decoder API.
- Added passive LAN-gateway mDNS discovery for SmartConn, EUL and
  Virtual-Network-Gateway-Adapter. Zeroconf is lazy and available only through
  the optional `discovery` extra; discovery never opens a gateway connection or
  sends telegrams.

## 1.0.1

### Fixed

- Updated the CoAP extra from obsolete `aiocoap 0.4a1` to a Python 3.10–3.14
  compatible release range and made the optional CoAP import lazy.
- Fixed CI push coverage for the repository's `master` branch.
- Added clean source-archive manifests and release-time package-version checks.
- Removed deprecated setuptools `tests_require` metadata and the deprecated
  license classifier warning.

### Added

- Added Eltako profiles `A5-13-02`, `A5-13-04`, `A5-14-01`, `A5-14-03`,
  `A5-14-05`, `A5-14-07`, and `A5-14-08`, including Eltako-specific bit
  layouts, scaling, metadata, error codes, and round-trip tests.
- Added ESP3/VLD support for `D2-00-01`, `D2-14-40`, and `D2-14-41` through
  the protocol-neutral `VLDMessage` type. Reserved/error values remain
  available as raw attributes and are not silently converted to physical
  values.
- Added the corresponding FWS61, FSU55D/FSU65D, eTronic, FFGB-hg, and
  FMMS44SB/FMS55SB/FMS55ESB/FMS65ESB entries to the independent device catalog.

## 1.0.0

### Added

- Portable gateway constants, passive serial-port scanning, protocol identity
  parsers, and reusable discovery/memory diagnostics in `eltakobus.const`,
  `eltakobus.gateway_scan`, `eltakobus.gateway_identity`, and
  `eltakobus.diagnostics`.
- Hardware-independent unit tests for the new gateway helpers.
- Added EEP `A5-02-05` for pure temperature sensors such as STM 330, including
  the official 0 to 40 °C scaling, metadata, validation, and regression tests.
- Added EEP `A5-07-03` for occupancy, supply voltage, and 10-bit illumination.
- Added the missing standard profiles `A5-02-01` through `A5-02-1B` (where
  applicable), `A5-02-20`, `A5-02-30`, `A5-06-03`, and `A5-07-02` from EEP
  2.6.7, including their documented bit layouts and physical ranges.
- Added EEP `F6-05-02` for smoke-detector alarm and low-battery status.
- Added Eltako catalogue profiles `A5-06-02`, `A5-09-05`, `A5-14-09`,
  `A5-14-0A`, `A5-20-04`, and
  `F6-05-01`, and aligned `A5-02-05` and `A5-30-03` with Eltako's inverted
  temperature scaling and status markers.
- Documented triage of upstream Home Assistant Eltako issues and the boundary
  between library-level and Home-Assistant-specific changes.

- Corrected the project licensing to the original LGPLv3-or-later terms,
  preserved the accompanying GPLv3 text required by LGPLv3, and clarified
  original and current author attribution.
- Added pull-request/push CI across Python 3.10–3.14 with unit tests,
  compilation checks, distribution builds, and `twine` metadata validation.
- Hardened the release workflow by testing declared package extras, validating
  build artifacts, and checking wheel installation before PyPI publication.
- Synchronized `requirements.txt` with the declared serial, CoAP, ESP3, test,
  and build dependencies; removed the unrelated `serial` package and the
  standard-library `asyncio` entry.
- Expanded offline replay coverage to all recorded memory rows, discovery
  frames, passive telegrams, switch-state results, and TCP-adapter input.
- Added `ESP2TCPSerialInterface` (also available as the upstream-compatible
  `ESP2TCP2SerialCommunicator`) for ESP2-over-TCP gateway adapters, including
  framed telegram parsing, asynchronous exchanges, callbacks, clean stop,
  and automatic reconnect.
- Added optional `ESP3MessageAdapter` support (`pip install .[esp3]`) with
  standards-compliant seven-byte RADIO_ERP1 optional data, defensive response
  conversion, and logging/ignoring of malformed ESP3 packets.
- Added structured metadata for all registered EEP profiles.
- Added the HA-independent `eltakobus.device_catalog` with the Eltako/EnOcean
  device list, gateway descriptions, receive/sender EEP mappings, PCT14
  programming hints, address counts, and device-name normalization.
- Added catalog lookup helpers (`find_hw_type`, `describe_gateway_type`,
  `devices_for_eep`, and `eep_device_mapping`) with unit tests.
- Added HA-independent Eltako teach-in support with the documented sender
  payloads, outgoing 4BS message builder, and links from sender EEPs to
  catalog devices in `eltakobus.teach_in`.
- Added dedicated Eltako telegram tests for FTF65S, FHD65SB, FLT58, FKS-H,
  FHMB/FRWB, FFGB/mTronic, FWS81, FRW, gateway switching, and shutter
  status/command markers.
- Added Home Assistant integration compatibility tests covering all imported
  EEP classes, constructor contracts, enum helpers, and common outgoing
  telegrams.
- Added `EEPMetadata` and `EEPFieldMetadata` with names, descriptions, ORG
  identifiers, units, logical value ranges, data types, and enum values.
- Added `EEP.get_metadata()` and JSON-friendly `EEPMetadata.as_dict()`.
- Added developer documentation for using, testing, and extending the library.
- Added a full command-line reference for `eltakotool.py` to the developer
  guide, and an `eltakotool.py --version` flag.
- Added `eltakotool.py benchmark ADDRESS`, measuring forced-poll
  request/response performance across several `delay_message` values and
  recommending the fastest delay meeting a minimum success rate.
- Added `tests/eltakotool_test.py`, covering argument parsing, the
  `benchmark` command's delay/rate measurement, and the `fakefam` command's
  serial/socket fallback.

### Fixed

- Fixed A5-10-03 target-temperature decoding and encoding to honor the
  documented 8 °C lower bound.
- Corrected the A5-06-03/A5-07-03 10-bit illumination layout: DB2 contains
  the two most significant bits and DB1 the eight least significant bits.
- Corrected A5-04-03 to use the official humidity-in-DB3 and 10-bit
  temperature-in-DB2/DB1 layout; added an independent OpenOcean comparison
  report and raw-payload regression coverage.
- `eltakotool.py --serial_lib_version 1` no longer crashes with a
  `NameError`: the option now parses as `int`, matching the `--baud_rate`
  option, which previously compared a string against `1`/`2` and left `bus`
  unassigned.
- `eltakotool.py fakefam` no longer crashes: it passed an unsupported `loop=`
  keyword argument to `asyncio.start_unix_server()`/`asyncio.start_server()`,
  and fell through into dead code referencing an undefined variable after a
  successful serial connection closed. `fakefam` now also honors
  `--baud_rate` instead of always using 57600.

### Compatibility

- Existing EEP constructors, encoders, decoders, and `EEP.find()` behavior are
  unchanged.
- H5-3F-7F keeps its existing three-argument whole-second constructor and now
  optionally supports 100-ms movement-time resolution.
- Metadata containers use immutable standard-library named tuples and add no
  runtime dependency.

### Packaging

- Source distributions and wheels include `eltakobus` only; repository tests
  and hardware fixtures remain available in the source tree but are excluded
  from installed library packages.

## Bug fix in initializing EEP A5-10-06 HeatingCooling

## 0.0.81 Echo Tests are made optional for serial connection.

## 0.0.80 New EEP added A5_09_04 CO2TemperatureHumiditySensor

## 0.0.79 Broken message handling fixed

## 0.0.78 Additional type for FSB14 added

## 0.0.77 Prettified broken telegram logs

## 0.0.76 Print parse error of broken packages

## 0.0.75 repeater mode functions added

## 0.0.74 Exception handling in serial thread extended

## 0.0.73 Added functions for discovery of devices
* Added functions for discovery of devices
* fixed blocking sleep function

## 0.0.68 Added helper functions for AddressExpression

## 0.0.67 updates b2s so that other objects of the same address can be printed as well

## 0.0.66 Fixed EEP A5-04-02 and added default values for EEPs

## 0.0.65 Added command to query for gateway base id and version

## 0.0.64 Refactored A5_10_06 (Heating and Cooling)
* Refactored A5_10_06 (Heating and Cooling)
* Cleaned up devices.py

## 0.0.63 Write sender with EEP F6-02-01 into actuator improved.
* Writing sender into actuator list with EEP F6-02-01/02. default: left push button

## 0.0.62 Added device FSR14M-2x 

## 0.0.61 Added EEP F6-01-01 for one-/push-button switch

## 0.0.59 Added EPP A5-10-03 for thermostat

## 0.0.57 Improved FTD14 handling

## 0.0.56 Added Sensor support for FTD14
- Sensors/Memory list of FTD14 can be read out

## 0.0.55 Added device FTD14
- Added device Telegram Duplicator (FTD14) which is a bus gateway

## 0.0.54 Added device FHK14 and F4HK14
- Added device FHK14 and F4HK14
- Changed slightly discovery mechanism of devices. (More than one type id can be added to identify device type)

## 0.0.53 Detection for FDG14 added
- Improvements to detect devices and added detection for FDG14 (DALI)

## 0.0.52 Unit Tests introduced
- Added initial unit test 
- Added test executing as part of release process

## 0.0.51
- Added EEP A5-30-01 and A5-30-03 for Digital Inputs

## 0.0.50
- Improved device programmability and added FAE14SSR and FMZ14

## 0.0.49
- Bug fixes/cleanup in EEPs

## 0.0.48
- Added EEP A5-0-03

## 0.0.47
- Made A5-08-01 compatible and fixed but

## 0.0.46
- added auto_reconnect as optional
- added more configuration possibility to RS485SerialInterfaceV2
- automatic release pipeline added

## 0.0.42
- Stabilized unlock and lock of FAM14

## 0.0.41
- Added get_all_sensors for FSB14 and FMZ14

## 0.0.40
- fixed message overflow in fgw14-usb. RS485 bus is working with 9600 and baudrate can be set to 57600 for FGW14-USB. When sending many message (ca. 12) in a row the buffer of FGW14-USB is flowing over.
- Added EEP H5-3F-7F for ensuring switches are programmed for cover (FSB14)

## 0.0.39
- status changed handler to serial connector added

## 0.0.38
- reconnect function for serial communication added

## 0.0.37
- extentions for management tooling

## 0.0.36
- fix of occupancy sensor (EEP A5-07-01)

## 0.0.35
- Status messages for temperature and humidity sensor (EEP A5-04-01) added
- Status messages for occupancy sensor (EEP A5-07-01) added

## 0.0.34
- Corrected telegram signals for window handle positions.

## 0.0.33
- new serial communication added which is running in a thread instead of event loop and which can automatically recover after connection loss.

## 0.0.32
- Changes for devices and sensor discovery added.

## 0.0.31
- Added parameter for baud rate.

## 0.0.30
- Status message for temperature actuator/sensor added. (EEP A5-10-06 and A5-10-12)
- Status message for air quality sensor added. (EEP A5-09-0C)

## 0.0.28
- Temperature and Humidity Sensor for EEP A5-04-02 added

## 0.0.27
- Bug Fix - Out of Memory: Range of device memory was not fitting.
- GFVS codes added so that automation software can use triggers in a generic manner.

## 0.0.26
- Refactoring and introduction of FGW14 communication

## 0.0.9
- Transferred from [GitLab eltakobus](https://gitlab.com/chrysn/eltakobus) library project to GitHub
