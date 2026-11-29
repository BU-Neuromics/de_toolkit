"""
detk-wrapr check (#239): its own options only, and the R packages each detk
method needs. A stub Rscript stands in for an R library with R and jsonlite
but without DESeq2 or logistf, the audit's case, so these tests need no R.
"""

import os
import stat

import pytest

import cli_adapter

# `Rscript -e "library(pkg)"` succeeds for the packages in the case and
# fails for any other, as R does for a missing package
STUB = """#!/bin/sh
case "$2" in
  {present}) exit 0 ;;
  *) echo "Error in $2 : there is no package" >&2; exit 1 ;;
esac
"""


def _stub(directory, *present):
    "A stub Rscript in *directory* whose library has the packages *present*"
    directory.mkdir(exist_ok=True)
    rscript = directory / "Rscript"
    cases = "|".join(f'"library({p})"' for p in present) or '"never"'
    rscript.write_text(STUB.format(present=cases))
    rscript.chmod(rscript.stat().st_mode | stat.S_IXUSR)
    return rscript


@pytest.fixture
def stub_r(tmp_path, monkeypatch):
    "PATH holds only a stub Rscript with jsonlite and fgsea, without DESeq2 or logistf"
    if os.name != "posix":
        pytest.skip("the stub Rscript is a shell script")
    rscript = _stub(tmp_path / "bin", "jsonlite", "fgsea")
    monkeypatch.setenv("PATH", str(rscript.parent))
    monkeypatch.chdir(tmp_path)
    return rscript


def check(*args):
    "detk-wrapr check, in process: its exit code and its warnings and errors"
    return cli_adapter.run(("detk-wrapr", "check", *args))


def check_logged(*args):
    "detk-wrapr check as installed, so its stderr has the lines it logs at INFO"
    return cli_adapter.run_console(("detk-wrapr", "check", *args))


def found_lines(stderr):
    "The '<pkg> found: <bool>' lines check logs, as {pkg: line}"
    lines = {}
    for line in stderr.splitlines():
        if " found: " in line:
            message = line.split(": ", 1)[-1] if line.startswith("[") else line
            lines[message.split(" found: ")[0].split()[-1]] = message
    return lines


# --------------------------------------------- the audit's case, reproduced
def test_without_a_method_check_keeps_its_exit_status(stub_r):
    # R and jsonlite are what check required in 1.0: exit 0 as then
    outcome = check()
    assert outcome.code == 0, outcome.stderr


def test_check_lists_each_method_package_as_found_or_missing(stub_r):
    found = found_lines(check_logged().stderr)
    assert "found: True" in found["jsonlite"]
    assert "found: True" in found["fgsea"]
    assert "found: False" in found["DESeq2"]
    assert "found: False" in found["logistf"]
    # BiocParallel is listed, as optional
    assert "found: False" in found["BiocParallel"]
    assert "optional" in found["BiocParallel"]
    # each names the detk command that uses it
    assert "detk-de deseq2" in found["DESeq2"]
    assert "detk-de firth" in found["logistf"]
    assert "detk-enrich fgsea" in found["fgsea"]


@pytest.mark.parametrize(
    "method,missing,install",
    [
        ("deseq2", "DESeq2", 'BiocManager::install("DESeq2")'),
        ("firth", "logistf", 'install.packages("logistf")'),
        ("vst", "DESeq2", 'BiocManager::install("DESeq2")'),
    ],
)
def test_asked_about_a_method_check_exits_1_naming_the_missing_package(
    stub_r, method, missing, install
):
    outcome = check("--method", method)
    assert outcome.code == 1
    last = outcome.stderr.strip().splitlines()[-1]
    assert last.startswith("detk-wrapr: error:"), last
    assert missing in last
    assert install in last


def test_a_method_whose_packages_are_found_exits_0(stub_r):
    outcome = check("--method", "fgsea")
    assert outcome.code == 0, outcome.stderr


def test_an_optional_package_missing_does_not_fail_its_method(tmp_path, monkeypatch):
    rscript = _stub(tmp_path / "bin", "jsonlite", "DESeq2", "SummarizedExperiment")
    monkeypatch.setenv("PATH", str(rscript.parent))
    monkeypatch.chdir(tmp_path)
    outcome = check_logged("--method", "deseq2")
    assert outcome.code == 0, outcome.stderr
    assert "found: False" in found_lines(outcome.stderr)["BiocParallel"]


def test_several_methods_name_every_missing_package(stub_r):
    outcome = check("--method", "deseq2", "--method", "firth", "--method", "fgsea")
    assert outcome.code == 1
    last = outcome.stderr.strip().splitlines()[-1]
    assert "DESeq2" in last and "logistf" in last
    # fgsea is found: no install hint for it
    assert 'install("fgsea")' not in last


def test_an_unknown_method_is_a_usage_error(stub_r):
    outcome = cli_adapter.invoke(("detk-wrapr", "check", "--method", "edger"))
    assert outcome.code == 2
    assert "edger" in outcome.stderr


def test_jsonlite_missing_still_fails_without_a_method(tmp_path, monkeypatch):
    rscript = _stub(tmp_path / "bin", "DESeq2")
    monkeypatch.setenv("PATH", str(rscript.parent))
    monkeypatch.chdir(tmp_path)
    outcome = check()
    assert outcome.code == 1
    assert "jsonlite" in outcome.stderr.strip().splitlines()[-1]


def test_rpath_names_the_rscript_check_asks(tmp_path, monkeypatch):
    # PATH has no Rscript; --rpath names the stub, which check then asks
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.chdir(tmp_path)
    rscript = _stub(tmp_path / "bin", "jsonlite", "logistf")
    outcome = check_logged("--rpath", str(rscript), "--method", "firth")
    assert outcome.code == 0, outcome.stderr
    assert str(rscript) in outcome.stderr


def test_an_rpath_that_is_not_an_executable_exits_1(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    outcome = check("--rpath", str(tmp_path / "no-such-Rscript"))
    assert outcome.code == 1
    assert "no-such-Rscript" in outcome.stderr.strip().splitlines()[-1]


# ------------------------------------------------- check's own options only
@pytest.mark.parametrize(
    "option",
    [
        ("--meta-in", "x.csv"),
        ("--meta-out", "x.csv"),
        ("--params-in", "x.json"),
        ("--params-out", "x.json"),
        ("--strict",),
        ("--routput-dir", "d"),
        ("-d", "\t"),
        ("--out-delim", "\t"),
        ("--report-dir", "d"),
        ("--no-report",),
    ],
)
def test_check_does_not_accept_options_that_do_nothing_for_it(option):
    outcome = cli_adapter.invoke(("detk-wrapr", "check", *option))
    assert outcome.code == 2, outcome.stderr
    assert option[0] in outcome.stderr


def test_check_help_lists_only_its_own_options():
    outcome = cli_adapter.invoke(("detk-wrapr", "check", "--help"))
    assert outcome.code == 0
    options = {
        word.rstrip(",")
        for line in outcome.stdout.splitlines()
        if line.startswith("  -")
        for word in line.split()
        if word.startswith("-")
    }
    assert options == {
        "-h",
        "--help",
        "--rpath",
        "--method",
        "--version",
        "-v",
        "--verbose",
        "-q",
        "--quiet",
        "--shut-up",
    }


def test_run_keeps_every_option():
    outcome = cli_adapter.invoke(("detk-wrapr", "run", "--help"))
    for option in ("--rpath", "--routput-dir", "--meta-in", "--params-out", "--strict"):
        assert option in outcome.stdout
    for option in ("--out-delim", "--report-dir", "--no-report", "--method"):
        assert (option in outcome.stdout) == (option != "--method")
