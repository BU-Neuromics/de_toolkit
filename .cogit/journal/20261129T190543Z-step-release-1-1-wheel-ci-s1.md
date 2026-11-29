---
kind: step
time: 2026-11-29T19:05:43Z
by: DETK/developer
node: release-1-1/wheel-ci
step: s1
branch: node/237-wheel-ci
verdict: done
commits: [fc52ca5]
decisions: [DETK-1160]
---

# Done: Write the reproduction test(s) of the first acceptance criterion and confirm they fail on v1.0.1 as stated; then fix, with tests, docs and a CHANGELOG entry under 1.1.0; open the PR

## Summary

release.yml: wheel-chain (built wheel, before publish; publish/attach wait for it) and pypi-chain (de_toolkit==<tag> from PyPI after publish) run tests/release/check_installed_chain.py with python -I outside the checkout: filter -> norm deseq2 -> de deseq2 -> enrich fgsea -c -> report on de_toolkit/test_data.csv, Process Run Crate validation, #207 lineage. Reproduction: tests/ci/test_release_wheel_check.py fails on main's release.yml; the check fails on de_toolkit 1.0.0 from PyPI (gsea.csv does not trace to counts/sample_info). Broken-crate failures in tests/release/test_check_installed_chain.py. Dry runs: pull_request (paths) and workflow_dispatch; publish gated on tag push. DETK-1160 Provisional.

## Artifacts

## Findings

## Questions
