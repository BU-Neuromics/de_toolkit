"""release.yml runs the installed package from counts to a validated crate
(#237), before publishing and after.

``wheel-chain`` installs the built wheel and ``pypi-chain`` installs
``de_toolkit==<version>`` from PyPI after ``publish``, each into a clean venv
beside R, and runs tests/release/check_installed_chain.py with ``python -I``
from outside the checkout. A failure of either fails the run: no step or job
may continue on error, and publish waits for wheel-chain. Only a pushed tag
publishes; the pull_request and workflow_dispatch runs are dry runs. The
negative cases run the same checks on altered copies, so a check that stops
catching its case fails here.
"""

import copy
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / ".github" / "workflows" / "release.yml"
SCRIPT = "tests/release/check_installed_chain.py"
TAG_ONLY = "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"


def load():
    return yaml.safe_load(RELEASE.read_text())


def needs(job):
    n = job.get("needs", [])
    return {n} if isinstance(n, str) else set(n)


def runs(job):
    "every step's run script in *job*, joined"
    return "\n".join(s.get("run", "") for s in job.get("steps", []))


def locked_roc_validator():
    lock = (ROOT / "uv.lock").read_text()
    m = re.search(r'name = "roc-validator"\nversion = "([^"]+)"', lock)
    return m.group(1)


def chain_problems(name, job, install):
    "how *job* fails to run the check on the package *install* puts in a venv"
    found = []
    if job is None:
        return [f"no {name} job"]
    if job.get("continue-on-error"):
        found.append(f"{name} continues on error")
    for step in job.get("steps", []):
        if step.get("continue-on-error"):
            found.append(f"{name}: step {step.get('name')!r} continues on error")
    script = runs(job)
    if not re.search(install, script):
        found.append(f"{name} does not install the package with {install!r}")
    if not re.search(r"-I \S*" + re.escape(SCRIPT), script):
        found.append(f"{name} does not run {SCRIPT} with python -I")
    if '--forbid "$GITHUB_WORKSPACE"' not in script:
        found.append(f"{name} does not forbid importing from the checkout")
    if "--version" not in script:
        found.append(f"{name} does not pass the version to check")
    if 'cd "$RUNNER_TEMP"' not in script:
        found.append(f"{name} does not run outside the checkout")
    create = " ".join(str(s.get("with", {}).get("create-args", "")) for s in job.get("steps", []))
    for pkg in ("r-base", "bioconductor-deseq2", "bioconductor-fgsea"):
        if pkg not in create.split():
            found.append(f"{name} does not install {pkg}")
    pins = [
        s["env"]["ROC_VALIDATOR"]
        for s in job.get("steps", [])
        if "ROC_VALIDATOR" in s.get("env", {})
    ]
    if pins != [locked_roc_validator()]:
        found.append(f"{name} pins roc-validator {pins}, not uv.lock's {locked_roc_validator()}")
    for step in job.get("steps", []):
        if step.get("uses", "").startswith("actions/checkout"):
            w = step.get("with", {})
            if w.get("sparse-checkout") != "tests/release" or not w.get("path"):
                found.append(f"{name} checks out more than tests/release, or at the root")
    return found


def problems(workflow):
    found = []
    jobs = workflow.get("jobs") or {}
    found += chain_problems("wheel-chain", jobs.get("wheel-chain"), r"pip\" install .*dist/\*\.whl")
    found += chain_problems(
        "pypi-chain",
        jobs.get("pypi-chain"),
        r"--index-url https://pypi\.org/simple \"de_toolkit==\$VERSION\"",
    )
    if "wheel-chain" in jobs and "build" not in needs(jobs["wheel-chain"]):
        found.append("wheel-chain does not need build")
    if "pypi-chain" in jobs:
        if "publish" not in needs(jobs["pypi-chain"]):
            found.append("pypi-chain does not run after publish")
        cond = str(jobs["pypi-chain"].get("if", ""))
        if "needs.publish.result == 'success'" not in cond:
            found.append("pypi-chain does not run when publish succeeds")
    for job_id in ("publish", "attach-to-release"):
        job = jobs.get(job_id) or {}
        if "wheel-chain" not in needs(job):
            found.append(f"{job_id} does not wait for wheel-chain")
        if job.get("if") != TAG_ONLY:
            found.append(f"{job_id} runs on more than a pushed v* tag: if={job.get('if')!r}")
    triggers = workflow.get(True, workflow.get("on")) or {}
    if (triggers.get("push") or {}).get("tags") != ["v*"]:
        found.append("release.yml no longer runs on a pushed v* tag")
    return found


def test_release_runs_the_installed_package_to_a_validated_crate():
    assert problems(load()) == []


def test_the_pypi_check_installs_the_tag_version():
    script = runs(load()["jobs"]["pypi-chain"])
    assert 'VERSION="${GITHUB_REF_NAME#v}"' in script


# each alteration must be caught: (description, edit of the parsed workflow)
def _drop(job):
    return lambda w: w["jobs"].pop(job)


def _set(job, key, value):
    def edit(w):
        w["jobs"][job][key] = value

    return edit


def _step_continues(job):
    def edit(w):
        w["jobs"][job]["steps"][-2]["continue-on-error"] = True

    return edit


def _run_from_checkout(w):
    for s in w["jobs"]["pypi-chain"]["steps"]:
        if "run" in s:
            s["run"] = s["run"].replace(" -I ", " ")


def _no_fgsea(w):
    for s in w["jobs"]["wheel-chain"]["steps"]:
        if "create-args" in s.get("with", {}):
            s["with"]["create-args"] = s["with"]["create-args"].replace("bioconductor-fgsea", "")


def _install_from_checkout(w):
    for s in w["jobs"]["wheel-chain"]["steps"]:
        if "run" in s:
            s["run"] = s["run"].replace("dist/*.whl", "-e .")


def _full_checkout(w):
    w["jobs"]["wheel-chain"]["steps"][0] = {"uses": "actions/checkout@v4"}


ALTERATIONS = [
    ("no wheel-chain job", _drop("wheel-chain")),
    ("no pypi-chain job", _drop("pypi-chain")),
    ("publish does not wait for the wheel check", _set("publish", "needs", "build")),
    ("pypi-chain runs before publishing", _set("pypi-chain", "needs", "build")),
    ("publish on a pull request", _set("publish", "if", "true")),
    ("attach on a manual run", _set("attach-to-release", "if", None)),
    ("the wheel check may fail", _set("wheel-chain", "continue-on-error", True)),
    ("the PyPI check step may fail", _step_continues("pypi-chain")),
    ("the check imports from the checkout", _run_from_checkout),
    ("no fgsea in the environment", _no_fgsea),
    ("the checkout installed in place of the wheel", _install_from_checkout),
    ("the whole repository checked out at the root", _full_checkout),
]


@pytest.mark.parametrize("edit", [e for _, e in ALTERATIONS], ids=[d for d, _ in ALTERATIONS])
def test_an_altered_release_workflow_is_caught(edit):
    w = copy.deepcopy(load())
    edit(w)
    assert problems(w)
