# 2.0.0 release readiness

The current branch is still `2.0.0rc1`. This checklist records the promotion
gate; it does not tag or publish a release.

## Automated gates

- [x] Full unit and integration test suite
- [x] ESP2/ESP3 framing and message-classification robustness tests
- [x] Ruff and mypy configuration in CI
- [x] Compilation and EEP/catalog validation
- [x] SBOM and dependency inventory generation
- [ ] Isolated package build with network access
- [ ] `twine check` on the final distributions

## Operational evidence

- [x] Offline recording, inspection and replay commands
- [x] Gateway diagnostic reports with opt-in transport metrics
- [x] Explicit reconnect and queue/backpressure semantics
- [ ] Real ESP2 gateway reconnect report
- [ ] Real ESP3/TCP gateway reconnect and sustained-stream report

## Promotion procedure

1. Run the complete CI matrix and save the distribution checksums.
2. Attach the hardware acceptance reports and review API/deprecation changes.
3. Change the package and documentation version from `2.0.0rc1` to `2.0.0`.
4. Update `CHANGES.md`, create the signed `v2.0.0` tag and publish artifacts.

The final version change is intentionally left separate from this implementation
commit until the environment can complete the isolated build and hardware
acceptance gates.
