"""A clang configuration file (``--config=<path>``) named by a compile command is read in
its place, as clang 18 reads it, and its options go through the compile-command filter.

The grammar tests hold ``config_file`` to clang 18.1.1's ``tokenizeConfigFile`` and
``ExpansionContext`` (measured with clang 18 where the source left a doubt). The oracle
tests hold the expansion to libclang itself: for each sample file, what the engine
extracts with the ``--config=<file>`` passed on to libclang as it is equals what it
extracts with the file read here and filtered.
"""

import json
import os
import sys
import threading
from pathlib import Path

import pytest

# the libclang engine is optional, and its package imports it
pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.preproc import compile_db, config_file
from sphinx_codelinks.analyse.preproc.config_file import ConfigFileError
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig


@pytest.mark.parametrize(
    ("text", "words"),
    [
        pytest.param("-DX -DY\n", ["-DX", "-DY"], id="words"),
        pytest.param("-DX", ["-DX"], id="no-final-newline"),
        pytest.param("# -DX\n  # -DY\n-DZ\n", ["-DZ"], id="comment-lines"),
        pytest.param("-DX # -DY\n", ["-DX", "#", "-DY"], id="hash-inside-a-line"),
        pytest.param("-DX \\\n -DY\n", ["-DX", "-DY"], id="continued-line"),
        pytest.param("-DX \\\r\n -DY\r\n", ["-DX", "-DY"], id="continued-crlf"),
        pytest.param("-DX\\\n# -DY\n", ["-DX#", "-DY"], id="continued-into-a-hash"),
        pytest.param('-D"Y=1 2"\n', ["-DY=1 2"], id="double-quotes"),
        pytest.param("-D'Z=3'\n", ["-DZ=3"], id="single-quotes"),
        pytest.param("-DX=a\\\\b\n", ["-DX=a\\b"], id="escaped-backslash"),
        pytest.param("-DX=a\\ b\n", ["-DX=a b"], id="escaped-space"),
        pytest.param('"" -DX\n', ["-DX"], id="empty-quotes"),
        pytest.param('-D"X\n', ["-DX"], id="unterminated-quote"),
        pytest.param("-DX\\", ["-DX\\"], id="trailing-backslash"),
    ],
)
def test_a_configuration_file_is_split_into_words_as_clang_splits_it(text, words):
    """``tokenizeConfigFile`` and ``TokenizeGNUCommandLine`` of clang 18.1.1."""
    assert config_file.tokenize(text) == words


@pytest.mark.parametrize(
    ("word", "expanded"),
    [
        ("-I<CFGDIR>/inc", "-I/c/inc"),
        ("<CFGDIR>", "/c"),
        ("-Wl,<CFGDIR>/a,<CFGDIR>/b", "-Wl,/c/a,/c/b"),
        ("-DX", "-DX"),
    ],
)
def test_cfgdir_is_the_directory_of_the_file(word, expanded):
    """``<CFGDIR>`` is replaced as clang's ``ExpandBasePaths`` replaces it."""
    if os.name == "nt":
        pytest.skip("POSIX paths")
    assert config_file._expand_cfgdir(word, "/c") == expanded


def _write(path: Path, data: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data)
    return path


def test_nested_files_are_read_relative_to_the_file_naming_them(tmp_path: Path):
    """A nested ``@`` file and a nested ``--config=<path>`` in a configuration file
    are read in place, a relative name against the directory of the file it is in;
    ``<CFGDIR>`` is the directory of the file it is in."""
    _write(tmp_path / "a.cfg", "-DA @sub/b.rsp --config=sub/c.cfg -DE\n")
    _write(tmp_path / "sub" / "b.rsp", "-DB @d.rsp -I<CFGDIR>\n")
    _write(tmp_path / "sub" / "d.rsp", "-DD\n")
    _write(tmp_path / "sub" / "c.cfg", "-DC\n")
    sub = str(tmp_path / "sub")
    assert config_file.read_config_file("./a.cfg", tmp_path) == [
        "-DA",
        "-DB",
        "-DD",
        f"-I{sub}",
        "-DC",
        "-DE",
    ]


@pytest.mark.parametrize(
    ("files", "why"),
    [
        pytest.param({}, "cannot open", id="missing"),
        pytest.param({"a.cfg": "@missing.rsp\n"}, "cannot open", id="missing-nested"),
        # clang 18 appends an absolute nested --config= to the file's directory, and
        # then does not find it (measured)
        pytest.param(
            {"a.cfg": "--config={ROOT}/abs/b.cfg\n", "abs/b.cfg": "-DB\n"},
            "cannot open",
            id="nested-absolute-config",
        ),
        # a bare name is searched for in clang's own folders, which a parse has not
        pytest.param({"a.cfg": "--config=b.cfg\n"}, "names the", id="nested-bare-name"),
        pytest.param({"a.cfg": "@a.cfg\n"}, "recursive", id="recursive"),
        pytest.param(
            # the documented bound, 1 MiB, written out: one byte over it
            {"a.cfg": "-DX " * (1024 * 1024 // 4) + " "},
            "over",
            id="too-large",
        ),
    ],
)
def test_a_configuration_file_clang_would_not_read_is_left_out(
    tmp_path: Path, files: dict, why: str
):
    """A file clang refuses (the compile fails), and one over the bounds."""
    for name, data in files.items():
        if isinstance(data, str):
            data = data.replace("{ROOT}", tmp_path.as_posix())
        _write(tmp_path / name, data)
    with pytest.raises(ConfigFileError, match=why):
        config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path)


def test_a_file_at_the_documented_size_is_read(tmp_path: Path):
    """A file of exactly 1 MiB is read (the bound is the documented one)."""
    _write(tmp_path / "a.cfg", "#" * (1024 * 1024 - 5) + "\n-DX")
    assert config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path) == ["-DX"]


def test_the_words_of_an_entry_are_bounded(tmp_path: Path):
    """No more than ``MAX_WORDS`` (100 000) words, ``@`` words included, are read for
    one entry: a file of 100 001 words is not read."""
    _write(tmp_path / "a.cfg", "-DX\n" * 100_001)
    with pytest.raises(ConfigFileError, match="words"):
        config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path)
    _write(tmp_path / "b.cfg", "-DX\n" * 100_000)
    assert len(config_file.read_config_file(str(tmp_path / "b.cfg"), tmp_path)) == (
        100_000
    )


def test_the_files_of_an_entry_are_bounded_and_fan_out_returns(tmp_path: Path):
    """Every file read counts toward one budget per entry, a nested one each time it is
    read: a file naming the next 30 times, six deep (30 ** 6 reads), is left out at
    once rather than expanded."""
    for level in range(6):
        _write(tmp_path / f"f{level}.rsp", f"@f{level + 1}.rsp\n" * 30)
    _write(tmp_path / "f6.rsp", "")
    _write(tmp_path / "a.cfg", "@f0.rsp\n")
    raised: list[BaseException] = []

    def read() -> None:
        try:
            config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path)
        except BaseException as error:  # asserted below
            raised.append(error)

    # in a thread, so a reader that fans out fails the test rather than hanging it
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(timeout=10)
    assert not reader.is_alive(), "the fan of files was expanded, not bounded"
    assert len(raised) == 1
    assert isinstance(raised[0], ConfigFileError)
    assert "files" in str(raised[0])


def test_the_budget_is_shared_by_the_files_of_an_entry(tmp_path: Path):
    """Two configuration files of one entry share one budget (``filter_args`` passes
    one ``Budget`` to each)."""
    _write(tmp_path / "a.cfg", "-DX\n")
    budget = config_file.Budget()
    for _ in range(config_file.MAX_FILES):
        config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path, budget)
    with pytest.raises(ConfigFileError, match="files"):
        config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path, budget)


def test_a_file_that_is_not_utf_8_is_read_with_its_bytes(tmp_path: Path):
    """An undecodable byte is kept as it is (``surrogateescape``), so the file's other
    options survive, and goes back to libclang as that byte."""
    _write(tmp_path / "a.cfg", b"-DX\n# caf\xe9\n-DY=\xe9\n")
    words = config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path)
    assert words == ["-DX", "-DY=\udce9"]
    assert words[1].encode("utf-8", "surrogateescape") == b"-DY=\xe9"


def test_nested_files_are_bounded_in_depth(tmp_path: Path):
    """No more than ``MAX_DEPTH`` nested ``@`` files are read."""
    depth = config_file.MAX_DEPTH + 2
    _write(tmp_path / "a.cfg", "@f0.rsp\n")
    for level in range(depth):
        _write(tmp_path / f"f{level}.rsp", f"@f{level + 1}.rsp\n")
    _write(tmp_path / f"f{depth}.rsp", "-DX\n")
    with pytest.raises(ConfigFileError, match="nested"):
        config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX pipes and devices")
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("kind", ["fifo", "stdin", "directory"])
def test_a_configuration_file_that_is_not_a_regular_file_is_left_out(
    tmp_path: Path, nested: bool, kind: str
):
    """A pipe (on which clang would wait), standard input and a directory are not
    read, named or nested; the test returns, so nothing waited."""
    target = tmp_path / "special"
    if kind == "fifo":
        os.mkfifo(target)
    elif kind == "directory":
        target.mkdir()
    else:
        target = Path("/dev/stdin")
    name = str(target)
    if nested:
        _write(tmp_path / "a.cfg", f"@{target}\n")
        name = str(tmp_path / "a.cfg")
    with pytest.raises(ConfigFileError):
        config_file.read_config_file(name, tmp_path)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"\xef\xbb\xbf-DX\n", id="utf-8-mark"),
        pytest.param("-DX\n".encode("utf-16"), id="utf-16-mark"),
        pytest.param(b"\xfe\xff" + "-DX\n".encode("utf-16-be"), id="utf-16-be-mark"),
    ],
)
def test_a_byte_order_mark_is_read_as_clang_reads_it(tmp_path: Path, data: bytes):
    """A UTF-8 mark is skipped; a UTF-16 file is decoded."""
    _write(tmp_path / "a.cfg", data)
    assert config_file.read_config_file(str(tmp_path / "a.cfg"), tmp_path) == ["-DX"]


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        # read where the command line names it by a path, joined or separate
        (["--config=cfg/a.cfg"], ["-DA", "-DB"]),
        (["--config", "cfg/a.cfg"], ["-DA", "-DB"]),
        # the configuration file's options first, as clang puts them
        (["-DC", "--config=cfg/a.cfg"], ["-DA", "-DB", "-DC"]),
        # a name without a directory: clang searches its own folders; left out
        (["--config=a.cfg", "-DC"], ["-DC"]),
        (["--config", "a.cfg", "-DC"], ["-DC"]),
        # a file clang would not read: left out
        (["--config=cfg/missing.cfg", "-DC"], ["-DC"]),
        # the value of a pass-through option is not read
        (["-Xlinker", "--config=cfg/a.cfg"], ["-Xlinker", "--config=cfg/a.cfg"]),
        # nor behind /clang: (clang-cl does not read it there, measured)
        (["/clang:--config=cfg/a.cfg"], []),
    ],
)
def test_the_filter_reads_a_configuration_file_in_its_place(
    tmp_path: Path, argv: list[str], expected: list[str]
):
    """The arguments the filter passes on for an entry naming a configuration file."""
    _write(tmp_path / "cfg" / "a.cfg", "-DA -MD -MF dep.d\n-DB --driver-mode=cl\n")
    got = compile_db.filter_args(["clang", *argv, "-c", "a.c"], "a.c", tmp_path)
    assert got == expected


def test_a_configuration_file_is_filtered_as_a_command_line_of_its_own(tmp_path: Path):
    """Each file's options are filtered on their own (clang parses each on its own):
    a carrier at the end of a file takes no value from the command line, and
    ``-working-directory`` and ``--driver-mode`` are read from the command line only."""
    _write(
        tmp_path / "a.cfg",
        "-working-directory /etc -working-directory=/etc -DA -Xclang\n",
    )
    got = compile_db.filter_args(
        ["clang", "--config=./a.cfg", "-Xclang", "-DB", "-c", "a.c"], "a.c", tmp_path
    )
    assert got == ["-DA", "-Xclang", "-DB"]


@pytest.mark.parametrize("last", ["-mllvm", "-I", "-Xarch_host", "-D", "-Xlinker"])
def test_a_files_last_option_waiting_for_its_value_is_left_out(
    tmp_path: Path, last: str
):
    """clang parses a configuration file on its own, so an option at its end still
    waiting for its value takes nothing from the command line (clang refuses the
    file): it is left out, and the command line's first word stays its own."""
    _write(tmp_path / "a.cfg", f"-DA {last}\n")
    _write(tmp_path / "b.cfg", "-M\n")
    got = compile_db.filter_args(
        ["clang", "--config=./a.cfg", "-Xlinker", "-M", "-c", "a.c"], "a.c", tmp_path
    )
    assert got == ["-DA", "-Xlinker", "-M"]
    got = compile_db.filter_args(
        ["clang", "--config=./a.cfg", "--config=./b.cfg", "-c", "a.c"], "a.c", tmp_path
    )
    assert got == ["-DA"]


# The oracle: libclang reading the file itself, and the expansion.

_SOURCE = """\
// @a, IMPL_A, impl
#if defined(__thumb__)
// @arm, IMPL_ARM, impl
#else
// @host, IMPL_HOST, impl
#endif
#ifdef BOARD_X
// @board, IMPL_BOARD, impl
#endif
#ifdef X
// @x, IMPL_X, impl
#endif
#ifdef Y
// @y, IMPL_Y, impl
#endif
#if defined(Z) && Z == 2
// @z, IMPL_Z2, impl
#endif
#if __has_include(<board.h>)
#include <board.h>
#endif
#ifdef BOARD_HEADER
// @header, IMPL_HEADER, impl
#endif
#ifdef PRE
// @pre, IMPL_PRE, impl
#endif
"""

_SAMPLES = [
    # an embedded toolchain's configuration file (the Arm toolchains' documented use)
    pytest.param(
        {
            "tc/armv7em.cfg": "--target=thumbv7em-none-eabi\n-mcpu=cortex-m4\n"
            "-DBOARD_X\n-nostdlibinc\n-isystem <CFGDIR>/inc\n",
            "tc/inc/board.h": "#define BOARD_HEADER 1\n",
        },
        ["--config=tc/armv7em.cfg"],
        ["IMPL_A", "IMPL_ARM", "IMPL_BOARD", "IMPL_HEADER"],
        id="embedded-toolchain",
    ),
    # the order: the file first, the command line after it
    # (each also tells the file's options last, and the file left out, apart)
    pytest.param(
        {"a.cfg": "-DX=1 -DY\n"},
        ["--config=./a.cfg", "-UX"],
        ["IMPL_A", "IMPL_HOST", "IMPL_Y"],
        id="file-then-U",
    ),
    pytest.param(
        {"a.cfg": "-UX -DZ=2\n"},
        ["-DX", "--config=./a.cfg"],
        ["IMPL_A", "IMPL_HOST", "IMPL_X", "IMPL_Z2"],
        id="D-then-file-U",
    ),
    pytest.param(
        {"a.cfg": "-DX\n", "b.cfg": "-UX -DY\n"},
        ["--config=./b.cfg", "--config=./a.cfg"],
        ["IMPL_A", "IMPL_HOST", "IMPL_X", "IMPL_Y"],
        id="two-files-in-order",
    ),
    # the grammar
    pytest.param(
        {
            "a.cfg": "# a comment\n-DX \\\n  -D'Z=2'\n@sub/more.rsp\n",
            "sub/more.rsp": "-include <CFGDIR>/pre.h\n",
            "sub/pre.h": "#define PRE 1\n",
        },
        ["--config=./a.cfg"],
        ["IMPL_A", "IMPL_HOST", "IMPL_PRE", "IMPL_X", "IMPL_Z2"],
        id="grammar",
    ),
    # the seams clang reads as one stream: an @ file's last word takes the file's next
    pytest.param(
        {"a.cfg": "@sub/b.rsp X\n", "sub/b.rsp": "-D\n"},
        ["--config=./a.cfg"],
        ["IMPL_A", "IMPL_HOST", "IMPL_X"],
        id="at-file-seam",
    ),
    pytest.param(
        {"a.cfg": "--config=sub/n.cfg X\n", "sub/n.cfg": "-D\n"},
        ["--config=./a.cfg"],
        ["IMPL_A", "IMPL_HOST", "IMPL_X"],
        id="nested-config-seam",
    ),
    # a file that is not UTF-8: a Latin-1 comment line
    pytest.param(
        {"a.cfg": b"-DX\n# caf\xe9 cr\xe8me\n"},
        ["--config=./a.cfg"],
        ["IMPL_A", "IMPL_HOST", "IMPL_X"],
        id="cfg-binary",
    ),
    pytest.param(
        {"a.cfg": b"\xef\xbb\xbf-DY\n"},
        ["--config=./a.cfg"],
        ["IMPL_A", "IMPL_HOST", "IMPL_Y"],
        id="utf-8-mark",
    ),
]


def _extracted(project: Path, options: list[str]) -> list[str]:
    (project / "case.c").write_text(_SOURCE)
    database = project / "compile_commands.json"
    arguments = ["clang", *options, "-c", "case.c"]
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
    return sorted(need.need["id"] for need in analyse.oneline_needs)


@pytest.mark.parametrize(("files", "options", "expected"), _SAMPLES)
def test_a_configuration_file_is_read_as_libclang_reads_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    files: dict,
    options: list[str],
    expected: list[str],
):
    """The oracle: what the engine extracts with the file read here and filtered equals
    what it extracts with the ``--config=<file>`` passed to libclang as it is (the
    file's options are first in either case)."""
    project = tmp_path.resolve()
    for name, data in files.items():
        _write(project / name, data)
    expanded = _extracted(project, options)

    real = compile_db.filter_args

    def unfiltered(argv, input_file, directory=None):
        named = [
            f"--config={project / arg.removeprefix('--config=')}"
            for arg in argv
            if arg.startswith("--config=")
        ]
        rest = [arg for arg in argv if not arg.startswith("--config=")]
        return [*named, *real(rest, input_file, directory)]

    monkeypatch.setattr(compile_db, "filter_args", unfiltered)
    assert expanded == expected
    assert _extracted(project, options) == expected
