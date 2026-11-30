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
transport, payload lengths, defaults and field metadata. Field ranges and enum
values are available through `metadata.fields`.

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
