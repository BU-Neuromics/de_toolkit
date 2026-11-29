---
kind: step
time: 2026-11-29T19:26:22Z
by: DETK/developer
node: release-1-1/fgsea-seed
step: s1
branch: node/231-fgsea-seed
verdict: done
commits: [af80d73, 5575f5e]
decisions: []
---

# Done: Write the reproduction test(s) of the first acceptance criterion and confirm they fail on v1.0.1 as stated; then fix, with tests, docs and a CHANGELOG entry under 1.1.0; open the PR

## Summary

detk-enrich fgsea --seed N calls set.seed(N) before fgsea/fgseaMultilevel; the same seed, inputs and -p give identical tables (checked plain, -p 2, --multilevel). Without --seed a seed is drawn (secrets.randbelow(2^31)), used and logged (DETK-0603 Option A); params.seed in the module JSON always holds the seed used (schema unchanged). A seed set.seed() rejects (non-integer, outside +-(2^31-1)) exits 2 before R. fgsea()/FGSEARes take seed=. Reproduction (commit af80d73, alone, with the audit's table + GMT in tests/enrich/data): v1.0.0 rerun gave up NES 2.1255/2.1426, background -1.6232/-1.6032; test_fgsea_same_seed_same_table and test_fgsea_without_seed_records_one_that_replays fail on main 424b5e5 and pass here. Help, docs/tools/enrich.md, SKILL.md fgsea example (--seed 1) + commands.md, CHANGELOG 1.1.0 (unreleased) Added. Out of scope: completions regenerated (required by tests/completion). Readings flagged, no Proposed decision: seed range is set.seed's (negatives allowed); replay needs the same -p. Full local suite with R 2934 passed/135 skipped; CI green incl. R. PR #241

## Artifacts

## Findings

## Questions
