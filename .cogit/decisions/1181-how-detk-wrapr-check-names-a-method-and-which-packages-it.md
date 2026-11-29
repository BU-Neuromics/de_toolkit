---
template: adr
state: Provisional
authority: [DETK/developer]
date: 2026-11-29
from: {node: features/wrapr-check-options, step: s1}
applies: [features/wrapr-check-options]
allowed_by: [reasonable]
reason: "the method-aware check's option, its methods and packages, and --rpath, within the node's acceptance"
---

# How detk-wrapr check names a method and which packages it checks

## Background

`detk-wrapr check` checks that R can be run from detk. In 1.0.0 it checked
Rscript and jsonlite only, so it passed on an R without DESeq2 or logistf,
and `detk-de deseq2` or `detk-de firth` then failed. The node's acceptance
(#239) asks check to list each R package a detk method uses (DESeq2,
logistf, fgsea; BiocParallel optional) as found or missing, and, asked
about a method through an option "whose name is this node's call", to exit
1 naming the missing package and how to install it; without the option it
keeps 1.0's exit status. release-1-1/preflight builds on it.

## Context

- The detk commands that run R, and what each loads (`require_r` and the
  scripts): `detk-de deseq2` DESeq2, and BiocParallel only with `--cores`;
  `detk-de firth` logistf (and base R's parallel); `detk-enrich fgsea`
  fgsea (its data.table and BiocParallel are fgsea's own dependencies);
  `detk-transform vst` and `rlog` DESeq2 and SummarizedExperiment.
  `detk-norm deseq2` computes size factors in Python.
- Option metavars are a closed list (tests/cli/test_cli_help_sections.py):
  WHAT is "one of the listed choices".
- check accepted `--rpath` in 1.0.0 and its docs say it checks "the one
  `--rpath` names", but the code asked the Rscript on the PATH.
- Criteria: an option name an agent or user guesses from the commands;
  install hints that work; no change to 1.0's exit status without the
  option; nothing outside the node.

## Options

### 1. The option

- **A: `--method WHAT`, choices `deseq2, firth, fgsea, vst, rlog`,
  repeatable.** The subcommand names of the commands that run R; `deseq2`
  covers `detk-de deseq2` (and `detk-norm deseq2` needs no R). Repeating
  checks several methods in one call, which the preflight can use.
- B: `--for "de deseq2"` (the command words). Exact, but awkward to type
  and to validate; the subcommand names are already unique.
- C: `--packages DESeq2,...`. Leaves the user to know which packages a
  method needs, the thing check should know.

### 2. Which packages are listed

- **A: those of every R method, SummarizedExperiment included** (vst and
  rlog `require_r` it), BiocParallel listed as optional. The listing names
  the commands each package serves.
- B: only DESeq2, logistf, fgsea and BiocParallel, as the acceptance lists
  them. Leaves out a package vst/rlog check before running.

### 3. A missing optional package

- **A: listed as found: False (optional for detk-de deseq2) and never a
  failure**, since `detk-de deseq2` without `--cores` does not load it.
- B: fail `--method deseq2` without it. Fails a run that would succeed.

### 4. Install hints

- **A: `install.packages("pkg")` for the CRAN packages (jsonlite, logistf),
  `BiocManager::install("pkg")` for the Bioconductor ones**, as DESeq2's
  existing message in wrapr.py does.

### 5. `--rpath`

- **A: check asks the Rscript `--rpath` names** (`check_r_package` gains an
  `rpath` argument, default the PATH's), and an `--rpath` that is not an
  executable file exits 1 naming it. The documented behaviour; the
  acceptance keeps `--rpath` on check.
- B: drop `--rpath` from check. Contradicts the acceptance.

## Decision

1A, 2A, 3A, 4A, 5A. The method names are the subcommands a user already
types; the listing is complete for the commands that run R, and only what a
method cannot run without fails it.

## Consequences

- A new detk command that runs R adds a row to `wrapr.R_METHODS`; the
  test of check's listing and the help's choices follow from it.
- release-1-1/preflight can call `wrapr.check(methods=...)` or reuse
  `R_METHODS` for the method it is asked about.
- Revisit if a method gains a required package (fgsea's are its own
  dependencies today) or if the preflight wants the command words instead.
