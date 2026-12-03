# Public API and deprecation policy

## Public surface

The supported public surface consists of:

- names imported from `eltakobus` and documented in `docs/INDEX.md`;
- documented modules such as `eltakobus.esp2_tcp`, `eltakobus.esp3_tcp`,
  `eltakobus.memory_session`, `eltakobus.secure_teach_in` and
  `eltakobus.diagnostic_snapshot`;
- constructors, methods and attributes covered by compatibility tests.

Names in private modules, attributes beginning with `_`, test helpers and
example scripts are implementation details. Applications should prefer the
explicit canonical modules over compatibility shims.

## Compatibility rules

Minor 2.x releases preserve existing constructors, `EEP.find()` identifiers,
ESP2 message serialization, transport defaults and documented result objects.
New safety features are opt-in unless a legacy operation would otherwise be
unsafe. Hardware I/O remains explicit and is never introduced by a diagnostic
or parser call.

## Deprecation process

1. The change is announced in `CHANGES.md` and the affected API documentation.
2. The old name remains functional for at least one minor release and emits a
   `DeprecationWarning` only when the old behavior is actually used.
3. A compatibility test covers both the old and canonical replacement paths.
4. Removal is reserved for the next major version and is called out in the
   release notes and migration guide.

Compatibility re-export modules may remain longer when removing them would
break established integrations. Security boundaries and wire-format behavior
are not silently weakened for compatibility.

## Current release gate

Before tagging a release, CI must pass the full supported Python matrix,
static-quality checks, compile checks, SBOM/license validation, conformance
vectors, package build and `twine check`. A release candidate is not promoted
until the isolated build and at least one real gateway acceptance report are
available.
