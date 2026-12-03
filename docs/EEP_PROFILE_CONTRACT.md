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
