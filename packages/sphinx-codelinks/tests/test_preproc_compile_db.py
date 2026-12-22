import json
from pathlib import Path

import pytest

# `sphinx_codelinks.analyse.preproc.__init__` imports the libclang loader eagerly, and
# `loader.py` evaluates `PARSE_OPTIONS = _parse_options()` at module scope -- so importing
# anything from that package needs the optional `libclang` extra. Without this guard the
# module raises ModuleNotFoundError during COLLECTION, taking the whole run with it, while
# the three sibling modules that already carry the guard skip politely. libclang is
# genuinely optional here: it is behind an extra at runtime and behind the
# `codelinks-libclang` dependency group in CI
pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse import analyse as analyse_module
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.preproc import compile_db
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig


class _RecordingLogger:
    """Stand-in for the module logger that records warning calls.

    The real ``CodelinksLogger`` is slotted, so its methods can't be
    monkeypatched on the instance; tests swap the module-level ``logger`` for
    one of these instead.
    """

    def __init__(self) -> None:
        self.warnings: list[str] = []

    def warning(self, *_a: object, **_k: object) -> None:
        self.warnings.append("warning")

    def info(self, *_a: object, **_k: object) -> None:
        pass

    def debug(self, *_a: object, **_k: object) -> None:
        pass


def test_find_compile_db_in_build_dir(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    build = tmp_path / "build"
    build.mkdir()
    db = build / "compile_commands.json"
    db.write_text("[]")
    src = tmp_path / "src" / "deep"
    src.mkdir(parents=True)
    # Walk up from src/deep should find build/compile_commands.json? No:
    # walk-up only ascends; the db is in a sibling 'build'. So a db placed
    # at the project root is what walk-up finds. Place one at root instead.
    root_db = tmp_path / "compile_commands.json"
    root_db.write_text("[]")
    found = compile_db.find_compile_db(src, project_root=tmp_path)
    assert found == root_db


def test_find_compile_db_absent(tmp_path: Path):
    (tmp_path / "ubproject.toml").write_text("")
    src = tmp_path / "a"
    src.mkdir()
    assert compile_db.find_compile_db(src, project_root=tmp_path) is None


def test_find_compile_db_stops_at_git_root(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    db = tmp_path / "compile_commands.json"
    db.write_text("[]")
    nested = tmp_path / "x" / "y"
    nested.mkdir(parents=True)
    assert compile_db.find_compile_db(nested) == db


def test_filter_args_strips_compiler_and_output():
    argv = [
        "clang++",
        "-std=c++17",
        "-c",
        "-o",
        "out.o",
        "-DVARIANT_A=1",
        "-I/inc",
        "-MMD",
        "-MF",
        "dep.d",
        "src/a.cpp",
    ]
    out = compile_db.filter_args(argv, "src/a.cpp")
    assert out == ["-std=c++17", "-DVARIANT_A=1", "-I/inc"]


def test_load_flags_map_command_and_arguments_forms(tmp_path: Path):
    a = tmp_path / "a.cpp"
    a.write_text("")
    b = tmp_path / "b.cpp"
    b.write_text("")
    db = tmp_path / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(tmp_path),
                    "arguments": ["clang++", "-DA=1", "-c", str(a)],
                    "file": str(a),
                },
                {
                    "directory": str(tmp_path),
                    "command": "clang++ -DB=2 -c b.cpp",
                    "file": "b.cpp",
                },
            ]
        )
    )

    flags = compile_db.load_flags_map(db)
    working = f"-working-directory={tmp_path.resolve()}"
    assert flags[a.resolve()] == [working, "-DA=1"]
    assert flags[b.resolve()] == [working, "-DB=2"]


def test_load_flags_map_relative_input_path_stripped(tmp_path: Path):
    """Regression: entry whose arguments reference input by relative subdir path must be stripped.

    When directory = tmp_path, file = "src/a.cpp", and arguments contains "src/a.cpp",
    the old code passed abs_file to filter_args. The input_names set only includes
    the basename "a.cpp" and the absolute path — NOT the relative "src/a.cpp" — so
    the relative path leaked as a spurious positional argument.
    """
    src = tmp_path / "src"
    src.mkdir()
    a = src / "a.cpp"
    a.write_text("")
    db = tmp_path / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(tmp_path),
                    "file": "src/a.cpp",
                    "arguments": ["clang++", "-DA=1", "-c", "src/a.cpp"],
                }
            ]
        )
    )

    flags = compile_db.load_flags_map(db)
    assert flags[a.resolve()] == [f"-working-directory={tmp_path.resolve()}", "-DA=1"]


def test_load_flags_map_starts_every_entry_with_its_working_directory(
    tmp_path: Path,
) -> None:
    """Each entry's arguments start with ``-working-directory=<its directory>``, so a
    relative ``-I`` (or ``-iquote``, ``-isystem``, ``-include``, ``-imacros``) resolves
    against the entry's directory, as the build resolves it, and not against the
    directory the analysis happens to run in. The flag is first, and the entry's own
    arguments follow unchanged."""
    build = tmp_path / "build"
    other = tmp_path / "other"
    db = tmp_path / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(build),
                    "file": "../a.cpp",
                    "arguments": ["clang++", "-I../include", "-c", "../a.cpp"],
                },
                {
                    "directory": str(other),
                    "file": "b.cpp",
                    "command": "clang++ -iquote q -DB=1 -c b.cpp",
                },
            ]
        )
    )

    flags = compile_db.load_flags_map(db)

    assert flags[(tmp_path / "a.cpp").resolve()] == [
        f"-working-directory={build.resolve()}",
        "-I../include",
    ]
    assert flags[(other / "b.cpp").resolve()] == [
        f"-working-directory={other.resolve()}",
        "-iquote",
        "q",
        "-DB=1",
    ]


@pytest.mark.parametrize("directory", [".", "build", "build/../build"])
def test_load_flags_map_relative_directory_is_taken_against_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, directory: str
) -> None:
    """A relative ``directory`` is taken against the database file's own directory,
    never against the process' working directory: the analysis runs elsewhere here,
    and both the entry's file and its working directory still land beside the
    database."""
    project = tmp_path / "project"
    (project / "build").mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    db = project / "compile_commands.json"
    db.write_text(
        json.dumps(
            [{"directory": directory, "file": "a.cpp", "arguments": ["cc", "a.cpp"]}]
        )
    )

    flags = compile_db.load_flags_map(db)

    expected_dir = (project / directory).resolve()
    assert flags == {
        expected_dir / "a.cpp": [f"-working-directory={expected_dir}"],
    }


def test_working_directory_reads_the_flag_else_the_process_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The working directory of an argument list is its ``-working-directory=``;
    without one it is the process' working directory, where libclang takes a
    relative path."""
    assert compile_db.working_directory(
        ["-DA", f"-working-directory={tmp_path}", "-I."]
    ) == Path(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert compile_db.working_directory(["-DA"]) == Path.cwd()
    # an entry's own -working-directory follows the one load_flags_map puts first,
    # and libclang takes the last
    assert compile_db.working_directory(
        ["-working-directory=/first", "-DA", "-working-directory=/own"]
    ) == Path("/own")


def test_defines_to_args(tmp_path: Path):
    out = compile_db.defines_to_args(
        Path("a.cpp"),
        PreprocessorConfig(defines=["VARIANT_A", "X=2"], includes=[tmp_path / "inc"]),
    )
    assert "-DVARIANT_A" in out
    assert "-DX=2" in out
    assert f"-I{(tmp_path / 'inc')}" in out
    assert "-std=c++17" in out


def test_filter_args_strips_compiler_launcher_prefix():
    """A launcher prefix (ccache/sccache/distcc) precedes the real compiler.

    Both leading non-flag tokens must be dropped; leaving the compiler in makes
    libclang treat it as a second input and return a NULL translation unit.
    """
    argv = ["ccache", "/usr/bin/g++", "-DA=1", "-c", "a.cpp"]
    assert compile_db.filter_args(argv, "a.cpp") == ["-DA=1"]


def test_filter_args_keeps_separate_form_value_matching_input_basename():
    """The value of a separate-form flag (-include/-isystem/-I/...) must be kept
    even when it shares the input's basename; only the positional input is
    stripped."""
    argv = ["clang++", "-DA=1", "-include", "/compat/foo.cpp", "-c", "foo.cpp"]
    assert compile_db.filter_args(argv, "foo.cpp") == [
        "-DA=1",
        "-include",
        "/compat/foo.cpp",
    ]


def test_filter_args_drops_an_options_terminator_and_the_inputs_after_it():
    """``--`` ends the options (CMake and some generators write ``-c -- <file>``):
    it and every argument after it are inputs, and are left out. Passed on, the
    arguments libclang adds after the entry's own would be read as inputs too (no
    preprocessing record, so the markers of every arm), and a second input makes a
    second compiler job, which libclang refuses."""
    argv = ["clang++", "-DX=1", "-c", "--", "src/a.cpp", "other.cpp", "-DY=1"]
    assert compile_db.filter_args(argv, "src/a.cpp") == ["-DX=1"]


def test_filter_args_double_dash_as_the_last_argument():
    """A trailing ``--`` ends nothing that follows, and is left out all the same."""
    argv = ["clang++", "-DX=1", "-c", "a.cpp", "--"]
    assert compile_db.filter_args(argv, "a.cpp") == ["-DX=1"]


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        pytest.param(
            ["clang++", "-DX", "--", "a.cpp", "--", "b.cpp"], ["-DX"], id="two-ends"
        ),
        pytest.param(
            ["clang++", "-Xlinker", "--", "-DX", "--", "a.cpp", "-DY"],
            ["-DX"],
            id="a-value-then-an-end",
        ),
        pytest.param(
            ["clang++", "-DX", "--", "-Xlinker", "--", "-DY"],
            ["-DX"],
            id="an-end-then-a-value",
        ),
    ],
)
def test_filter_args_two_double_dashes(argv: list[str], expected: list[str]):
    """The first ``--`` that is not an option's value ends the options; one that is
    an option's value ends nothing, and after the end nothing is an option."""
    assert compile_db.filter_args(argv, "a.cpp") == expected


#: clang 18's options that take the argument after them as their value for another
#: tool or for one architecture (``clang --help-hidden``), plus the joined-target forms.
PASS_THROUGH_OPTIONS = [
    "-Xanalyzer",
    "-Xarch_device",
    "-Xarch_host",
    "-Xarch_x86_64",
    "-Xassembler",
    "-Xclang",
    "-Xcuda-fatbinary",
    "-Xcuda-ptxas",
    "-Xlinker",
    "-Xoffload-linker",
    "-Xoffload-linker-nvptx64",
    "-Xopenmp-target",
    "-Xopenmp-target=nvptx64",
    "-Xpreprocessor",
    "-mllvm",
    "-z",
]


@pytest.mark.parametrize("option", PASS_THROUGH_OPTIONS)
def test_filter_args_double_dash_handed_to_another_tool_ends_nothing(option: str):
    """``-Xlinker --`` hands the ``--`` to the linker: the driver reads the arguments
    after it as options. libclang, though, takes the first ``--`` of its arguments
    for the end of the options whatever precedes it, so the option is left out with
    its ``--``, and the ``-DFEATURE`` after it is kept. That loses nothing a working
    entry has: a real compile rejects a ``--`` handed to the compiler or the driver
    (``-Xclang``, ``-Xpreprocessor``, ``-Xarch_host``), and the other tools have no
    say in preprocessing."""
    argv = ["clang++", "-std=c++17", option, "--", "-DFEATURE", "-c", "a.cpp"]
    assert compile_db.filter_args(argv, "a.cpp") == ["-std=c++17", "-DFEATURE"]


#: The ``-Xarch_<arch>`` and ``-Xopenmp-target`` options, whose value the driver reads as
#: one of its own.
XARCH_OPTIONS = [
    o
    for o in PASS_THROUGH_OPTIONS
    if o.startswith("-Xarch_") or o.startswith("-Xopenmp-target")
]


#: The options that hand their value to the compiler, behind which only what changes
#: what the parse reads is kept (``test_preproc_compile_command_filter.py``).
CARRIERS = ["-Xclang", "-Xpreprocessor"]


@pytest.mark.parametrize(
    "option",
    [o for o in PASS_THROUGH_OPTIONS if o not in XARCH_OPTIONS and o not in CARRIERS],
)
def test_filter_args_keeps_another_tools_argument_verbatim(option: str):
    """Any other value of such an option is kept with it, verbatim: it is not read
    as one of the driver's own options (``-c``, ``-o``) or as the input. (Not
    ``-Xarch_<arch>``, whose value is the driver's own option: see
    :func:`test_filter_args_reads_an_xarch_value_as_a_bare_option`; nor ``-Xclang``
    and ``-Xpreprocessor``, behind which an ``-o`` is left out.)"""
    argv = ["clang++", option, "-o", option, "a.cpp", "-DX", "-c", "a.cpp"]
    assert compile_db.filter_args(argv, "a.cpp") == [
        option,
        "-o",
        option,
        "a.cpp",
        "-DX",
    ]


@pytest.mark.parametrize("option", XARCH_OPTIONS)
@pytest.mark.parametrize(
    ("values", "kept"),
    [
        pytest.param(["-MD"], False, id="MD"),
        pytest.param(["-MMD"], False, id="MMD"),
        pytest.param(["-MP"], False, id="MP"),
        pytest.param(["-c"], False, id="c"),
        pytest.param(["-MFdep.d"], False, id="MF-joined"),
        pytest.param(["-o"], False, id="o"),
        pytest.param(["-MF"], False, id="MF"),
        pytest.param(["-M"], False, id="M"),
        pytest.param(["-MJ"], False, id="MJ"),
        pytest.param(["-Wp,-MD,dep.d"], False, id="Wp-MD"),
        pytest.param(["a.cpp"], False, id="input"),
        pytest.param(["-DFOO"], True, id="define"),
        pytest.param(["-nostdinc"], True, id="nostdinc"),
    ],
)
def test_filter_args_reads_an_xarch_value_as_a_bare_option(
    option: str, values: list[str], kept: bool
):
    """``-Xarch_host`` (and ``-Xarch_<arch>`` for the architecture a Mach-O target
    compiles, and ``-Xopenmp-target``) hands its value to the driver itself, which reads it as one of its own
    options: so the value goes through the rules a bare option does. One that would
    be left out (an output, a dependency file, ``-c``, the input) is left out with
    its ``-Xarch_*``, and one that would be kept stays with it. Passed on,
    ``-Xarch_host -MD`` makes the parse write a dependency file
    (:func:`test_an_xarch_dependency_file_option_writes_no_file`)."""
    argv = ["clang++", "-DX", option, *values, "-DY", "-c", "a.cpp"]
    middle = [option, *values] if kept else []
    assert compile_db.filter_args(argv, "a.cpp") == ["-DX", *middle, "-DY"]


@pytest.mark.parametrize("last", ["-Xlinker", "-mllvm", "-I", "-D", "-include", "-x"])
def test_filter_args_leaves_out_an_option_missing_its_value(last):
    """An entry that ends with an option still waiting for its value leaves it out: a
    compile refuses it ("argument to '-Xlinker' is missing"), and passed on it would
    take the source libclang appends for its value."""
    assert compile_db.filter_args(["clang++", "-DX", last], "a.cpp") == ["-DX"]


@pytest.mark.parametrize(
    "option", ["-include", "-isystem", "-iquote", "-idirafter", "-isysroot", "-x", "-I"]
)
def test_filter_args_joins_a_double_dash_value_to_its_option(option: str):
    """A ``--`` that is the value of ``-I`` (likewise ``-include``, ``-isystem``, ...)
    ends nothing, and is passed on joined to its option (``-I--``), which the driver
    reads the same, so that libclang does not take it for the end of the options."""
    argv = ["clang++", option, "--", "-DFEATURE", "-c", "a.cpp"]
    assert compile_db.filter_args(argv, "a.cpp") == [f"{option}--", "-DFEATURE"]


@pytest.mark.parametrize("option", ["-o", "-MF", "-MT", "-MQ"])
def test_filter_args_drops_a_double_dash_value_with_its_dropped_option(option: str):
    """``-o --`` names an output: it is left out with its value, as before, and the
    arguments after it are still options."""
    argv = ["clang++", option, "--", "-DFEATURE", "-c", "a.cpp"]
    assert compile_db.filter_args(argv, "a.cpp") == ["-DFEATURE"]


def test_filter_args_openmp_target_joined_and_separate_forms():
    """``-Xopenmp-target=<triple> <arg>`` takes the ``--`` after the triple as its
    value; ``-Xopenmp-target <arg>`` takes the triple, and the ``--`` after it ends
    the options (clang 18: "no such file or directory: '-DFEATURE'")."""
    joined = ["clang++", "-Xopenmp-target=nvptx64", "--", "-DFEATURE", "a.cpp"]
    assert compile_db.filter_args(joined, "a.cpp") == ["-DFEATURE"]
    separate = ["clang++", "-Xopenmp-target", "nvptx64", "--", "-DFEATURE", "a.cpp"]
    assert compile_db.filter_args(separate, "a.cpp") == [
        "-Xopenmp-target",
        "nvptx64",
    ]


def test_load_flags_map_entry_with_options_terminator(tmp_path: Path):
    """The ``command`` form of an entry that ends its options with ``--`` gives its
    file the options before it, and nothing after."""
    db = tmp_path / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(tmp_path),
                    "file": "a.cpp",
                    "command": "clang++ -DX=1 -c -- a.cpp",
                }
            ]
        )
    )
    flags = compile_db.load_flags_map(db)
    assert flags[(tmp_path / "a.cpp").resolve()] == [
        f"{compile_db.WORKING_DIRECTORY_FLAG}{tmp_path.resolve()}",
        "-DX=1",
    ]


def _extract_ids(root: Path, arguments: list[str], files: dict[str, str]) -> set[str]:
    """The one-line need ids the libclang engine extracts from ``root/case.cpp``
    under one ``compile_commands.json`` entry with ``arguments``, run in ``root``;
    ``files`` are written under ``root`` first, ``case.cpp`` among them."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    db = root / "compile_commands.json"
    db.write_text(
        json.dumps(
            [{"directory": str(root), "file": "case.cpp", "arguments": arguments}]
        )
    )
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / "case.cpp"],
            src_dir=root,
            get_oneline_needs=True,
            get_need_id_refs=False,
            preprocessor=PreprocessorConfig(compile_commands=db),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return {need.need["id"] for need in analyse.oneline_needs}


def test_an_entry_with_a_joined_value_and_an_options_terminator_is_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Through libclang: ``-I --`` reaches the parse as ``-I--``, so the header in the
    directory named ``--`` is found and the arm its macro selects is active; and the
    ``other.cpp`` after the entry's ``--`` is left out, or it would be a second input
    and libclang would load no unit at all. Each of the two, passed on as the entry
    has it, leaves the parse without a unit."""
    monkeypatch.chdir(tmp_path)
    source = (
        '#include "feature.h"\n'
        "// @always, IMPL_ALWAYS, impl\n"
        "#ifdef FEATURE\n// @on, IMPL_ON, impl\n"
        "#else\n// @off, IMPL_OFF, impl\n#endif\n"
    )
    files = {
        "case.cpp": source,
        "other.cpp": "int other;\n",
        "--/feature.h": "#define FEATURE 1\n",
    }
    arguments = [
        "clang++",
        "-std=c++17",
        "-I",
        "--",
        "-c",
        "--",
        "case.cpp",
        "other.cpp",
    ]

    assert _extract_ids(tmp_path, arguments, files) == {"IMPL_ALWAYS", "IMPL_ON"}


def test_an_xarch_dependency_file_option_writes_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """``-Xarch_host -MD`` is the driver's own ``-MD``: passed on, the parse writes
    ``case.d`` into the process' working directory. It is left out like a bare
    ``-MD``, so the parse writes nothing."""
    project = tmp_path / "project"
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    arguments = ["clang++", "-std=c++17", "-Xarch_host", "-MD", "-c", "case.cpp"]

    ids = _extract_ids(project, arguments, {"case.cpp": "// @a, IMPL_A, impl\n"})

    assert ids == {"IMPL_A"}
    assert sorted(tmp_path.rglob("*.d")) == []


@pytest.mark.parametrize(
    "values",
    [
        # -Wp,<values> whose first non-empty value is -MD or -MMD: clang 18 skips the
        # empty values, reads it as a dependency-file request, to the next value when
        # exactly one more non-empty value follows, else to <stem>.d, and discards
        # every value after it (a -D is not applied)
        pytest.param(["-Wp,-MD,dep.d"], id="Wp-MD-file"),
        pytest.param(["-Wp,-MMD,dep.d"], id="Wp-MMD-file"),
        pytest.param(["-Wp,-MD,dep.d,-DX=1"], id="Wp-MD-file-define"),
        pytest.param(["-Wp,-MMD,a.d,b.d"], id="Wp-MMD-three-values"),
        pytest.param(["-Wp,-MD"], id="Wp-MD-alone"),
        pytest.param(["-Wp,-MMD"], id="Wp-MMD-alone"),
        pytest.param(["-Wp,-MD,"], id="Wp-MD-empty-value"),
        # clang skips the empty values of a -Wp, list: the first non-empty one decides
        pytest.param(["-Wp,,-MD,dep.d"], id="Wp-empty-MD-file"),
        pytest.param(["-Wp,,-MMD"], id="Wp-empty-MMD"),
        pytest.param(["-Wp,,,-MD"], id="Wp-two-empty-MD"),
        # a compilation-database fragment, separate and joined
        pytest.param(["-MJ", "cdb.json"], id="MJ"),
        pytest.param(["-MJcdb.json"], id="MJ-joined"),
        # the dependency rule on standard output, or a dependency file
        pytest.param(["-M"], id="M"),
        pytest.param(["-MM"], id="MM"),
        pytest.param(["--dependencies"], id="dependencies"),
        pytest.param(["--user-dependencies"], id="user-dependencies"),
        pytest.param(["--write-dependencies"], id="write-dependencies"),
        pytest.param(["--write-user-dependencies"], id="write-user-dependencies"),
        # the dependency family's modifiers, left out with it as -MG and -MP are
        pytest.param(
            ["--print-missing-file-dependencies"], id="print-missing-file-dependencies"
        ),
        pytest.param(["-MV"], id="MV"),
        # a -Wp, with any value that does not change what is read is left out whole:
        # these write nothing themselves, and were kept until every value was judged
        pytest.param(["-Wp,-MP"], id="Wp-MP"),
        pytest.param(["-Wp,-MT,t"], id="Wp-MT"),
        pytest.param(["-Wp,-MF,dep.d"], id="Wp-MF"),
    ],
)
def test_filter_args_leaves_out_an_option_that_writes_or_prints(values: list[str]):
    """An option with which the parse would write a file the compile command names
    (a dependency file, a compilation-database fragment) or print the dependency
    rule on the process' standard output is left out with its value, as ``-MD``,
    ``-MF dep.d`` and ``-o out.o`` are: an analysis only reads. So are the dependency
    family's modifiers (``-MV``, ``--print-missing-file-dependencies``), which write
    and print nothing themselves."""
    argv = ["gcc", "-DA", *values, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", "-DB"]


@pytest.mark.parametrize(
    "value",
    [
        # what decides an #if arm: applied by the parse
        pytest.param("-Wp,-DX=1", id="define"),
        pytest.param("-Wp,-DX=1,-DY=1", id="two-defines"),
        pytest.param("-Wp,-UX", id="undefine"),
        pytest.param("-Wp,-I,dir", id="include-dir"),
        pytest.param("-Wp,-include,h.h,-Idir,-std=c11", id="include-joined-std"),
        # empty values are skipped: the first non-empty one is a define, or there is none
        pytest.param("-Wp,,-DX=1", id="empty-then-define"),
    ],
)
def test_filter_args_keeps_another_wp_argument_verbatim(value: str):
    """A ``-Wp,`` argument each non-empty value of which changes what the parse reads
    (a ``-D``, ``-U``, ``-I``, ``-include``, ``-std=``...) is kept as the entry has it:
    it can decide an ``#if``."""
    argv = ["gcc", "-DA", value, "-DB", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA", value, "-DB"]


def test_filter_args_trailing_mj_without_a_value():
    """``-MJ`` as an entry's last argument is left out, as a trailing ``-o`` is, and
    does not raise; passed on, the parse would take the engine's next argument for
    its file name."""
    argv = ["gcc", "-DA", "-c", "a.c", "-MJ"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA"]


def test_filter_args_dependency_target_and_file_options_as_before():
    """``-MT``, ``-MQ`` and ``-MF``, separate or joined, are still left out with their
    values."""
    argv = ["gcc", "-MD", "-MF", "dep.d", "-MT", "t", "-MQ", "q", "-MFx.d", "-MTy"]
    argv += ["-DA", "-c", "a.c"]
    assert compile_db.filter_args(argv, "a.c") == ["-DA"]


_ARMS = "#ifdef X\n// @on, IMPL_ON, impl\n#else\n// @off, IMPL_OFF, impl\n#endif\n"


@pytest.mark.parametrize(
    "values",
    [
        pytest.param(["-Wp,-MD,.case.o.d"], id="Wp-MD-file"),
        pytest.param(["-Wp,-MMD,.case.o.d"], id="Wp-MMD-file"),
        pytest.param(["-Wp,-MD,dep.d,-DX=1"], id="Wp-MD-file-define"),
        pytest.param(["-Wp,-MD"], id="Wp-MD-alone"),
        pytest.param(["-Wp,,-MD,dep.d"], id="Wp-empty-MD-file"),
        pytest.param(["-MJ", "case.o.json"], id="MJ"),
        pytest.param(["-MJcase.o.json"], id="MJ-joined"),
        pytest.param(["--write-dependencies"], id="write-dependencies"),
        pytest.param(["--write-user-dependencies"], id="write-user-dependencies"),
        pytest.param(["-M"], id="M"),
        pytest.param(["-MM"], id="MM"),
        pytest.param(["--dependencies"], id="dependencies"),
        pytest.param(["--user-dependencies"], id="user-dependencies"),
    ],
)
def test_an_option_that_writes_or_prints_writes_and_prints_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    values: list[str],
):
    """Through libclang, from a working directory that is not the entry's: passed on,
    each of these makes the parse write a file where its relative name resolves from
    the process' working directory (``-working-directory`` does not move it; an
    absolute name is written where it points) or print the dependency rule on file
    descriptor 1. Left out, nothing is written or printed, and the file's markers
    are extracted as before: for ``-Wp,-MD,dep.d,-DX=1`` too, whose ``-DX=1`` the
    parse discarded when it was passed on (the ``X``-off arm either way)."""
    project = tmp_path.resolve() / "project"
    cwd = tmp_path.resolve() / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    arguments = ["clang++", "-std=c++17", *values, "-c", "-o", "case.o", "case.cpp"]
    source = "// @a, IMPL_A, impl\n" + _ARMS

    ids = _extract_ids(project, arguments, {"case.cpp": source})

    assert ids == {"IMPL_A", "IMPL_OFF"}
    assert list(cwd.iterdir()) == []
    assert sorted(p.name for p in project.iterdir()) == [
        "case.cpp",
        "compile_commands.json",
    ]
    assert capfd.readouterr().out == ""


def test_a_kept_wp_define_decides_an_arm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """``-Wp,-DX=1`` is kept and applied by the parse: its ``X`` selects the arm."""
    monkeypatch.chdir(tmp_path)
    arguments = ["clang++", "-std=c++17", "-Wp,-DX=1", "-c", "case.cpp"]

    ids = _extract_ids(tmp_path.resolve(), arguments, {"case.cpp": _ARMS})

    assert ids == {"IMPL_ON"}


def test_defines_to_args_pins_cpp_for_gnu_cpp_dialect():
    """A GNU C++ dialect (gnu++17/gnu++20) is a C++ standard; pairing it with
    ``-x c`` makes clang reject it and return a NULL TU. It must resolve to C++."""
    assert compile_db.defines_to_args(
        Path("a.h"), PreprocessorConfig(std="gnu++17")
    ) == [
        "-x",
        "c++",
        "-std=gnu++17",
    ]
    # A GNU C dialect stays C.
    assert compile_db.defines_to_args(Path("a.h"), PreprocessorConfig(std="gnu11")) == [
        "-x",
        "c",
        "-std=gnu11",
    ]


def test_malformed_compile_commands_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A present-but-malformed compile_commands.json must not crash or skip every
    file: the resolver warns and falls back to the global defines."""
    db = tmp_path / "compile_commands.json"
    db.write_text("{ this is not valid json")
    src = tmp_path / "case.cpp"
    src.write_text("// @X, IMPL_X, impl, [REQ]\n")
    cfg = SourceAnalyseConfig(
        src_files=[src],
        src_dir=tmp_path,
        get_oneline_needs=True,
        preprocessor=PreprocessorConfig(defines=["FALLBACK=1"], compile_commands=db),
    )
    analyse = SourceAnalyse(cfg)

    rec = _RecordingLogger()
    monkeypatch.setattr(analyse_module, "logger", rec)

    args = analyse._resolve_preproc_args(src)

    assert args is not None, "malformed DB should fall back, not skip the file"
    assert "-DFALLBACK=1" in args, "should fall back to the global defines"
    assert rec.warnings, "expected a warning about the malformed compile_commands.json"


def test_missing_explicit_compile_commands_warns_and_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """An explicit compile_commands path that is not a readable file must warn
    and fall back to the global defines (not silently, not skip every file)."""
    missing = tmp_path / "does_not_exist.json"
    src = tmp_path / "case.cpp"
    src.write_text("// @X, IMPL_X, impl, [REQ]\n")
    cfg = SourceAnalyseConfig(
        src_files=[src],
        src_dir=tmp_path,
        get_oneline_needs=True,
        preprocessor=PreprocessorConfig(
            defines=["FALLBACK=1"], compile_commands=missing
        ),
    )
    analyse = SourceAnalyse(cfg)

    rec = _RecordingLogger()
    monkeypatch.setattr(analyse_module, "logger", rec)

    args = analyse._resolve_preproc_args(src)

    assert args is not None, "missing DB path should fall back, not skip the file"
    assert "-DFALLBACK=1" in args, "should fall back to the global defines"
    assert rec.warnings, "expected a warning about the missing compile_commands path"


def test_is_translation_unit_source():
    # Compiled translation-unit sources (skipped when build-excluded).
    assert compile_db.is_translation_unit_source(Path("a.c"))
    assert compile_db.is_translation_unit_source(Path("a.cpp"))
    assert compile_db.is_translation_unit_source(Path("a.cc"))
    assert compile_db.is_translation_unit_source(Path("a.cxx"))
    assert compile_db.is_translation_unit_source(Path("A.CPP"))  # case-insensitive
    # Header-like files (parsed standalone when absent from the DB).
    assert not compile_db.is_translation_unit_source(Path("a.h"))
    assert not compile_db.is_translation_unit_source(Path("a.hpp"))
    assert not compile_db.is_translation_unit_source(Path("a.hxx"))
    assert not compile_db.is_translation_unit_source(Path("a.hh"))
    assert not compile_db.is_translation_unit_source(Path("a.ci"))
    assert not compile_db.is_translation_unit_source(Path("a.ihl"))


# THE SHARED SPLIT TABLE: a compilation database's ``command`` string and the arguments
# it splits into. ubCode's reader (``shlex_split`` in its ``compile_db.rs``) carries the
# same rows, row for row: one splitter, one rule (#2692). A backslash escapes a quote, a
# backslash or a whitespace character and is kept before any other character (a Windows
# path separator); quotes group; inside single quotes everything is literal; a word made
# only of empty quotes is no argument; a trailing backslash escapes nothing and is
# dropped; an unclosed quote runs to the end of the string.
SHARED_SPLIT_TABLE = [
    pytest.param(
        r"C:\gnu\bin\arm-none-eabi-gcc.exe -IC:\inc -c f.c",
        [r"C:\gnu\bin\arm-none-eabi-gcc.exe", r"-IC:\inc", "-c", "f.c"],
        id="windows_compiler_path",
    ),
    pytest.param(
        r'"C:\Program Files\gnu\bin\arm-none-eabi-gcc.exe" -I"C:\My Inc" -c f.c',
        [
            r"C:\Program Files\gnu\bin\arm-none-eabi-gcc.exe",
            r"-IC:\My Inc",
            "-c",
            "f.c",
        ],
        id="quoted_path_with_spaces",
    ),
    pytest.param(
        r"gcc -DNAME=\"x\" -c f.c",
        ["gcc", '-DNAME="x"', "-c", "f.c"],
        id="escaped_double_quotes",
    ),
    pytest.param(
        r'gcc "-DMSG=\"a b\"" -c f.c',
        ["gcc", '-DMSG="a b"', "-c", "f.c"],
        id="escaped_quotes_inside_quotes",
    ),
    pytest.param(
        r"gcc -DP=a\\b -IC:\\inc -c f.c",
        ["gcc", r"-DP=a\b", r"-IC:\inc", "-c", "f.c"],
        id="double_backslash",
    ),
    pytest.param(
        "gcc -c f.c\\",
        ["gcc", "-c", "f.c"],
        id="trailing_backslash",
    ),
    pytest.param(
        r"gcc '-DX=a b' -DP='a\b' '-DQ=\"' -c f.c",
        ["gcc", "-DX=a b", r"-DP=a\b", r"-DQ=\"", "-c", "f.c"],
        id="single_quotes",
    ),
    pytest.param(
        "gcc -DE=\"\" -DF='' '' \"\" -c f.c",
        ["gcc", "-DE=", "-DF=", "-c", "f.c"],
        id="empty_quotes",
    ),
    pytest.param(
        'gcc "-DX=1 -c f.c',
        ["gcc", "-DX=1 -c f.c"],
        id="unclosed_quote",
    ),
    pytest.param(
        "gcc -DX=a\u00a0b -DY=c\u3000d -DZ=e\u2003f -DV=g\vh -DF=i\fj -c f.c",
        [
            "gcc",
            "-DX=a\u00a0b",
            "-DY=c\u3000d",
            "-DZ=e\u2003f",
            "-DV=g\vh",
            "-DF=i\fj",
            "-c",
            "f.c",
        ],
        id="only_ascii_whitespace_splits",
    ),
    pytest.param(
        "gcc -IC:\\My\u00a0Docs\\inc -c f.c",
        ["gcc", "-IC:\\My\u00a0Docs\\inc", "-c", "f.c"],
        id="a_path_holding_a_no_break_space",
    ),
    pytest.param(
        "clang++ -DB=2 -c b.cpp",
        ["clang++", "-DB=2", "-c", "b.cpp"],
        id="posix_plain",
    ),
    pytest.param(
        "gcc  -I'inc dir'\t-DMSG=\"hello world\"\n-c a.c ",
        ["gcc", "-Iinc dir", "-DMSG=hello world", "-c", "a.c"],
        id="posix_quotes_and_whitespace",
    ),
    pytest.param(
        r'gcc -Ipath\ with\ space -DQ="a\"b" -DR=a\'b -c a.c',
        ["gcc", "-Ipath with space", '-DQ=a"b', "-DR=a'b", "-c", "a.c"],
        id="posix_escapes",
    ),
    pytest.param(
        "/opt/gcc-arm/bin/arm-none-eabi-gcc -mcpu=cortex-m4 -I../inc -c ../src/a.c",
        [
            "/opt/gcc-arm/bin/arm-none-eabi-gcc",
            "-mcpu=cortex-m4",
            "-I../inc",
            "-c",
            "../src/a.c",
        ],
        id="posix_compiler_path",
    ),
]


@pytest.mark.parametrize(("command", "argv"), SHARED_SPLIT_TABLE)
def test_split_command(command: str, argv: list[str]) -> None:
    """Every row of the shared split table (#2692): a ``command`` written on Windows
    keeps its backslashes, and POSIX input splits as POSIX ``shlex`` splits it."""
    assert compile_db.split_command(command) == argv


@pytest.mark.parametrize(
    "command",
    [
        "clang++ -DB=2 -c b.cpp",
        "clang++ -iquote q -DB=1 -c b.cpp",
        "clang++ -DX=1 -c -- a.cpp",
        "gcc -c b.c",
        "gcc  -I'inc dir'\t-DMSG=\"hello world\"\n-c a.c ",
        r'gcc -Ipath\ with\ space -DQ="a\"b" -DR=a\'b -c a.c',
        "/opt/gcc-arm/bin/arm-none-eabi-gcc -mcpu=cortex-m4 -I../inc -c ../src/a.c",
        r"gcc -DP=a\\b -c f.c",
        r"gcc '-DX=a b' -DP='a\b' -c f.c",
    ],
)
def test_split_command_posix_input_is_split_as_before(command: str) -> None:
    """POSIX input without an empty argument or a lone backslash splits exactly as
    POSIX ``shlex`` split it before the splitter changed: the command strings of the
    suite's own databases among them."""
    import shlex

    assert compile_db.split_command(command) == shlex.split(command)


def test_windows_command_names_its_compiler(tmp_path: Path) -> None:
    """A ``command``-form entry written on Windows: its compiler's backslashed path is
    read for the target its name carries, and its ``-I`` value keeps its backslashes
    (POSIX ``shlex`` read ``C:gnubinarm-none-eabi-gcc.exe``, no target)."""
    (tmp_path / "f.c").write_text("")
    db = tmp_path / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(tmp_path),
                    "command": r"C:\gnu\bin\arm-none-eabi-gcc.exe -IC:\inc -c f.c",
                    "file": "f.c",
                }
            ]
        )
    )
    [(_path, entry)] = compile_db.load_entries(db)
    assert entry.compiler_target == "arm-none-eabi"
    assert entry.args[1:] == [r"-IC:\inc"]


def test_the_loader_keeps_whether_the_words_as_written_refuse_a_derivation(
    tmp_path: Path,
) -> None:
    """The refusal of a derived sysroot reads the entry's words AS THE DATABASE WRITES
    THEM (GCC saw those words), not the arguments the compile-command filter keeps: that
    drops an ``@file`` word, which GCC expands, and long options it does not know; and
    the words before the compiler word, which only a known launcher may be. The loader
    keeps the verdict, one boolean, rather than the words."""
    (tmp_path / "f.c").write_text("")
    db = tmp_path / "compile_commands.json"
    words = [
        ["arm-none-eabi-gcc", "@nano.rsp", "-c", "f.c"],
        "arm-none-eabi-gcc -c f.c @more.rsp",
        ["arm-none-eabi-gcc", "--spec", "nano.specs", "-c", "f.c"],
        ["arm-none-eabi-gcc", "-iprefix", "p/", "-Wp,-iwithprefix,inc", "-c", "f.c"],
        "arm-none-eabi-gcc -iprefix p/ --include-with-prefix inc -c f.c",
        ["arm-none-eabi-gcc", "-isystem", "-B", "-c", "f.c"],
        ["arm-none-eabi-gcc", "-D", "@x.rsp", "-c", "f.c"],
        ["env", "CPATH=pico/include", "arm-none-eabi-gcc", "-c", "f.c"],
        "ccache arm-none-eabi-gcc -c f.c",
        ["arm-none-eabi-gcc", "-c", "f.c"],
    ]
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(tmp_path),
                    ("command" if isinstance(w, str) else "arguments"): w,
                    "file": "f.c",
                }
                for w in words
            ]
        )
    )
    entries = [entry for _path, entry in compile_db.load_entries(db)]
    assert "@nano.rsp" not in entries[0].args
    assert [entry.derivation_refused for entry in entries] == [
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        False,
        False,
    ]


@pytest.mark.parametrize(
    ("command", "now", "posix"),
    [
        pytest.param(r'gcc "a\ b"', ["gcc", "a b"], ["gcc", r"a\ b"], id="dq_bs_space"),
        pytest.param(
            r'''gcc "a\'b"''', ["gcc", "a'b"], ["gcc", r"a\'b"], id="dq_bs_quote"
        ),
        pytest.param(
            "gcc '' \"\" -c", ["gcc", "-c"], ["gcc", "", "", "-c"], id="empty"
        ),
        pytest.param(r"gcc a\b", ["gcc", r"a\b"], ["gcc", "ab"], id="bs_kept"),
        pytest.param("gcc a\\", ["gcc", "a"], None, id="trailing_bs"),
        pytest.param('gcc "a b', ["gcc", "a b"], None, id="unclosed"),
    ],
)
def test_where_a_posix_command_splits_differently(
    command: str, now: list[str], posix: list[str] | None
) -> None:
    """Every way the splitter departs from POSIX ``shlex`` on input a POSIX shell could
    have written, as the changelog states them: a backslash inside double quotes before
    a space or a single quote escapes it, a backslash before any other character is kept,
    a word of empty quotes is no argument, and a trailing backslash or an unclosed quote
    is read rather than an error (``None``: ``shlex`` raises)."""
    import shlex

    assert compile_db.split_command(command) == now
    if posix is None:
        with pytest.raises(ValueError):
            shlex.split(command)
    else:
        assert shlex.split(command) == posix
