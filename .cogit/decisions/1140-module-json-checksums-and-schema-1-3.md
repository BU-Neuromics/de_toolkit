---
template: adr
state: Accepted
authority: [human]
date: 2026-11-29
from: {node: release-1-1/crate-checksums, step: s1}
applies: [release-1-1/crate-checksums]
issue: 235
revisions:
  - {date: 2026-12-28, by: adamlabadorf, change: Accepted, chosen: A, why: "from the terminal: Schema 1.3 is shared with DETK-1120; reconcile at merge"}
---

# Module JSON checksums: an optional `checksums` field, schema 1.3, and module_schema.json

- Proposed by: the developer session of release-1-1/crate-checksums, 2026-11-29

## Background

DETK-0604 (Accepted) has every native detk command record the SHA-256 of
each file it read or wrote when `DETK_CHECKSUMS=1` is set. The module JSON
needs somewhere to hold them, and `report.py` says a field added to the
envelope raises `schema_version`'s minor and is described in
`de_toolkit/module_schema.json`. That file is not in this node's scope
(de_toolkit/report.py, de_toolkit/crate.py, tests/report/, docs/report.md,
CHANGELOG), and the acceptance says "not requested, the output is as in
1.0".

## Context

- `module_schema.json` sets no `additionalProperties: false`, so a document
  with the new field validates against the 1.2 schema as shipped; the gap
  is that the schema does not describe the field.
- Raising `MODULE_SCHEMA_VERSION` for every document would change every
  document written without checksums (against "as in 1.0"), and fail
  `tests/util/test_record.py`, which asserts 1.2 (outside the scope).
- detk-util record already keeps its checksums in its `properties`
  (`inputs`/`outputs`, each `path`, `sha256`, `size`); the native field uses
  the same item shape.

## Options

**A. (recommended, as PR implements)** An optional envelope field
`checksums`: a list of `{path, sha256, size}`, path relative to `workdir`,
once per file, inputs then sample information then outputs. A document that
has it says `schema_version` 1.3; one without it is unchanged at 1.2. Add
`de_toolkit/module_schema.json` to this node's scope so its description
names 1.3 and the `checksums` property (a docs-only change to the schema:
no document that validates today stops validating).

**B.** As A, but leave `module_schema.json` for a later node; the PR's docs
(docs/report.md) describe the field meanwhile.

**C.** Raise the version to 1.3 for every document. Simpler to state, but
changes every document and an out-of-scope test.

## Decision

Option A: (recommended, as PR implements), chosen by adamlabadorf on 2026-12-28, with no recommendation named in its header.

### The recommendation, not chosen

Recommended: **A**. The PR implements A within the current scope; on
acceptance the schema description is one more commit on the same branch.

## Consequences

Written for the recommendation; a session revises it for Option A.

Under A, release-1-1/crate-checksums's scope gains
`de_toolkit/module_schema.json`. A reader of a 1.3 document that does not
know `checksums` loses nothing else; every other field is as in 1.2.
