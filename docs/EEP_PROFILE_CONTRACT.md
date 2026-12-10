# Public EEP/profile contract

External integrations should use the registry and capability API instead of
walking `EEP.__subclasses__()`:

```python
from eltakobus.eep import EEP

profile = EEP.find("D2-01-0E")
defaults = profile.default_values()
capabilities = profile.capabilities()
message = profile(**defaults)
```

`EEP.registry()` returns a deterministic mapping of canonical EEP identifiers
to profile classes. `EEP.all_profiles()` returns the same profiles in sorted
order and each `eep_string` occurs exactly once. `EEP.find_all()` returns the
same canonical tuple, optionally filtered by identifier. The older
`EEP.profiles()` and `EEP.find()` APIs remain available.

Every public profile exposes `default_values()` and `metadata.default_values`,
as well as `capabilities()` with EEP identifier, RORG, decode/encode support,
transport, payload lengths, defaults, channel ranges, reserved values,
deprecation/reference information and field metadata. Field ranges and enum
values are available through `metadata.fields`. Capability dictionaries are
JSON-safe and deterministic; command mappings use string keys after JSON
normalization.

For an encodable profile, `default_values()` is an executable contract: the
mapping can be passed to the profile constructor and `encode_message()` must
succeed. `capabilities()["payload_lengths"]` contains the resulting payload
length(s), while `constructor_parameters` and `field_aliases` make the
integration-facing names explicit even where a legacy implementation uses a
different metadata name. This is intentionally a library-level contract and
does not require importing Home Assistant.

The contract currently covers the common sensor/controller families as well as
the previously incomplete A5-38-08 central command and H5-3F-7F shutter
profiles. A5-02 variants publish a lower-bound temperature default so every
profile-specific range is valid. Existing constructor sentinel values such as
`mode=0` and `priority=0` remain accepted for compatibility; new callers
should use the advertised valid defaults.

## D2-01 actuator profiles

`D2-01-0D`, `D2-01-0E`, `D2-01-0F` and `D2-01-12` advertise a valid default
`command=1` (`SET_OUTPUT`). Channels are constrained by the profile: 0 for
the single-channel profiles and 0..1 for `D2-01-12`. Status and measurement
responses are decode-only; output, status-query and supported measurement-query
commands are encodable according to the profile.

These profiles produce `VLDMessage`, which is ESP3-only. They must be sent
through the explicit boundary:

```python
frame = message.to_esp3_frame(destination=bytes.fromhex("051C0D4F"))
# or: ESP3MessageAdapter().convert_vld_to_esp3_frame(message, destination=...)
```

The destination is a four-byte ESP3 address. VLD has no semantically correct
ESP2 serialization and therefore intentionally has no `serialize()` method.
Decode-only D2 sensor profiles advertise `encodable=False` and their supported
payload lengths without pretending that they can be transmitted.

## A5-20-01 MD15 bidirectional heating actuator

`A5-20-01` is available through `EEP.find("A5-20-01")` and is a native ESP2
4BS profile. `decode_message()` exposes the MD15 status telegram, including
valve position, internal temperature, battery state, window-open detection,
temperature-sensor failure, obstruction and emergency/self-controlled mode.
The explicit `encode_control_message()` API builds the controller-to-actuator
telegram; it supports both temperature-setpoint and valve-position operation,
room-temperature feedback, summer mode and the documented service flags.

The MD15 teach-in request is `80 08 0A 87`; the public
`build_teach_in_message(address, "A5-20-01")` helper creates it. The response
is `80 08 0A F0` and is available through
`build_teach_in_confirmation_message()` or
`A5_20_01.encode_teach_in_response()`. The profile uses no Home Assistant
specific types or behavior.

The library catalog maps the Eltako variants `FKS-E`, `FKS-MD15` and `FKS-SV`
to `A5-20-01` for both received status telegrams and outgoing controller
telegrams. The FKS-E documentation uses the same DB3..DB0 layout: DB3 is
either valve position or temperature setpoint, DB2 is the inverted room
temperature, and DB1 selects the control function.

`A5-20-04` is the distinct FKS-H profile. It reports valve position in DB3,
actual temperature in DB1, and selects DB2 as feed temperature (`DB0=0x08`),
setpoint temperature (`DB0=0x0A`) or error code (`DB0=0x09`). Its documented
teach-in payload is `80 20 45 80` and is available through the public teach-in
helpers.

The dedicated convenience function `build_fks_h_teach_in_message(address)`
is available for callers that do not want to resolve the EEP name manually.
`A5-20-04` does not inherit from or reuse the `A5-20-01` profile class; the
two profiles have separate metadata, field ranges, status markers and wire
semantics.

`D2-01-0E` additionally advertises `supports_measurement`,
`supports_power_measurement`, `supports_energy_measurement`, `channel_count`
and `supported_measurement_units` through `EEP.capabilities()`. The three
non-metering profiles advertise measurement support as false; their channel
counts are 1, 1 and 2 respectively.

CMD 0x7 responses can be consumed through the public
`D2_01MeasurementUnit` and `D2_01Measurement` types. Reserved unit codes are
rejected. The wire value is not scaled by the EEP; the helper only provides an
explicit normalized view (energy in Wh, power in W).

## H7-3F-7F free RGBW/WWKW profile

`H7-3F-7F` is the library name for Eltako's free `07-3F-7F` profile. The
manufacturer describes it as ORG `0x07` with four DB3..DB0 bytes, so it uses
`Regular4BSMessage` and is not a D2 VLD profile. `Free3F7FDeviceType.FRGBW`
supports red, green, blue and white; `Free3F7FDeviceType.FWWKW` supports warm
white and cold white. Absolute channel commands use 10-bit values `0..1023`;
relative commands use `Free3F7FChannel` masks and an explicit speed byte.
The capability contract reports the wire transport as `ESP2`/ORG `0x07` and
sets `native_esp3=true` because the same four-byte payload can be wrapped in
an addressed native ESP3 RADIO_ERP1 frame.

`build_teach_in_message(..., "H7-3F-7F")` produces `FF F8 0D 87`, and
`build_teach_in_confirmation_message(..., "H7-3F-7F")` produces
`FF F8 0D 86`. The profile's `to_esp3_frame(address, destination)` method
creates an addressed native RADIO_ERP1 frame with RORG `0xA5`.

## A5-3F-7F FJ62/FJ62NP GFVS profile

`A5-3F-7F` is the FJ62/FJ62NP GFVS control profile. ELTAKO documents it as
an ORG `0x07`/4BS payload, separate from the actuator's `H5-3F-7F` runtime
sender profile and `G5-3F-7F` status profile. DB3/DB2 carry either seconds or
100-ms runtime, DB1 is `STOP` (`0x00`), `UP` (`0x01`) or `DOWN` (`0x02`), and
DB0 contains learn, block, time-base and GFVS-learn flags.

`A5_3F_7F` exposes typed `FJ62Command` values, validates the documented
ranges and reserved bits, and provides `to_esp3_frame(address, destination)`.
`build_gfvs_teach_in_message(address)` produces the exact `FF F8 0D 80`
4BS teach-in telegram. The FJ62 manual describes the actuator's resulting
confirmation as a G5 status telegram rather than a second A5 teach-in payload.

## A5-10-06 and automated-meter helpers

Integrations should prefer `A5_10_06.encode_priority_command(...)` for
priority-only operations. It encodes `THERMOSTAT` as `00-00-00-0E` without
using a synthetic 40 °C target; other priorities require an explicit target.

Automated-meter profiles expose both raw `meter_reading` and
decimal-divisor-aware `scaled_meter_reading`. Their DB0 encoder preserves the
documented channel, learn, data-type and divisor bit fields.
