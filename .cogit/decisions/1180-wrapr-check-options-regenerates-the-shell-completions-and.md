---
template: adr
state: Accepted
authority: [human]
date: 2026-11-29
from: {node: features/wrapr-check-options, step: s1}
applies: [features/wrapr-check-options]
revisions:
  - {date: 2026-12-28, by: adamlabadorf, change: Accepted, chosen: A, why: from the terminal}
---

# wrapr-check-options regenerates the shell completions and the skill's commands reference its parser change makes stale

## Background

detk ships shell completion scripts in `de_toolkit/completions/`
(`detk.bash`, `detk.zsh`, `detk.tcsh`), generated from the argparse parsers
by `python -m de_toolkit.completions._generate`; and the `detk` agent skill
ships `skills/detk/references/commands.md`, the usage block of each command
copied from its `--help`. CI checks both against the installed parsers
(`tests/completion/test_completion.py::test_shipped_script_is_current`,
`tests/skills/test_skills.py`), so a parser change that leaves them alone
fails CI.

## Context

- features/wrapr-check-options (#239) takes run's options and the
  table/report common options off `detk-wrapr check` and adds `--method`,
  as its acceptance requires. That makes all three completion scripts and
  the skill's `detk-wrapr check` usage block stale.
- The node's scope lists `de_toolkit/wrapr.py`, `tests/`, `docs/` and the
  CHANGELOG; it lists neither `de_toolkit/completions/` nor `skills/`. The
  worker instructions are not to widen scope without a decision.
- DETK-0940 is the precedent: outlier-entropy-p regenerated `detk.zsh` for
  the same reason, accepted by Adam.
- Criteria: CI green; the shipped completion and skill reference match the
  shipped help; nothing changes outside scope except what follows
  mechanically from the in-scope change.

## Options

### Option A: regenerate them in this node's PR, and add them to the scope

The completions come from the project's generator, no hand edit: check's
lists lose run's and the report options and gain `--method`. In
`commands.md` the check usage block is regenerated from `--help` (the
`tests/docs/docs_usage.py` function), and the one sentence on the common
options gains "the wrapr check subcommand takes only `--version` and the
logging options", so the skill does not tell an agent check takes `-d`.
CI passes. Cost: the scope grows by four files, three generated.

### Option B: leave them and let another node regenerate them

The scope stays as planned, but the PR's CI fails on the completion and
skill tests, and main would ship completions and a skill reference offering
options check rejects.

## Decision

Option A: regenerate them in this node's PR, and add them to the scope, chosen by adamlabadorf on 2026-12-28, with no recommendation named in its header.

### The recommendation, not chosen

Recommended: **Option A**, as DETK-0940: the files follow mechanically from
the in-scope parser change, and Option B leaves CI red for no gain. Done in
the PR's fix commit pending this decision; if rejected, those four files are
reverted (and CI fails until another node regenerates them).

## Consequences

Written for the recommendation; a session revises it for Option A.

- The node's scope gains `de_toolkit/completions/detk.{bash,zsh,tcsh}`
  (generated) and `skills/detk/references/commands.md`.
- features/de-methods also edits `de_toolkit/wrapr.py`; parser changes in
  other nodes regenerate the same completion files, and the merges are
  simple (regenerate after merging main).
