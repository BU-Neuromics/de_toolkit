"""Run the installed de_toolkit from counts to a validated crate (#237).

The release workflow runs this script twice: on the built wheel before it is
published, and on the version PyPI serves after publishing. Each time the
package is installed into a clean environment with R (DESeq2, fgsea) and this
script runs with ``python -I`` from outside the checkout, so it imports and
runs the installed package, never the source tree:

    python -I check_installed_chain.py --version 1.1.0 \\
        --validator /path/to/rocrate-validator --forbid "$GITHUB_WORKSPACE" WORKDIR

It checks that de_toolkit imports from site-packages at the version asked
for, then in WORKDIR runs, as a user types them, on the counts the package
ships (``de_toolkit/test_data.csv``)::

    detk-filter -> detk-norm deseq2 -> detk-de deseq2 -> detk-enrich fgsea -c
    -> detk-report generate

and checks the crate the report holds: it conforms to the Process Run Crate
profile (the ``rocrate-validator`` command given, at REQUIRED severity) and
its edges trace the fgsea table back through each step to the counts and
the sample information (the lineage of release-1-0-1/lineage-test, #207),
and the normalized counts back to the counts. Any failure exits 1.

``--crate-only REPORT_DIR`` checks an existing report directory's crate and
runs nothing, which is how the tests show the check fails on a broken crate.

The script uses only the standard library and the installed detk commands:
it must not import anything from the checkout.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from importlib import metadata, resources
from pathlib import Path

CRATE = "ro-crate-metadata.json"

# the packaged counts have three samples, a, b and c: b and c share a group
SAMPLE_INFO = "sample,group\na,x\nb,y\nc,y\n"
GMT_SETS = 4  # gene sets set0..set3, every fourth gene of the counts each

# the chain, as a user types it, in one working directory (one report)
CHAIN = [
    ["detk-filter", "-o", "filtered.csv", "mean(all) > 10", "counts.csv"],
    ["detk-norm", "deseq2", "-o", "norm.csv", "filtered.csv"],
    ["detk-de", "deseq2", "-o", "de.csv", "counts ~ group", "filtered.csv", "sample_info.csv"],
    [
        "detk-enrich",
        "fgsea",
        "--minSize",
        "2",
        "-c",
        "group__y__stat",
        "-o",
        "gsea.csv",
        "sets.gmt",
        "de.csv",
    ],
    ["detk-report", "generate"],
]

# File -> the Files it must trace back to, and the actions on the way to the
# first one listed, newest first; ids as the crate names them, relative to
# the report directory (the default ./detk_report)
LINEAGE = {
    "../gsea.csv": (
        ["../counts.csv", "../sample_info.csv", "../sets.gmt"],
        ["detk-enrich fgsea run", "detk-de deseq2 run", "detk-filter run"],
    ),
    "../norm.csv": (["../counts.csv"], ["detk-norm deseq2 run", "detk-filter run"]),
}
SOURCES = {"../counts.csv", "../sample_info.csv", "../sets.gmt"}


class CheckFailed(Exception):
    pass


def check_installed(version, forbid):
    "de_toolkit imports from an installed distribution of *version*"
    import de_toolkit

    where = Path(de_toolkit.__file__).resolve()
    for f in forbid:
        if where.is_relative_to(Path(f).resolve()):
            raise CheckFailed(f"de_toolkit imports from {where}, inside {f}, not an install")
    found = {"de_toolkit.__version__": de_toolkit.__version__}
    try:
        found["installed distribution"] = metadata.version("de_toolkit")
    except metadata.PackageNotFoundError:
        found["installed distribution"] = None
    wrong = {k: v for k, v in found.items() if v != version}
    if wrong:
        raise CheckFailed(f"expected de_toolkit {version}, found {wrong}")
    print(f"de_toolkit {version} from {where.parent}")


def write_inputs(work):
    "counts.csv (the packaged counts), sample_info.csv and sets.gmt in *work*"
    counts = resources.files("de_toolkit").joinpath("test_data.csv").read_text()
    (work / "counts.csv").write_text(counts)
    (work / "sample_info.csv").write_text(SAMPLE_INFO)
    genes = [line.split(",", 1)[0] for line in counts.splitlines()[1:]]
    (work / "sets.gmt").write_text(
        "".join(
            f"set{k}\tdescription\t" + "\t".join(genes[k::GMT_SETS]) + "\n" for k in range(GMT_SETS)
        )
    )


def run_chain(work):
    "Run each command of the chain in *work* with the installed detk scripts"
    bindir = os.path.dirname(sys.executable)
    for args in CHAIN:
        exe = shutil.which(args[0], path=bindir)
        if exe is None:
            raise CheckFailed(f"{args[0]} is not installed next to {sys.executable}")
        print("$", " ".join(args), flush=True)
        p = subprocess.run([exe, *args[1:]], cwd=work, capture_output=True, text=True)
        if p.returncode != 0:
            raise CheckFailed(f"{' '.join(args)} exited {p.returncode}\n{p.stdout}\n{p.stderr}")


def validate(report, validator):
    "The crate in *report* conforms to the Process Run Crate profile (REQUIRED)"
    cmd = [
        validator,
        "--no-interactive",
        "--disable-color",
        "validate",
        "--profile-identifier",
        "process-run-crate",
        "--requirement-severity",
        "REQUIRED",
        "--verbose",
        str(report),
    ]
    print("$", " ".join(cmd), flush=True)
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise CheckFailed(
            f"the crate in {report} is not a valid Process Run Crate "
            f"({validator} exited {p.returncode})\n{p.stdout}\n{p.stderr}"
        )
    print(f"{report / CRATE} is a valid Process Run Crate (REQUIRED)")


def lineage(graph, start):
    """Every File *start* came from, walking result -> action -> object
    edges: ``{file id: the ids of the actions that led to it}``."""
    entities = {e["@id"]: e for e in graph}
    made_by = {}
    for e in graph:
        if e.get("@type") == "CreateAction":
            for r in e.get("result", []):
                made_by.setdefault(r["@id"], []).append(e["@id"])
    found = {}
    todo = [(start, ())]
    while todo:
        fid, path = todo.pop()
        for action in made_by.get(fid, []):
            if action in path:  # a file a step both read and wrote
                continue
            for o in entities[action].get("object", []):
                if entities.get(o["@id"], {}).get("@type") == "File" and o["@id"] not in found:
                    found[o["@id"]] = path + (action,)
                    todo.append((o["@id"], path + (action,)))
    return found


def check_lineage(report):
    "The crate's edges trace each table of LINEAGE back to its sources"
    graph = json.loads((report / CRATE).read_text())["@graph"]
    entities = {e["@id"]: e for e in graph}
    made = {
        r["@id"] for e in graph if e.get("@type") == "CreateAction" for r in e.get("result", [])
    }
    problems = []
    if SOURCES & made:
        problems.append(f"source files are the result of an action: {sorted(SOURCES & made)}")
    for table, (sources, steps) in LINEAGE.items():
        if table not in entities:
            problems.append(f"{table} is not in the crate")
            continue
        found = lineage(graph, table)
        missing = [s for s in sources if s not in found]
        if missing:
            problems.append(
                f"{table} does not trace back to {missing}; it traces back to {sorted(found)}"
            )
            continue
        names = [entities[a].get("name") for a in found[sources[0]]]
        if names != steps:
            problems.append(f"{table} traces back to {sources[0]} through {names}, not {steps}")
        else:
            print(f"{table} <- {' <- '.join(names)} <- {sources[0]}")
    if problems:
        raise CheckFailed("lineage:\n  " + "\n  ".join(problems))


def check_crate(report, validator):
    if not (report / CRATE).is_file():
        raise CheckFailed(f"no {CRATE} in {report}")
    validate(report, validator)
    check_lineage(report)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("workdir", type=Path, help="an empty or new directory to run the chain in")
    p.add_argument("--version", help="the de_toolkit version that must be installed")
    p.add_argument(
        "--validator",
        default="rocrate-validator",
        help="the rocrate-validator command (default: rocrate-validator on PATH)",
    )
    p.add_argument(
        "--forbid",
        action="append",
        default=[],
        metavar="DIR",
        help="fail if de_toolkit imports from inside DIR (the checkout); repeatable",
    )
    p.add_argument(
        "--crate-only",
        action="store_true",
        help="WORKDIR is a report directory: check its crate and run nothing",
    )
    args = p.parse_args(argv)
    try:
        if args.crate_only:
            check_crate(args.workdir, args.validator)
        else:
            if not args.version:
                p.error("--version is required unless --crate-only")
            check_installed(args.version, args.forbid)
            args.workdir.mkdir(parents=True, exist_ok=True)
            if any(args.workdir.iterdir()):
                raise CheckFailed(f"{args.workdir} is not empty")
            write_inputs(args.workdir)
            run_chain(args.workdir)
            check_crate(args.workdir / "detk_report", args.validator)
    except CheckFailed as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    print("OK: counts to a validated crate, lineage traced")
    return 0


if __name__ == "__main__":
    sys.exit(main())
