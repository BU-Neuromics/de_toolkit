---
template: adr
state: Provisional
authority: [DETK/developer]
date: 2026-11-29
from: {node: release-1-1/wheel-ci, step: s1}
applies: [release-1-1/wheel-ci]
allowed_by: [reasonable]
reason: "within the node's scope and acceptance; reversible by editing release.yml"
---

# How the release check of the installed package is wired and what it runs on

## Background

release-1-1/wheel-ci (#237) adds to `.github/workflows/release.yml` a check
that installs the published de_toolkit in a clean environment with R and
runs counts through to a validated crate with the lineage assertions of
release-1-0-1/lineage-test. The node fixes what the check must do; four
choices of how were left to the developer.

## Context

Criteria: the acceptance (install `de_toolkit==<tag>` from PyPI, no checkout
on the import path, the five-command chain on packaged test data, the
Process Run Crate validator, the lineage edges, a failure fails the run, a
shown failure on a broken crate); nothing published by a test of the
workflow; the node's scope (release.yml, tests/, docs/dev/); a check a
maintainer can rerun.

## Options

1. **Packaged test data.** (a) `de_toolkit/test_data.csv`, the counts file
   the wheel already ships (3 samples, 1000 genes), with a sample sheet and
   a GMT the script writes; (b) the lineage test's synthetic counts,
   written by the script; (c) add a counts/sample sheet/GMT set to the
   package. (c) is outside the scope (`de_toolkit/`); (b) is not packaged;
   (a) is the letter of "packaged" and also proves the file ships. Chosen:
   (a). DESeq2 runs with b and c in one group and a alone.
2. **When the check runs.** (a) after publish only, as the objective says;
   (b) also on the built wheel before publish, with publish and
   attach-to-release waiting for it, as the node's notes suggest. (b)
   catches a bad wheel before it is on PyPI, where a version cannot be
   reused. Chosen: (b), both.
3. **Testing the workflow without releasing.** (a) only unit tests of the
   script and a structural test of the YAML; (b) also `pull_request`
   (paths: release.yml, tests/release/**) and `workflow_dispatch` (input:
   a released version) triggers, with publish and attach-to-release gated
   on `github.event_name == 'push' && startsWith(github.ref,
   'refs/tags/v')`. (b) gives a real run of the job on a runner before the
   1.1 cut, and a way to recheck any published version; its risk, a
   publish on a non-tag event, is held by the job `if:` and a test that
   fails when it is loosened. Chosen: (b).
4. **The validator.** (a) installed into the venv under test; (b) a venv
   of its own, `roc-validator` at the version uv.lock pins, run as its CLI.
   (a) lets the validator's dependencies change the versions the user's
   install resolved; (b) keeps that venv exactly `pip install
   de_toolkit==X`. Chosen: (b); a test fails if the pin drifts from
   uv.lock.

## Decision

1(a), 2(b), 3(b), 4(b), as above: the check is
`tests/release/check_installed_chain.py`, run with `python -I` from
`$RUNNER_TEMP` with only `tests/release/` checked out into a subdirectory
and `--forbid "$GITHUB_WORKSPACE"`, by the jobs `wheel-chain` and
`pypi-chain`.

## Consequences

The release run takes longer (two micromamba R environments, a few minutes
each). Pull requests touching release.yml or tests/release/ run build and
wheel-chain. A manual run of Release with a version is the way to recheck a
published release. Revisit if PyPI's lag exceeds the ten-minute retry, or
if the package gains a proper example data set (then 1(c)).
