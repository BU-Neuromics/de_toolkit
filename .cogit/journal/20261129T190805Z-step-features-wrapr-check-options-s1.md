---
kind: step
time: 2026-11-29T19:08:05Z
by: DETK/developer
node: features/wrapr-check-options
step: s1
branch: node/239-wrapr-check-options
verdict: done
commits: [e80dc0f, 4133b55, d7c9ff9]
decisions: [DETK-1180, DETK-1181]
---

# Done: Fix it with tests and a CHANGELOG entry; open the PR

## Summary

detk-wrapr check takes only --rpath, --method and the version/logging options; lists each method's R packages (DESeq2, SummarizedExperiment, logistf, fgsea; BiocParallel optional) as found or missing; --method WHAT (deseq2, firth, fgsea, vst, rlog; repeatable) exits 1 naming missing packages with install hints; without it, 1.0's exit status. --rpath now honoured. Reproduction: tests/cli/test_wrapr_check.py (stub Rscript) committed first in e80dc0f, 21 of 24 fail on main; all pass here. Full suite 2903 passed. DETK-1180 Proposed (scope: regenerated completions + skill commands reference, as DETK-0940); DETK-1181 Provisional (option, packages, --rpath).

## Artifacts

## Findings

## Questions

- DETK-1180 wrapr-check-options regenerates the shell completions and the skill's commands reference its parser change makes stale

The step is not ticked: a Proposed record blocks its node until the human answers it (ADR 0055).
