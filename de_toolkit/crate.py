"""
Process Run Crate emitter.

Writes an ``ro-crate-metadata.json`` describing every recorded detk tool
invocation as standards-conformant provenance, following the Workflow Run
RO-Crate *Process Run Crate* profile (https://w3id.org/ro/wfrun/process/0.5),
which models exactly detk's execution style: individual tools run by hand or
by a script, chained through data lineage (one action's output file is the
next action's input) -- an "implicit workflow".

The crate is a second, standards-facing view of the same facts recorded in the
module JSON documents under ``<report_dir>/json/``:

- each module document becomes a ``CreateAction`` (with a deterministic
  ``urn:uuid`` derived from the document id, so regeneration is idempotent)
- each detk subtool is a ``SoftwareApplication`` (per-subtool granularity,
  e.g. ``detk-norm deseq2`` and ``detk-norm library`` are distinct entities)
- invocation parameters become ``PropertyValue`` entities in the action's
  ``object`` list, alongside the input files
- input/output files are shared ``File`` entities, so chaining is visible in
  the graph
- a step ``detk-util record`` recorded (an external command, DETK-0061) is a
  ``CreateAction`` whose ``instrument`` is the external tool with its version,
  since that is the software that made its files; its ``object`` and
  ``result`` list every input and output (the envelope's ``in_file_paths``
  and ``out_file_paths``)
- a ``File`` carries ``sha256`` and ``contentSize`` only when detk-util
  record checksummed it (DETK-0061): a file named in the ``properties``
  ``inputs`` or ``outputs`` of a step it recorded, with the checksum and
  size it took there. A file of a recorded step whose checksum the envelope
  does not hold has neither, nor has any file of a detk command unless a
  recorded step checksummed the same file (it then carries that step's
  checksum, the producer's when one step wrote it and another read it)
- a step that ran R lists, after the detk tool in its action's
  ``instrument``, R and each R/Bioconductor package its scripts attached as
  a ``SoftwareApplication`` with its ``softwareVersion``, read from the R
  session that ran (the document's ``software``, #233); one entity for each
  name and version, shared by every action that used it
- a command that wrote its result to standard output (``out_file_path``
  ``stdout``, the marker) has no ``result`` File for it

The crate is written into the report directory and rooted there
(DETK-0280): each report has its own, and a file is named by its path
relative to the report directory (``../counts.csv`` for a file in the working
directory of the default ``./detk_report``), never by an absolute ``file://``
URI. The emitter is hand-rolled (the crate is a single JSON-LD file)
to avoid a runtime dependency; conformance is checked in the test suite.
"""

import json
import math
import os
import pathlib
import urllib.parse
import uuid
from datetime import datetime, UTC

import numpy as np

from .version import __version__

PROFILE_URI = "https://w3id.org/ro/wfrun/process/0.5"
RO_CRATE_SPEC = "https://w3id.org/ro/crate/1.1"
RO_CRATE_CONTEXT = "https://w3id.org/ro/crate/1.1/context"
# the Workflow Run terms (sha256), added to the context when a file has one
WFRUN_CONTEXT = "https://w3id.org/ro/terms/workflow-run/context"
CRATE_FILENAME = "ro-crate-metadata.json"
# the out_file_path a detk command records when it writes its result to
# standard output (its -o default); not a file, so the crate lists none for it.
# A file really named stdout is recorded ./stdout (see report._file_relpath)
STDOUT_MARKER = "stdout"


def finite_json(obj):
    """A copy of *obj* that is strictly valid JSON when serialized (#116):
    a non-finite number (NaN, inf, -inf), Python or numpy, at any nesting
    level, becomes None (JSON null); numpy scalars and arrays become their
    Python values; tuples become lists. Mappings keep their key order."""
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        value = float(obj)
        return value if math.isfinite(value) else None
    if isinstance(obj, dict):
        return {k: finite_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [finite_json(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return finite_json(obj.tolist())
    return obj


_REPO_URL = "https://github.com/BU-Neuromics/de_toolkit"
_DOCS_URL = "https://bu-neuromics.github.io/de_toolkit/"

# module name (lowercased DetkModule subclass) -> (executable, subcommand)
SUBTOOLS = {
    "basestats": ("detk-stats", "basestats"),
    "coldist": ("detk-stats", "coldist"),
    "rowdist": ("detk-stats", "rowdist"),
    "colzero": ("detk-stats", "colzero"),
    "rowzero": ("detk-stats", "rowzero"),
    "entropy": ("detk-stats", "entropy"),
    "pca": ("detk-stats", "pca"),
    "filtercounts": ("detk-filter", None),
    "deseq2norm": ("detk-norm", "deseq2"),
    "librarysize": ("detk-norm", "library"),
    "fpkmcounts": ("detk-norm", "fpkm"),
    "cpmcounts": ("detk-norm", "cpm"),
    "tpmcounts": ("detk-norm", "tpm"),
    "plogcounts": ("detk-transform", "plog"),
    "vstcounts": ("detk-transform", "vst"),
    "rlogcounts": ("detk-transform", "rlog"),
    "deseq2counts": ("detk-de", "deseq2"),
    "flgcounts": ("detk-de", "firth"),
    "fgseares": ("detk-enrich", "fgsea"),
    "tidy": ("detk-util", "tidy"),
    "tidycounts": ("detk-util", "tidy-counts"),
    "tidycovs": ("detk-util", "tidy-covs"),
    "annotate": ("detk-util", "annotate"),
    "gather": ("detk-util", "gather"),
    "record": ("detk-util", "record"),
    "pmftransform": ("detk-outlier", "shrink"),
    "shrinkcounts": ("detk-outlier", "shrink"),
    "entropycounts": ("detk-outlier", "entropy"),
}

_ENCODING_FORMATS = {
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".txt": "text/plain",
    ".json": "application/json",
    ".html": "text/html",
    ".gz": "application/gzip",
    ".gmt": "text/tab-separated-values",
    ".rda": "application/octet-stream",
    ".rds": "application/octet-stream",
}


def _tool_label(name):
    "Human-readable tool label for a module name, e.g. 'detk-norm deseq2'."
    exe, sub = SUBTOOLS.get(name, ("detk", name))
    return f"{exe} {sub}" if sub else exe


def _software_id(name):
    exe, sub = SUBTOOLS.get(name, ("detk", name))
    frag = f"{exe}-{sub}" if sub else exe
    return f"{_REPO_URL}#{frag}"


def _action_id(doc_id):
    "Deterministic urn:uuid for a module document id, stable across rebuilds."
    return "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{_REPO_URL}/run/{doc_id}"))


def _file_ref(path, workdir, crate_root, report_dir=None):
    """Crate identifier for *path*: its POSIX path relative to the crate
    root. *path* is relative to the document's *workdir*, which is relative
    to *report_dir* (the crate root unless given; an absolute workdir, as
    schema 1.0 and 1.1 documents hold, is itself). An absolute ``file://``
    URI only when no relative path exists (another Windows drive)."""
    if path is None:
        return None
    if workdir is None:
        base = os.getcwd()
    else:
        base = os.path.join(report_dir or crate_root, workdir)
    abspath = os.path.normpath(os.path.join(base, path))
    try:
        rel = os.path.relpath(abspath, crate_root)
    except ValueError:
        return pathlib.Path(abspath).as_uri()
    return pathlib.PurePath(rel).as_posix()


def _file_entity(ref):
    ent = {"@id": ref, "@type": "File"}
    name = ref.rsplit("/", 1)[-1]
    ent["name"] = name
    fmt = _ENCODING_FORMATS.get(os.path.splitext(name)[1].lower())
    if fmt:
        ent["encodingFormat"] = fmt
    return ent


def _is_local(ref):
    return ref is not None and not ref.startswith("file://")


def _paths(doc, many, one):
    "The file paths of *doc*: the list *many* when written (schema 1.1), else [*one*]"
    paths = doc.get(many)
    if paths is None:
        paths = [doc.get(one)]
    return [p for p in paths if p is not None]


def _link(files, ref, digest, produced):
    """The reference to the File entity *ref*, made in *files* if new;
    *digest* (record's sha256 and size of it) goes on the entity: the
    producer's wins, a reader's fills one in"""
    ent = files.setdefault(ref, _file_entity(ref))
    if digest and digest.get("sha256") and (produced or "sha256" not in ent):
        ent["sha256"] = digest["sha256"]
        if digest.get("size") is not None:
            ent["contentSize"] = str(digest["size"])
    return {"@id": ref}


def _recorded_tool(doc):
    """(tool, version) of a step detk-util record recorded, from its params"""
    params = doc.get("params") or {}
    tool = params.get("tool") or "unknown"
    version = params.get("tool_version") or "unknown"
    return str(tool), str(version)


def _recorded_tool_id(tool, version):
    return "#tool-" + urllib.parse.quote(f"{tool}-{version}", safe="")


def _software_entity_id(name, version):
    return "#software-" + urllib.parse.quote(f"{name}-{version}", safe="")


def _ran_software(doc):
    """(name, version) of each piece of software besides detk the step of
    *doc* ran (R and its packages), as its document's ``software`` lists it"""
    ran = []
    for entry in doc.get("software") or []:
        if isinstance(entry, dict) and entry.get("name"):
            ran.append((str(entry["name"]), str(entry.get("version") or "unknown")))
    return ran


def build_crate(docs, crate_root, report_dir=None):
    """Build the crate JSON-LD (as a dict) for *docs*, a list of module JSON
    documents (as written by DetkModuleJSON), rooted at *crate_root*;
    *report_dir*, the directory the documents' workdir is relative to, is
    the crate root unless given."""
    files = {}  # ref -> entity, shared across actions so lineage is visible
    software = {}
    actions = []
    param_entities = []

    for doc in sorted(docs, key=lambda d: d.get("last_modified", 0)):
        name = doc.get("name", "unknown")
        doc_id = doc.get("id", name)
        workdir = doc.get("workdir")

        def ref_of(path, workdir=workdir):
            return _file_ref(path, workdir, crate_root, report_dir)

        recorded = name == "record"
        if recorded:
            # the external tool made the files, so it is the instrument
            tool, version = _recorded_tool(doc)
            sw_id = _recorded_tool_id(tool, version)
            action_name = f"{tool} run (recorded by {_tool_label(name)})"
            if sw_id not in software:
                software[sw_id] = {
                    "@id": sw_id,
                    "@type": "SoftwareApplication",
                    "name": tool,
                    "softwareVersion": version,
                }
        else:
            sw_id = _software_id(name)
            action_name = f"{_tool_label(name)} run"
            if sw_id not in software:
                software[sw_id] = {
                    "@id": sw_id,
                    "@type": "SoftwareApplication",
                    "name": _tool_label(name),
                    "url": _DOCS_URL,
                    "softwareVersion": doc.get("detk_version", __version__),
                }

        # the checksums record took of its files, by the file they name
        digests = {}
        if recorded:
            props = doc.get("properties") or {}
            for d in list(props.get("inputs") or []) + list(props.get("outputs") or []):
                if isinstance(d, dict) and d.get("path") is not None:
                    digests[ref_of(d["path"])] = d

        objects = []
        seen = set()
        inputs = _paths(doc, "in_file_paths", "in_file_path")
        if doc.get("column_data_path") is not None:
            inputs.append(doc["column_data_path"])
        for path in inputs:
            ref = _link(files, ref_of(path), digests.get(ref_of(path)), produced=False)
            if ref["@id"] not in seen:
                seen.add(ref["@id"])
                objects.append(ref)

        params = doc.get("params") or {}
        for key in sorted(params):
            value = params[key]
            if value is None:
                continue
            pid = f"#param-{doc_id}-{key}"
            param_entities.append(
                {
                    "@id": pid,
                    "@type": "PropertyValue",
                    "name": f"{_tool_label(name)} {key}",
                    "value": value
                    if isinstance(value, (str, int, float, bool))
                    else json.dumps(finite_json(value), allow_nan=False),
                }
            )
            objects.append({"@id": pid})

        results = []
        seen = set()
        for path in _paths(doc, "out_file_paths", "out_file_path"):
            # standard output is no file; a step record recorded names only
            # files it found and checksummed, so its stdout is one
            if path == STDOUT_MARKER and not recorded:
                continue
            ref = _link(files, ref_of(path), digests.get(ref_of(path)), produced=True)
            if ref["@id"] not in seen:
                seen.add(ref["@id"])
                results.append(ref)

        # R and the packages the step loaded, after the detk tool
        instrument = [{"@id": sw_id}]
        for tool, version in _ran_software(doc):
            ran_id = _software_entity_id(tool, version)
            software.setdefault(
                ran_id,
                {
                    "@id": ran_id,
                    "@type": "SoftwareApplication",
                    "name": tool,
                    "softwareVersion": version,
                },
            )
            if {"@id": ran_id} not in instrument:
                instrument.append({"@id": ran_id})

        action = {
            "@id": _action_id(doc_id),
            "@type": "CreateAction",
            "name": action_name,
            "instrument": instrument if len(instrument) > 1 else instrument[0],
        }
        if doc.get("start_time"):
            action["startTime"] = doc["start_time"]
        if doc.get("end_time"):
            action["endTime"] = doc["end_time"]
        if objects:
            action["object"] = objects
        if results:
            action["result"] = results
        actions.append(action)

    has_part = [
        {"@id": ref}
        for ref, ent in files.items()
        if _is_local(ref) and os.path.exists(os.path.join(crate_root, ref))
    ]

    root = {
        "@id": "./",
        "@type": "Dataset",
        "conformsTo": {"@id": PROFILE_URI},
        "name": "detk analysis provenance",
        "description": (
            "Provenance of the de_toolkit (detk) tool executions in the report "
            "in this directory, recorded as a Process Run Crate. Each "
            "CreateAction is one detk invocation; the same facts in detk's "
            "native format are in the json/ folder beside this file. File "
            "paths are relative to this directory."
        ),
        # detk cannot assert a license over the user's data; RO-Crate allows a
        # textual statement, and the owner may replace it with a license URI
        "license": (
            "Not specified -- rights to the data described by this crate remain with its owner."
        ),
        "datePublished": datetime.now(UTC).isoformat(),
        "hasPart": has_part,
        "mentions": [{"@id": a["@id"]} for a in actions],
    }

    # the profile itself must be present in the graph as a contextual entity
    profile = {
        "@id": PROFILE_URI,
        "@type": "CreativeWork",
        "name": "Process Run Crate",
        "version": PROFILE_URI.rsplit("/", 1)[-1],
    }

    descriptor = {
        "@id": CRATE_FILENAME,
        "@type": "CreativeWork",
        "conformsTo": {"@id": RO_CRATE_SPEC},
        "about": {"@id": "./"},
    }

    graph = [descriptor, root, profile]
    graph.extend(files.values())
    graph.extend(software.values())
    graph.extend(param_entities)
    graph.extend(actions)

    context = RO_CRATE_CONTEXT
    if any("sha256" in ent for ent in files.values()):
        context = [RO_CRATE_CONTEXT, WFRUN_CONTEXT]
    return {"@context": context, "@graph": graph}


def write_crate(docs, crate_root, report_dir=None):
    """Write ro-crate-metadata.json for *docs* at *crate_root* (the report
    directory, which *report_dir* is unless given). Returns the path
    written, or None if there are no documents to describe."""
    if not docs:
        return None
    crate = build_crate(docs, crate_root, report_dir)
    path = os.path.join(crate_root, CRATE_FILENAME)
    with open(path, "w") as f:
        json.dump(finite_json(crate), f, indent=2, allow_nan=False)
    return path
