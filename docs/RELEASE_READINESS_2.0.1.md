# 2.0.1 release readiness

This checklist records the patch-release evidence for the public EEP/profile
contract added after `2.0.0`.

## Automated gates

- [x] Full unit and integration test suite
- [x] EEP registry/default/capability and D2-01 negative tests
- [x] ESP3 VLD frame conformance vector and address validation
- [x] Existing ESP2 and gateway identity compatibility tests
- [x] Compilation and EEP/catalog validation
- [x] Isolated package build with network access
- [x] `twine check` on the final distributions
- [x] `git diff --check`

## Release identity

- Package version: `2.0.1`
- Tag: `v2.0.1`
- Changelog section: `CHANGES.md` → `2.0.1`

The patch contains no Home Assistant-specific workaround. It extends the
library contract while retaining the existing ESP2 API.
