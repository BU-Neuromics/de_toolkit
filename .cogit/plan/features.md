---
kind: outcome
objective: 'detk covers more of a bulk RNA-seq DE analysis after 1.0: explicit contrasts, sample QC, and DE methods beyond DESeq2'
acceptance:
  - 'the feature candidates of the Phase 3 review not taken into 1.0 (#26, #27, #28), and the review follow-ups #44 and #164 (#45 moved to release-1-0-1), are each done or set aside with a reason'
prev: [release]
issue: 238
visited: 424b5e5
---

# Features after 1.0

## Implementation plan

- [ ] [Contrasts](features/contrasts.md) <!-- s4 -->
- [ ] [Sample QC](features/sample-qc.md) <!-- s5 -->
- [ ] [DE methods](features/de-methods.md) <!-- s6 -->
- [ ] ~~@human --size-factors writes or goes moved to `release/size-factors`~~ not done <!-- s8 -->
- [ ] ~~@human Annotate's mapping file in the provenance moved to `release-1-0-1/crate-inputs`~~ not done <!-- s9 -->
- [ ] [detk-wrapr check lists only its own options](features/wrapr-check-options.md) <!-- s10 -->
- [ ] @human Accept <!-- s7 -->

## Notes

From the Phase 3 feature review (#23): after 1.0. #24, #29 and #25 moved into `release`
(Adam, 2026-11-09).

2026-11-27: crate-inputs (#45) moved to `release-1-0-1` (the audit's
provenance finding). A later, optional idea from the same audit, recorded
here only (Adam: "post-1.x note"): benchmark agents running the same tasks
with and without the detk skill (a happy path, a sample mismatch, a missing
backend, an ambiguous rank column, an unspecified reference level), scoring
the commands run, the questions escalated to the user and the correctness
of the final artifacts.
