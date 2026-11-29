# Releasing

`.github/workflows/release.yml` builds, checks and publishes de_toolkit when
a version tag is pushed (`git tag v1.1.0 && git push origin v1.1.0`; the tag
must match `de_toolkit/version.py`). Its jobs:

| job | runs | does |
| --- | --- | --- |
| `build` | always | `uv build`; imports the wheel in a clean venv; checks it ships the report templates |
| `wheel-chain` | after `build` | the built wheel, counts to a validated crate (below) |
| `publish` | pushed `v*` tag only, after `build` and `wheel-chain` | PyPI Trusted Publishing |
| `attach-to-release` | pushed `v*` tag only, after `build` and `wheel-chain` | uploads `dist/*` to the tag's GitHub Release, if one exists |
| `pypi-chain` | after `publish` succeeds, or on a manual run | `de_toolkit==<version>` from PyPI, counts to a validated crate |

## Counts to a validated crate

`wheel-chain` and `pypi-chain` run `tests/release/check_installed_chain.py`
(#237) against the package as a user installs it: a micromamba environment
with Python, R, DESeq2 and fgsea from bioconda; the package in a fresh venv
(the wheel, or `pip install de_toolkit==<version>` from PyPI, retried for
ten minutes while PyPI catches up); `roc-validator` at the version
`uv.lock` pins, in a venv of its own. Only `tests/release/` is checked out,
into a subdirectory, and the script runs with `python -I` from
`$RUNNER_TEMP`, so nothing from the checkout is on the import path; the
script also fails if `de_toolkit` imports from inside the workspace
(`--forbid`) or is not the version expected (the tag, without its `v`).

The script writes `counts.csv` from the counts the package ships
(`de_toolkit/test_data.csv`, three samples), a sample sheet putting `b` and
`c` in one group and `a` in another, and a GMT of four gene sets, then runs

```
detk-filter -o filtered.csv "mean(all) > 10" counts.csv
detk-norm deseq2 -o norm.csv filtered.csv
detk-de deseq2 -o de.csv "counts ~ group" filtered.csv sample_info.csv
detk-enrich fgsea --minSize 2 -c group__y__stat -o gsea.csv sets.gmt de.csv
detk-report generate
```

and checks `detk_report/ro-crate-metadata.json`: `rocrate-validator`
finds it a Process Run Crate (REQUIRED severity), and its
result -> action -> object edges trace `gsea.csv` back through fgsea,
DESeq2 and the filter to `counts.csv`, and to `sample_info.csv` and
`sets.gmt`, and `norm.csv` back to `counts.csv` (the lineage of #207). Any
failure exits 1, failing the job and the run. The report directory is
uploaded as an artifact (`wheel-chain-report`, `pypi-chain-report`).

To run it locally, against an installed de_toolkit with R on `PATH`:

```
python -I tests/release/check_installed_chain.py --version 1.1.0 \
    --validator "$(which rocrate-validator)" --forbid "$PWD" /tmp/chain
```

`--crate-only DIR` checks an existing report directory's crate and runs
nothing. `tests/release/test_check_installed_chain.py` shows the check fails
on deliberately broken crates (the fgsea step's DESeq2 input removed; the
profile declaration removed); `tests/ci/test_release_wheel_check.py` checks
the workflow wires the jobs as described here.

## Dry runs

Nothing but a pushed `v*` tag publishes. A pull request that changes
`release.yml` or `tests/release/` runs `build` and `wheel-chain` on it. A
manual run (Actions -> Release -> Run workflow, with a version already on
PyPI) runs `build`, `wheel-chain` and `pypi-chain` against that version,
which is how to check a published release again.
