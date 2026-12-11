"""No option of a ``compile_commands.json`` entry makes the libclang parse write, modify or
delete a file, print on standard output or read standard input.

The compile-command filter (``compile_db.filter_args``) keeps behind ``-Xclang``,
``-Xpreprocessor`` and in a ``-Wp,`` list only what changes what the parse reads, and
leaves out ``--config``, two driver writers, the driver's queries and the modules family.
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
pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.preproc import compile_db
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig

#: Read the case's one source through its compilation database, with the real engine,
#: and write the one-line need ids to the result file. Python's own standard output is
#: sent to standard error, so file descriptor 1 holds only what the parse printed.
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
                {},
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


ROWS = [
    *_writer_rows(),
    # a configuration file, whose options clang applies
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
    # entry with a relative one, and an old one pruned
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


@pytest.mark.parametrize(("options", "case"), ROWS)
def test_no_compile_command_option_makes_the_parse_write_print_or_read_stdin(
    tmp_path: Path, options: list[str], case: dict
) -> None:
    """Each of these options, passed on, made the parse create a file or a directory
    (relative paths from the process' working directory, module caches beside the
    entry or in the user's cache directory), delete an old module, print on file
    descriptor 1, or read the translation unit from standard input (libclang 18.1.1).

    The engine runs in a subprocess started in a directory that is not the entry's,
    with its home, cache and temporary directories empty directories of the case and
    standard input a pipe holding a declaration and a marker: nothing under the case
    is created, modified or deleted but the result file, nothing is printed on file
    descriptor 1, and the entry's own markers are extracted."""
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
        (root / name).write_text(text.replace("{ABS}", absolute))
    if "setup" in case:
        case["setup"](root)
    # no -std: libclang reads standard input as C, so a C++ -std would refuse that
    # parse, and the engine read the file again without -mcpu=help
    arguments = ["clang++"]
    arguments += [option.replace("{ABS}", absolute) for option in options]
    arguments += ["-c", "-o", "case.o", "case.cpp"]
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
        timeout=120,
        check=False,
    )

    assert process.returncode == 0, process.stderr.decode(errors="replace")
    after = _snapshot(root)
    owned = {"out", "out/ids.json"}
    changed = sorted(
        name
        for name in after.keys() | before.keys()
        if name not in owned and before.get(name) != after.get(name)
    )
    assert changed == []
    assert process.stdout == b""
    assert json.loads(result.read_text()) == _EXTRACTED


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
    ("-target-feature", "+neon"),
    ("-resource-dir", "/res"),
    # a kept option keeps exactly its value, whatever it looks like
    ("-include", "-dependency-dot"),
]

#: Carried options left out with the next pair of the same carrier, their value.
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
    ("-load", "plugin.so"),
    ("-triple", "arm-none-eabi"),
    ("-o", "out.o"),
]

#: Carried options left out alone.
LEFT_OUT_ALONE = [
    "-fdump-record-layouts-complete",
    "--show-includes",
    "-fmodules",
    "-fmodules-cache-path=cache",
    "-fmodule-map-file=module.modulemap",
    "-emit-pch",
    "-undef",
    "-fno-signed-char",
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
    read first, the language, the standard, a Microsoft or GNU extension and the
    builtin headers' options are kept, each spelling with its value joined."""
    argv = ["clang", "-DA", carrier, value, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", carrier, value, "-DB"]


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
    """Any other carried option is left out with its carrier, and with the next pair
    of the same carrier when that holds a word that is no option, or ``-``: its value
    (a file it writes, a plugin, a precompiled header)."""
    argv = ["clang", "-DA", carrier, option, carrier, value, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]


@pytest.mark.parametrize("carrier", ["-Xclang", "-Xpreprocessor"])
@pytest.mark.parametrize("value", LEFT_OUT_ALONE)
def test_a_carried_option_that_does_not_change_what_is_read_is_left_out(
    carrier: str, value: str
):
    """A carried option that writes, prints, turns modules on or changes nothing the
    filter knows to be read is left out with its carrier: an allowlist, so one that
    does change what is read (``-undef``, ``-fno-signed-char``) is left out too. The
    carried pair after it, an option of its own, is judged on its own."""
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
        # a carrier with no value, or a value of --, is left out
        pytest.param(["-DA", "-Xclang"], ["-DA"], id="carrier-last"),
        pytest.param(["-Xclang", "-I", "-Xclang", "--", "-DX"], ["-DX"], id="dashes"),
        # the value of an option left out is a word or -, not another option
        pytest.param(
            ["-Xclang", "-dependency-dot", "-Xclang", "-DX"],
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
    carrier, which the driver hands on right after it."""
    assert compile_db.filter_args(["clang", *argv, "-c", "a.c"], "a.c") == expected


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("-Wp,-dependency-dot,out.dot", id="writer"),
        pytest.param("-Wp,-DX,-dependency-dot,out.dot", id="define-then-writer"),
        pytest.param("-Wp,-DX,-MD,dep.d", id="define-then-MD"),
        pytest.param("-Wp,-header-include-file,-", id="stdout"),
        pytest.param("-Wp,-I", id="include-dir-without-value"),
        pytest.param("-Wp,-DX,-include", id="include-without-value"),
        pytest.param("-Wp,-fmodules", id="modules"),
        pytest.param("-Wp,-undef", id="undef"),
    ],
)
def test_a_wp_argument_with_any_value_not_kept_is_left_out_whole(value: str):
    """A ``-Wp,`` hands each of its values to the compiler: it is kept only when every
    non-empty value is a kept option (with its value, where it takes one), else left
    out whole, its ``-D`` with it. This takes over the rule that left out a ``-Wp,``
    whose first non-empty value is ``-MD`` or ``-MMD``: a ``-Wp,-DX,-dependency-dot,f``
    (a writer after a kept first value) is left out now too."""
    argv = ["clang", "-DA", value, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]


@pytest.mark.parametrize(
    "values",
    [
        # a configuration file, joined and separate
        pytest.param(["--config=/abs/c.cfg"], id="config-joined"),
        pytest.param(["--config", "/abs/c.cfg"], id="config-separate"),
        # the two driver writers
        pytest.param(["-gen-cdb-fragment-path", "cdb"], id="gen-cdb-fragment-path"),
        pytest.param(["-diagnostic-log-file", "log"], id="diagnostic-log-file"),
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
        pytest.param(["--help"], id="help"),
        pytest.param(["--version"], id="version"),
        pytest.param(["-dumpversion"], id="dumpversion"),
        pytest.param(["-dumpmachine"], id="dumpmachine"),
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
        pytest.param(["-fprebuilt-module-path=dir"], id="fprebuilt-module-path"),
        pytest.param(["-fapinotes-modules"], id="fapinotes-modules"),
        pytest.param(["-fbuild-session-timestamp=1"], id="fbuild-session"),
        pytest.param(["-fmodule-implementation-of", "M"], id="implementation-of"),
        pytest.param(["-fmodules-user-build-path", "dir"], id="user-build-path"),
    ],
)
def test_a_driver_option_that_writes_prints_or_reads_stdin_is_left_out(
    values: list[str],
):
    """``--config`` (clang applies its file's options, which this filter never sees),
    the two driver writers, the driver's queries and the modules family are left out
    with their values; so are they behind ``-Xarch_host``, which hands the driver
    its own option."""
    argv = ["clang", "-DA", *values, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]
    xarch = ["clang", "-DA", "-Xarch_host", *values, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(xarch, "a.c") == ["-DA", "-DB"]


@pytest.mark.parametrize(
    "values",
    [
        # measured: no standard input read and nothing printed (refused on x86-64)
        pytest.param(["-march=help"], id="march-help"),
        # turns modules off
        pytest.param(["-fno-modules"], id="fno-modules"),
    ],
)
def test_a_driver_option_that_neither_writes_prints_nor_reads_stdin_is_kept(
    values: list[str],
):
    """Options measured to write, print and read nothing stay."""
    argv = ["clang", "-DA", *values, "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", *values]


@pytest.mark.parametrize("carrier", ["-Xclang", "-Xpreprocessor", "-Xlinker"])
def test_an_xarch_value_that_hands_on_is_left_out(carrier: str):
    """``-Xarch_host -Xclang`` is left out: its value is an option that hands on."""
    argv = ["clang", "-DA", "-Xarch_host", carrier, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]


def test_an_xarch_wp_writer_is_left_out():
    """``-Xarch_host -Wp,-dependency-dot,f`` wrote ``f`` (the driver reads the
    ``-Wp,``): the ``-Wp,`` rule applies behind ``-Xarch_host``."""
    argv = ["clang", "-Xarch_host", "-Wp,-dependency-dot,f", "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DB"]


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
