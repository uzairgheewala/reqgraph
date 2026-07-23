# Release checklist

- [ ] Regenerate schemas and scenario corpus.
- [ ] Run the complete Python suite with OR-Tools and Django installed.
- [ ] Run compatibility checks against the previous release baseline.
- [ ] Run Milestone B, C, D, and E validators.
- [ ] Run benchmark smoke and compare against the release candidate baseline.
- [ ] Run Ruff and strict Mypy checks.
- [ ] Build and type-check Studio.
- [ ] Build both Python source distributions and wheels.
- [ ] Run `twine check`.
- [ ] Build and smoke-test both containers.
- [ ] Update changelog and migration guide.
- [ ] Generate the complete file manifest and release checksums.
