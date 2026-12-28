---
template: adr
state: Accepted
authority: [human]
date: 2026-11-29
from: {node: release-1-1/crate-versions, step: s1}
applies: [release-1-1/crate-versions]
allowed_by: [reasonable]
issue: 233
revisions:
  - {date: 2026-12-28, by: adamlabadorf, change: Accepted, chosen: A, why: "from the terminal: Schema 1.3 is shared with DETK-1140; reconcile at merge"}
---

# Where the R session's versions are recorded, so the crate can name them

## Background

release-1-1/crate-versions (#233) makes each R-backed step's crate action
name R and the R/Bioconductor packages it loaded, with their versions, as
`SoftwareApplication` entities in its `instrument`. Its scope is
de_toolkit/wrapr.py, de_toolkit/crate.py, tests/report/, docs/report.md
and the CHANGELOG.

## Context

The crate is built by `crate.build_crate` from the module JSON documents in
`<report_dir>/json/`, often in a later process (`detk-report`), so the
versions must be in the document. wrapr.py can read them from the R session
that ran (R's version and `packageVersion()` of each package the script
attached), but it does not write the document: `report.DetkModuleJSON`
(de_toolkit/report.py) builds the envelope from the module's `params` and
`properties`, and `de_toolkit/module_schema.json` specifies it (1.2). None
of these is in scope, so no in-scope change can make the acceptance test
("the action's instrument lists R and DESeq2 with versions read from the R
session that ran") pass.

Criteria: the versions are provenance of the run, not a module's result;
the module JSON schema and the crate are under the 1.0 semver promise, so a
change must be additive; the record id must not change for a run that is
otherwise identical; the widening should be the smallest that does it.

## Options

**A. A new optional envelope field `software`, schema 1.3** (recommended).
wrapr appends, after the script, R code that writes `R.version.string`'s
version and the version of every package the script attached (base
packages left out) to a file in its R output directory; `WrapR.execute`
reads it into `WrapR.software` and adds it to a process-level list in
wrapr. `DetkModuleJSON` writes that list, when not empty, as
`"software": [{"name": "R", "version": "4.4.1"}, {"name": "DESeq2",
"version": "1.46.0"}, ...]` and clears it; `crate.build_crate` makes each
entry a `SoftwareApplication` (`@id` `#software-<name>-<version>`, shared
across actions) and the action's `instrument` the detk tool followed by
them. Not hashed into `id`. Widens the scope by de_toolkit/report.py (about
5 lines) and de_toolkit/module_schema.json (one optional property,
`schema_version` 1.3); docs/report.md's tables gain the row. A 1.2 document
and a step without R give the same crate as before.

**B. A reserved key in `properties`** (`properties.software`), added by
`DetkModule.json` in de_toolkit/common.py. No schema version change, but
`properties` is documented as module-specific results consumed by the
report views, and every R-backed module's properties gain a key the views
do not use. Widens the scope by common.py instead.

**C. In `params`.** No widening beyond a module file, but `params` is the
invocation and is hashed into the record `id` (#182): the same command run
under another R would get a new id and keep two records. Rejected.

## Decision

Option A: A new optional envelope field `software`, schema 1.3, chosen by adamlabadorf on 2026-12-28, with no recommendation named in its header.

### The recommendation, not chosen

Proposed, for Adam: **A**. It keeps the versions where provenance lives
(the envelope, beside `detk_version`), is an additive minor schema change
for 1.1.0, and touches two more files by a few lines. Not applied: the
in-scope part (wrapr capturing the versions, crate.py naming them, the
reproduction test) is written on the branch; the PR waits for this answer.

## Consequences

Written for the recommendation; a session revises it for Option A.

- If A: crate-versions' scope gains de_toolkit/report.py and
  de_toolkit/module_schema.json; the module JSON is 1.3, which the
  CHANGELOG 1.1.0 entry and docs/report.md say.
- If B: the scope gains de_toolkit/common.py; docs/report.md documents the
  reserved `properties.software`.
- Either way, the reproduction test runs in CI's "test with R (bioconda)"
  job (it needs DESeq2), with an R-free test of the crate built from a
  document that holds the versions.
