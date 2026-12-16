"""The ``--specs`` files a derived sysroot reads (``analyse/preproc/specs.py`` and
``analyse/preproc/toolchain.py``): an entry whose spec files ship with the toolchain and
are proven not to change which headers are read, or to change them only in
``nano.specs``' one measured way, derives the sysroot as any other entry does.

The two SHARED tables are data files both tools read row for row:
``tests/data/preproc/spec_files_table.json`` (a spec file's text -> accepted? and the
directories it adds, as written) and ``tests/data/preproc/spec_words_table.json`` (an
entry's words -> derived? and the directories added, against the toolchain the table
holds). The file texts of the two real toolchains are copied into the first; no test
runs a real GCC (the ground truth is a probe outside the repository, whose results the
rows' notes quote).

Paths: an expected directory is spelled the way the product spells it, the derived
sysroot (``str`` of a ``Path``: ``\\`` on Windows) joined by plain string concatenation
with the ``/``-written rest of an ``=`` directory, as GCC joins them. Every file is
written as bytes, so that a Windows checkout does not turn ``\\n`` into ``\\r\\n``.
"""

from __future__ import annotations

import errno
import json
import os
import pickle
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors

pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse import analyse as analyse_module
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.preproc import toolchain
from sphinx_codelinks.analyse.preproc.sysroot import SysrootSource, give
from sphinx_codelinks.analyse.preproc.target import Decision, TargetSource, again
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig
from sphinx_codelinks.source_discover.config import CommentType

from .test_need_id_refs import _build, _json, _project

DATA = Path(__file__).parent / "data" / "preproc"
FILES_TABLE = json.loads((DATA / "spec_files_table.json").read_text(encoding="utf-8"))
WORDS_TABLE = json.loads((DATA / "spec_words_table.json").read_text(encoding="utf-8"))
COMPILER = "toolchain/bin/arm-none-eabi-gcc"
TRIPLE = "arm-none-eabi"
UNIX = pytest.mark.skipif(
    sys.platform == "win32", reason="an absolute DIR starts with `/` (A1.2)"
)


def _specs() -> Any:
    """The module under test, imported when a test runs (so that each test, not the
    collection, fails where it does not exist)."""
    from sphinx_codelinks.analyse.preproc import specs

    return specs


def _write(root: Path, files: dict[str, str | bytes]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())


def _joined(sysroot: str, written: str) -> str:
    """A written DIR as the product resolves it: ``=`` -> the sysroot + the rest."""
    return sysroot + written[1:] if written.startswith("=") else written


# --- THE SHARED SPEC FILES TABLE ----------------------------------------------------------


@pytest.mark.parametrize(
    "row", [pytest.param(r, id=r["id"]) for r in FILES_TABLE["rows"]]
)
def test_the_shared_spec_files_table(row: dict[str, Any]) -> None:
    """P3 (the grammar), P4 (what a file may touch), P5 (the one header-changing form)
    and AMENDMENT 1: the file's text alone decides, row for row with ubCode."""
    verdict = _specs().classify(row["text"])
    assert (verdict.accepted, list(verdict.adds)) == (row["accepted"], row["adds"])


def test_the_shared_spec_files_table_holds_the_26_shipped_files() -> None:
    """The 13 files of each of the two real toolchains are rows, nano.specs the only
    one that adds a directory."""
    shipped = [r for r in FILES_TABLE["rows"] if r["rule"] == "shipped"]
    assert len(shipped) == 26
    assert all(r["accepted"] for r in shipped)
    assert {r["id"] for r in shipped if r["adds"]} == {"armgnu_nano", "debian_nano"}


# --- THE SHARED SPEC WORDS TABLE ----------------------------------------------------------


def _toolchain_root(root: Path) -> str:
    _write(root, WORDS_TABLE["toolchain"])
    return str(root / "toolchain" / TRIPLE)


def _derive_words(
    root: Path, words: list[str], chains: Any = None
) -> tuple[str, tuple[str, ...]] | None:
    """The whole decision for an entry ``COMPILER *words`` run in ``root``: its words
    as the database writes them, then the toolchain and its spec files."""
    argv = [COMPILER, *words]
    chains = chains or toolchain.Toolchains(lambda _triple: True)
    return chains.derivation_for(
        COMPILER,
        root,
        TRIPLE,
        refused=toolchain.refuses(argv, 0),
        specs=toolchain.spec_words(argv, 0),
    )


@pytest.mark.parametrize(
    "row", [pytest.param(r, id=r["id"]) for r in WORDS_TABLE["rows"]]
)
def test_the_shared_spec_words_table(tmp_path: Path, row: dict[str, Any]) -> None:
    """P1 (the spellings), P2 (where the file is), P6 (two adding files) and A2.1 (the
    word before an adding spec word), against the table's toolchain."""
    root = tmp_path.resolve()
    sysroot = _toolchain_root(root)
    derived = _derive_words(root, row["words"])
    assert (derived is not None) is row["derives"]
    if derived is not None:
        assert derived == (sysroot, tuple(_joined(sysroot, a) for a in row["adds"]))


def test_the_word_rule_alone_no_longer_refuses_a_spec_word() -> None:
    """``--specs=NAME`` and ``-specs=NAME`` leave the word rule: their files decide."""
    assert not toolchain.selects_other_headers(["--specs=nano.specs"])
    assert not toolchain.selects_other_headers(["-specs=nano.specs"])
    assert toolchain.selects_other_headers(["--specs", "nano.specs"])
    assert toolchain.selects_other_headers(["-Wp,-specs=nano.specs"])


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        pytest.param(
            [COMPILER, "--specs=a.specs"], (("a.specs", True),), id="compiler"
        ),
        pytest.param(
            ["ccache", COMPILER, "-c", "-specs=b.specs"],
            (("b.specs", True),),
            id="launcher_then_flag",
        ),
        pytest.param(
            [COMPILER, "-Xlinker", "--specs=a.specs", "--specs=b.specs"],
            (("a.specs", False), ("b.specs", True)),
            id="value_position",
        ),
        pytest.param([COMPILER, "--specs", "a.specs"], (), id="two_words"),
    ],
)
def test_spec_words_keep_each_name_and_its_neighbour(
    argv: list[str], expected: tuple[tuple[str, bool], ...]
) -> None:
    """Each spec word after the compiler, its NAME and whether the word directly before
    it may precede an adding spec word (A2.1)."""
    index = argv.index(COMPILER)
    assert toolchain.spec_words(argv, index) == expected


# --- P2: where the file is ----------------------------------------------------------------

NOSYS = next(r["text"] for r in FILES_TABLE["rows"] if r["id"] == "armgnu_nosys")
NANO = next(r["text"] for r in FILES_TABLE["rows"] if r["id"] == "armgnu_nano")
NANO_DEBIAN = next(r["text"] for r in FILES_TABLE["rows"] if r["id"] == "debian_nano")
P5_ABSOLUTE = (
    "%rename cpp_unique_options x_cuo\n\n*cpp_unique_options:\n"
    "-isystem {dir} %(x_cuo)\n"
)


def _plain_toolchain(root: Path, layout: str = "tarball") -> tuple[str, str]:
    """A toolchain with ``include/stdio.h`` and newlib-nano's directory; the compiler
    word (relative to ``root``) and the derived sysroot."""
    sysroot = root / "toolchain" / (TRIPLE if layout == "tarball" else f"lib/{TRIPLE}")
    _write(
        root,
        {
            COMPILER: "",
            f"{sysroot.relative_to(root).as_posix()}/include/stdio.h": "",
            f"{sysroot.relative_to(root).as_posix()}/include/newlib-nano/newlib.h": "",
        },
    )
    return COMPILER, str(sysroot)


def _derive(root: Path, *names: str) -> tuple[str, tuple[str, ...]] | None:
    return _derive_words(root, [f"--specs={name}" for name in names])


@pytest.mark.parametrize(
    "where",
    ["arm-none-eabi/lib", "arm-none-eabi/newlib", "lib/gcc/arm-none-eabi/13.2.1"],
)
def test_the_file_is_found_in_each_of_the_three_places(
    tmp_path: Path, where: str
) -> None:
    """P2: ``D/lib/NAME``, ``D/newlib/NAME``, ``TOP/lib/gcc/P/<version>/NAME``."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    _write(root, {f"toolchain/{where}/nano.specs": NANO})
    assert _derive(root, "nano.specs") == (
        sysroot,
        (sysroot + "/include/newlib-nano",),
    )


def test_a_file_only_in_the_working_directory_is_not_read(tmp_path: Path) -> None:
    """P2: GCC's working-directory fallback (M1) is not followed."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {"nosys.specs": NOSYS})
    assert _derive(root, "nosys.specs") is None


def test_identical_copies_are_one_file(tmp_path: Path) -> None:
    """P2: found more than once, all byte-identical (Debian's ``lib -> newlib``)."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    _write(
        root,
        {
            "toolchain/arm-none-eabi/lib/nosys.specs": NOSYS,
            "toolchain/arm-none-eabi/newlib/nosys.specs": NOSYS,
            "toolchain/lib/gcc/arm-none-eabi/13.2.1/nosys.specs": NOSYS,
        },
    )
    assert _derive(root, "nosys.specs") == (sysroot, ())


def test_copies_that_differ_are_not_accepted(tmp_path: Path) -> None:
    """P2: copies whose bytes differ (a CR is enough) are not accepted."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(
        root,
        {
            "toolchain/arm-none-eabi/lib/nosys.specs": NOSYS,
            "toolchain/lib/gcc/arm-none-eabi/13.2.1/nosys.specs": NOSYS.replace(
                "\n", "\r\n"
            ),
        },
    )
    assert _derive(root, "nosys.specs") is None


@pytest.mark.parametrize(
    ("content", "accepted"),
    [
        pytest.param(b"#" * (64 * 1024 - 1) + b"\n", True, id="64_kib"),
        pytest.param(b"#" * (64 * 1024) + b"\n", False, id="over_64_kib"),
        pytest.param(b"# \xff\n", False, id="not_utf8"),
    ],
)
def test_the_size_and_the_encoding(
    tmp_path: Path, content: bytes, accepted: bool
) -> None:
    """P2: a file over 64 KiB, or whose bytes are not UTF-8, is not accepted."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    _write(root, {"toolchain/arm-none-eabi/lib/x.specs": content})
    assert _derive(root, "x.specs") == ((sysroot, ()) if accepted else None)


def test_a_file_over_64_kib_is_never_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2, P8: a file whose size is over 64 KiB is refused before it is read."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {f"toolchain/{TRIPLE}/lib/x.specs": b"#" * (64 * 1024) + b"\n"})
    specs = _specs()
    reads: list[str] = []
    real = specs._read
    monkeypatch.setattr(specs, "_read", lambda path: reads.append(path) or real(path))
    assert _derive(root, "x.specs") is None
    assert reads == []


def test_a_file_that_grew_after_its_stat_is_not_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2: a file over 64 KiB when read is refused, though its ``stat`` said less (it
    grew in between)."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {f"toolchain/{TRIPLE}/lib/x.specs": b"#" * (64 * 1024) + b"\n"})
    specs = _specs()
    real = specs._stat

    def small(path: str) -> os.stat_result:
        status = real(path)
        if not os.fspath(path).endswith("x.specs"):
            return status
        fields = list(status)
        fields[6] = 10  # st_size
        return os.stat_result(fields)

    monkeypatch.setattr(specs, "_stat", small)
    assert _derive(root, "x.specs") is None


def test_a_directory_is_not_a_spec_file(tmp_path: Path) -> None:
    """P2: a non-regular file is not accepted."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    (root / "toolchain" / TRIPLE / "lib" / "nosys.specs").mkdir(parents=True)
    assert _derive(root, "nosys.specs") is None


@pytest.mark.skipif(
    sys.platform == "win32" or not Path("/dev/null").exists(),
    reason="a link to a character device",
)
def test_a_link_to_a_device_is_not_a_spec_file(tmp_path: Path) -> None:
    """P2: a spec file that is a link to a character device (``/dev/null``, which
    reads as an empty, accepted text) is not a regular file: not accepted."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    lib = root / "toolchain" / TRIPLE / "lib"
    lib.mkdir(parents=True)
    (lib / "null.specs").symlink_to("/dev/null")
    assert _derive(root, "null.specs") is None


def test_a_version_entry_that_is_a_file_is_no_place(tmp_path: Path) -> None:
    """P2: an entry of ``lib/gcc/P`` that is not a directory holds no spec file, and
    the others are still looked in."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    _write(
        root,
        {
            "toolchain/lib/gcc/arm-none-eabi/README": "",
            "toolchain/lib/gcc/arm-none-eabi/13.2.1/nosys.specs": NOSYS,
        },
    )
    assert _derive(root, "nosys.specs") == (sysroot, ())


def _failing(
    monkeypatch: pytest.MonkeyPatch,
    seam: str,
    failing: Callable[[str], bool],
    error: int = errno.EACCES,
) -> None:
    """The specs module's file-system seam ``seam`` raising the ``OSError`` of
    ``error`` for the paths ``failing`` names."""
    specs = _specs()
    real = getattr(specs, seam)

    def raising(path: str) -> Any:
        if failing(os.fspath(path)):
            raise OSError(error, os.strerror(error), os.fspath(path))
        return real(path)

    monkeypatch.setattr(specs, seam, raising)


@pytest.mark.parametrize(
    ("seam", "error"),
    [
        ("_stat", errno.EACCES),
        ("_stat", errno.EIO),
        ("_read", errno.EACCES),
        ("_listdir", errno.EACCES),
    ],
)
def test_every_file_system_failure_is_not_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seam: str, error: int
) -> None:
    """P2: a failure reading the file, stat'ing a place or listing GCC's versions is
    "not accepted" (nothing derived), never an exception; the staleness check that
    reads it again raises nothing either."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {"toolchain/lib/gcc/arm-none-eabi/13.2.1/nosys.specs": NOSYS})
    chains = toolchain.Toolchains(lambda _triple: True)
    assert _derive_words(root, ["--specs=nosys.specs"], chains) is not None
    record = chains.spec_record()
    _failing(monkeypatch, seam, lambda path: "gcc" in path or "specs" in path, error)
    assert _derive(root, "nosys.specs") is None
    assert toolchain.specs_changed(record, {})


def test_an_absent_version_directory_is_no_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2: no ``lib/gcc/P`` at all (ENOENT) is "not there", not a failure."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    _write(root, {"toolchain/arm-none-eabi/lib/nosys.specs": NOSYS})
    assert _derive(root, "nosys.specs") == (sysroot, ())


# --- P5 / A1.3: the added directories ---------------------------------------------------


def test_an_equals_dir_needs_the_tarball_layout(tmp_path: Path) -> None:
    """A1.3: GCC's sysroot is D only in the Arm GNU layout (candidate 1, measured);
    Debian's GCC has none and keeps ``=/...`` literally. So nano.specs' ``=`` form in
    the Debian layout (candidate 2) is not accepted, though the directory exists."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root, "debian")
    _write(root, {f"toolchain/lib/{TRIPLE}/lib/nano.specs": NANO})
    assert Path(sysroot, "include", "newlib-nano").is_dir()
    assert _derive(root, "nano.specs") is None


@UNIX
@pytest.mark.parametrize("layout", ["tarball", "debian"])
def test_an_absolute_dir_is_taken_as_written(tmp_path: Path, layout: str) -> None:
    """P5: a DIR without ``=`` is taken as written, in either layout (Debian's own
    nano.specs names ``/usr/include/newlib/nano``)."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root, layout)
    nano = root / "usr-include-newlib-nano"
    nano.mkdir()
    lib = (
        f"toolchain/{TRIPLE}/lib"
        if layout == "tarball"
        else f"toolchain/lib/{TRIPLE}/newlib"
    )
    _write(root, {f"{lib}/nano.specs": P5_ABSOLUTE.format(dir=nano.as_posix())})
    assert _derive(root, "nano.specs") == (sysroot, (nano.as_posix(),))


def test_debians_own_nano_specs_needs_its_directory(tmp_path: Path) -> None:
    """P5: an added directory that does not exist (Debian's ``/usr/include/newlib/nano``
    on a machine without it) is not accepted."""
    root = tmp_path.resolve()
    _plain_toolchain(root, "debian")
    _write(root, {f"toolchain/lib/{TRIPLE}/newlib/nano.specs": NANO_DEBIAN})
    expected_none = not Path("/usr/include/newlib/nano").is_dir()
    assert (_derive(root, "nano.specs") is None) is expected_none


def test_an_added_directory_that_is_missing_is_not_accepted(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    _write(
        root,
        {
            COMPILER: "",
            f"toolchain/{TRIPLE}/include/stdio.h": "",
            f"toolchain/{TRIPLE}/lib/nano.specs": NANO,
        },
    )
    assert _derive(root, "nano.specs") is None


# --- P7: only where a sysroot is derived ----------------------------------------------


def test_spec_files_are_read_only_where_a_sysroot_is_derived(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P7: no spec file is read for an entry that would not derive without its spec
    words (a refused word, no evidence, a bare compiler name, no C library)."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS})
    specs = _specs()
    reads: list[str] = []
    real = specs._read

    def counting(path: str) -> bytes:
        reads.append(path)
        return real(path)

    monkeypatch.setattr(specs, "_read", counting)
    words = ["-B/x", "--specs=nosys.specs"]
    assert _derive_words(root, words) is None
    no_evidence = toolchain.Toolchains(lambda _triple: False)
    assert _derive_words(root, ["--specs=nosys.specs"], no_evidence) is None
    bare = toolchain.Toolchains(lambda _triple: True).derivation_for(
        "arm-none-eabi-gcc", root, TRIPLE, specs=(("nosys.specs", True),)
    )
    assert bare is None
    assert reads == []
    assert _derive_words(root, ["--specs=nosys.specs"]) is not None
    assert len(reads) == 1


# --- P8: memoised per batch per (toolchain, NAME) -----------------------------------------


def test_a_spec_file_is_read_once_per_toolchain_and_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P8: two compilers of one toolchain, the same NAME on many entries: one read."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(
        root,
        {
            "toolchain/bin/arm-none-eabi-g++": "",
            f"toolchain/{TRIPLE}/lib/nano.specs": NANO,
            f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS,
        },
    )
    specs = _specs()
    reads: list[str] = []
    real = specs._read

    def counting(path: str) -> bytes:
        reads.append(path)
        return real(path)

    monkeypatch.setattr(specs, "_read", counting)
    chains = toolchain.Toolchains(lambda _triple: True)
    for word in [COMPILER, "toolchain/bin/arm-none-eabi-g++"] * 50:
        assert chains.derivation_for(
            word,
            root,
            TRIPLE,
            specs=(("nano.specs", True), ("nosys.specs", True)),
        )
    assert len(reads) == 2


# --- P9: staleness -----------------------------------------------------------------------


def test_the_spec_record_sees_an_edited_file(tmp_path: Path) -> None:
    """P9: a spec file edited between builds gives the new result on the next check."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    spec = root / "toolchain" / TRIPLE / "lib" / "nosys.specs"
    _write(root, {f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS})
    chains = toolchain.Toolchains(lambda _triple: True)
    assert _derive_words(root, ["--specs=nosys.specs"], chains) is not None
    record = chains.spec_record()
    assert not toolchain.specs_changed(record, {})
    spec.write_bytes(b"*cpp:\n-isystem /x %(cpp)\n")
    assert toolchain.specs_changed(record, {})
    spec.write_bytes(NOSYS.encode())
    assert not toolchain.specs_changed(record, {})


SPECS_PROJECT_FILES = {
    "build/compile_commands.json": json.dumps(
        [
            {
                "directory": "../src",
                "file": "refs.cpp",
                "arguments": [
                    "../toolchain/bin/arm-none-eabi-g++",
                    "--specs=nosys.specs",
                    "-c",
                    "refs.cpp",
                ],
            }
        ]
    ),
    "toolchain/bin/arm-none-eabi-g++": "",
    "toolchain/arm-none-eabi/include/stdio.h": "#pragma once\n#define __NEWLIB__ 1\n",
    "toolchain/arm-none-eabi/lib/nosys.specs": NOSYS,
    "src/refs.cpp": (
        "#include <stdio.h>\n"
        "// @need-ids: REQ_001\nvoid implements_a() {}\n"
        "#ifdef __NEWLIB__\n// @newlib, S_NEWLIB, impl\n"
        "#else\n// @other, S_OTHER, impl\n#endif\n"
    ),
}
SPECS_PROJECT_TOML = (
    "\n[codelinks.projects.src.analyse.preprocessor]\n"
    'compile_commands = "../build/compile_commands.json"\n'
)
SPEC_FILE = "toolchain/arm-none-eabi/lib/nosys.specs"


def _traced(app: SphinxTestApp) -> set[str]:
    return {need for need in _json(app)["needs"] if need.startswith("S_")}


def _pickled_ns(app: SphinxTestApp) -> int:
    return Path(app.doctreedir, "environment.pickle").stat().st_mtime_ns


def _no_change(app: SphinxTestApp, pickled_ns: int) -> None:
    assert "0 changed" in strip_colors(app._status.getvalue())
    assert _pickled_ns(app) == pickled_ns


def test_p9_a_spec_file_edited_between_builds(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """P9 through Sphinx: a nosys-like file derives; edited to redefine ``cpp`` the
    entry no longer derives on the next build; edited back it derives again. A build
    with nothing changed reads nothing and does not rewrite the environment."""
    _project(tmp_path, toml_extra=SPECS_PROJECT_TOML, files=SPECS_PROJECT_FILES)
    app = _build(tmp_path, make_app)
    assert _traced(app) == {"S_NEWLIB"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)

    (tmp_path / SPEC_FILE).write_bytes(b"*cpp:\n-isystem /x %(cpp)\n")
    app = _build(tmp_path, make_app, freshenv=False)
    assert _traced(app) == {"S_OTHER"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)

    (tmp_path / SPEC_FILE).write_bytes(NOSYS.encode())
    app = _build(tmp_path, make_app, freshenv=False)
    assert _traced(app) == {"S_NEWLIB"}


def test_an_environment_pickled_at_env_version_18_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """P10: an environment of ``env_version`` 18 read every ``--specs`` entry without a
    derived sysroot: 19 discards it and reads every document again."""
    _project(tmp_path, toml_extra=SPECS_PROJECT_TOML, files=SPECS_PROJECT_FILES)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 19
    env.version["sphinx_codelinks"] = 18
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))
    app = _build(tmp_path, make_app, freshenv=False)
    assert (
        "loading pickled environment... failed: build environment version not current"
        in strip_colors(app._status.getvalue())
    )


# --- P6: placement -----------------------------------------------------------------------

WD = "-working-directory=/w"


def test_give_inserts_the_added_directories_after_the_sysroot() -> None:
    """P6: each added directory is ONE argument ``-isystem<dir>``, right after the
    derived ``--sysroot=``, before every argument of the entry's own; both are part of
    the arguments the parse is keyed on."""
    args, decision = give(
        [WD, "-Iinc", "-isystem", "esys", "-c"],
        Decision(TargetSource.compiler_name, TRIPLE),
        entry=True,
        setting=None,
        host=lambda _t: False,
        sysroot_read=lambda _t: False,
        toolchain=lambda _a, _t: ("/tc/arm-none-eabi", ("/tc/nano", "/tc/two")),
    )
    assert args == [
        WD,
        "--sysroot=/tc/arm-none-eabi",
        "-isystem/tc/nano",
        "-isystem/tc/two",
        "-Iinc",
        "-isystem",
        "esys",
        "-c",
    ]
    assert decision.sysroot.source is SysrootSource.compiler
    assert decision.sysroot.added == ("-isystem/tc/nano", "-isystem/tc/two")


def test_a_parse_made_again_without_the_target_drops_the_added_directories() -> None:
    """Retry (b) drops the derived sysroot and what its spec files added with it."""
    args, decision = give(
        [WD, "--target=arm-none-eabi", "-mcpu=bogus"],
        Decision(TargetSource.compiler_name, TRIPLE),
        entry=True,
        setting=None,
        host=lambda _t: False,
        sysroot_read=lambda _t: False,
        toolchain=lambda _a, _t: ("/tc/arm-none-eabi", ("/tc/nano",)),
    )
    (keep, _kept), (drop, dropped) = again(args, decision)
    assert "-isystem/tc/nano" in keep
    assert "-isystem/tc/nano" not in drop
    assert dropped.sysroot.added == ("-isystem/tc/nano",)


PLACEMENT_SOURCE = (
    "#include <newlib.h>\n"
    "// @Always, IMPL_ALWAYS, impl\n"
    "#if defined(FROM_I)\n// @i, IMPL_I, impl\n"
    "#elif defined(FROM_NANO)\n// @nano, IMPL_NANO, impl\n"
    "#elif defined(FROM_ENTRY_ISYSTEM)\n// @entry isystem, IMPL_ENTRY_ISYSTEM, impl\n"
    "#elif defined(FROM_SYSROOT)\n// @sysroot, IMPL_SYSROOT, impl\n"
    "#else\n// @other, IMPL_OTHER, impl\n#endif\n"
)


def _placement(root: Path, argv: list[str], *, with_i: bool) -> set[str]:
    """``main.c`` (:data:`PLACEMENT_SOURCE`) compiled by ``argv``, read by the libclang
    engine, a competing ``newlib.h`` in each directory."""
    files: dict[str, str | bytes] = {
        "main.c": PLACEMENT_SOURCE,
        COMPILER: "",
        f"toolchain/{TRIPLE}/include/stdio.h": "",
        f"toolchain/{TRIPLE}/include/newlib.h": "#define FROM_SYSROOT 1\n",
        f"toolchain/{TRIPLE}/include/newlib-nano/newlib.h": "#define FROM_NANO 1\n",
        f"toolchain/{TRIPLE}/lib/nano.specs": NANO,
        "esys/newlib.h": "#define FROM_ENTRY_ISYSTEM 1\n",
    }
    if with_i:
        files["inc/newlib.h"] = "#define FROM_I 1\n"
    _write(root, files)
    db = root / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(root),
                    "file": "main.c",
                    "arguments": [*argv, "-c", "main.c"],
                }
            ]
        )
    )
    analyse_module.forget_reported_sysroots()
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / "main.c"],
            src_dir=root,
            comment_type=CommentType.cpp,
            get_oneline_needs=True,
            preprocessor=PreprocessorConfig(compile_commands=db, std="c11"),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return {need.need["id"] for need in analyse.oneline_needs}


@pytest.mark.parametrize(
    ("words", "with_i", "marker"),
    [
        pytest.param(
            ["-Iinc", "-isystem", "esys", "--specs=nano.specs"],
            True,
            "IMPL_I",
            id="i_first",
        ),
        pytest.param(
            ["-isystem", "esys", "--specs=nano.specs"],
            False,
            "IMPL_NANO",
            id="nano_before_the_entrys_isystem",
        ),
        pytest.param(
            ["--specs=nano.specs", "-isystem", "esys"],
            False,
            "IMPL_NANO",
            id="whatever_the_word_order",
        ),
        pytest.param(
            ["-isystem", "esys"],
            False,
            "IMPL_ENTRY_ISYSTEM",
            id="without_specs_the_entrys_isystem",
        ),
        pytest.param([], False, "IMPL_SYSROOT", id="without_either_the_sysroot"),
    ],
)
def test_the_added_directory_is_searched_where_gcc_searches_it(
    tmp_path: Path, words: list[str], with_i: bool, marker: str
) -> None:
    """P6, measured through libclang: GCC (measured, Arm GNU 13.2) searches the entry's
    ``-I`` first, then newlib-nano, then the entry's ``-isystem``, then its own
    directories and the C library's; the parse reads the same ``newlib.h`` each time."""
    root = tmp_path.resolve()
    ids = _placement(root, [COMPILER, *words], with_i=with_i)
    assert ids == {"IMPL_ALWAYS", marker}
