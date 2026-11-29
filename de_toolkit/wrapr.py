r"""
Run R from detk: check that R and the packages detk needs are installed
(check), or run a standalone R script with a counts matrix, its sample
information and parameters handed to it the way detk's own R steps receive
them (run).
"""

# each subcommand: the one line the command's help lists it with, its
# description and its examples
SUBCOMMANDS = {
    "check": dict(
        help="Check that R and the packages detk's R methods need are installed",
        description="""\
Check that the Rscript executable is found and that the R package jsonlite,
which the wrapr interface needs, is installed; then list each R package a
detk method uses as found or missing. Exits 1 if Rscript or jsonlite is
missing, or if a package a method named with --method needs is missing.""",
        examples=[
            ("Check the R installation detk will use", "detk-wrapr check"),
            (
                "Check that detk-de deseq2 and detk-de firth can run",
                "detk-wrapr check --method deseq2 --method firth",
            ),
        ],
    ),
    "run": dict(
        help="Run an R script with a counts matrix and parameters",
        description="""\
Run the R script <rscript> with Rscript, handing it the counts file
<counts_in> (and the sample information file given with --meta-in) and the
parameters in --params-in, the way detk's own R steps receive them. The
script's output goes to <out>.""",
        examples=[
            (
                "Run script.R on counts.csv and its sample information",
                "detk-wrapr run --meta-in=sample_info.csv script.R counts.csv out.csv",
            ),
        ],
    ),
}


# the detk methods that run R (detk-wrapr check --method): the command each
# is, the R packages it needs, and those it uses only when asked (detk-de
# deseq2 --cores runs DESeq2 in parallel with BiocParallel). The packages
# these load in turn (fgsea's data.table and BiocParallel) come with them.
R_METHODS = {
    "deseq2": dict(command="detk-de deseq2", needs=("DESeq2",), optional=("BiocParallel",)),
    "firth": dict(command="detk-de firth", needs=("logistf",), optional=()),
    "fgsea": dict(command="detk-enrich fgsea", needs=("fgsea",), optional=()),
    "vst": dict(
        command="detk-transform vst", needs=("DESeq2", "SummarizedExperiment"), optional=()
    ),
    "rlog": dict(
        command="detk-transform rlog", needs=("DESeq2", "SummarizedExperiment"), optional=()
    ),
}

# the R packages that come from CRAN; the others are Bioconductor's
CRAN_PACKAGES = {"jsonlite", "logistf"}


def r_install_hint(pkg):
    "How to install the R package *pkg*, as an R expression"
    if pkg in CRAN_PACKAGES:
        return f'install.packages("{pkg}")'
    return f'BiocManager::install("{pkg}")'


def build_parser():
    "The detk-wrapr command line parser"
    parser = DetkParser(prog="detk-wrapr", description=__doc__.strip())
    add_command_options(parser)
    subs = add_subcommands(parser)
    for name, spec in SUBCOMMANDS.items():
        sub = subs.add_parser(
            name, help=spec["help"], description=spec["description"], examples=spec["examples"]
        )
        sub.add_argument(
            "--rpath",
            metavar="FILE",
            help="Path to the Rscript executable; found on the PATH when not given",
        )
        if name == "check":
            add_check_arguments(sub)
        else:
            add_run_arguments(sub)
    return parser


def add_check_arguments(sub):
    "check's own options, and of the common options only those that act on it"
    sub.add_argument(
        "--method",
        metavar="WHAT",
        action="append",
        choices=list(R_METHODS),
        help="Exit 1 unless the R packages this detk method needs are installed; may be repeated",
    )
    # check writes no table and no report: the version and logging options
    group = sub.add_argument_group("common options")
    add_version_option(group)
    # the logging options of add_common_options, which check shares
    group.add_argument("-v", "--verbose", action="store_true", help="Make log output verbose")
    group.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Turn off all logging except warnings and errors",
    )
    group.add_argument("--shut-up", action="store_true", help="Turn off ALL logging")


def add_run_arguments(sub):
    "run's positionals and options, and the common options"
    sub.add_argument("rscript", metavar="<rscript>", help="The R script to run")
    sub.add_argument(
        "counts_in",
        metavar="<counts_in>",
        nargs="?",
        help="Counts file handed to the script: features in rows, samples in columns",
    )
    sub.add_argument("out", metavar="<out>", nargs="?", help="File the script writes its output to")
    sub.add_argument(
        "--routput-dir",
        metavar="DIR",
        help="Keep the files handed to and written by R in DIR, for debugging "
        "(when not given, a temporary directory deleted after the run)",
    )
    sub.add_argument(
        "--meta-in",
        metavar="FILE",
        help="Sample information file for the columns of the counts, as other "
        "detk commands take it",
    )
    sub.add_argument(
        "--meta-out",
        metavar="FILE",
        help="Destination of the sample information as the R script leaves it",
    )
    sub.add_argument(
        "--params-in",
        metavar="FILE",
        help="JSON file of parameters handed to the R script",
    )
    sub.add_argument(
        "--params-out",
        metavar="FILE",
        help="Destination of the JSON output parameters of the R script",
    )
    sub.add_argument(
        "--strict",
        action="store_true",
        help="Require the counts columns and the --meta-in rows to match",
    )
    add_common_options(sub)


from collections import defaultdict
import json
import logging
import os
import pandas as pd
import pathlib
from pprint import pformat
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from .common import (
    cli_main,
    CountMatrixFile,
    DetkParser,
    add_command_options,
    add_common_options,
    add_subcommands,
    add_version_option,
    parse_cli,
    read_id_table,
    set_logging,
)
from .util import which

# setup logging, null on the library level
logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


class RscriptExecutableNotFound(Exception):
    pass


class RPackageMissing(Exception):
    pass


class RExecutionError(Exception):
    pass


def r_error_cause(stderr):
    """
    R's error from its *stderr*, on one line: the first line starting with
    ``Error``, joined with the indented lines that continue it (R splits
    ``Error in f(x) :`` and its message over two lines); else the last line.
    """
    lines = stderr.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("Error"):
            parts = [line.strip()]
            for more in lines[i + 1 :]:
                if not more.strip() or not more[0].isspace():
                    break
                parts.append(more.strip())
            return " ".join(parts)
    rest = [line.strip() for line in lines if line.strip()]
    return rest[-1] if rest else "no error message"


def get_r_path():
    "Return the path to Rscript found in the shell environment."
    return which("Rscript")


def check_r():
    "Tests whether the Rscript executable can be found."
    return get_r_path() is not None


def check_r_package(pkg, rpath=None):
    "Tests whether the R package *pkg* is installed in *rpath*, or the Rscript on the PATH."
    r_path = rpath or get_r_path()
    if r_path is None:
        # Rscript is not installed, so no R package can be available
        return False
    cmd = [r_path, "-e", f"library({pkg})"]
    logger.debug("check_r_package cmd: %s", cmd)
    p = subprocess.run(cmd, shell=False, capture_output=True)
    logger.debug("check_r_package stdout:\n%s", pformat(p.stdout.decode("utf-8")))
    logger.debug("check_r_package stderr:\n%s", pformat(p.stderr.decode("utf-8")))

    return p.returncode == 0


def require_r_package(pkg):
    "Check whether pkg is installed in R, and raise if not."
    if not check_r_package(pkg):
        raise RPackageMissing(
            f"R package {pkg} is needed for this functionality; "
            f'install it in R with install.packages("{pkg}")'
        )


def require_r(*pkgs):
    """Decorator for functions that require using R. Raises exception if
    either Rscript or jsonlite or other packages provided cannot be found.
    Can be called with or without arguments. When arguments are supplied,
    the arguments should be strings of names of R packages required by the
    decorated function.

    **Examples**

    @require_r
    def call_requiring_only_Rscript_and_jsonlite() :
        ...

    @require_r('logistf',...)
    def call_requiring_Rscript_jsonlite_and_logistf_and_others() :
        ...
    """
    # when decorated without arguments
    if callable(pkgs[0]):
        f = pkgs[0]

        def decorator(*args, **kwargs):
            if not check_r():
                raise RscriptExecutableNotFound(
                    "Rscript executable could not be "
                    "found on PATH. Rscript is needed for this functionality"
                )
            require_r_package("jsonlite")
            return f(*args, **kwargs)
    # when decorated with arguments
    else:

        def decorator(f):
            def wrapped(*args, **kwargs):
                if not check_r():
                    raise RscriptExecutableNotFound(
                        "Rscript executable could not be "
                        "found on PATH. Rscript is needed for this functionality"
                    )
                else:
                    require_r_package("jsonlite")
                    for pkg in pkgs:
                        require_r_package(pkg)
                return f(*args, **kwargs)

            return wrapped

    return decorator


def check_deseq2():
    "Tests whether the DESeq2 bioconductor package is installed."
    wr = wrapr("library(DESeq2)")
    return wr.success


@require_r
def require_deseq2(f):
    """Decorator for functions that require using DESeq2. Raises exception if
    the package cannot be found."""

    def _f(*args, **kwargs):
        if not check_deseq2():
            raise RPackageMissing(
                "R package DESeq2 is needed for this functionality; install it in R "
                'with BiocManager::install("DESeq2")'
            )
        else:
            return f(*args, **kwargs)

    return _f


_script_tmpl = """\
args <- commandArgs(trailingOnly=TRUE)
counts.fn <- args[1]; metadata.fn <- args[2]; params.fn <- args[3];
out.fn <- args[4]; metadata.out.fn <- args[5]; params.out.fn <- args[6];
library(jsonlite)
json <- readChar(params.fn, file.info(params.fn)$size)
params <- if(nchar(json) > 0) {{
    read_json(params.fn,simplifyVector=TRUE)
}} else {{
    list()
}}

# Read the CSV *fn*, written by pandas, with its first column (feature IDs or
# sample names) as text, exactly as written: read.csv's type.convert would
# turn an all-numeric ID column into numbers, so 007 became 7 and the
# versioned IDs 1.10 and 1.1 both became 1.1. The other columns are typed as
# read.csv types them. With row.names=TRUE the IDs become the row names.
read.id.csv <- function(fn, row.names=FALSE) {{
    df <- read.csv(fn, colClasses="character", check.names=FALSE)
    if(ncol(df) > 1) {{
        df[-1] <- lapply(df[-1], type.convert, as.is=TRUE)
    }}
    if(row.names) {{
        ids <- df[[1]]
        df <- df[-1]
        rownames(df) <- ids
    }}
    df
}}

{script}
"""


class WrapR:
    """
    Wrapper object for calling R code with Rscript.

    .. note::
        The attributes are only populated after the execute() method has
        been run

    Parameters
    ----------

    rscript_path : str
        path to the R script to run

    counts : pandas.DataFrame, optional
        dataframe containing counts to be passed to R

    metadata : pandas.DataFrame, optional
        dataframe containing metadata to be passed to R

    params : dict, optional
        dict of parameters to be passed to R

    output_fn : str, optional
        path to file where R should write output, if not provided the output
        is written to a temporary file and deleted upon WrapR object deletion

    metadata_out_fn : str, optional
        path to file where R should write metadata output

    rpath : str
        path to the Rscript executable, taken from the PATH environment
        variable if None

    raise_on_error : bool
        raise an exception if R encounters an error, other wise fail silently
        and deadly

    Attributes
    ----------

    output : pandas.DataFrame
        dataframe of the tabular output created by R script, indexed by its
        first column read as text (see :func:`de_toolkit.common.read_id_table`),
        so an ID such as ``007`` is kept as written

    metadata_out : pandas.DataFrame
        dataframe of the tabular metadata output created by R script, indexed
        by its first column read as text

    params_out : dict
        dict of the output parameters list created by R script

    stdout : str
        string capturing the standard output of the R script

    stderr : str
        string capturing the standard error of the R script

    retcode : int
        return code of the R process

    success : bool
        True if retcode == 0

    Raises
    ------

    de_toolkit.wrapr.RExecutionError
        when *raise_on_error* is True, raise whenever R encounters an error

    Examples
    --------

    Basic usage accepts a path to an R script and loads the content of
    the file pointed to by *out.fn* in the R script into the *output*
    attribute:

    >>> with open('script.R','wt') as f :
            # note reference to implicitly defined *out.fn*
            # R variable
            f.write('write.csv(c(1,2,3,4),out.fn)')
    >>> r = WrapR('script.R',output_fn='test.csv')
    >>> r.execute()
    >>> r.output
       x
    1  1
    2  2
    3  3
    4  4
    >>> pandas.read_csv('test.csv',index_col=0)
       x
    1  1
    2  2
    3  3
    4  4

    Can also use a context manager when the output doesn't need to be
    written to a named file:

    >>> with WrapR('script.R') as r :
            r.execute()
            print(r.output)
       x
    1  1
    2  2
    3  3
    4  4

    The standard output of the R script can be accessed with the *stdout*
    attribute:

    >>> with open('euler.R','wt') as f :
            f.write('exp(complex(real=0,imag=pi))+1')
    >>> with WrapR('euler.R','wt') as r :
            r.execute()
            print(r.stdout)
    [1] 0+1.224647e-16i


    """

    def __init__(
        self,
        rscript_path,
        counts=None,
        metadata=None,
        params=None,
        output_fn=None,
        metadata_out_fn=None,
        params_out_fn=None,
        rpath=None,
        raise_on_error=True,
        routput_dir=None,
    ):

        self._files = {}
        self._paths = defaultdict(str)

        # custom rpath
        self._paths["rpath"] = rpath or get_r_path()

        logger.debug("rpath: %s", self._paths["rpath"])

        # if routput_dir is specified, create the directory if necessary and
        # write all of the temporary files to it
        self.routput_dir = routput_dir
        self._tempdir = None
        if routput_dir is not None:
            pathlib.Path(routput_dir).mkdir(parents=True, exist_ok=True)
        else:
            self._tempdir = TemporaryDirectory()
            self.routput_dir = self._tempdir.name
        logger.debug("R output dir: %s", self.routput_dir)

        # load script code and put into the template that defines convenience
        # in/out filename variables
        with open(os.path.join(self.routput_dir, "script.R"), "w") as f:
            self._files["rscript"] = f
            self._paths["rscript"] = f.name
            with open(os.path.realpath(rscript_path)) as f_in:
                f.write(_script_tmpl.format(script=f_in.read()))
            f.flush()

        # write counts to tempfile
        with open(os.path.join(self.routput_dir, "counts.csv"), "w") as f:
            self._files["counts_in"] = f
            self._paths["counts_in"] = f.name
            if counts is not None:
                counts.to_csv(self._files["counts_in"])
                f.flush()

        # set counts output file if provided, otherwise create temp file
        self._paths["output"] = output_fn
        if output_fn is None:
            self._files["output"] = open(os.path.join(self.routput_dir, "counts_out.csv"), "w")
            self._paths["output"] = self._files["output"].name

        # write metadata to tempfile if provided
        with open(os.path.join(self.routput_dir, "meta_in.csv"), "w") as f:
            self._files["meta_in"] = f
            self._paths["meta_in"] = f.name
            if metadata is not None:
                metadata.to_csv(self._files["meta_in"])
                f.flush()

        # set metadata output file if provided, otherwise create temp file
        self._paths["meta_out"] = metadata_out_fn
        if metadata_out_fn is None:
            self._files["meta_out"] = open(os.path.join(self.routput_dir, "meta_out.csv"), "w")
            self._paths["meta_out"] = self._files["meta_out"].name

        # write out params json if provided
        with open(os.path.join(self.routput_dir, "params_in.json"), "w") as f:
            self._files["params_in"] = f
            self._paths["params_in"] = f.name
            if params is not None:
                json.dump(params, f)
                f.flush()

        self._paths["params_out"] = params_out_fn
        if params_out_fn is None:
            self._files["params_out"] = open(os.path.join(self.routput_dir, "params_out.json"), "w")
            self._paths["params_out"] = self._files["params_out"].name

        logger.debug("wrapr paths:\n %s", pformat(self._paths))

        # initialize output members
        self.output = None
        self.metadata_out = None
        self.params_out = None

        self.raise_on_error = raise_on_error

    @require_r
    def execute(self):
        """
        Execute the R script and load in the resulting output files, if any.
        """

        # construct Rscript command
        cmd = (
            (
                "{rpath} --vanilla {rscript} {counts_in} {meta_in} {params_in} "
                "{output} {meta_out} {params_out}"
            )
            .format(**self._paths)
            .split(" ")
        )
        logger.info("executing Rscript: %s", self._paths["rscript"])
        logger.debug(cmd)

        # run the R script
        p = subprocess.run(cmd, capture_output=True)

        self.process = p
        self.stdout = p.stdout.decode()
        logger.debug("R script stdout:\n %s", pformat(self.stdout))

        # write stdout to file in the r output directory
        with open(os.path.join(self.routput_dir, "stdout"), "w") as f:
            f.write(self.stdout)

        self.stderr = p.stderr.decode()
        logger.debug("R script stderr:\n %s", pformat(self.stderr))

        # write stderr to file in the r output directory
        with open(os.path.join(self.routput_dir, "stderr"), "w") as f:
            f.write(self.stderr)

        self.returncode = p.returncode
        logger.debug("R script return code: %d", self.returncode)
        self.success = p.returncode == 0

        if self.raise_on_error and not self.success:
            # the first line is the cause a command prints (common.cli_main):
            # R's own error line, and where R's full output was written
            if self._tempdir is not None:
                # the temporary directory goes when the command exits
                where = "rerun with --routput-dir DIR to keep R's output"
            else:
                where = f"R's output is in {self.routput_dir}"
            raise RExecutionError(
                f"R encountered an error (exit {self.returncode}): "
                f"{r_error_cause(self.stderr)} [{where}]\n\n"
                + f"stdout:\n{self.stdout}\n\n"
                + f"stderr:\n{self.stderr}\n"
            )

        # read in the outputs
        if os.path.exists(self._paths["output"]):
            try:
                self.output = read_id_table(self._paths["output"])
            except pd.errors.EmptyDataError:
                logger.debug("No output was found, continuing")
                pass

        if os.path.exists(self._paths["meta_out"]):
            try:
                self.metadata_out = read_id_table(self._paths["meta_out"])
            except pd.errors.EmptyDataError:
                logger.debug("No metadata output was found, continuing")
                pass

        if os.path.exists(self._paths["params_out"]):
            logger.info("writing out R script params json to %s", self._paths["params_out"])
            with open(self._paths["params_out"]) as f:
                json_str = f.read()
                if len(json_str) > 0:
                    self.params_out = json.loads(json_str)

                    # jsonlite puts all elements of lists into arrays,
                    # recurse through params and replace length 1 lists
                    # with the value
                    def flat(e):
                        if isinstance(e, dict):
                            return {k: flat(v) for k, v in e.items()}
                        elif isinstance(e, list):
                            if len(e) == 1:
                                return flat(e[0])
                            else:
                                return [flat(_) for _ in e]
                        else:
                            return e

                    self.params_out = flat(self.params_out)

        logger.info("R script done executing")

    def __enter__(self):
        logger.debug("entered WrapR context manager")
        return self

    def __exit__(self, *args):
        logger.debug("exitred WrapR context manager")
        # clean up the temp files if no r output directory was supplied
        if self._tempdir is not None:
            self._tempdir.cleanup()


def wrapr(Rcode, **kwargs):
    """Convenience wrapper for WrapR object. Writes *Rcode* to a temporary file
    and executes it as it would if it were provided.

    Parameters
    ----------

    Rcode : str
        string containing valid R code to be executed

    Returns
    -------

    obj
        A WrapR object executed with the code in input string

    Examples
    --------

    >>> with wrapr('write.csv(c(1,2,3,4),out.fn)') as r :
            print(r.output)
       x
    1  1
    2  2
    3  3
    4  4

    """

    logger.info("wrapr() executing")
    with NamedTemporaryFile("wt") as f:
        logger.debug("writing R code to %s", f.name)
        logger.debug("R code:\n%s", pformat(Rcode))
        f.write(Rcode)
        f.flush()
        wr = WrapR(f.name, **kwargs)
        wr.execute()
        return wr


@cli_main
def main(argv=sys.argv):

    args = parse_cli(build_parser(), argv)

    set_logging(args)
    logger.info("cmd: %s", " ".join(argv[1:]))

    if args.subcommand == "run":
        logger.info("Executing standalone R script")

        counts = None
        column_data = None

        if args.counts_in is not None:
            # a repeated sample header or feature ID is an error; the script
            # may take any matrix, so its values are not checked (DETK-0850)
            counts_obj = CountMatrixFile(
                args.counts_in, args.meta_in, strict=args.strict, check="ids"
            )

            logger.info("counts matrix created successfully")

            counts = counts_obj.counts
            column_data = counts_obj.column_data

        params = None
        if args.params_in is not None and os.path.exists(args.params_in):
            with open(args.params_in) as f:
                params = json.load(f)

        with WrapR(
            args.rscript,
            counts,
            column_data,
            params=params,
            output_fn=args.out,
            metadata_out_fn=args.meta_out,
            params_out_fn=args.params_out,
            rpath=args.rpath,
            routput_dir=args.routput_dir,
        ) as wr:
            wr.execute()

    elif args.subcommand == "check":
        check(rpath=args.rpath, methods=args.method or ())


def check(rpath=None, methods=()):
    """
    detk-wrapr check: log whether Rscript (*rpath*, or the one on the PATH)
    and jsonlite are found, then each R package of :data:`R_METHODS` as found
    or missing. Raises if Rscript or jsonlite is missing, or a package one of
    *methods* needs; a package only some use (BiocParallel) never fails.
    """
    if rpath is not None:
        if not (os.path.isfile(rpath) and os.access(rpath, os.X_OK)):
            raise RscriptExecutableNotFound(
                f"--rpath {rpath} is not an executable file, wrapr interface and "
                "functions will not work"
            )
        r_path = rpath
    else:
        if not check_r():
            raise RscriptExecutableNotFound(
                "Rscript executable not found, wrapr interface and functions will not work"
            )
        r_path = get_r_path()

    logger.info("R found: True")
    logger.info("R path: %s", r_path)

    jsonlite = check_r_package("jsonlite", rpath=r_path)
    logger.info("jsonlite found: %s", jsonlite)
    if not jsonlite:
        raise RPackageMissing(
            "R package jsonlite must be installed, wrapr interface and functions will "
            f"not work; install it in R with {r_install_hint('jsonlite')}"
        )

    # each package, the commands that need it and those that may use it
    needed_by, optional_for = {}, {}
    for spec in R_METHODS.values():
        for pkg in spec["needs"]:
            needed_by.setdefault(pkg, []).append(spec["command"])
        for pkg in spec["optional"]:
            optional_for.setdefault(pkg, []).append(spec["command"])
    found = {}
    for pkg in [*needed_by, *(p for p in optional_for if p not in needed_by)]:
        found[pkg] = check_r_package(pkg, rpath=r_path)
        uses = []
        if pkg in needed_by:
            uses.append("needed by " + ", ".join(needed_by[pkg]))
        if pkg in optional_for:
            uses.append("optional for " + ", ".join(optional_for[pkg]))
        logger.info("%s found: %s (%s)", pkg, found[pkg], "; ".join(uses))

    missing = []
    for method in methods:
        for pkg in R_METHODS[method]["needs"]:
            if not found[pkg] and pkg not in missing:
                missing.append(pkg)
    if missing:
        asked = ", ".join(R_METHODS[m]["command"] for m in dict.fromkeys(methods))
        raise RPackageMissing(
            f"R package{'s' if len(missing) > 1 else ''} {', '.join(missing)} needed by "
            f"{asked} {'are' if len(missing) > 1 else 'is'} missing; install "
            + ("them" if len(missing) > 1 else "it")
            + " in R with "
            + "; ".join(r_install_hint(pkg) for pkg in missing)
        )


if __name__ == "__main__":
    main()
