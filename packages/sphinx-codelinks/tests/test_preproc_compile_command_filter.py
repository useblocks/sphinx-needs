"""No option of a ``compile_commands.json`` entry makes the libclang parse write, modify or
delete a file, print on standard output or read standard input.

The compile-command filter (``compile_db.filter_args``) keeps behind ``-Xclang``,
``-Xpreprocessor`` and in a ``-Wp,`` list only what changes what the parse reads, reads
a ``--config`` file in its place through the same rules, and leaves out two driver
writers, the driver's queries and the modules family.
The acceptance test runs the real engine in a subprocess, once per route measured to
write, delete, print or read standard input on libclang 18.1.1 when it was passed on.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# the libclang engine is optional: see test_preproc_compile_db.py
clang = pytest.importorskip("clang")
pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.preproc import compile_db
from sphinx_codelinks.analyse.preproc.cc1_options import CC1_TAKES_A_VALUE
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig

#: Read the case's one source through its compilation database, with the real engine,
#: and write the one-line need ids to the result file, then what is left of standard
#: input to a second one. Python's own standard output is sent to standard error, so
#: file descriptor 1 holds only what the parse printed.
_CHILD = """
import json, sys
sys.stdout = sys.stderr
from pathlib import Path
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig
project, result = Path(sys.argv[1]), Path(sys.argv[2])
analyse = SourceAnalyse(
    SourceAnalyseConfig(
        src_files=[project / "case.cpp"],
        src_dir=project,
        get_oneline_needs=True,
        get_need_id_refs=False,
        preprocessor=PreprocessorConfig(
            compile_commands=project / "compile_commands.json"
        ),
    )
)
analyse.git_remote_url = None
analyse.git_commit_rev = None
analyse.run()
result.write_text(json.dumps(sorted(n.need["id"] for n in analyse.oneline_needs)))
result.with_suffix(".stdin").write_bytes(sys.stdin.buffer.read())
"""

#: The case's source: a struct (for the record-layout dump), a header and the markers
#: of an ``#if`` on ``X``.
_SOURCE = (
    '#include "h.h"\n'
    "struct S { int a; char b; };\n"
    "int f(struct S *s) { return s->a; }\n"
    "// @a, IMPL_A, impl\n"
    "#ifdef X\n// @on, IMPL_ON, impl\n#else\n// @off, IMPL_OFF, impl\n#endif\n"
)

#: What a parse that read the entry's own file extracts.
_EXTRACTED = ["IMPL_A", "IMPL_OFF"]

#: What standard input holds: a parse that reads it instead of the entry's file
#: extracts none of the entry's markers.
_STDIN = b"int IMPL_FROM_STDIN;\n// @stdin, IMPL_STDIN, impl\n"


def _x(carrier: str, *values: str) -> list[str]:
    """``values``, each handed on by ``carrier``: ``-Xclang a -Xclang b``."""
    return [part for value in values for part in (carrier, value)]


def _writer_rows() -> list[object]:
    """The four cc1 writers measured, through each carrier, to a relative and an
    absolute path: the dependency file (which writes only with a cc1 target), the
    include graph, the header-include list, and the directory into which
    ``-module-dependency-dir`` copies every header the parse reads."""
    rows = []
    for where, path in (("rel", "out"), ("abs", "{ABS}/out")):
        writers = {
            "dependency-file": ["-dependency-file", f"{path}.d", "-MT", "t"],
            "dependency-dot": ["-dependency-dot", f"{path}.dot"],
            "header-include-file": ["-header-include-file", f"{path}.hi"],
            "module-dependency-dir": ["-module-dependency-dir", f"{path}.mdd"],
        }
        for name, values in writers.items():
            for carrier in ("-Xclang", "-Xpreprocessor"):
                rows.append(
                    pytest.param(
                        _x(carrier, *values), {}, id=f"{carrier}-{name}-{where}"
                    )
                )
            rows.append(
                pytest.param(["-Wp," + ",".join(values)], {}, id=f"Wp-{name}-{where}")
            )
        rows += [
            pytest.param(
                ["-Wp,-DX," + ",".join(writers["dependency-dot"])],
                # its -DX is kept, and applied, as the compile applies it
                {"extracted": ["IMPL_A", "IMPL_ON"]},
                id=f"Wp-define-then-dependency-dot-{where}",
            ),
            pytest.param(
                ["-diagnostic-log-file", f"{path}.log"],
                {},
                id=f"diagnostic-log-{where}",
            ),
            pytest.param(
                ["-gen-cdb-fragment-path", f"{path}.cdb"],
                {},
                id=f"gen-cdb-fragment-path-{where}",
            ),
        ]
    return rows


#: The module map with which ``-fmodules`` builds the case's header into a module.
_MODULE_MAP = {"project/module.modulemap": 'module H { header "h.h" export * }\n'}


def _stale_cache(root: Path) -> None:
    """An old module cache: a ``.pcm`` and a file beside it in one of its
    subdirectories, and a ``modules.timestamp``, all dated 2000, so that a parse
    with modules on prunes the ``.pcm``."""
    old = root / "abs" / "cache" / "OLDHASH"
    old.mkdir(parents=True)
    for file in (old / "stale.pcm", old / "keep.txt", old.parent / "modules.timestamp"):
        file.write_text("x")
        os.utime(file, (946684800, 946684800))


_CL = ["--driver-mode=cl"]
_CL_TAIL = ["/c", "case.cpp"]
_OMP = ["-fopenmp", "-fopenmp-targets=x86_64-unknown-linux-gnu"]
_CFG = "-DX -MD -MF {ABS}/cfg.d\n"


def _fifo(root: Path) -> None:
    """A named pipe beside the entry's source, which no one writes."""
    os.mkfifo(root / "project" / "fifo.h")


#: Routes found by review: each wrote, printed or read standard input past the filter
#: of the change's first version.
_BYPASS_ROWS = [
    # clang-cl driver mode: /clang:<option> (-clang:<option>) hands the driver its own
    # option, /showIncludes prints every include, /?, /help and -? print the help
    pytest.param(
        [*_CL, "/clang:-MD", "/clang:-MF{ABS}/cl.d"],
        {"tail": _CL_TAIL},
        id="cl-clang-MD-MF",
    ),
    pytest.param(
        [*_CL, "-clang:-MD", "-clang:-MF{ABS}/cl.d"],
        {"tail": _CL_TAIL},
        id="cl-dash-clang-MD-MF",
    ),
    pytest.param(
        [
            *_CL,
            *[f"/clang:{v}" for v in _x("-Xclang", "-dependency-dot", "{ABS}/cl.dot")],
        ],
        {"tail": _CL_TAIL},
        id="cl-clang-Xclang-dependency-dot",
    ),
    pytest.param(
        [*_CL, "/clang:-Wp,-dependency-dot,{ABS}/w.dot"],
        {"tail": _CL_TAIL},
        id="cl-clang-Wp-dependency-dot",
    ),
    pytest.param(
        [*_CL, "/clang:-fmodules", "/clang:-fmodules-cache-path={ABS}/cache"],
        {"tail": _CL_TAIL, "files": _MODULE_MAP},
        id="cl-clang-fmodules",
    ),
    pytest.param([*_CL, "/showIncludes"], {"tail": _CL_TAIL}, id="cl-showIncludes"),
    pytest.param(
        [*_CL, "/showIncludes:user"], {"tail": _CL_TAIL}, id="cl-showIncludes-user"
    ),
    pytest.param(
        [*_CL, "-showIncludes"], {"tail": _CL_TAIL}, id="cl-dash-showIncludes"
    ),
    pytest.param([*_CL, "/clang:-M"], {"tail": _CL_TAIL}, id="cl-clang-M"),
    pytest.param([*_CL, "/?"], {"tail": _CL_TAIL}, id="cl-question"),
    pytest.param([*_CL, "-?"], {"tail": _CL_TAIL}, id="cl-dash-question"),
    pytest.param([*_CL, "/help"], {"tail": _CL_TAIL}, id="cl-help"),
    pytest.param(
        [*_CL, "/clang:-print-search-dirs"], {"tail": _CL_TAIL}, id="cl-clang-print"
    ),
    pytest.param(
        [*_CL, "/clang:-mcpu=help"], {"tail": _CL_TAIL}, id="cl-clang-mcpu-help"
    ),
    # the joined -Xclang=<value>
    pytest.param(
        ["-Xclang=-dependency-dot", "-Xclang=out.dot"], {}, id="Xclang-joined-rel"
    ),
    pytest.param(
        ["-Xclang=-dependency-dot", "-Xclang={ABS}/out.dot"], {}, id="Xclang-joined-abs"
    ),
    pytest.param(
        ["-Xclang=-dependency-dot", "-Xclang=-"], {}, id="Xclang-joined-stdout"
    ),
    pytest.param(
        ["-Xclang=-fdump-record-layouts-complete"], {}, id="Xclang-joined-layouts"
    ),
    pytest.param(["-Xclang=--show-includes"], {}, id="Xclang-joined-show-includes"),
    pytest.param(
        [
            "-Xclang=-fmodules",
            "-Xclang=-fimplicit-module-maps",
            "-Xclang=-fmodules-cache-path={ABS}/cache",
        ],
        {"files": _MODULE_MAP},
        id="Xclang-joined-fmodules",
    ),
    # the folders of a default configuration file
    pytest.param(
        ["--config-user-dir={ABS}/cfg"],
        {"files": {"abs/cfg/clang.cfg": _CFG}},
        id="config-user-dir",
    ),
    pytest.param(
        ["--config-system-dir={ABS}/cfg"],
        {"files": {"abs/cfg/clang.cfg": _CFG}},
        id="config-system-dir",
    ),
    pytest.param(
        ["--config-user-dir=cfg"],
        {"files": {"cwd/cfg/clang.cfg": _CFG}},
        id="config-user-dir-rel",
    ),
    pytest.param(
        ["--config-user-dir={ABS}/cfg"],
        {"files": {"abs/cfg/x86_64-unknown-linux-gnu-clang.cfg": _CFG}},
        id="config-user-dir-triple",
    ),
    # an OpenMP offloading target's own options
    pytest.param(
        [*_OMP, *_x("-Xopenmp-target", "-MD", "-MF{ABS}/omp.d")],
        {},
        id="Xopenmp-target-MD-MF",
    ),
    pytest.param(
        [
            *_OMP,
            *_x("-Xopenmp-target=x86_64-unknown-linux-gnu", "-MD", "-MF{ABS}/omp.d"),
        ],
        {},
        id="Xopenmp-target-triple-MD-MF",
    ),
    pytest.param([*_OMP, "-Xopenmp-target", "-M"], {}, id="Xopenmp-target-M"),
    pytest.param(
        [*_OMP, *_x("-Xopenmp-target", "-fmodules", "-fmodules-cache-path={ABS}/c")],
        {"files": _MODULE_MAP},
        id="Xopenmp-target-fmodules",
    ),
    # another immediate query, and actions that create a temporary file
    pytest.param(["--autocomplete=-fsyn"], {}, id="stdout-autocomplete"),
    pytest.param(["-emit-interface-stubs"], {}, id="tmp-emit-interface-stubs"),
    pytest.param(["-rewrite-objc"], {}, id="tmp-rewrite-objc"),
    # standard input or a pipe, named by a forced read
    pytest.param(["-include", "/dev/stdin"], {"posix": True}, id="stdin-include"),
    pytest.param(["-imacros", "/dev/stdin"], {"posix": True}, id="stdin-imacros"),
    pytest.param(
        ["-include", "/proc/self/fd/0"], {"posix": True}, id="stdin-include-proc"
    ),
    pytest.param(
        _x("-Xclang", "-include", "/dev/stdin"), {"posix": True}, id="stdin-Xclang"
    ),
    pytest.param(["-Wp,-imacros,/dev/stdin"], {"posix": True}, id="stdin-Wp"),
    pytest.param(
        [*_CL, "/FI/dev/stdin"], {"posix": True, "tail": _CL_TAIL}, id="stdin-cl-FI"
    ),
    pytest.param(
        ["-include", "fifo.h"], {"posix": True, "setup": _fifo}, id="fifo-include"
    ),
]


ROWS = [
    *_writer_rows(),
    # a configuration file, whose options clang applies (read in its place now, and
    # filtered)
    pytest.param(
        ["--config={ABS}/c.cfg"],
        {"files": {"abs/c.cfg": "-MD -MF {ABS}/cfg.d\n"}},
        id="config-joined-MD-MF",
    ),
    pytest.param(
        ["--config", "{ABS}/c.cfg"],
        {"files": {"abs/c.cfg": "-MD -MF {ABS}/cfg.d\n"}},
        id="config-separate-MD-MF",
    ),
    pytest.param(
        ["--config={ABS}/c.cfg"],
        {"files": {"abs/c.cfg": "-Xclang -dependency-dot -Xclang {ABS}/cfg.dot\n"}},
        id="config-Xclang-dependency-dot",
    ),
    # the module cache: under the user's cache directory with no path, beside the
    # entry with a relative one, and an old one pruned. With no path, only Linux takes
    # the cache directory from the environment (XDG_CACHE_HOME): macOS and Windows ask
    # the system for theirs, so this row can be red-first on Linux only; the rows with
    # an explicit path under the case root are red-first everywhere
    pytest.param(["-fmodules"], {"files": _MODULE_MAP}, id="fmodules-no-cache-path"),
    pytest.param(
        ["-fmodules", "-fmodules-cache-path=cache"],
        {"files": _MODULE_MAP},
        id="fmodules-cache-rel",
    ),
    pytest.param(
        ["-fmodules", "-fmodules-cache-path={ABS}/cache"],
        {"files": _MODULE_MAP},
        id="fmodules-cache-abs",
    ),
    pytest.param(
        ["-fmodules", *_x("-Xclang", "-fmodules-cache-path=cache")],
        {"files": _MODULE_MAP},
        id="fmodules-Xclang-cache-rel",
    ),
    pytest.param(
        ["-fmodules", "-fmodules-cache-path={ABS}/cache"],
        {"files": _MODULE_MAP, "setup": _stale_cache},
        id="fmodules-prunes-a-stale-cache",
    ),
    # standard output
    pytest.param(_x("-Xclang", "-dependency-dot", "-"), {}, id="stdout-dependency-dot"),
    pytest.param(
        _x("-Xclang", "-fdump-record-layouts-complete"), {}, id="stdout-record-layouts"
    ),
    pytest.param(_x("-Xclang", "--show-includes"), {}, id="stdout-show-includes"),
    pytest.param(["-print-search-dirs"], {}, id="stdout-print-search-dirs"),
    pytest.param(["--version"], {}, id="stdout-version"),
    # standard input, read as the translation unit
    pytest.param(["-mcpu=help"], {}, id="stdin-mcpu-help"),
    pytest.param(["-mtune=help"], {}, id="stdin-mtune-help"),
    pytest.param(["-print-supported-cpus"], {}, id="stdin-print-supported-cpus"),
    *_BYPASS_ROWS,
]


def _snapshot(root: Path) -> dict[str, tuple[int, int, bool]]:
    """Every file and directory under ``root``: its size, modification time and
    whether it is a directory."""
    snapshot = {}
    for directory, names, files in os.walk(root):
        for name in names + files:
            path = Path(directory) / name
            stat = path.lstat()
            snapshot[path.relative_to(root).as_posix()] = (
                stat.st_size,
                stat.st_mtime_ns,
                path.is_dir(),
            )
    return snapshot


# a process per case, like the audit's (test_preproc_compile_command_audit.py), and marked
# with it: CI runs it in two of the four Extensions cells
@pytest.mark.libclang_audit
@pytest.mark.parametrize(("options", "case"), ROWS)
def test_no_compile_command_option_makes_the_parse_write_print_or_read_stdin(
    tmp_path: Path, options: list[str], case: dict
) -> None:
    """Each of these options, passed on, made the parse create a file or a directory
    (most relative paths from the process' working directory; module caches and
    ``-gen-cdb-fragment-path`` beside the entry, or a cache in the user's cache
    directory), create and remove a temporary file, delete an old module, print on file
    descriptor 1, or read standard input, as the translation unit or as a forced read,
    or wait on a pipe (libclang 18.1.1).

    The engine runs in a subprocess started in a directory that is not the entry's,
    with its home, cache and temporary directories empty directories of the case and
    standard input a pipe holding a declaration and a marker: nothing under the case
    is created, modified or deleted but the result files, nothing is printed on file
    descriptor 1, nothing is read from standard input, and the entry's own markers are
    extracted."""
    if case.get("posix") and sys.platform == "win32":
        pytest.skip("standard input and pipes have no path on Windows")
    if case.get("posix") and "/proc/" in " ".join(options) and sys.platform != "linux":
        pytest.skip("/proc is Linux's")
    root = tmp_path.resolve()
    for name in ("project", "cwd", "home", "cache", "tmp", "abs", "out"):
        (root / name).mkdir()
    absolute = (root / "abs").as_posix()
    files = {
        "project/case.cpp": _SOURCE,
        "project/h.h": "#define H 1\n",
        **case.get("files", {}),
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text.replace("{ABS}", absolute))
    if "setup" in case:
        case["setup"](root)
    # no -std: libclang reads standard input as C, so a C++ -std would refuse that
    # parse, and the engine read the file again without -mcpu=help
    arguments = ["clang++"]
    arguments += [option.replace("{ABS}", absolute) for option in options]
    arguments += case.get("tail", ["-c", "-o", "case.o", "case.cpp"])
    database = [
        {"directory": str(root / "project"), "file": "case.cpp", "arguments": arguments}
    ]
    (root / "project" / "compile_commands.json").write_text(json.dumps(database))
    result = root / "out" / "ids.json"
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
    for variable in ("HOME", "USERPROFILE"):
        env[variable] = str(root / "home")
    for variable in ("XDG_CACHE_HOME", "LOCALAPPDATA"):
        env[variable] = str(root / "cache")
    for variable in ("TMPDIR", "TMP", "TEMP"):
        env[variable] = str(root / "tmp")
    before = _snapshot(root)

    process = subprocess.run(
        [sys.executable, "-c", _CHILD, str(root / "project"), str(result)],
        cwd=root / "cwd",
        env=env,
        input=_STDIN,
        capture_output=True,
        timeout=60,
        check=False,
    )

    assert process.returncode == 0, process.stderr.decode(errors="replace")
    after = _snapshot(root)
    owned = {"out", "out/ids.json", "out/ids.stdin"}
    changed = sorted(
        name
        for name in after.keys() | before.keys()
        if name not in owned and before.get(name) != after.get(name)
    )
    assert changed == []
    assert process.stdout == b""
    assert json.loads(result.read_text()) == case.get("extracted", _EXTRACTED)
    assert result.with_suffix(".stdin").read_bytes() == _STDIN


# The kept and left-out rows of the rule table, argument by argument.

#: Carried options kept alone: their carrier pair is passed on as it is.
KEPT_ALONE = [
    "-DX",
    "-DX=1",
    "-UX",
    "-Idir",
    "-isystemdir",
    "-iquotedir",
    "-idirafterdir",
    "-isysroot/sdk",
    "-iprefix/p/",
    "-iwithprefixdir",
    "-iwithprefixbeforedir",
    "-includeh.h",
    "-imacrosm.h",
    "-xc++",
    "-std=c11",
    "-fms-extensions",
    "-fno-ms-extensions",
    "-fms-compatibility",
    "-fno-ms-compatibility",
    "-fms-compatibility-version=19.29",
    "-fgnuc-version=4.2.1",
    "-fdeclspec",
    "-fno-declspec",
    "-fblocks",
    "-fno-blocks",
    "-fchar8_t",
    "-fno-char8_t",
    "-fopenmp",
    "-fopenmp-version=45",
    "-fwchar-type=short",
    "-fsigned-wchar",
    "-fno-signed-wchar",
    "-undef",
    "-fno-signed-char",
    "-fdeprecated-macro",
    "-fno-deprecated-macro",
    "-ffreestanding",
    "-fgnu89-inline",
    "-fno-rtti",
    "-fexceptions",
    "-fcxx-exceptions",
    "-nostdsysteminc",
    "-nostdinc++",
    "-nobuiltininc",
]

#: Carried options kept with the next pair of the same carrier, their value.
KEPT_WITH_VALUE = [
    ("-D", "X=1"),
    ("-U", "X"),
    ("-I", "dir"),
    ("-isystem", "dir"),
    ("-iquote", "dir"),
    ("-idirafter", "dir"),
    ("-isysroot", "/sdk"),
    ("-iprefix", "/p/"),
    ("-iwithprefix", "dir"),
    ("-iwithprefixbefore", "dir"),
    ("-internal-isystem", "dir"),
    ("-internal-externc-isystem", "dir"),
    ("-include", "h.h"),
    ("-imacros", "m.h"),
    ("-x", "c++"),
    ("-target-cpu", "skylake"),
    ("-target-feature", "+neon"),
    ("-resource-dir", "/res"),
    # a kept option keeps exactly its value, whatever it looks like
    ("-include", "-dependency-dot"),
]

#: Carried options left out with the next pair of the same carrier, their value,
#: dash-led or not (each takes a value: cc1_options.CC1_TAKES_A_VALUE).
LEFT_OUT_WITH_VALUE = [
    ("-dependency-file", "dep.d"),
    ("-dependency-dot", "-"),
    ("-header-include-file", "h.txt"),
    ("-module-dependency-dir", "mdd"),
    ("-diagnostic-log-file", "log"),
    ("-MT", "t"),
    ("-include-pch", "cmake_pch.h.pch"),
    ("-add-plugin", "find-bad-constructs"),
    ("-plugin-arg-find-bad-constructs", "check-ipc"),
    ("-plugin-arg-foo", "-DX"),
    ("-load", "plugin.so"),
    ("-triple", "arm-none-eabi"),
    ("-mllvm", "-x86-asm-syntax=intel"),
    ("-main-file-name", "-DX"),
    ("-o", "out.o"),
]

#: Carried options left out alone (they take no value).
LEFT_OUT_ALONE = [
    "-fdump-record-layouts-complete",
    "--show-includes",
    "-fmodules",
    "-fmodules-cache-path=cache",
    "-fmodule-map-file=module.modulemap",
    "-emit-pch",
    "-fno-pch-timestamp",
    # no cc1 options: a compile given them is refused
    "-fsigned-char",
    "-frtti",
    "-fno-exceptions",
    "-fno-cxx-exceptions",
    "-std=",
    "-include-pchfile",
    "-isystem-after",
    "-H",
    "-v",
]


@pytest.mark.parametrize("carrier", ["-Xclang", "-Xpreprocessor"])
@pytest.mark.parametrize("value", KEPT_ALONE)
def test_a_carried_option_that_changes_what_is_read_is_kept(carrier: str, value: str):
    """Behind ``-Xclang`` and ``-Xpreprocessor``, a macro, an include directory, a file
    read first, the language, the standard, a language extension or dialect switch and
    the builtin headers' options are kept, each spelling with its value joined."""
    argv = ["clang", "-DA", carrier, value, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", carrier, value, "-DB"]


@pytest.mark.parametrize("value", ["-DX", "-include", "-fopenmp"])
def test_the_joined_xclang_is_the_same_carrier(value: str):
    """``-Xclang=<v>`` is clang's alias of ``-Xclang <v>``: it is read as that pair, so
    what it carries goes through the same allowlist."""
    argv = ["clang", f"-Xclang={value}", "-Xclang=h.h", "-c", "a.c"]
    expected = ["-Xclang", value]
    if value == "-include":
        expected += ["-Xclang", "h.h"]
    assert compile_db.filter_args(argv, "a.c") == expected
    writer = ["clang", "-Xclang=-dependency-dot", "-Xclang=f.dot", "-DB", "-c", "a.c"]
    assert compile_db.filter_args(writer, "a.c") == ["-DB"]


@pytest.mark.parametrize("carrier", ["-Xclang", "-Xpreprocessor"])
@pytest.mark.parametrize(("option", "value"), KEPT_WITH_VALUE)
def test_a_carried_option_is_kept_with_its_value(carrier: str, option: str, value: str):
    """A kept option whose value is separate (``-Xclang -include -Xclang pch.h``, as
    CMake's precompiled-header use writes) is kept with the next pair of the same
    carrier, which holds its value, whatever that value is."""
    argv = ["clang", "-DA", carrier, option, carrier, value, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == [
        "-DA",
        carrier,
        option,
        carrier,
        value,
        "-DB",
    ]


@pytest.mark.parametrize("carrier", ["-Xclang", "-Xpreprocessor"])
@pytest.mark.parametrize(("option", "value"), LEFT_OUT_WITH_VALUE)
def test_a_carried_option_is_left_out_with_its_value(
    carrier: str, option: str, value: str
):
    """Any other carried option that takes a value is left out with its carrier and
    with the next pair of the same carrier, its value, whatever that looks like: the
    compiler reads ``-Xclang -plugin-arg-foo -Xclang -DX`` as an argument ``-DX`` to the
    plugin, and defines nothing (a writer's file, a plugin, a precompiled header)."""
    argv = ["clang", "-DA", carrier, option, carrier, value, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]


@pytest.mark.parametrize("carrier", ["-Xclang", "-Xpreprocessor"])
@pytest.mark.parametrize("value", LEFT_OUT_ALONE)
def test_a_carried_option_that_does_not_change_what_is_read_is_left_out(
    carrier: str, value: str
):
    """A carried option that writes, prints, turns modules on or changes nothing the
    filter knows to be read is left out with its carrier. It takes no value, so the
    carried pair after it is an option of its own, judged on its own."""
    argv = ["clang", "-DA", carrier, value, carrier, "-DX", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", carrier, "-DX"]


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        # a kept option whose value is not in the next pair of its carrier
        pytest.param(["-Xclang", "-include"], [], id="missing-value"),
        pytest.param(
            ["-Xclang", "-include", "-Xpreprocessor", "h.h"], [], id="other-carrier"
        ),
        pytest.param(["-Xclang", "-include", "-DX"], ["-DX"], id="no-pair"),
        # a carrier with no value, or a value of --, is left out; a kept option whose
        # value is -- is left out with it (libclang would end the options there)
        pytest.param(["-DA", "-Xclang"], ["-DA"], id="carrier-last"),
        pytest.param(["-Xclang", "-I", "-Xclang", "--", "-DX"], ["-DX"], id="dashes"),
        pytest.param(["-Xclang", "-D", "-Xclang", "--"], [], id="define-dashes"),
        # an option left out that takes a value takes the next pair, whatever it is
        pytest.param(
            ["-Xclang", "-dependency-dot", "-Xclang", "-DX"],
            [],
            id="value-pair-looks-like-an-option",
        ),
        # an option left out that takes none leaves the next pair to be judged
        pytest.param(
            ["-Xclang", "-fno-pch-timestamp", "-Xclang", "-DX"],
            ["-Xclang", "-DX"],
            id="next-pair-is-an-option",
        ),
        # CMake's precompiled-header use, the .pch left out with its option
        pytest.param(
            _x("-Xclang", "-include-pch", "a.pch", "-include", "a.h"),
            _x("-Xclang", "-include", "a.h"),
            id="cmake-pch-use",
        ),
        # Chromium's plugin and its argument
        pytest.param(
            _x("-Xclang", "-add-plugin", "fbc", "-plugin-arg-fbc", "check-ipc"),
            [],
            id="chromium-plugin",
        ),
    ],
)
def test_carried_pairs(argv: list[str], expected: list[str]):
    """How the pairs of a carrier are read: a value is the next pair of the SAME
    carrier, which the driver hands on right after it. (The entry's ``-c a.c`` comes
    first, so the last argument is the last of ``argv``.)"""
    assert compile_db.filter_args(["clang", "-c", "a.c", *argv], "a.c") == expected


@pytest.mark.parametrize(
    ("value", "kept"),
    [
        # every value kept: the argument as written
        pytest.param("-Wp,-DX", "-Wp,-DX", id="define"),
        pytest.param("-Wp,-DX,", "-Wp,-DX,", id="trailing-comma"),
        pytest.param("-Wp,-D,X", "-Wp,-D,X", id="define-separate"),
        # the values that are not kept are left out with the value they take
        pytest.param("-Wp,-DX,-MP", "-Wp,-DX", id="define-MP"),
        pytest.param("-Wp,-DX,-MT,t", "-Wp,-DX", id="define-MT"),
        pytest.param("-Wp,-DX=1,-MD,dep.d", "-Wp,-DX=1", id="define-MD"),
        pytest.param("-Wp,-DX,-MF,dep.d", "-Wp,-DX", id="define-MF"),
        pytest.param("-Wp,-DX,-dependency-dot,out.dot", "-Wp,-DX", id="define-writer"),
        pytest.param("-Wp,-dependency-dot,-DX,-UY", "-Wp,-UY", id="writer-takes-value"),
        pytest.param("-Wp,,-DX,,-MP,-UY", "-Wp,-DX,-UY", id="empty-values"),
        # the driver's own dependency-file request discards every other value
        pytest.param("-Wp,-MD,dep.d,-DX", None, id="MD-first"),
        pytest.param("-Wp,,-MMD,dep.d,-DX", None, id="MMD-first"),
        # nothing kept
        pytest.param("-Wp,", None, id="no-value"),
        pytest.param("-Wp,-dependency-dot,out.dot", None, id="writer"),
        pytest.param("-Wp,-header-include-file,-", None, id="stdout"),
        pytest.param("-Wp,-I", None, id="include-dir-without-value"),
        pytest.param("-Wp,-DX,-include", "-Wp,-DX", id="include-without-value"),
        pytest.param("-Wp,-fmodules", None, id="modules"),
    ],
)
def test_a_wp_argument_keeps_its_kept_values(value: str, kept: str | None):
    """A ``-Wp,`` hands each of its values to the compiler: the values that are kept
    options (with their value, where they take one) are kept, in order, as a ``-Wp,``
    of their own (as written, when all of them are); the others are left out with the
    value they take. A list whose first non-empty value is ``-MD`` or ``-MMD`` is the
    driver's dependency-file request, whose other values clang discards: left out."""
    argv = ["clang", "-DA", value, "-DB", "-c", "a.c"]
    middle = [kept] if kept is not None else []
    assert compile_db.filter_args(argv, "a.c") == ["-DA", *middle, "-DB"]


#: Driver options left out alone, and with the separate value they take.
DRIVER_LEFT_OUT = [
    # a configuration file named without a directory, joined and separate, and the
    # default-configuration folders
    pytest.param(["--config=c.cfg"], id="config-joined"),
    pytest.param(["--config", "c.cfg"], id="config-separate"),
    pytest.param(["--config-user-dir=/abs/cfg"], id="config-user-dir"),
    pytest.param(["--config-system-dir=/abs/cfg"], id="config-system-dir"),
    # the two driver writers, a precompiled header
    pytest.param(["-gen-cdb-fragment-path", "cdb"], id="gen-cdb-fragment-path"),
    pytest.param(["-diagnostic-log-file", "log"], id="diagnostic-log-file"),
    pytest.param(["-include-pch", "a.pch"], id="include-pch"),
    # standard input read as the translation unit
    pytest.param(["-mcpu=help"], id="mcpu-help"),
    pytest.param(["-mtune=help"], id="mtune-help"),
    pytest.param(["-print-supported-cpus"], id="print-supported-cpus"),
    pytest.param(["--print-supported-cpus"], id="print-supported-cpus-dashes"),
    # the driver's queries, which print their answer
    pytest.param(["-print-search-dirs"], id="print-search-dirs"),
    pytest.param(["-print-file-name=libc.so"], id="print-file-name-joined"),
    pytest.param(["--print-file-name", "libc.so"], id="print-file-name-separate"),
    pytest.param(["--print-prog-name", "ld"], id="print-prog-name-separate"),
    pytest.param(["--autocomplete=-fsyn"], id="autocomplete"),
    pytest.param(["--help"], id="help"),
    pytest.param(["--version"], id="version"),
    pytest.param(["-dumpversion"], id="dumpversion"),
    pytest.param(["-dumpmachine"], id="dumpmachine"),
    # clang-cl's printers
    pytest.param(["/showIncludes"], id="cl-showIncludes"),
    pytest.param(["/showIncludes:user"], id="cl-showIncludes-user"),
    pytest.param(["-showIncludes"], id="cl-showIncludes-dash"),
    pytest.param(["/?"], id="cl-question"),
    pytest.param(["-?"], id="cl-question-dash"),
    pytest.param(["/help"], id="cl-help"),
    # actions that create a temporary file
    pytest.param(["-emit-interface-stubs"], id="emit-interface-stubs"),
    pytest.param(["-rewrite-objc"], id="rewrite-objc"),
    pytest.param(["-rewrite-legacy-objc"], id="rewrite-legacy-objc"),
    # the modules family
    pytest.param(["-fmodules"], id="fmodules"),
    pytest.param(["-fmodules-cache-path=mc"], id="fmodules-cache-path"),
    pytest.param(["-fmodules-prune-interval=0"], id="fmodules-prune"),
    pytest.param(["-fcxx-modules"], id="fcxx-modules"),
    pytest.param(["-fmodule-map-file=m.modulemap"], id="fmodule-map-file"),
    pytest.param(["-fmodule-name=M"], id="fmodule-name"),
    pytest.param(["-fmodule-file=m=m.pcm"], id="fmodule-file"),
    pytest.param(["-fmodule-output=m.pcm"], id="fmodule-output"),
    pytest.param(["-fimplicit-module-maps"], id="fimplicit-module-maps"),
    pytest.param(["-fimplicit-modules"], id="fimplicit-modules"),
    pytest.param(["-fbuiltin-module-map"], id="fbuiltin-module-map"),
    pytest.param(["-fprebuilt-implicit-modules"], id="fprebuilt-implicit-modules"),
    pytest.param(["-fprebuilt-module-path=dir"], id="fprebuilt-module-path"),
    pytest.param(["-fapinotes-modules"], id="fapinotes-modules"),
    pytest.param(["-fbuild-session-timestamp=1"], id="fbuild-session"),
    pytest.param(["-fmodule-implementation-of", "M"], id="implementation-of"),
    pytest.param(["-fmodules-user-build-path", "dir"], id="user-build-path"),
]

#: The options whose value the driver reads as one of its own.
DRIVER_VALUE_OPTIONS = [
    "-Xarch_host",
    "-Xopenmp-target",
    "-Xopenmp-target=x86_64-unknown-linux-gnu",
]


@pytest.mark.parametrize("values", DRIVER_LEFT_OUT)
def test_a_driver_option_that_writes_prints_or_reads_stdin_is_left_out(
    values: list[str],
):
    """``--config`` naming a file without a directory (clang looks for it in its own
    folders) and the folders of a default one, the two driver writers, a precompiled header,
    the driver's queries, clang-cl's printers, three actions that create a temporary
    file, and the modules family are left out with their values."""
    argv = ["clang", "-DA", *values, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]


@pytest.mark.parametrize("option", DRIVER_VALUE_OPTIONS)
@pytest.mark.parametrize("values", DRIVER_LEFT_OUT)
def test_a_driver_option_is_left_out_behind_an_option_that_hands_it_on(
    option: str, values: list[str]
):
    """The same option, the value of ``-Xarch_host`` or ``-Xopenmp-target``, is left
    out with that option; the driver reads that value as ONE argument, so the argument
    after it (``c.cfg`` after ``-Xarch_host --config``) is not its value and is judged
    on its own (here, a second input the compile would refuse)."""
    argv = ["clang", "-DA", option, *values, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", *values[1:], "-DB"]


@pytest.mark.parametrize("prefix", ["/clang:", "-clang:"])
@pytest.mark.parametrize("values", DRIVER_LEFT_OUT)
def test_a_driver_option_is_left_out_behind_clang_cl_pass_through(
    prefix: str, values: list[str]
):
    """clang-cl's ``/clang:<option>`` (``-clang:<option>``) hands the driver its own
    options, read as one command line of their own: the same rules apply to them,
    with the values they take (``/clang:-MF /clang:dep.d``)."""
    argv = ["clang", "--driver-mode=cl", "-DA", *[prefix + v for v in values]]
    argv += [f"{prefix}-DX", "-DB", "/c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == [
        "--driver-mode=cl",
        "-DA",
        "-DB",
        "/c",
        "/clang:-DX",
    ]


def test_clang_cl_pass_through_carries_cc1_options_through_the_allowlist():
    """``/clang:-Xclang /clang:<v>`` reaches the compiler: ``<v>`` goes through the
    carrier allowlist, with the value it takes."""
    argv = ["clang", "--driver-mode=cl"]
    argv += ["/clang:-Xclang", "/clang:-dependency-dot", "/clang:-Xclang", "/clang:f"]
    argv += ["/clang:-Xclang", "/clang:-DX", "/c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == [
        "--driver-mode=cl",
        "/c",
        "/clang:-Xclang",
        "/clang:-DX",
    ]


@pytest.mark.parametrize(
    "option",
    [
        "-Xlinker",
        "-Xpreprocessor",
        "-Xarch_host",
        "-Xopenmp-target",
        "-Xopenmp-target=x86_64-unknown-linux-gnu",
        "-Xoffload-linker",
        "-z",
        "-include",
        "-imacros",
        "-isystem",
        "-isysroot",
    ],
)
def test_clang_cl_reads_the_value_of_an_option_it_ignores_as_an_option(option):
    """clang-cl does not know the GNU driver's pass-through options, nor ``-include``,
    ``-isystem`` and the like: it ignores the option and reads the argument after it as
    one of its own (measured with clang 18), so that argument goes through the rules as
    a bare option. ``--driver-mode=cl`` decides only when it is the last driver mode."""
    tail = [option, "/clang:-M", "/c", "a.c"]
    assert compile_db.filter_args(["clang", "--driver-mode=cl", *tail], "a.c") == [
        "--driver-mode=cl",
        "/c",
    ]
    gnu = ["clang", "--driver-mode=cl", "--driver-mode=gcc", option, "-DX", "-c", "a.c"]
    assert compile_db.filter_args(gnu, "a.c")[0] == option


@pytest.mark.parametrize(
    ("option", "value"),
    [("-I", "inc"), ("-x", "c"), ("-mllvm", "-x86-asm-syntax=intel")],
)
def test_clang_cl_keeps_the_value_of_an_option_it_knows(option, value):
    """``-I``, ``-x`` and ``-mllvm`` are clang-cl's too, and take their value there."""
    argv = ["clang", "--driver-mode=cl", option, value, "/c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == [
        "--driver-mode=cl",
        option,
        value,
        "/c",
    ]


@pytest.mark.parametrize(
    "values",
    [
        # measured: no standard input read and nothing printed (refused on x86-64)
        pytest.param(["-march=help"], id="march-help"),
        # turns modules off
        pytest.param(["-fno-modules"], id="fno-modules"),
        # turns default configuration files off
        pytest.param(["--no-default-config"], id="no-default-config"),
    ],
)
def test_a_driver_option_that_neither_writes_prints_nor_reads_stdin_is_kept(
    values: list[str],
):
    """Options measured to write, print and read nothing stay."""
    argv = ["clang", "-DA", *values, "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", *values]


@pytest.mark.parametrize(
    "carrier", ["-Xclang", "-Xpreprocessor", "-Xlinker", "-Xclang=-DX", "/clang:-DX"]
)
@pytest.mark.parametrize("option", DRIVER_VALUE_OPTIONS)
def test_a_driver_value_that_hands_on_is_left_out(option: str, carrier: str):
    """``-Xarch_host -Xclang`` is left out: its value is an option that hands on."""
    argv = ["clang", "-DA", option, carrier, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]


@pytest.mark.parametrize("option", DRIVER_VALUE_OPTIONS)
def test_a_driver_value_wp_keeps_its_kept_values(option: str):
    """``-Xarch_host -Wp,-dependency-dot,f`` wrote ``f`` (the driver reads the
    ``-Wp,``): the ``-Wp,`` rule applies behind ``-Xarch_host`` and ``-Xopenmp-target``."""
    argv = ["clang", option, "-Wp,-dependency-dot,f", "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DB"]
    argv = ["clang", option, "-Wp,-DX,-MP", "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == [option, "-Wp,-DX", "-DB"]


def test_a_driver_value_that_takes_a_value_leaves_the_next_argument():
    """The driver reads the value of ``-Xarch_host`` as one argument: ``-Xarch_host -MF``
    leaves out ``-MF`` alone, and the ``-DX`` after it is the entry's own option."""
    argv = ["clang", "-Xarch_host", "-MF", "-DX", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DX"]


def _special_files(root: Path) -> dict[str, str]:
    """Paths that are not regular files, by name, where this machine has them."""
    found = {}
    null = os.stat(os.devnull)
    for name in ("/dev/stdin", "/proc/self/fd/0", "/dev/fd/0"):
        # standard input, unless it is the null device (as under a test runner)
        if Path(name).exists() and not os.path.samestat(os.stat(name), null):
            found[name] = name
    if hasattr(os, "mkfifo"):
        os.mkfifo(root / "fifo.h")
        found["fifo"] = "fifo.h"
        (root / "link.h").symlink_to(root / "fifo.h")
        found["symlink-to-fifo"] = "link.h"
    return found


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFO or /dev/stdin here")
@pytest.mark.parametrize(
    "spell",
    [
        pytest.param(lambda v: ["-include", v], id="include"),
        pytest.param(lambda v: [f"-include{v}"], id="include-joined"),
        pytest.param(lambda v: ["-imacros", v], id="imacros"),
        pytest.param(lambda v: ["--include", v], id="include-dashes"),
        pytest.param(lambda v: [f"--include={v}"], id="include-dashes-joined"),
        pytest.param(lambda v: ["--driver-mode=cl", "/FI", v], id="cl-FI"),
        pytest.param(lambda v: ["--driver-mode=cl", f"/FI{v}"], id="cl-FI-joined"),
        pytest.param(lambda v: _x("-Xclang", "-include", v), id="Xclang-include"),
        pytest.param(lambda v: _x("-Xclang", f"-imacros{v}"), id="Xclang-joined"),
        pytest.param(lambda v: [f"-Wp,-DY,-imacros,{v}"], id="Wp"),
        pytest.param(lambda v: ["-Xarch_host", f"-include{v}"], id="Xarch"),
    ],
)
def test_a_forced_read_of_something_not_a_regular_file_is_left_out(
    tmp_path: Path, spell
):
    """``-include``, ``-imacros`` and clang-cl's ``/FI``, bare, carried or in a
    ``-Wp,`` list, whose value exists and is not a regular file (standard input, a pipe,
    a device, also through a symbolic link) are left out with their value: the parse
    would read standard input, or wait on the pipe. A regular file and a missing one
    stay, and so does the null device (it never blocks and reads empty); a relative
    value is looked up in the entry's directory."""
    (tmp_path / "h.h").write_text("#define X 1\n")
    for name, value in _special_files(tmp_path).items():
        argv = ["clang", "-DA", *spell(value), "-DB", "-c", "a.c"]
        out = compile_db.filter_args(argv, "a.c", tmp_path)
        out = [arg for arg in out if arg != "--driver-mode=cl"]
        assert out in (["-DA", "-DB"], ["-DA", "-Wp,-DY", "-DB"]), name
    for value in ("h.h", "missing.h", str(tmp_path / "h.h"), os.devnull):
        argv = ["clang", "-DA", *spell(value), "-DB", "-c", "a.c"]
        out = compile_db.filter_args(argv, "a.c", tmp_path)
        out = [arg for arg in out if arg != "--driver-mode=cl"]
        assert out[1:-1] != [], value


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFO here")
def test_a_forced_read_is_looked_up_in_the_include_search(tmp_path: Path):
    """A forced read the entry's directory does not hold is looked up where the entry's
    ``-I`` (``-isystem``, ``-iquote``, ``-idirafter``) directories hold it: ``-I/dev
    -include stdin`` reads standard input, and is left out."""
    (tmp_path / "inc").mkdir()
    os.mkfifo(tmp_path / "inc" / "pipe.h")
    argv = ["clang", "-Iinc", "-include", "pipe.h", "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c", tmp_path) == ["-Iinc", "-DB"]
    argv = [
        "clang",
        "-Xclang",
        "-I",
        "-Xclang",
        "inc",
        "-include",
        "pipe.h",
        "-c",
        "a.c",
    ]
    assert compile_db.filter_args(argv, "a.c", tmp_path) == _x("-Xclang", "-I", "inc")


# What is extracted does not change for an entry whose carried values all change what
# is read; entries refused before (a precompiled header this libclang cannot load, a
# plugin it does not have) are read now.

_ARMS = (
    "// @a, IMPL_A, impl\n"
    "#ifdef X\n// @on, IMPL_ON, impl\n#else\n// @off, IMPL_OFF, impl\n#endif\n"
)


def _extracted(root: Path, options: list[str], source: str) -> list[str]:
    """The one-line need ids the engine extracts from ``root/project/case.cpp`` under
    one entry with ``options``, beside ``x.h`` (which defines ``X``) and ``inc/y.h``
    (which defines ``X`` too)."""
    project = root / "project"
    (project / "inc").mkdir(parents=True)
    (project / "case.cpp").write_text(source)
    (project / "x.h").write_text("#define X 1\n")
    (project / "inc" / "y.h").write_text("#define X 1\n")
    arguments = ["clang++", "-std=c++17"]
    arguments += [option.replace("{DIR}", project.as_posix()) for option in options]
    arguments += ["-c", "case.cpp"]
    database = project / "compile_commands.json"
    database.write_text(
        json.dumps(
            [{"directory": str(project), "file": "case.cpp", "arguments": arguments}]
        )
    )
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[project / "case.cpp"],
            src_dir=project,
            get_oneline_needs=True,
            get_need_id_refs=False,
            preprocessor=PreprocessorConfig(compile_commands=database),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return sorted(need.need["id"] for need in analyse.oneline_needs)


@pytest.mark.parametrize(
    ("options", "source"),
    [
        pytest.param(_x("-Xclang", "-DX"), _ARMS, id="Xclang-define"),
        pytest.param(_x("-Xclang", "-D", "X"), _ARMS, id="Xclang-define-separate"),
        pytest.param(_x("-Xclang", "-include", "x.h"), _ARMS, id="Xclang-include"),
        pytest.param(
            _x("-Xclang", "-I", "inc"), '#include "y.h"\n' + _ARMS, id="Xclang-I"
        ),
        pytest.param(
            _x("-Xpreprocessor", "-include", "x.h"), _ARMS, id="Xpreprocessor-include"
        ),
        pytest.param(["-Wp,-DX"], _ARMS, id="Wp-define"),
        pytest.param(["-Wp,-include,x.h"], _ARMS, id="Wp-include"),
        # refused before, read now: CMake's precompiled-header use, whose .pch this
        # libclang cannot load (here: there is none), and Chromium's plugin
        pytest.param(
            _x(
                "-Xclang",
                "-include-pch",
                "{DIR}/cmake_pch.hxx.pch",
                "-include",
                "{DIR}/x.h",
            ),
            _ARMS,
            id="cmake-pch-use",
        ),
        pytest.param(
            [
                *_x("-Xclang", "-add-plugin", "find-bad-constructs"),
                *_x("-Xclang", "-plugin-arg-find-bad-constructs", "check-ipc"),
                "-DX",
            ],
            _ARMS,
            id="chromium-plugin",
        ),
    ],
)
def test_what_a_kept_carried_value_selects_is_extracted(
    tmp_path: Path, options: list[str], source: str
):
    """A carried macro, include directory or forced include still selects the arm it
    selected (``IMPL_ON``). An entry this libclang refused, because of a carried
    precompiled header it cannot load or a plugin it does not have, read as written
    before (both arms), is now parsed, its arms decided."""
    assert _extracted(tmp_path.resolve(), options, source) == ["IMPL_A", "IMPL_ON"]


#: A carried value on the allowlist, and an #if condition it decides; each measured
#: against the compile (clang 18 -E -C with the same arguments) to take the ON arm.
_ALLOWLIST_PINS = [
    pytest.param(_x("-Xclang", "-fopenmp"), "defined(_OPENMP)", id="openmp"),
    pytest.param(
        _x("-Xpreprocessor", "-fopenmp"), "defined(_OPENMP)", id="openmp-apple-idiom"
    ),
    pytest.param(
        _x("-Xclang", "-fopenmp", "-fopenmp-version=45"),
        "_OPENMP == 201511",
        id="openmp-version",
    ),
    pytest.param(
        _x("-Xclang", "-fwchar-type=short", "-fno-signed-wchar"),
        "__SIZEOF_WCHAR_T__ == 2",
        id="wchar-type",
    ),
    pytest.param(_x("-Xclang", "-undef"), "!defined(__GNUC__)", id="undef"),
    pytest.param(
        _x("-Xclang", "-fno-signed-char"), "defined(__CHAR_UNSIGNED__)", id="char"
    ),
    pytest.param(
        _x("-Xclang", "-fdeprecated-macro"), "defined(__DEPRECATED)", id="deprecated"
    ),
    pytest.param(_x("-Xclang", "-ffreestanding"), "__STDC_HOSTED__ == 0", id="hosted"),
    pytest.param(
        _x("-Xclang", "-fgnu89-inline"), "defined(__GNUC_GNU_INLINE__)", id="gnu89"
    ),
    pytest.param(
        ["-x", "c++", *_x("-Xclang", "-fno-rtti")], "!defined(__GXX_RTTI)", id="rtti"
    ),
    pytest.param(
        _x("-Xclang", "-fexceptions"), "defined(__EXCEPTIONS)", id="exceptions"
    ),
    pytest.param(
        _x("-Xclang", "-target-cpu", "skylake"), "defined(__AVX2__)", id="target-cpu"
    ),
]


def _without_carried(options: list[str]) -> list[str]:
    """``options`` without their carried pairs (``-Xclang <v>``)."""
    out: list[str] = []
    words = iter(options)
    for word in words:
        if word in ("-Xclang", "-Xpreprocessor"):
            next(words, None)
        else:
            out.append(word)
    return out


@pytest.mark.parametrize("carried", [True, False], ids=["carried", "control"])
@pytest.mark.parametrize(("options", "condition"), _ALLOWLIST_PINS)
def test_an_allowlisted_carried_value_decides_the_arm_the_compile_does(
    tmp_path: Path, options: list[str], condition: str, carried: bool
):
    """Each value added to the allowlist changes an ``#if`` arm, and the parse now takes
    the arm the compile takes; without the carried value (the control) it takes the
    other one, so no pin passes vacuously. The entry names its target, so the
    predefined macros are the same on every machine (the wheel's default target on
    Windows is the MSVC one, which predefines neither ``__GNUC_GNU_INLINE__`` nor
    ``__EXCEPTIONS`` and leaves ``__GNUC__`` undefined)."""
    project = tmp_path.resolve()
    source = (
        "// @a, IMPL_A, impl\n"
        f"#if {condition}\n// @on, IMPL_ON, impl\n#else\n// @off, IMPL_OFF, impl\n#endif\n"
    )
    (project / "case.c").write_text(source)
    database = project / "compile_commands.json"
    used = options if carried else _without_carried(options)
    arguments = ["clang", "--target=x86_64-unknown-linux-gnu", *used, "-c", "case.c"]
    database.write_text(
        json.dumps(
            [{"directory": str(project), "file": "case.c", "arguments": arguments}]
        )
    )
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[project / "case.c"],
            src_dir=project,
            get_oneline_needs=True,
            get_need_id_refs=False,
            preprocessor=PreprocessorConfig(compile_commands=database),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    arm = "IMPL_ON" if carried else "IMPL_OFF"
    assert sorted(n.need["id"] for n in analyse.oneline_needs) == ["IMPL_A", arm]


#: The 122 cc1 options of clang 18.1.1 that take a separate value, as their derivation
#: from ``Options.td`` gave them (see ``cc1_options.py``), written out here so that a
#: name dropped from the table is seen rather than its case silently not collected.
_CC1_VALUED = (
    "--emit-symbol-graph=",
    "--imacros",
    "--include",
    "--vfsoverlay",
    "-D",
    "-F",
    "-I",
    "-MQ",
    "-MT",
    "-U",
    "-add-plugin",
    "-analyze-function",
    "-analyzer-checker",
    "-analyzer-config",
    "-analyzer-config-compatibility-mode",
    "-analyzer-constraints",
    "-analyzer-disable-checker",
    "-analyzer-dump-egraph",
    "-analyzer-inline-max-stack-depth",
    "-analyzer-inlining-mode",
    "-analyzer-max-loop",
    "-analyzer-output",
    "-analyzer-purge",
    "-arcmt-migrate-report-output",
    "-as-secure-log-file",
    "-ast-dump-filter",
    "-ast-merge",
    "-aux-target-cpu",
    "-aux-target-feature",
    "-aux-triple",
    "-c-isystem",
    "-chain-include",
    "-code-completion-at",
    "-cxx-isystem",
    "-darwin-target-variant-triple",
    "-default-function-attr",
    "-dependency-dot",
    "-dependency-file",
    "-diagnostic-log-file",
    "-dumpdir",
    "-dwarf-debug-flags",
    "-error-on-deserialized-decl",
    "-exception-model",
    "-fbracket-depth",
    "-fconstant-string-class",
    "-fcuda-include-gpubinary",
    "-fdebug-compilation-dir",
    "-fdiagnostics-format",
    "-fdiagnostics-show-category",
    "-ferror-limit",
    "-fexperimental-openacc-macro-override",
    "-fmodule-feature",
    "-fmodule-implementation-of",
    "-fmodules-user-build-path",
    "-fopenmp-host-ir-file-path",
    "-ftabstop",
    "-ftrapv-handler",
    "-function-alignment",
    "-header-include-file",
    "-iapinotes-modules",
    "-idirafter",
    "-iframework",
    "-iframeworkwithsysroot",
    "-imacros",
    "-include",
    "-include-pch",
    "-interface-stub-version=",
    "-internal-externc-isystem",
    "-internal-isystem",
    "-iprefix",
    "-iquote",
    "-isysroot",
    "-isystem",
    "-ivfsoverlay",
    "-iwithprefix",
    "-iwithprefixbefore",
    "-iwithsysroot",
    "-load",
    "-main-file-name",
    "-mdebug-pass",
    "-meabi",
    "-mfloat-abi",
    "-mfpmath",
    "-mlimit-float-precision",
    "-mlink-bitcode-file",
    "-mlink-builtin-bitcode",
    "-mllvm",
    "-module-dependency-dir",
    "-mregparm",
    "-mrelocation-model",
    "-msmall-data-limit",
    "-mt-migrate-directory",
    "-mthread-model",
    "-mtp",
    "-o",
    "-objc-isystem",
    "-objcxx-isystem",
    "-object-file-name",
    "-opt-record-file",
    "-opt-record-format",
    "-opt-record-passes",
    "-pic-level",
    "-plugin",
    "-record-command-line",
    "-remap-file",
    "-resource-dir",
    "-serialize-diagnostic-file",
    "-source-date-epoch",
    "-split-dwarf-file",
    "-split-dwarf-output",
    "-stack-protector",
    "-stack-protector-buffer-size",
    "-stack-usage-file",
    "-target-abi",
    "-target-cpu",
    "-target-feature",
    "-target-linker-version",
    "-triple",
    "-tune-cpu",
    "-vfsoverlay",
    "-working-directory",
    "-x",
)


def test_the_cc1_table_is_the_derived_one():
    """``CC1_TAKES_A_VALUE`` is exactly the derived list above."""
    assert sorted(CC1_TAKES_A_VALUE) == sorted(_CC1_VALUED)


@pytest.mark.parametrize("name", _CC1_VALUED)
def test_every_cc1_option_that_takes_a_value_takes_its_pair(name: str):
    """For every derived name: behind ``-Xclang``, the next carried argument is the
    option's value, so ``-Xclang <name> -Xclang -DX`` never defines ``X`` (the option
    is left out with its value, or kept with it when it is on the allowlist)."""
    argv = ["clang", "-Xclang", name, "-Xclang", "-DX", "-c", "a.c"]
    got = compile_db.filter_args(argv, "a.c")
    assert got in ([], ["-Xclang", name, "-Xclang", "-DX"]), got


@pytest.mark.parametrize(
    "options",
    [["--sysroot=/dev/null"], ["-isysroot", "/dev/null"], ["-include", "/dev/null"]],
)
def test_the_null_device_is_kept(tmp_path: Path, options: list[str]):
    """The null device never blocks and reads empty, and ``--sysroot=/dev/null`` and
    ``-isysroot /dev/null`` are real idioms: an argument naming it is kept, and the
    file is extracted as without it."""
    if os.name == "nt":
        pytest.skip("POSIX null device")
    argv = ["clang", "-DA", *options, "-c", "case.c"]
    assert compile_db.filter_args(argv, "case.c", tmp_path) == ["-DA", *options]
    assert _extracted_in(tmp_path, options, "// @a, IMPL_A, impl\n") == ["IMPL_A"]


#: A macro whose value names a device, in every spelling the path rules exempt: a
#: macro definition never opens its value (the four first rows are the ones measured
#: dropped before the exemption).
_TEXT_VALUED = [
    pytest.param(["-DTTY=/dev/tty", "-DA=1"], id="D-tty"),
    pytest.param(["-DDEV=/dev/urandom"], id="D-urandom"),
    pytest.param(["-D", "CONSOLE=/dev/console"], id="D-separate-console"),
    pytest.param(["-UX=/dev/tty"], id="U"),
    pytest.param(["--define-macro=X=/dev/tty"], id="define-macro-joined"),
    pytest.param(["--define-macro", "X=/dev/tty"], id="define-macro-separate"),
    pytest.param(["-Xclang", "-D", "-Xclang", "X=/dev/tty"], id="Xclang-D-pair"),
    pytest.param(["-Xclang", "-DX=/dev/tty"], id="Xclang-D-joined"),
    pytest.param(["-Xpreprocessor", "-DX=/dev/tty"], id="Xpreprocessor-D"),
    pytest.param(["-Wp,-DX=/dev/tty"], id="Wp-D"),
    pytest.param(["--driver-mode=cl", "/DX=/dev/tty"], id="cl-D-joined"),
    pytest.param(["--driver-mode=cl", "/D", "X=/dev/tty"], id="cl-D-separate"),
    pytest.param(["--driver-mode=cl", "/UX=/dev/tty"], id="cl-U"),
    pytest.param(["--driver-mode=cl", "/clang:-DX=/dev/tty"], id="cl-clang-D"),
]


@pytest.mark.parametrize("options", _TEXT_VALUED)
def test_a_macro_whose_value_names_a_device_is_kept(tmp_path: Path, options: list[str]):
    """The path rules do not look at the value of an option that only defines or
    undefines a macro (``-DTTY=/dev/tty``): it is text the parse never opens, and an
    embedded project defining a device name that way would otherwise lose the macro."""
    if os.name == "nt":
        pytest.skip("POSIX device paths")
    mode = [o for o in options if o.startswith("--driver-mode=")]
    rest = [o for o in options if o not in mode]
    argv = ["clang", *mode, "-DA", *rest, "-c", "case.c"]
    assert compile_db.filter_args(argv, "case.c", tmp_path) == [*mode, "-DA", *rest]


def test_a_macro_whose_value_names_a_device_is_extracted(tmp_path: Path):
    """``-DTTY=/dev/tty`` reaches the parse: the arm it selects is extracted."""
    if os.name == "nt":
        pytest.skip("POSIX device paths")
    source = "#ifdef TTY\n// @a, IMPL_ON, impl\n#else\n// @b, IMPL_OFF, impl\n#endif\n"
    assert _extracted_in(tmp_path, ["-DTTY=/dev/tty"], source) == ["IMPL_ON"]


@pytest.mark.parametrize(
    "options",
    [
        ["-include", "/dev/stdin"],
        ["-fprofile-use=/dev/stdin"],
        ["-DX=1", "-include", "/dev/stdin"],
        ["-Xclang", "-include", "-Xclang", "/dev/stdin"],
    ],
)
def test_a_path_value_naming_stdin_is_still_left_out(options: list[str]):
    """The exemption is for text-valued options only: a forced read or a profile
    naming standard input is still left out. Run with standard input a pipe, since
    under the test runner it is the null device, which is kept."""
    if os.name == "nt":
        pytest.skip("POSIX standard input")
    kept = _filtered_with_stdin_a_pipe(["clang", "-DA", *options, "-c", "case.c"])
    assert "/dev/stdin" not in kept and "-fprofile-use=/dev/stdin" not in kept
    assert kept[0] == "-DA"


def test_a_macro_whose_value_names_stdin_is_kept():
    """``-DX=/dev/stdin`` is text: kept with standard input a pipe, where
    ``/dev/stdin`` is no null device (under the test runner it is one, and kept
    whatever the rule)."""
    if os.name == "nt":
        pytest.skip("POSIX standard input")
    argv = ["clang", "-DA", "-DX=/dev/stdin", "-c", "case.c"]
    assert _filtered_with_stdin_a_pipe(argv) == ["-DA", "-DX=/dev/stdin"]


def _filtered_with_stdin_a_pipe(argv: list[str]) -> list[str]:
    """``filter_args(argv, "case.c")`` in a child whose standard input is a pipe."""
    code = (
        "import json, sys\n"
        "from sphinx_codelinks.analyse.preproc import compile_db\n"
        "print(json.dumps(compile_db.filter_args(json.loads(sys.argv[1]), 'case.c')))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, json.dumps(argv)],
        stdin=subprocess.PIPE,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(done.stdout)


_CL = ["--driver-mode=cl", "/c"]


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        pytest.param(["/Tp", "case.c"], [*_CL, "/TP", "/DA"], id="Tp-separate"),
        pytest.param(["/Tpcase.c"], [*_CL, "/TP", "/DA"], id="Tp-joined"),
        pytest.param(["/Tc", "case.c"], [*_CL, "/TC", "/DA"], id="Tc-separate"),
        pytest.param(["/Tccase.c"], [*_CL, "/TC", "/DA"], id="Tc-joined"),
        pytest.param(["-Tp", "src/case.c"], [*_CL, "/TP", "/DA"], id="dash-Tp-path"),
        pytest.param(
            ["/Tp", "other.c"], [*_CL, "/Tp", "other.c", "/DA"], id="Tp-another-file"
        ),
    ],
)
def test_an_option_whose_value_is_the_input_becomes_the_language_of_every_input(
    words: list[str], expected: list[str]
):
    """clang-cl's `/Tp` and `/Tc` (`-Tp`, `-Tc`) take an input file of the language
    they name. When that file is the entry's own, which libclang appends itself, the
    pair becomes `/TP` (`/TC`), the language for every input: the same for an entry
    whose one input is its source, wherever later arguments put it (kept as a pair,
    the source would be read twice and the parse refused). Another file stays with
    its option."""
    argv = ["clang-cl", "--driver-mode=cl", "/c", *words, "/DA"]
    assert compile_db.filter_args(argv, "case.c") == expected


@pytest.mark.parametrize(
    ("file", "words", "expected"),
    [
        pytest.param("case.c", ["/Tp", "case.c"], "IMPL_CXX", id="Tp-separate"),
        pytest.param("case.c", ["/Tpcase.c"], "IMPL_CXX", id="Tp-joined"),
        pytest.param("case.cpp", ["/Tc", "case.cpp"], "IMPL_C", id="Tc-separate"),
        pytest.param("case.cpp", ["/Tccase.cpp"], "IMPL_C", id="Tc-joined"),
    ],
)
def test_an_option_whose_value_is_the_input_selects_its_language(
    tmp_path: Path, file: str, words: list[str], expected: str
):
    """A clang-cl entry ``/Tp case.c`` reads the C file as C++, and ``/Tc case.cpp``
    the C++ file as C, as the compile does."""
    project = tmp_path / "project"
    project.mkdir()
    (project / file).write_text(
        "#ifdef __cplusplus\n// @a, IMPL_CXX, impl\n#else\n// @b, IMPL_C, impl\n#endif\n"
    )
    arguments = ["clang-cl", "--driver-mode=cl", "/c", *words]
    database = project / "compile_commands.json"
    database.write_text(
        json.dumps([{"directory": str(project), "file": file, "arguments": arguments}])
    )
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[project / file],
            src_dir=project,
            get_oneline_needs=True,
            get_need_id_refs=False,
            preprocessor=PreprocessorConfig(compile_commands=database),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    assert sorted(n.need["id"] for n in analyse.oneline_needs) == [expected]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a FIFO")
def test_each_read_of_a_database_checks_the_paths_again(tmp_path: Path):
    """The path checks are memoised for one read of a database: a FIFO made after a
    first read (where its name named nothing, and was kept) is seen by the next."""
    database = tmp_path / "compile_commands.json"
    (tmp_path / "case.c").write_text("int a;\n")
    entry = {
        "directory": str(tmp_path),
        "file": "case.c",
        "arguments": [
            "clang",
            "-include",
            "late.h",
            "-fprofile-use=prof",
            "-c",
            "case.c",
        ],
    }
    database.write_text(json.dumps([entry]))
    ((_, first),) = compile_db.load_entries(database)
    assert "late.h" in first.args and "-fprofile-use=prof" in first.args
    os.mkfifo(tmp_path / "late.h")
    os.mkfifo(tmp_path / "prof")
    ((_, second),) = compile_db.load_entries(database)
    assert "late.h" not in second.args and "-fprofile-use=prof" not in second.args


def test_the_path_rules_are_off_where_they_are_not_posix(monkeypatch, tmp_path: Path):
    """Off POSIX (``PATH_RULES`` false) no path is examined, so a word ending in a
    reserved device name (``-Isilicon``: ``con`` names the console in every Windows
    folder) is kept; here a FIFO named ``con`` stands in for that device."""

    def examined(*_args: object) -> object:
        raise AssertionError("a path was examined")

    monkeypatch.setattr(compile_db, "PATH_RULES", False)
    monkeypatch.setattr(compile_db, "_kind", examined)
    monkeypatch.setattr(compile_db, "_word_paths", examined)
    if hasattr(os, "mkfifo"):
        os.mkfifo(tmp_path / "con")
    argv = ["clang", "-Isilicon", "-include", "/dev/zero", "-c", "case.c"]
    assert compile_db.filter_args(argv, "case.c", tmp_path) == argv[1:4]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX path rules")
def test_a_word_ending_in_a_special_file_name_is_left_out_on_posix(tmp_path: Path):
    """The same entry on POSIX: ``silicon`` ends in ``con``, a FIFO in the entry's
    folder, so G1 leaves ``-Isilicon`` out (the stated cost of every suffix)."""
    os.mkfifo(tmp_path / "con")
    argv = ["clang", "-DA", "-Isilicon", "-c", "case.c"]
    assert compile_db.filter_args(argv, "case.c", tmp_path) == ["-DA"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX path rules")
def test_a_symbolic_link_to_a_regular_file_is_kept(tmp_path: Path):
    """G1 follows symbolic links: one to a regular header is kept."""
    (tmp_path / "real.h").write_text("#define X 1\n")
    (tmp_path / "link.h").symlink_to(tmp_path / "real.h")
    argv = ["clang", "-DA", "-include", "link.h", "-c", "case.c"]
    assert compile_db.filter_args(argv, "case.c", tmp_path) == [
        "-DA",
        "-include",
        "link.h",
    ]


@pytest.mark.skipif(not Path("/dev/zero").exists(), reason="needs /dev/zero")
@pytest.mark.parametrize(
    "options", [["-include", "/dev/zero"], ["-fprofile-use=/dev/zero"]]
)
def test_a_character_device_other_than_the_null_device_is_left_out(
    tmp_path: Path, options: list[str]
):
    """Only the null device is exempt: ``/dev/zero``, a character device too, would
    be read for ever, and is left out."""
    argv = ["clang", "-DA", *options, "-c", "case.c"]
    assert compile_db.filter_args(argv, "case.c", tmp_path) == ["-DA"]


def test_the_residue_of_the_path_rules_is_documented():
    """A directory the driver derives from two options (``-iprefix`` with
    ``-iwithprefix``) is outside the two path rules; the design note says so."""
    note = Path(__file__).parents[1] / "design" / "preproc-compile-command-filter.md"
    text = note.read_text(encoding="utf-8")
    assert "`-iprefix /` with `-iwithprefix dev`" in text


def _pch(project: Path) -> None:
    """``x.h.pch``, ``x.h`` (which defines ``X``) precompiled by this libclang."""
    index = clang.cindex.Index.create()
    unit = index.parse(str(project / "x.h"), args=["-x", "c++-header", "-std=c++17"])
    unit.save(str(project / "x.h.pch"))


@pytest.mark.parametrize(
    ("options", "expected", "setup"),
    [
        # a -Wp, list keeps its kept values: the compile applies the -D beside a
        # dependency option, and the dependency option writes nothing
        pytest.param(["-Wp,-DX,-MP"], "IMPL_ON", None, id="Wp-define-MP"),
        pytest.param(["-Wp,-DX,-MT,t"], "IMPL_ON", None, id="Wp-define-MT"),
        pytest.param(["-Wp,-DX=1,-MD,dep.d"], "IMPL_ON", None, id="Wp-define-MD"),
        pytest.param(["-Wp,-DX,-MF,dep.d"], "IMPL_ON", None, id="Wp-define-MF"),
        pytest.param(["-Wp,-DX,"], "IMPL_ON", None, id="Wp-trailing-comma"),
        # the driver's dependency-file request discards the -DX after it, as the
        # compile does
        pytest.param(["-Wp,-MD,dep.d,-DX"], "IMPL_OFF", None, id="Wp-MD-first"),
        pytest.param(["-Wp,"], "IMPL_OFF", None, id="Wp-alone"),
        # a carried option left out takes its value, whatever it looks like: the
        # compile reads -DX as the plugin's argument, and defines nothing
        pytest.param(
            _x("-Xclang", "-plugin-arg-foo", "-DX"), "IMPL_OFF", None, id="plugin-arg"
        ),
        pytest.param(
            _x("-Xclang", "-mllvm", "-x86-asm-syntax=intel"),
            "IMPL_OFF",
            None,
            id="mllvm-value",
        ),
        # a precompiled header is left out in both spellings: without the paired
        # -include, what it defined is lost
        pytest.param(["-include-pch", "x.h.pch"], "IMPL_OFF", _pch, id="include-pch"),
        pytest.param(
            _x("-Xclang", "-include-pch", "x.h.pch"),
            "IMPL_OFF",
            _pch,
            id="Xclang-include-pch",
        ),
    ],
)
def test_what_is_read_after_the_review_rules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    options: list[str],
    expected: str,
    setup,
):
    """The arm each of these entries now reads, and that nothing is written beside the
    entry or in the working directory (``dep.d``)."""
    root = tmp_path.resolve()
    cwd = root / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    project = root / "project"
    project.mkdir()
    (project / "x.h").write_text("#define X 1\n")
    if setup is not None:
        setup(project)
    before = sorted(p.name for p in project.iterdir())
    root_project = root
    ids = _extracted_in(root_project, options, _ARMS)
    assert ids == ["IMPL_A", expected]
    assert list(cwd.iterdir()) == []
    after = sorted(p.name for p in project.iterdir())
    assert after == sorted([*before, "case.cpp", "compile_commands.json", "inc"])


def _extracted_in(root: Path, options: list[str], source: str) -> list[str]:
    """:func:`_extracted`, for a ``root/project`` that may already exist."""
    project = root / "project"
    (project / "inc").mkdir(parents=True, exist_ok=True)
    if not (project / "x.h").exists():
        (project / "x.h").write_text("#define X 1\n")
    (project / "inc" / "y.h").write_text("#define X 1\n")
    (project / "case.cpp").write_text(source)
    arguments = ["clang++", "-std=c++17", *options, "-c", "case.cpp"]
    database = project / "compile_commands.json"
    database.write_text(
        json.dumps(
            [{"directory": str(project), "file": "case.cpp", "arguments": arguments}]
        )
    )
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[project / "case.cpp"],
            src_dir=project,
            get_oneline_needs=True,
            get_need_id_refs=False,
            preprocessor=PreprocessorConfig(compile_commands=database),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return sorted(need.need["id"] for need in analyse.oneline_needs)
