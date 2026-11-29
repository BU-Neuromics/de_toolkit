"""The crate names R and the R/Bioconductor packages a step ran (#233).

In 1.0.0 the crate action of an R-backed step (``detk-de deseq2``, say) had
the detk tool as its only ``instrument``, with no word of R or of DESeq2's
version. Each R-backed action now lists, after the detk tool, R and every
package its scripts attached, as ``SoftwareApplication`` entities whose
versions were read from the R session that ran.
"""

import json
import os
import subprocess
import sys

import numpy as np
import pytest

from de_toolkit import wrapr
from de_toolkit.crate import CRATE_FILENAME, build_crate, write_crate

from r_packages import needs_r
from test_crate import assert_valid_process_run_crate, doc, graph_of


def instrument_of(action):
    "The action's instrument, as a list of the entities' ids"
    inst = action["instrument"]
    return [i["@id"] for i in (inst if isinstance(inst, list) else [inst])]


def ran(graph, action):
    "{name: version} of the software, besides the detk tool, the action used"
    ids = instrument_of(action)[1:]
    for i in ids:
        assert graph[i]["@type"] == "SoftwareApplication"
    return {graph[i]["name"]: graph[i]["softwareVersion"] for i in ids}


# ------------------------------------------- the crate of a document (no R)

SOFTWARE = [
    {"name": "R", "version": "4.4.1"},
    {"name": "DESeq2", "version": "1.46.0"},
    {"name": "jsonlite", "version": "1.8.9"},
]


def test_software_of_a_document_is_in_the_instrument(tmp_path):
    crate = build_crate([doc("deseq2counts", "d1", software=SOFTWARE)], str(tmp_path))
    g = graph_of(crate)
    (action,) = [e for e in g.values() if e["@type"] == "CreateAction"]

    # the detk tool first, as before, then what it ran
    assert g[instrument_of(action)[0]]["name"] == "detk-de deseq2"
    assert ran(g, action) == {"R": "4.4.1", "DESeq2": "1.46.0", "jsonlite": "1.8.9"}


def test_software_entities_are_shared_across_actions(tmp_path):
    docs = [
        doc("deseq2norm", "n1", software=SOFTWARE[:2], last_modified=1),
        doc("deseq2counts", "d1", software=SOFTWARE, last_modified=2),
    ]
    g = graph_of(build_crate(docs, str(tmp_path)))
    r = [e for e in g.values() if e["@type"] == "SoftwareApplication" and e["name"] == "R"]
    assert len(r) == 1
    actions = [e for e in g.values() if e["@type"] == "CreateAction"]
    assert all(r[0]["@id"] in instrument_of(a) for a in actions)


def test_a_step_without_r_keeps_one_instrument(tmp_path):
    # a document with no software (a step without R, or schema 1.2 and
    # before) gives the crate it gave before
    g = graph_of(build_crate([doc("basestats", "b1")], str(tmp_path)))
    (action,) = [e for e in g.values() if e["@type"] == "CreateAction"]
    assert isinstance(action["instrument"], dict)


def test_crate_with_software_validates(tmp_path):
    pytest.importorskip("rocrate_validator")
    report = tmp_path / "detk_report"
    report.mkdir()
    write_crate([doc("deseq2counts", "d1", software=SOFTWARE, workdir="..")], str(report))
    assert_valid_process_run_crate(report)


# --------------------------------------------- the R session that ran (R)


def r_versions(*packages):
    "{name: version} of R and *packages*, as the installed R reports them"
    code = 'cat("R", paste(R.version$major, R.version$minor, sep="."), "\\n");' + "".join(
        f'cat("{p}", as.character(packageVersion("{p}")), "\\n");' for p in packages
    )
    p = subprocess.run(
        [wrapr.get_r_path(), "--vanilla", "-e", code], capture_output=True, text=True, check=True
    )
    return dict(line.split() for line in p.stdout.splitlines() if line.strip())


@needs_r()
def test_wrapr_reads_the_versions_from_the_session():
    wrapr.take_software()
    with wrapr.wrapr("x <- 1") as r:
        software = r.software
    expected = r_versions("jsonlite")
    # R first, then what the script attached (the wrapr template attaches
    # jsonlite); no base package
    assert software[0] == {"name": "R", "version": expected["R"]}
    assert {"name": "jsonlite", "version": expected["jsonlite"]} in software
    assert not {e["name"] for e in software} & {"stats", "utils", "methods", "base"}
    assert wrapr.take_software() == software
    assert wrapr.session_software() == []


def counts_csv(path):
    "A counts matrix DESeq2 fits: 200 genes, 3 samples in each of 2 groups"
    rng = np.random.default_rng(233)
    mean = rng.gamma(2, 100, size=200)
    with open(path, "w") as f:
        f.write("gene," + ",".join(f"s{i}" for i in range(1, 7)) + "\n")
        for g, m in enumerate(mean):
            row = rng.negative_binomial(5, 5 / (5 + m), size=6)
            f.write(f"g{g}," + ",".join(str(v) for v in row) + "\n")


@needs_r("DESeq2")
def test_deseq2_crate_names_r_and_deseq2(tmp_path):
    # in 1.0.0 the action's instrument was detk-de deseq2 alone
    counts_csv(tmp_path / "counts.csv")
    (tmp_path / "sample_info.csv").write_text(
        "sample,group\n" + "".join(f"s{i},{'AB'[i > 3]}\n" for i in range(1, 7))
    )
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    p = subprocess.run(
        ["detk-de", "deseq2", "-o", "de.csv", "counts ~ group", "counts.csv", "sample_info.csv"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert p.returncode == 0, p.stderr

    report = tmp_path / "detk_report"
    g = graph_of(json.loads((report / CRATE_FILENAME).read_text()))
    (action,) = [e for e in g.values() if e["@type"] == "CreateAction"]
    assert g[instrument_of(action)[0]]["name"] == "detk-de deseq2"

    software = ran(g, action)
    expected = r_versions("DESeq2")
    assert software["R"] == expected["R"]
    assert software["DESeq2"] == expected["DESeq2"]

    pytest.importorskip("rocrate_validator")
    assert_valid_process_run_crate(report)
