# 2.0.0 release readiness

This checklist records the promotion and operational evidence for stable
2.0.0.

## Automated gates

- [x] Full unit and integration test suite
- [x] ESP2/ESP3 framing and message-classification robustness tests
- [x] Ruff and mypy configuration in CI
- [x] Compilation and EEP/catalog validation
- [x] SBOM and dependency inventory generation
- [x] Isolated package build with network access
- [x] `twine check` on the final distributions

## Operational evidence

- [x] Offline recording, inspection and replay commands
- [x] Gateway diagnostic reports with opt-in transport metrics
- [x] Explicit reconnect and queue/backpressure semantics
- [ ] Real ESP2 gateway reconnect report
- [ ] Real ESP3/TCP gateway reconnect and sustained-stream report

## Promotion procedure

1. Run the complete CI matrix and save the distribution checksums.
2. Attach the hardware acceptance reports and review API/deprecation changes.
3. Confirm that the package and documentation version is `2.0.0`.
4. Update `CHANGES.md`, create the signed `v2.0.0` tag and publish artifacts.

The automated version and distribution gates are complete. The two hardware
acceptance reports remain operational evidence to be collected against real
ESP2 and ESP3 gateways.
