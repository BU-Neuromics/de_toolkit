"""Checksums of each native step's files, on request (#235, DETK-0604).

With ``DETK_CHECKSUMS=1`` in the environment, each native detk command
records the SHA-256 and size of every file it read or wrote in its module
JSON (the envelope's ``checksums``), and the Process Run Crate puts them on
the File entities. Without it, the output is as in 1.0: no file has a
checksum. In 1.0.0 (and 1.0.1) no File entity of a native step carried a
checksum, requested or not.
"""

import hashlib
import json

import pytest

from de_toolkit.crate import CRATE_FILENAME, RO_CRATE_CONTEXT, WFRUN_CONTEXT
from de_toolkit.report import MODULE_SCHEMA_VERSION

# how checksums are asked for (DETK-0604); a literal, so the test runs on
# 1.0.1, which has no such setting
CHECKSUMS_ENV = "DETK_CHECKSUMS"

COUNTS = "gene,s1,s2,s3,s4\ng1,10,20,30,40\ng2,100,150,120,90\ng3,5,7,9,11\ng4,60,40,80,50\n"
SAMPLE_INFO = "sample,group\ns1,A\ns2,A\ns3,B\ns4,B\n"


@pytest.fixture
def work(tmp_path, monkeypatch):
    "A working directory holding counts.csv and sample_info.csv, checksums not asked for"
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(CHECKSUMS_ENV, raising=False)
    (tmp_path / "counts.csv").write_text(COUNTS)
    (tmp_path / "sample_info.csv").write_text(SAMPLE_INFO)
    return tmp_path


def run(main, argv, monkeypatch):
    "Run *main* on *argv*, the process's command line, as the console script does"
    monkeypatch.setattr("sys.argv", argv)
    main(argv)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def crate(work):
    return json.loads((work / "detk_report" / CRATE_FILENAME).read_text())


def files(work):
    "The File entities of the default report's crate, by id"
    return {e["@id"]: e for e in crate(work)["@graph"] if e["@type"] == "File"}


def docs(work):
    return [
        json.loads(p.read_text()) for p in sorted((work / "detk_report" / "json").glob("*.json"))
    ]


def norm_deseq2(monkeypatch, *extra):
    from de_toolkit.norm import main

    argv = ["detk-norm", "deseq2", "--size-factors=sf.tsv", *extra, "counts.csv"]
    run(main, argv, monkeypatch)


# ----------------------------------------------------- the reproduction


def test_requested_each_file_the_step_read_or_wrote_has_its_sha256(work, monkeypatch):
    # in 1.0.1 no File entity of a native step carried a checksum, even with
    # DETK_CHECKSUMS=1
    monkeypatch.setenv(CHECKSUMS_ENV, "1")
    norm_deseq2(monkeypatch, "-o", "norm.csv")

    ents = files(work)
    assert set(ents) == {"../counts.csv", "../norm.csv", "../sf.tsv"}
    for ref, ent in ents.items():
        path = work / ref[3:]
        assert ent["sha256"] == sha256(path), ref
        assert ent["contentSize"] == str(path.stat().st_size), ref
    assert crate(work)["@context"] == [RO_CRATE_CONTEXT, WFRUN_CONTEXT]


def test_not_requested_no_file_has_a_checksum(work, monkeypatch):
    # the output is as in 1.0: no checksum in the crate or the module JSON
    norm_deseq2(monkeypatch, "-o", "norm.csv")

    for ent in files(work).values():
        assert "sha256" not in ent and "contentSize" not in ent
    assert crate(work)["@context"] == RO_CRATE_CONTEXT
    (doc,) = docs(work)
    assert "checksums" not in doc
    assert doc["schema_version"] == MODULE_SCHEMA_VERSION == "1.2"


@pytest.mark.parametrize("value", ["", "0", "no", "false", "off"])
def test_other_values_do_not_ask_for_checksums(work, monkeypatch, value):
    from de_toolkit.report import checksums_requested

    monkeypatch.setenv(CHECKSUMS_ENV, value)
    assert not checksums_requested()
    norm_deseq2(monkeypatch, "-o", "norm.csv")
    (doc,) = docs(work)
    assert "checksums" not in doc


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_values_that_ask_for_checksums(monkeypatch, value):
    from de_toolkit.report import checksums_requested

    monkeypatch.setenv(CHECKSUMS_ENV, value)
    assert checksums_requested()


# ------------------------------------------------------- the module JSON


def test_module_json_records_each_file_relative_to_workdir(work, monkeypatch):
    monkeypatch.setenv(CHECKSUMS_ENV, "1")
    norm_deseq2(monkeypatch, "-o", str(work / "norm.csv"))  # typed absolute

    (doc,) = docs(work)
    assert doc["schema_version"] == "1.3"
    assert doc["checksums"] == [
        {"path": name, "sha256": sha256(work / name), "size": (work / name).stat().st_size}
        for name in ("counts.csv", "norm.csv", "sf.tsv")
    ]


def test_the_sample_information_file_has_its_checksum(work, monkeypatch):
    from de_toolkit.filter import main

    monkeypatch.setenv(CHECKSUMS_ENV, "1")
    argv = ["detk-filter", "-o", "filtered.csv", "mean(group) > 1", "counts.csv"]
    run(main, argv + ["sample_info.csv"], monkeypatch)

    ents = files(work)
    assert set(ents) == {"../counts.csv", "../sample_info.csv", "../filtered.csv"}
    for ref, ent in ents.items():
        assert ent["sha256"] == sha256(work / ref[3:]), ref


def test_standard_output_has_no_checksum(work, monkeypatch, capsys):
    # counts on standard output: no file, so nothing to hash; the size
    # factors file and the input still are
    monkeypatch.setenv(CHECKSUMS_ENV, "1")
    norm_deseq2(monkeypatch)

    (doc,) = docs(work)
    assert [c["path"] for c in doc["checksums"]] == ["counts.csv", "sf.tsv"]
    assert set(files(work)) == {"../counts.csv", "../sf.tsv"}


def test_a_chained_file_carries_its_checksum_in_both_steps(work, monkeypatch):
    # one step's output, the next one's input: one File, one checksum
    from de_toolkit.filter import main as filter_main

    monkeypatch.setenv(CHECKSUMS_ENV, "1")
    norm_deseq2(monkeypatch, "-o", "norm.csv")
    argv = ["detk-filter", "-o", "filtered.csv", "mean(all) > 1", "norm.csv"]
    run(filter_main, argv, monkeypatch)

    ents = files(work)
    assert ents["../norm.csv"]["sha256"] == sha256(work / "norm.csv")
    actions = [e for e in crate(work)["@graph"] if e["@type"] == "CreateAction"]
    assert any({"@id": "../norm.csv"} in a.get("result", []) for a in actions)
    assert any({"@id": "../norm.csv"} in a.get("object", []) for a in actions)


def test_record_keeps_its_own_checksums(work, monkeypatch):
    # detk-util record checksums its files itself (DETK-0061); its
    # envelope gets no second copy
    from de_toolkit.util import main

    monkeypatch.setenv(CHECKSUMS_ENV, "1")
    argv = ["detk-util", "record", "-i", "counts.csv", "-o", "copy.csv", "--", "cp"]
    run(main, argv + ["counts.csv", "copy.csv"], monkeypatch)

    (doc,) = docs(work)
    assert "checksums" not in doc
    assert doc["schema_version"] == "1.2"
    assert files(work)["../copy.csv"]["sha256"] == sha256(work / "copy.csv")
