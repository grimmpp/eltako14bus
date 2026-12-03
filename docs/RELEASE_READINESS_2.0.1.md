# Native ESP3/D2-01 2.0.4 patch readiness

This checklist records the remaining release evidence for the native ESP3 and
D2-01 contract changes after `2.0.3`.

## Automated gates

- [x] Full unit and integration test suite (`373 passed, 2 skipped`)
- [x] EEP registry/default/capability and D2-01 negative tests
- [x] ESP3 VLD frame conformance vector and address validation
- [x] Existing ESP2 and gateway identity compatibility tests
- [x] Compilation and EEP/catalog validation
- [x] Isolated package build with network access
- [x] `twine check` on the final distributions
- [x] `git diff --check`
- [ ] Full supported-Python CI matrix
- [x] Package build and `twine check` for `2.0.4`
- [ ] Hardware-backed ESP3 reconnect acceptance

## Release identity

- Package version: `2.0.4`
- Tag: not created
- Changelog section: `CHANGES.md` → `2.0.4`

The patch contains no Home Assistant-specific workaround. It extends the
library contract while retaining the existing ESP2 API.
