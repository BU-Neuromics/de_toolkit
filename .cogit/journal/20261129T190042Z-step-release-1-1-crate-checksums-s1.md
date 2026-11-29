---
kind: step
time: 2026-11-29T19:00:42Z
by: DETK/developer
node: release-1-1/crate-checksums
step: s1
branch: node/235-crate-checksums
verdict: done
commits: [35ba984, 6d286e7, 18eef8b, 09624a9]
decisions: []
---

# Done: Write the reproduction test(s) of the first acceptance criterion and confirm they fail on v1.0.1 as stated; then fix, with tests, docs and a CHANGELOG entry under 1.1.0; open the PR

## Summary

With DETK_CHECKSUMS=1 (DETK-0604; 1/true/yes/on, any case) every native detk command records the SHA-256 and size of each file it read or wrote (inputs, column data, outputs; stdout and non-files skipped) in its module JSON as an optional envelope field checksums (path relative to workdir, sha256, size), taken in DetkModuleJSON after the step wrote its outputs; such a document says schema_version 1.3, one without is 1.2 as before. crate.py reads them like record's digests, so each File gets sha256 and contentSize (producer wins) and the context gains the Workflow Run terms. detk-util record is unchanged (its own checksums, no envelope copy). Reproduction tests/report/test_crate_checksums.py (commit 35ba984, alone): test_requested_each_file_the_step_read_or_wrote_has_its_sha256 fails on main 424b5e5 (KeyError sha256: no File of detk-norm deseq2 --size-factors has a checksum with DETK_CHECKSUMS=1), passes here; test_not_requested_no_file_has_a_checksum holds on both. tests/report/test_crate.py's docs-wording test updated to the new docs/report.md text and runs with checksums off. docs/report.md (new section, schema table row), CHANGELOG 1.1.0 (unreleased) Additions. Proposed DETK-1140: module_schema.json (outside scope) should describe checksums and 1.3; recommends adding it to scope. Full suite 2911 passed (the one failure, the docs-wording test, fixed since; tests/report 253 passed), ruff and mkdocs --strict clean.

## Artifacts

## Findings

## Questions
