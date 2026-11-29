"""The release check of the installed package (check_installed_chain.py,
#237) passes on a good crate and fails on a broken one.

With R (DESeq2, fgsea) and rocrate-validator, the whole chain runs against
the package as installed in the test environment, then the check is run
again on deliberately edited copies of its crate: one with the fgsea step's
DESeq2 input removed (the v1.0.0 crate's shape, #207), one that no longer
conforms to the Process Run Crate profile. Without R, the lineage half runs
on hand-written crates."""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest

import check_installed_chain as chain
from r_packages import needs_r

import de_toolkit

REPO = Path(__file__).resolve().parents[2]
NOT_A_VALIDATOR = shutil.which("true")  # accepts any crate, to test the lineage half alone


def _action(aid, name, objects, results):
    return {
        "@id": aid,
        "@type": "CreateAction",
        "name": name,
        "object": [{"@id": o} for o in objects] + [{"@id": "#param-x"}],
        "result": [{"@id": r} for r in results],
    }


def _crate(report, broken=False):
    "a crate with the chain's edges; *broken*: fgsea lists only the GMT (v1.0.0)"
    files = [
        "../counts.csv",
        "../sample_info.csv",
        "../sets.gmt",
        "../filtered.csv",
        "../norm.csv",
        "../de.csv",
        "../gsea.csv",
    ]
    graph = [{"@id": f, "@type": "File"} for f in files] + [
        {"@id": "#param-x", "@type": "PropertyValue"},
        _action("#filter", "detk-filter run", ["../counts.csv"], ["../filtered.csv"]),
        _action("#norm", "detk-norm deseq2 run", ["../filtered.csv"], ["../norm.csv"]),
        _action(
            "#de",
            "detk-de deseq2 run",
            ["../filtered.csv", "../sample_info.csv"],
            ["../de.csv"],
        ),
        _action(
            "#fgsea",
            "detk-enrich fgsea run",
            ["../sets.gmt"] if broken else ["../sets.gmt", "../de.csv"],
            ["../gsea.csv"],
        ),
    ]
    report.mkdir(exist_ok=True)
    (report / chain.CRATE).write_text(json.dumps({"@graph": graph}))
    return report


def check(report, validator=NOT_A_VALIDATOR):
    return chain.main(["--crate-only", "--validator", validator, str(report)])


# ------------------------------------------------------------ without R


@pytest.mark.skipif(NOT_A_VALIDATOR is None, reason="no `true` command")
def test_lineage_of_the_chain_passes(tmp_path, capsys):
    assert check(_crate(tmp_path / "r")) == 0
    out = capsys.readouterr().out
    assert (
        "../gsea.csv <- detk-enrich fgsea run <- detk-de deseq2 run <- detk-filter run"
        " <- ../counts.csv"
    ) in out
    assert "OK:" in out


@pytest.mark.skipif(NOT_A_VALIDATOR is None, reason="no `true` command")
def test_lineage_fails_without_the_fgsea_to_de_edge(tmp_path, capsys):
    assert check(_crate(tmp_path / "r", broken=True)) == 1
    err = capsys.readouterr().err
    assert "../gsea.csv does not trace back to ['../counts.csv', '../sample_info.csv']" in err


@pytest.mark.skipif(NOT_A_VALIDATOR is None, reason="no `true` command")
def test_lineage_fails_when_a_source_was_made_by_a_step(tmp_path, capsys):
    report = _crate(tmp_path / "r")
    crate = json.loads((report / chain.CRATE).read_text())
    for e in crate["@graph"]:
        if e["@id"] == "#filter":
            e["result"].append({"@id": "../counts.csv"})
    (report / chain.CRATE).write_text(json.dumps(crate))
    assert check(report) == 1
    assert "source files are the result of an action" in capsys.readouterr().err


def test_a_failing_validator_fails_the_check(tmp_path, capsys):
    assert check(_crate(tmp_path / "r"), validator=shutil.which("false") or "false") == 1
    assert "is not a valid Process Run Crate" in capsys.readouterr().err


def test_a_missing_crate_fails_the_check(tmp_path, capsys):
    assert check(tmp_path) == 1
    assert f"no {chain.CRATE}" in capsys.readouterr().err


def test_the_wrong_version_fails(capsys):
    with pytest.raises(chain.CheckFailed, match="expected de_toolkit 0.0.0"):
        chain.check_installed("0.0.0", [])


def test_an_import_from_the_checkout_fails():
    "the test environment's de_toolkit is the checkout: --forbid catches it"
    if not Path(de_toolkit.__file__).resolve().is_relative_to(REPO):
        pytest.skip("de_toolkit is installed outside the checkout here")
    with pytest.raises(chain.CheckFailed, match="not an install"):
        chain.check_installed(de_toolkit.__version__, [str(REPO)])


def test_the_chain_is_the_one_the_release_promises():
    "detk-filter -> detk-norm deseq2 -> detk-de deseq2 -> detk-enrich fgsea -c -> detk-report"
    assert [c[:2] for c in chain.CHAIN] == [
        ["detk-filter", "-o"],
        ["detk-norm", "deseq2"],
        ["detk-de", "deseq2"],
        ["detk-enrich", "fgsea"],
        ["detk-report", "generate"],
    ]
    assert "-c" in chain.CHAIN[3]


def test_the_counts_are_the_packaged_test_data(tmp_path):
    chain.write_inputs(tmp_path)
    packaged = Path(de_toolkit.__file__).parent / "test_data.csv"
    assert (tmp_path / "counts.csv").read_text() == packaged.read_text()
    samples = (tmp_path / "counts.csv").read_text().splitlines()[0].split(",")[1:]
    info = [line.split(",")[0] for line in chain.SAMPLE_INFO.splitlines()[1:]]
    assert samples == info


# --------------------------------------------- the whole chain, with R


@pytest.fixture(scope="module")
def chain_report(tmp_path_factory):
    "the chain run once against the installed package: its report directory"
    validator = shutil.which("rocrate-validator", path=os.path.dirname(sys.executable))
    if validator is None:
        pytest.skip("rocrate-validator is not installed")
    work = tmp_path_factory.mktemp("chain") / "work"
    rc = chain.main(["--version", de_toolkit.__version__, "--validator", validator, str(work)])
    assert rc == 0
    return work / "detk_report", validator


def _edited(report, tmp_path, edit):
    "a copy of the chain's work directory, its crate edited by *edit*"
    shutil.copytree(report.parent, tmp_path / "work")
    copy = tmp_path / "work" / report.name
    crate = json.loads((copy / chain.CRATE).read_text())
    edit(crate["@graph"])
    (copy / chain.CRATE).write_text(json.dumps(crate))
    return copy


@needs_r("DESeq2", "fgsea")
def test_the_installed_chain_passes(chain_report, capsys):
    report, validator = chain_report
    assert check(report, validator) == 0
    assert "is a valid Process Run Crate" in capsys.readouterr().out


@needs_r("DESeq2", "fgsea")
def test_the_check_fails_on_a_crate_without_the_fgsea_to_de_edge(chain_report, tmp_path, capsys):
    report, validator = chain_report

    def drop_de_input(graph):
        for e in graph:
            if e.get("name") == "detk-enrich fgsea run":
                e["object"] = [o for o in e["object"] if o["@id"] != "../de.csv"]

    assert check(_edited(report, tmp_path, drop_de_input), validator) == 1
    assert "../gsea.csv does not trace back to" in capsys.readouterr().err


@needs_r("DESeq2", "fgsea")
def test_the_check_fails_on_a_crate_that_is_not_a_process_run_crate(chain_report, tmp_path, capsys):
    report, validator = chain_report

    def drop_profile(graph):
        for e in graph:
            if e["@id"] == "./":
                e.pop("conformsTo", None)

    assert check(_edited(report, tmp_path, drop_profile), validator) == 1
    assert "is not a valid Process Run Crate" in capsys.readouterr().err
