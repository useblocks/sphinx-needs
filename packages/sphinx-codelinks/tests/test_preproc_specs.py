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
from sphinx_codelinks.analyse.preproc import compile_db, toolchain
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


def _toolchain_root(root: Path, layout: str = "tarball") -> str:
    """The table's toolchain written into ``root`` (its Debian-layout one for a row
    whose ``layout`` is ``debian``); the sysroot it derives."""
    if layout == "debian":
        _write(root, WORDS_TABLE["toolchain_debian"])
        return str(root / "toolchain" / "lib" / TRIPLE)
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
        isysroot=toolchain.names_an_isysroot(argv, 0),
    )


@pytest.mark.parametrize(
    "row", [pytest.param(r, id=r["id"]) for r in WORDS_TABLE["rows"]]
)
def test_the_shared_spec_words_table(tmp_path: Path, row: dict[str, Any]) -> None:
    """P1 (the spellings), P2 (where the file is), P6 (two adding files) and A2.1 (the
    word before an adding spec word), A5.1 (``-isysroot``) and A5.2 (one namespace per
    entry), against the table's toolchain of the row's layout."""
    root = tmp_path.resolve()
    sysroot = _toolchain_root(root, row.get("layout", "tarball"))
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


VERSION_DIR = f"toolchain/lib/gcc/{TRIPLE}/13.2.1"
LIBEXEC_DIR = f"toolchain/libexec/gcc/{TRIPLE}/13.2.1"


def _plain_toolchain(
    root: Path, layout: str = "tarball", *, compiler: str = COMPILER
) -> tuple[str, str]:
    """A toolchain with ``include/stdio.h``, newlib-nano's directory and GCC's one
    version directory (in the tarball layout with its ``libexec`` twin, where cc1
    is); the compiler word (relative to ``root``) and the derived sysroot."""
    prefix = Path(compiler).name.removesuffix("-gcc")
    sysroot = root / "toolchain" / (prefix if layout == "tarball" else f"lib/{prefix}")
    _write(
        root,
        {
            compiler: "",
            f"{sysroot.relative_to(root).as_posix()}/include/stdio.h": "",
            f"{sysroot.relative_to(root).as_posix()}/include/newlib-nano/newlib.h": "",
            f"toolchain/lib/gcc/{prefix}/13.2.1/README": "",
            **(
                {f"toolchain/libexec/gcc/{prefix}/13.2.1/README": ""}
                if layout == "tarball"
                else {}
            ),
        },
    )
    return compiler, str(sysroot)


def _derive(root: Path, *names: str) -> tuple[str, tuple[str, ...]] | None:
    return _derive_words(root, [f"--specs={name}" for name in names])


# GCC 13.2's places for --specs=NAME (A3.4, measured by planting one file at a time),
# relative to the toolchain's top: D is the sysroot, P the triple, V the version
PLACES = {
    "tarball": [
        f"lib/gcc/{TRIPLE}/13.2.1",  # TOP/lib/gcc/P/V
        "lib/gcc",  # TOP/lib/gcc
        f"{TRIPLE}/lib/{TRIPLE}/13.2.1",  # D/lib/P/V
        f"{TRIPLE}/lib",  # D/lib
        f"{TRIPLE}/usr/lib/{TRIPLE}/13.2.1",  # D/usr/lib/P/V
        f"{TRIPLE}/usr/lib",  # D/usr/lib
    ],
    "debian": [
        f"lib/gcc/{TRIPLE}/13.2.1",
        "lib/gcc",
        f"lib/{TRIPLE}/lib/{TRIPLE}/13.2.1",
        f"lib/{TRIPLE}/lib",
    ],
}
# places GCC does not look in (measured: it falls back to the working directory)
NOT_PLACES = {
    "tarball": [
        f"{TRIPLE}/newlib",
        TRIPLE,
        "lib",
        f"lib/{TRIPLE}/lib",
        f"lib/gcc/{TRIPLE}",
        f"{TRIPLE}/lib/thumb/v7e-m+fp/hard",
        f"{TRIPLE}/lib/gcc/{TRIPLE}/13.2.1",
    ],
    "debian": [
        f"lib/{TRIPLE}/newlib",
        f"lib/{TRIPLE}",
        f"lib/{TRIPLE}/usr/lib",
        f"lib/{TRIPLE}/usr/lib/{TRIPLE}/13.2.1",
        f"{TRIPLE}/lib",
        f"lib/gcc/{TRIPLE}",
        f"lib/{TRIPLE}/lib/thumb/v7e-m+fp/hard",
    ],
}


@pytest.mark.parametrize(
    ("layout", "where"),
    [
        pytest.param(layout, where, id=f"{layout}-{where}")
        for layout, places in PLACES.items()
        for where in places
    ],
)
def test_the_file_is_found_in_each_of_gccs_places(
    tmp_path: Path, layout: str, where: str
) -> None:
    """A3.4: each place of GCC's own list for the layout, the file there alone."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root, layout)
    _write(root, {f"toolchain/{where}/nosys.specs": NOSYS})
    assert _derive(root, "nosys.specs") == (sysroot, ())


@pytest.mark.parametrize(
    ("layout", "where"),
    [
        pytest.param(layout, where, id=f"{layout}-{where}")
        for layout, places in NOT_PLACES.items()
        for where in places
    ],
)
def test_a_file_where_gcc_does_not_look_is_not_read(
    tmp_path: Path, layout: str, where: str
) -> None:
    """A3.4: a file only in a directory GCC does not search for it (``D/newlib`` by
    that name, a multilib directory, the other layout's ``D/lib``) is not read."""
    root = tmp_path.resolve()
    _plain_toolchain(root, layout)
    _write(root, {f"toolchain/{where}/nosys.specs": NOSYS})
    assert _derive(root, "nosys.specs") is None


@pytest.mark.parametrize(
    ("layout", "where"),
    [
        pytest.param(layout, where, id=f"{layout}-{where}")
        for layout, places in PLACES.items()
        for where in places
    ],
)
def test_a_differing_copy_in_any_place_is_not_accepted(
    tmp_path: Path, layout: str, where: str
) -> None:
    """A3.4: a copy whose bytes differ, in any place of the list, beside one in
    another place: not accepted, whichever of the two GCC would read first."""
    root = tmp_path.resolve()
    _plain_toolchain(root, layout)
    other = next(place for place in PLACES[layout] if place != where)
    _write(
        root,
        {
            f"toolchain/{other}/nosys.specs": NOSYS,
            f"toolchain/{where}/nosys.specs": "# another file\n" + NOSYS,
        },
    )
    assert _derive(root, "nosys.specs") is None


@pytest.mark.parametrize("versions", [[], ["13.2.1", "14.1.0"]], ids=["none", "two"])
def test_gccs_version_directory_must_be_one(
    tmp_path: Path, versions: list[str]
) -> None:
    """A3.4: ``TOP/lib/gcc/P`` holding no version directory, or more than one: the
    version GCC searches is not known, so nothing is accepted."""
    root = tmp_path.resolve()
    _write(
        root,
        {
            COMPILER: "",
            f"toolchain/{TRIPLE}/include/stdio.h": "",
            f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS,
            f"toolchain/lib/gcc/{TRIPLE}/README": "",
            **{f"toolchain/lib/gcc/{TRIPLE}/{v}/README": "" for v in versions},
        },
    )
    assert _derive(root, "nosys.specs") is None
    assert _derive_words(root, []) is not None


@pytest.mark.parametrize(
    "libexec",
    [None, "9.9.9", "file"],
    ids=["no_libexec", "libexec_of_another_version", "libexec_entry_a_file"],
)
def test_the_tarball_version_directory_needs_its_libexec_twin(
    tmp_path: Path, libexec: str | None
) -> None:
    """A4.2: in the Arm GNU layout the one version directory ``V`` counts only when
    ``TOP/libexec/gcc/P/V`` is a directory too (where GCC's own cc1 lives): a lone
    ``lib/gcc/P/V`` beside a GCC of another version is not what it searches
    (measured), so the copy there is not read."""
    root = tmp_path.resolve()
    files: dict[str, str | bytes] = {
        COMPILER: "",
        f"toolchain/{TRIPLE}/include/stdio.h": "",
        f"toolchain/lib/gcc/{TRIPLE}/13.2.1/nosys.specs": NOSYS,
    }
    if libexec == "9.9.9":
        files[f"toolchain/libexec/gcc/{TRIPLE}/9.9.9/cc1"] = ""
    elif libexec == "file":
        files[f"toolchain/libexec/gcc/{TRIPLE}/13.2.1"] = ""
    _write(root, files)
    assert _derive(root, "nosys.specs") is None
    assert _derive_words(root, []) is not None


def test_the_debian_version_directory_needs_no_libexec(tmp_path: Path) -> None:
    """A4.2: Debian's GCC keeps cc1 in ``TOP/lib/gcc/P/V`` itself (measured), so the
    one version directory there is its own or GCC cannot run: no ``libexec``."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root, "debian")
    _write(root, {f"toolchain/lib/{TRIPLE}/lib/nosys.specs": NOSYS})
    assert not (root / "toolchain" / "libexec").exists()
    assert _derive(root, "nosys.specs") == (sysroot, ())


@UNIX
def test_debians_lib_link_reaches_newlib(tmp_path: Path) -> None:
    """A3.4: the Debian package's ``D/lib`` is a link to ``newlib``: a file in
    ``D/newlib`` is read through ``D/lib``, the one name GCC searches."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root, "debian")
    _write(root, {f"toolchain/lib/{TRIPLE}/newlib/nosys.specs": NOSYS})
    (Path(sysroot) / "lib").symlink_to("newlib")
    assert _derive(root, "nosys.specs") == (sysroot, ())


@UNIX
def test_d_lib_is_spelled_as_gcc_spells_it(tmp_path: Path) -> None:
    """A3.4: GCC spells ``D/lib`` also as ``TOP/lib/gcc/P/V/../../../../P/lib``, whose
    ``..`` the system resolves from where ``V`` really is: with ``V`` a link to a
    directory elsewhere, a differing copy at that spelling's end is not accepted."""
    root = tmp_path.resolve()
    _write(
        root,
        {
            COMPILER: "",
            f"toolchain/{TRIPLE}/include/stdio.h": "",
            f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS,
            "elsewhere/a/b/c/13.2.1/README": "",
            f"{LIBEXEC_DIR}/README": "",
            f"elsewhere/{TRIPLE}/lib/nosys.specs": "# another file\n" + NOSYS,
        },
    )
    (root / "toolchain" / "lib" / "gcc" / TRIPLE).mkdir(parents=True)
    (root / "toolchain" / "lib" / "gcc" / TRIPLE / "13.2.1").symlink_to(
        root / "elsewhere" / "a" / "b" / "c" / "13.2.1"
    )
    assert _derive(root, "nosys.specs") is None
    (root / "elsewhere" / TRIPLE / "lib" / "nosys.specs").write_bytes(NOSYS.encode())
    assert _derive(root, "nosys.specs") is not None


@UNIX
def test_a_name_with_a_colon_is_not_read(tmp_path: Path) -> None:
    """A3.6: ``c:nosys.specs`` (on Windows a drive-relative name, outside the
    toolchain) is not a spec file's name, even where such a file exists."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {f"toolchain/{TRIPLE}/lib/c:nosys.specs": NOSYS})
    assert _derive(root, "c:nosys.specs") is None


@pytest.mark.parametrize(
    ("prefix", "reads"),
    [
        ("arm-none-eabi", True),
        ("armeb-none-eabi", True),
        ("arm-zephyr-eabi", True),
        ("arm-none-eabihf", True),
        ("arm-eabi", True),
        ("ARM-none-EABI", True),
        ("riscv64-unknown-elf", False),
        ("riscv32-unknown-elf", False),
        ("powerpc-eabi", False),
        ("xtensa-esp32-elf", False),
        ("aarch64-none-elf", False),
        ("arm-none-elf", False),
        ("arm-linux-gnueabi", False),
        ("thumb-none-eabi", False),
        ("xarm-none-eabi", False),
        ("arm-none-EAB\u0130", False),  # lower-cased: "eabi" and a combining dot
    ],
)
def test_spec_files_are_read_only_for_an_arm_eabi_toolchain(
    prefix: str, reads: bool
) -> None:
    """A3.5: GCC's built-in spec names were measured for arm-none-eabi only: its first
    component starts with ``arm``, its last with ``eabi``."""
    assert _specs().reads_spec_files(prefix) is reads


@pytest.mark.parametrize("name", ["nosys.specs", "nano.specs"])
def test_another_targets_spec_word_derives_nothing(tmp_path: Path, name: str) -> None:
    """A3.5: a riscv toolchain shipping the same files: an entry with a spec word
    derives nothing, as before spec files were read; without one it derives."""
    root = tmp_path.resolve()
    compiler, _sysroot = _plain_toolchain(
        root, compiler="toolchain/bin/riscv64-unknown-elf-gcc"
    )
    _write(
        root,
        {
            "toolchain/riscv64-unknown-elf/lib/nosys.specs": NOSYS,
            "toolchain/riscv64-unknown-elf/lib/nano.specs": NANO,
        },
    )
    chains = toolchain.Toolchains(lambda _triple: True)
    argv = [compiler, f"--specs={name}"]
    assert (
        chains.derivation_for(
            compiler,
            root,
            "riscv64-unknown-elf",
            specs=toolchain.spec_words(argv, 0),
        )
        is None
    )
    assert chains.spec_record() == ()
    assert chains.derivation_for(compiler, root, "riscv64-unknown-elf") is not None


def test_a_file_only_in_the_working_directory_is_not_read(tmp_path: Path) -> None:
    """P2: GCC's working-directory fallback (M1) is not followed."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {"nosys.specs": NOSYS})
    assert _derive(root, "nosys.specs") is None


def test_identical_copies_are_one_file(tmp_path: Path) -> None:
    """A3.4: found in every place of the list, all byte-identical."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    _write(
        root,
        {f"toolchain/{where}/nosys.specs": NOSYS for where in PLACES["tarball"]},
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
    """A3.4: an entry of ``lib/gcc/P`` that is not a directory is no version
    directory: the one directory beside it is GCC's."""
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


@pytest.mark.parametrize("seam", ["_stat", "_read"])
def test_a_failure_on_the_spec_file_alone_is_not_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seam: str
) -> None:
    """P2: GCC's version directory read, a failure on the spec file itself is "not
    accepted", never an exception."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(root, {f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS})
    _failing(monkeypatch, seam, lambda path: path.endswith("nosys.specs"))
    assert _derive(root, "nosys.specs") is None


def test_an_absent_version_directory_is_not_accepted(tmp_path: Path) -> None:
    """A3.4: no ``lib/gcc/P`` at all: GCC's version directory is not known, the file
    is not accepted (and nothing raises)."""
    root = tmp_path.resolve()
    _write(
        root,
        {
            COMPILER: "",
            f"toolchain/{TRIPLE}/include/stdio.h": "",
            f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS,
        },
    )
    assert _derive(root, "nosys.specs") is None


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
        else f"toolchain/lib/{TRIPLE}/lib"
    )
    _write(root, {f"{lib}/nano.specs": P5_ABSOLUTE.format(dir=nano.as_posix())})
    assert _derive(root, "nano.specs") == (sysroot, (nano.as_posix(),))


def test_debians_own_nano_specs_needs_its_directory(tmp_path: Path) -> None:
    """P5: an added directory that does not exist (Debian's ``/usr/include/newlib/nano``
    on a machine without it) is not accepted."""
    root = tmp_path.resolve()
    _plain_toolchain(root, "debian")
    _write(root, {f"toolchain/lib/{TRIPLE}/lib/nano.specs": NANO_DEBIAN})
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
            f"{VERSION_DIR}/README": "",
            f"{LIBEXEC_DIR}/README": "",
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
    "toolchain/lib/gcc/arm-none-eabi/13.2.1/README": "",
    "toolchain/libexec/gcc/arm-none-eabi/13.2.1/README": "",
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


def test_an_environment_pickled_at_env_version_19_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """P10: an environment of ``env_version`` 19 read every ``--specs`` entry without a
    derived sysroot: 20 discards it and reads every document again."""
    _project(tmp_path, toml_extra=SPECS_PROJECT_TOML, files=SPECS_PROJECT_FILES)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 20
    env.version["sphinx_codelinks"] = 19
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
        f"{VERSION_DIR}/README": "",
        f"{LIBEXEC_DIR}/README": "",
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


def test_the_log_line_names_the_added_directories_for_every_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A3.7: one compiler, a first entry without an adding spec file and a second with
    nano.specs: the line for the second names newlib-nano's directory too (the line
    is due once per sysroot, compiler and added directories)."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    _write(
        root,
        {
            "a.c": "#include <stdio.h>\n// @a, IMPL_A, impl\n",
            "b.c": "#include <stdio.h>\n// @b, IMPL_B, impl\n",
            f"toolchain/{TRIPLE}/lib/nano.specs": NANO,
            f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS,
        },
    )
    db = root / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(root),
                    "file": name,
                    "arguments": [COMPILER, spec, "-c", name],
                }
                for name, spec in (
                    ("a.c", "--specs=nosys.specs"),
                    ("b.c", "--specs=nano.specs"),
                )
            ]
        )
    )
    lines: list[str] = []

    class Spy:
        """The module's logger, its ``debug`` lines kept."""

        def __init__(self, real: Any) -> None:
            self.real = real

        def debug(self, message: object, *_args: Any, **_kwargs: Any) -> None:
            lines.append(str(message))

        def __getattr__(self, name: str) -> Any:
            return getattr(self.real, name)

    monkeypatch.setattr(analyse_module, "logger", Spy(analyse_module.logger))
    analyse_module.forget_reported_sysroots()
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / "a.c", root / "b.c"],
            src_dir=root,
            comment_type=CommentType.cpp,
            get_oneline_needs=True,
            preprocessor=PreprocessorConfig(compile_commands=db, std="c11"),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    derived = [line for line in lines if "derived from the compiler" in line]
    nano = _joined(sysroot, "=/include/newlib-nano")
    assert len(derived) == 2, derived
    assert sum(f", reading {nano} first" in line for line in derived) == 1


def test_two_toolchains_in_one_analysis_read_their_own_spec_files(
    tmp_path: Path,
) -> None:
    """A5.3: two toolchains in one analysis, each with a ``nano.specs``: the first's
    adds its newlib-nano, the second's names a directory it lacks (not accepted).
    Each entry gets its own toolchain's answer, in either order: the memo is per
    toolchain and NAME, not per NAME."""
    root = tmp_path.resolve()
    _compiler, sysroot = _plain_toolchain(root)
    other = "other/bin/arm-none-eabi-gcc"
    _write(
        root,
        {
            f"toolchain/{TRIPLE}/lib/nano.specs": NANO,
            other: "",
            f"other/{TRIPLE}/include/stdio.h": "",
            f"other/lib/gcc/{TRIPLE}/13.2.1/README": "",
            f"other/libexec/gcc/{TRIPLE}/13.2.1/README": "",
            f"other/{TRIPLE}/lib/nano.specs": NANO,
        },
    )
    specs = (("nano.specs", True),)
    for order in ((COMPILER, other), (other, COMPILER)):
        chains = toolchain.Toolchains(lambda _triple: True)
        got = {
            word: chains.derivation_for(word, root, TRIPLE, specs=specs)
            for word in order
        }
        assert got[COMPILER] == (sysroot, (_joined(sysroot, "=/include/newlib-nano"),))
        assert got[other] is None


@pytest.mark.parametrize(
    ("words", "isysroot"),
    [
        pytest.param(["-isysroot", "/x"], True, id="separate"),
        pytest.param(["-Wp,-isysroot,/x"], True, id="wp"),
        pytest.param(["--isysroot", "/x"], False, id="long_spelling"),
        pytest.param(["-mthumb"], False, id="none"),
    ],
)
def test_the_loader_keeps_whether_an_entry_names_an_isysroot(
    tmp_path: Path, words: list[str], isysroot: bool
) -> None:
    """A5.1: the database loader keeps the verdict of :func:`.names_an_isysroot` on
    the entry's words as the database writes them, for the derivation to read."""
    db = tmp_path / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(tmp_path),
                    "file": "a.c",
                    "arguments": [COMPILER, *words, "--specs=nano.specs", "-c", "a.c"],
                }
            ]
        )
    )
    [(_path, entry)] = compile_db.load_entries(db)
    assert entry.isysroot is isysroot


def test_an_entry_with_an_isysroot_reads_no_equals_form_spec_file(
    tmp_path: Path,
) -> None:
    """A5.1 through the analysis: with ``-isysroot`` the nosys.specs entry still
    derives, the nano.specs one (an ``=`` directory, which ``-isysroot`` moves) does
    not."""
    root = tmp_path.resolve()
    _plain_toolchain(root)
    _write(
        root,
        {
            "a.c": "int a;\n",
            "b.c": "int b;\n",
            "xr/include/stdio.h": "",
            f"toolchain/{TRIPLE}/lib/nano.specs": NANO,
            f"toolchain/{TRIPLE}/lib/nosys.specs": NOSYS,
        },
    )
    db = root / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(root),
                    "file": name,
                    "arguments": [COMPILER, "-isysroot", "xr", spec, "-c", name],
                }
                for name, spec in (
                    ("a.c", "--specs=nosys.specs"),
                    ("b.c", "--specs=nano.specs"),
                )
            ]
        )
    )
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[],
            src_dir=root,
            comment_type=CommentType.cpp,
            preprocessor=PreprocessorConfig(compile_commands=db, std="c11"),
        )
    )
    sources = {
        path.name: decision.sysroot.source
        for path, _ordinal, _args, decision in analyse._entries_for(db)
    }
    assert sources == {"a.c": SysrootSource.compiler, "b.c": SysrootSource.none}
