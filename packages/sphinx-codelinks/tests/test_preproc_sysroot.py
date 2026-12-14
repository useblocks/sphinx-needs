"""The ``[preprocessor] sysroot`` setting (``analyse/preproc/sysroot.py``): a cross
build's system headers, the twin of useblocks/ubcode#5207.

A GCC cross compiler finds its C library itself (``arm-none-eabi-gcc`` reads newlib's
``<stdio.h>`` from its own installation), and the compilation database does not say
where. libclang, reading the same entry for the target its compiler's name carries,
finds no ``<stdio.h>`` at all, so a newlib macro (``__NEWLIB__``) is undefined and the
arm the build compiles is left out. The setting names the directory: it is inserted as
``--sysroot=`` into a parse whose target is not the machine's own and whose entry names
none of its own system headers.

Each test builds a fake sysroot under its temporary directory, ``include/stdio.h``
defining a macro (clang's bare-metal toolchain reads ``<sysroot>/include``), so nothing
depends on a toolchain installed on the machine. The shared extraction cases of
``tests/data/extraction/preproc_target.yaml`` pin the markers; these tests pin the rule
spelling by spelling, the parses made again, and the warnings.
"""

from __future__ import annotations

import json
import pickle
import platform
import shutil
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors

pytest.importorskip("clang.cindex")

from sphinx_codelinks.analyse import analyse as analyse_module
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.preproc import compile_db, target
from sphinx_codelinks.analyse.preproc.includer import compiler_search_path
from sphinx_codelinks.analyse.preproc.sysroot import (
    NONE,
    Sysroot,
    SysrootSource,
    give,
    own_system_headers,
)
from sphinx_codelinks.analyse.preproc.target import (
    Decision,
    NotRead,
    TargetSource,
    again,
    same_machine,
)
from sphinx_codelinks.config import (
    PreprocessorConfig,
    SourceAnalyseConfig,
    anchor_preproc_paths,
    convert_analyse_config,
)
from sphinx_codelinks.source_discover.config import CommentType

from .test_need_id_refs import _build, _json, _project
from .test_preproc_includer import _RecordingLogger

# --- which arguments name the entry's own system headers ------------------------------


@pytest.mark.parametrize(
    ("args", "own"),
    [
        pytest.param(["--sysroot=/s"], "/s", id="sysroot_joined"),
        pytest.param(["--sysroot", "/s"], "/s", id="sysroot_separate"),
        pytest.param(["-isysroot", "/i"], "/i", id="isysroot_separate"),
        pytest.param(["-isysroot/i"], "/i", id="isysroot_joined"),
        pytest.param(
            ["-isysroot", "/i", "--sysroot=/s"], "/s", id="sysroot_over_isysroot"
        ),
        pytest.param(["--sysroot=/a", "--sysroot", "/b"], "/b", id="last_sysroot"),
        pytest.param(["-isystem", "/x"], False, id="isystem_separate_is_not"),
        pytest.param(["-isystem/x"], False, id="isystem_joined_is_not"),
        pytest.param(["-isystem-after", "/x"], False, id="isystem_after_is_not"),
        pytest.param(["-isystem", "-nostdinc"], False, id="isystem_value_is_no_flag"),
        pytest.param(
            ["-isystem", "/x", "--sysroot=/s"], "/s", id="isystem_beside_sysroot"
        ),
        pytest.param(["-nostdinc"], None, id="nostdinc"),
        pytest.param(["--no-standard-includes"], None, id="no_standard_includes"),
        pytest.param(["-nostdlibinc"], None, id="nostdlibinc"),
        pytest.param(["-DX", "-I/x", "-mcpu=cortex-m3"], False, id="none"),
        pytest.param(["-nostdinc++"], False, id="nostdincxx_is_not"),
        pytest.param(["-idirafter", "/x"], False, id="idirafter_is_not"),
        pytest.param(["-iwithsysroot", "/x"], False, id="iwithsysroot_is_not"),
        pytest.param(
            ["-Xclang", "-isystem", "-Xclang", "/x"], False, id="handed_on_is_not"
        ),
        pytest.param(["-Xlinker", "--sysroot=/s"], False, id="handed_on_value_is_not"),
    ],
)
def test_the_entrys_own_system_headers(args: list[str], own: str | bool | None) -> None:
    """Every spelling clang's driver takes of the flags that replace or remove a
    parse's implicit system directories, and the sysroot each names (``None`` for an
    exclusion alone; ``False``: not the entry's own); ``-isystem`` adds a directory and
    removes none, an argument handed to another tool is not read, and a flag that only
    resembles one is not one (ubCode's ``the_entrys_own_system_headers``)."""
    expected = None if own is False else Sysroot(SysrootSource.entry, own)
    assert own_system_headers(args) == expected


@pytest.mark.parametrize(
    ("args", "own"),
    [
        pytest.param(["-isysroot", "/i"], False, id="isysroot_separate"),
        pytest.param(["-isysroot/i"], False, id="isysroot_joined"),
        pytest.param(["-isysroot", "-nostdinc"], False, id="isysroot_value_is_no_flag"),
        pytest.param(
            ["-isysroot", "/i", "--sysroot=/s"], "/s", id="sysroot_beside_isysroot"
        ),
        pytest.param(["-nostdinc", "-isysroot", "/i"], None, id="nostdinc_beside"),
        pytest.param(["--sysroot", "/s"], "/s", id="sysroot_alone"),
    ],
)
def test_the_entrys_own_system_headers_without_isysroot(
    args: list[str], own: str | bool | None
) -> None:
    """For a target that is not Apple's, ``-isysroot`` (joined or separate) is not one
    of the flags that name an entry's system headers: alone it names none, its
    separate value is still skipped (not read as a flag), and beside ``--sysroot`` or
    an exclusion the sysroot reported is theirs, never the ``-isysroot`` directory."""
    expected = None if own is False else Sysroot(SysrootSource.entry, own)
    assert own_system_headers(args, isysroot=False) == expected


def _declared(source: TargetSource, triple: str | None) -> Decision:
    return Decision(source, triple)


def _host(triple: str) -> bool:
    """Whether a triple is the machine's own, as the test machine says it."""
    return triple == "x86_64-linux-gnu"


#: the parse targets (``None``: no ``--target``) for which :func:`_read` says libclang
#: reads the setting's sysroot beside an entry's ``-isysroot``, as on a Linux machine
READ = frozenset({None, "arm-none-eabi", "x86_64-linux-gnu"})


def _read(triple: str | None) -> bool:
    """Whether libclang reads a system header from ``--sysroot`` beside an entry's
    ``-isysroot`` for a parse's target, as the test says it."""
    return triple in READ


WD = "-working-directory=/w"


@pytest.mark.parametrize(
    ("args", "source", "triple", "entry", "setting", "given", "reported"),
    [
        pytest.param(
            [WD, "--target=arm-none-eabi", "-DX"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            "/s",
            [WD, "--sysroot=/s", "--target=arm-none-eabi", "-DX"],
            "setting",
            id="cross_entry",
        ),
        pytest.param(
            [WD, "--target=arm-none-eabi"],
            TargetSource.entry,
            "arm-none-eabi",
            True,
            "/s",
            [WD, "--sysroot=/s", "--target=arm-none-eabi"],
            "setting",
            id="own_target",
        ),
        pytest.param(
            ["-DX"],
            TargetSource.setting,
            "arm-none-eabi",
            False,
            "/s",
            ["--sysroot=/s", "-DX"],
            "setting",
            id="table",
        ),
        pytest.param(
            ["-nostdinc"],
            TargetSource.setting,
            "arm-none-eabi",
            False,
            "/s",
            ["--sysroot=/s", "-nostdinc"],
            "setting",
            id="table_reads_no_own",
        ),
        pytest.param(
            [WD, "-DX"],
            TargetSource.host,
            None,
            True,
            "/s",
            [WD, "-DX"],
            "none",
            id="host",
        ),
        pytest.param(
            ["--target=x86_64-linux-gnu"],
            TargetSource.compiler_name,
            "x86_64-linux-gnu",
            True,
            "/s",
            ["--target=x86_64-linux-gnu"],
            "none",
            id="declared_host",
        ),
        pytest.param(
            ["--target=arm-none-eabi", "-isystem", "/x"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            "/s",
            ["--sysroot=/s", "--target=arm-none-eabi", "-isystem", "/x"],
            "setting",
            id="beside_isystem",
        ),
        pytest.param(
            ["--target=arm-none-eabi", "--sysroot=/own"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            "/s",
            ["--target=arm-none-eabi", "--sysroot=/own"],
            "entry",
            id="own_sysroot",
        ),
        pytest.param(
            ["-nostdinc"],
            TargetSource.host,
            None,
            True,
            "/s",
            ["-nostdinc"],
            "entry",
            id="own_on_host",
        ),
        pytest.param(
            ["-isystem", "/x"],
            TargetSource.host,
            None,
            True,
            "/s",
            ["-isystem", "/x"],
            "none",
            id="isystem_on_host",
        ),
        pytest.param(
            ["-isystem", "/x"],
            TargetSource.host,
            None,
            True,
            None,
            ["-isystem", "/x"],
            "none",
            id="isystem_on_host_unset",
        ),
        pytest.param(
            [WD, "--target=arm-none-eabi", "-isysroot", "/own"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            "/s",
            [WD, "--sysroot=/s", "--target=arm-none-eabi", "-isysroot", "/own"],
            "setting",
            id="isysroot_cross",
        ),
        pytest.param(
            ["--target=arm-none-eabi", "-isysroot/own"],
            TargetSource.entry,
            "arm-none-eabi",
            True,
            "/s",
            ["--sysroot=/s", "--target=arm-none-eabi", "-isysroot/own"],
            "setting",
            id="isysroot_joined_own_target",
        ),
        pytest.param(
            ["--target=arm-none-eabi", "-isysroot", "/own"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            None,
            ["--target=arm-none-eabi", "-isysroot", "/own"],
            "none",
            id="isysroot_cross_unset",
        ),
        pytest.param(
            ["-isysroot", "/own"],
            TargetSource.setting,
            "arm-none-eabi",
            True,
            "/s",
            ["--sysroot=/s", "-isysroot", "/own"],
            "setting",
            id="isysroot_setting_target",
        ),
        pytest.param(
            ["--target=x86_64-linux-gnu", "-isysroot", "/own"],
            TargetSource.compiler_name,
            "x86_64-linux-gnu",
            True,
            "/s",
            ["--target=x86_64-linux-gnu", "-isysroot", "/own"],
            "none",
            id="isysroot_declared_host",
        ),
        pytest.param(
            ["--target=arm64-apple-macos14", "-isysroot", "/sdk"],
            TargetSource.entry,
            "arm64-apple-macos14",
            True,
            "/s",
            ["--target=arm64-apple-macos14", "-isysroot", "/sdk"],
            "entry",
            id="isysroot_apple",
        ),
        pytest.param(
            ["-isysroot", "/sdk"],
            TargetSource.host,
            None,
            True,
            "/s",
            ["-isysroot", "/sdk"],
            "none",
            id="isysroot_on_host",
        ),
        pytest.param(
            ["--target=arm-none-eabi", "--sysroot=/own2", "-isysroot", "/own"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            "/s",
            ["--target=arm-none-eabi", "--sysroot=/own2", "-isysroot", "/own"],
            "entry",
            id="isysroot_beside_own_sysroot",
        ),
        pytest.param(
            ["--target=arm-none-eabi", "-nostdinc", "-isysroot", "/own"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            "/s",
            ["--target=arm-none-eabi", "-nostdinc", "-isysroot", "/own"],
            "entry",
            id="isysroot_beside_nostdinc",
        ),
        pytest.param(
            ["--target=arm-none-eabi"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            None,
            ["--target=arm-none-eabi"],
            "none",
            id="unset",
        ),
    ],
)
def test_the_setting_is_given_by_the_rule(
    args: list[str],
    source: TargetSource,
    triple: str | None,
    entry: bool,
    setting: str | None,
    given: list[str],
    reported: str,
) -> None:
    """The rule, decision by decision (ubCode's ``the_setting_is_given_by_the_rule``):
    inserted where ``--target`` is, for a declared target that is not the host's, and
    only then; an entry's own system headers win; the ``[preprocessor]`` table's
    arguments are not read for them. An entry's ``-isysroot`` is its own only for an
    Apple target or a parse with no declared target: for any other declared target
    the setting is given beside it, and without the setting it names nothing
    (``none``), so the remedy is the setting."""
    decision = _declared(source, triple)
    out, decided = give(
        args,
        decision,
        entry=entry,
        setting=Path(setting) if setting is not None else None,
        host=_host,
        sysroot_read=_read,
    )
    spelled = str(Path("/s"))
    assert out == [arg.replace("=/s", f"={spelled}") for arg in given]
    assert decided.sysroot.source == reported
    assert (decided.sysroot.inserted is not None) == (reported == "setting")
    # nothing else of the decision changes
    assert replace(decided, sysroot=NONE) == decision


def test_without_the_setting_nothing_is_asked_and_nothing_changes() -> None:
    """Unset, the arguments and the decision are those :func:`.target.decide` made, the
    same objects, and the host is never asked: a run without the setting probes no
    triple and parses what it parsed before the setting existed."""
    args = [WD, "--target=arm-none-eabi", "-DX"]
    decision = _declared(TargetSource.compiler_name, "arm-none-eabi")

    def never(triple: str) -> bool:
        raise AssertionError(f"asked for {triple}")

    out, decided = give(
        args, decision, entry=True, setting=None, host=never, sysroot_read=never
    )
    assert out is args
    assert decided is decision


@pytest.mark.parametrize(
    "args",
    [
        pytest.param([WD, "--target=arm-none-eabi", "-DX"], id="no_isysroot"),
        pytest.param(["--sysroot=/own", "-isysroot", "/i"], id="beside_sysroot"),
        pytest.param(["-isysroot", "/i", "--sysroot", "/own"], id="sysroot_after"),
    ],
)
def test_the_probe_is_asked_only_when_isysroot_alone_decides(args: list[str]) -> None:
    """Whether libclang reads the setting beside ``-isysroot`` (a probe) is asked only of an
    entry whose ``-isysroot`` changes what it names: an entry with none, or with its
    own ``--sysroot`` beside it, reads the same either way."""
    decision = _declared(TargetSource.compiler_name, "arm-none-eabi")

    def never(triple: str) -> bool:
        raise AssertionError(f"asked for {triple}")

    give(args, decision, entry=True, setting=None, host=never, sysroot_read=never)


#: no sysroot of the entry's own: the setting's rule decides
BY_RULE = "<by the rule>"


@pytest.mark.parametrize(
    "triple",
    ["arm-none-eabi", "x86_64-elf", "xtensa-esp32-elf"],
    ids=["read", "not_read", "refused"],
)
@pytest.mark.parametrize("setting", ["/s", None], ids=["setting", "no_setting"])
@pytest.mark.parametrize(
    ("beside", "own_dir", "read_dir"),
    [
        ([], "/i", BY_RULE),
        (["--sysroot=/s2"], "/s2", "/s2"),
        (["-nostdinc"], "/i", None),
    ],
    ids=["alone", "sysroot", "nostdinc"],
)
def test_isysroot_stops_being_the_entrys_own_where_libclang_reads_the_setting(
    triple: str,
    setting: str | None,
    beside: list[str],
    own_dir: str,
    read_dir: str | None,
) -> None:
    """Every cell of {read, not read, refused} x {setting, none} x {alone, beside
    ``--sysroot``, beside ``-nostdinc``}. Where the probe says libclang reads the
    setting's sysroot beside the entry's ``-isysroot`` (``arm-none-eabi``),
    ``-isysroot`` names nothing: alone, the setting is given by the usual rule (and
    without it the sysroot is none; :data:`BY_RULE` below); beside ``--sysroot`` or
    ``-nostdinc`` those are the entry's own, and the ``-isysroot`` directory is never
    reported. Where it does not (``x86_64-elf``), and for a probe libclang refused
    (``xtensa-esp32-elf``: not read), the entry's ``-isysroot`` is its own (its
    directory reported unless ``--sysroot`` names one), and the setting is never given:
    the reading before this rule."""
    args = [f"--target={triple}", *beside, "-isysroot", "/i"]
    decision = _declared(TargetSource.compiler_name, triple)
    out, decided = give(
        args,
        decision,
        entry=True,
        setting=Path(setting) if setting is not None else None,
        host=_host,
        sysroot_read=_read,
    )
    own = read_dir if _read(triple) else own_dir
    if own != BY_RULE:
        assert out == args
        assert decided.sysroot == Sysroot(SysrootSource.entry, own)
    elif setting is not None:
        assert out == [f"--sysroot={Path(setting)}", *args]
        assert decided.sysroot.source is SysrootSource.setting
    else:
        assert out == args
        assert decided.sysroot == NONE


def test_the_equals_prefix_stays_the_entrys_isysroot_beside_the_setting() -> None:
    """The lexical lookup's ``=`` rule is the last ``-isysroot``, else the last
    ``--sysroot`` (as GCC and clang read it, measured): the ``--sysroot=`` the setting
    inserts in front of an entry's ``-isysroot`` does not take the ``=`` prefix from
    it, and ``-iwithsysroot`` follows the same rule."""
    decision = _declared(TargetSource.compiler_name, "arm-none-eabi")
    args, decided = give(
        [
            WD,
            "--target=arm-none-eabi",
            "-isysroot",
            "/own",
            "-I=/eq",
            "-iwithsysroot",
            "/w",
        ],
        decision,
        entry=True,
        setting=Path("/s"),
        host=_host,
        sysroot_read=_read,
    )
    assert decided.sysroot.source is SysrootSource.setting
    assert args[1] == f"--sysroot={Path('/s')}"
    searched = compiler_search_path(args)
    assert searched.angled == (Path("/w") / "/own/eq", Path("/w") / "/own/w")


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("x86_64-pc-linux-gnu", "x86_64-unknown-linux-gnu", True),
        ("arm64-apple-macosx14.0.0", "arm64-apple-macosx15.1.0", True),
        ("aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu", False),
        ("x86_64-pc-windows-msvc", "x86_64-pc-linux-gnu", False),
        ("x86_64-pc-windows-msvc", "x86_64-pc-windows-gnu", False),
        ("thumbv7m-none-unknown-eabi", "x86_64-unknown-linux-gnu", False),
    ],
    ids=["vendor", "os_version", "arch", "os", "environment", "bare_metal"],
)
def test_same_machine_reads_arch_os_and_environment(a: str, b: str, same: bool) -> None:
    """Two triples libclang normalises name one machine when only their vendor or their
    OS version differs."""
    assert same_machine(a, b) is same
    assert same_machine(b, a) is same


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("x86_64-unknown-linux-gnu", "x86_64-redhat-linux", True),
        ("x86_64-unknown-linux-gnu", "x86_64-suse-linux", True),
        ("x86_64-unknown-linux-gnu", "x86_64-amazon-linux", True),
        ("x86_64-unknown-linux-gnu", "x86_64-unknown-linux", True),
        ("x86_64-redhat-linux", "x86_64-suse-linux", True),
        ("aarch64-unknown-linux-gnu", "aarch64-redhat-linux", True),
        ("x86_64-unknown-linux-gnu", "x86_64-pc-linux-gnu", True),
        ("x86_64-unknown-linux-gnu", "x86_64-alpine-linux-musl", False),
        ("x86_64-unknown-linux-musl", "x86_64-redhat-linux", False),
        ("x86_64-unknown-linux-gnu", "x86_64-unknown-linux-gnux32", False),
        ("x86_64-unknown-linux-gnu", "x86_64-unknown-linux-android", False),
        ("x86_64-unknown-linux-gnu", "i686-redhat-linux", False),
        ("x86_64-unknown-linux-gnu", "aarch64-redhat-linux", False),
        ("x86_64-unknown-linux-gnu", "x86_64-w64-windows-gnu", False),
        ("armv4t-none-unknown-eabi", "armv4t-none-unknown", False),
        ("x86_64-unknown-freebsd14.0", "x86_64-unknown-freebsd", True),
        ("arm64-apple-macosx14.0.0", "arm64-apple-macosx15.0.0", True),
        ("x86_64-w64-windows-gnu", "x86_64-w64-windows", False),
        ("x86_64-unknown-hurd-gnu", "x86_64-unknown-hurd", False),
        ("x86_64-unknown-linux-gnu", "x86_64-redhat-linux5", True),
    ],
    ids=[
        "redhat",
        "suse",
        "amazon",
        "unknown_vendor",
        "two_vendors_no_environment",
        "aarch64_redhat",
        "pc_vendor",
        "musl",
        "musl_is_not_read_as_the_other_side",
        "gnux32",
        "android",
        "i686",
        "aarch64",
        "windows",
        "no_environment_off_linux",
        "freebsd_version",
        "macosx_version",
        "windows_no_environment",
        "hurd_no_environment",
        "versioned_linux",
    ],
)
def test_same_machine_the_shared_table(a: str, b: str, same: bool) -> None:
    """The table both tools carry row for row (ubCode's ``same_machine`` table): a
    Linux triple with no environment (``x86_64-redhat-linux``, as libclang normalises
    a Red Hat, SUSE or Amazon GCC's name) is read as ``gnu``, which libclang reads it
    as (the same search list and the same ``__GLIBC__``, measured on an x86-64 Linux
    machine); for Linux only (Windows and Hurd with no environment are not ``gnu``),
    and as ``gnu``, not as the other side's environment."""
    assert same_machine(a, b) is same
    assert same_machine(b, a) is same


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("armv4t-none-unknown", "armv4t-none-unknown-gnu"),
        ("x86_64-unknown-freebsd", "x86_64-unknown-freebsd-gnu"),
        ("x86_64-w64-windows", "x86_64-w64-windows-gnu"),
    ],
    ids=["bare_metal", "freebsd", "windows"],
)
def test_no_environment_is_read_as_gnu_on_linux_only(a: str, b: str) -> None:
    """Beside the shared table (whose ``armv4t-none-unknown`` row holds either way): a
    triple with no environment whose OS is not ``linux`` is not read as ``gnu``."""
    assert not same_machine(a, b)
    assert not same_machine(b, a)


#: libclang 18.1.1 (the wheel), measured: whether a system header is read from
#: ``--sysroot`` given beside ``-isysroot``, for a parse's target
SYSROOT_READ_PROBE = [
    ("arm-none-eabi", True),
    ("aarch64-none-elf", True),
    ("riscv64-unknown-elf", True),
    ("powerpc-eabi", True),
    ("aarch64-linux-gnu", True),
    ("x86_64-redhat-linux", True),
    ("x86_64-linux-musl", True),
    ("aarch64-linux-musl", True),
    ("aarch64-linux-android21", True),
    ("x86_64-w64-mingw32", True),
    ("x86_64-unknown-freebsd14", True),
    ("wasm32-wasi", True),
    ("arm64-apple-macos14", False),
    ("x86_64-apple-darwin20", False),
    ("arm64-apple-ios17", False),
    ("x86_64-darwin", False),
    ("arm64-ios", False),
    ("aarch64-apple-driverkit23", False),
    ("x86_64-pc-cygwin", False),
    ("x86_64-unknown-elf", False),
    ("x86_64-elf", False),
    ("i686-elf", False),
    ("aarch64-unknown-none", False),
    ("x86_64-scei-ps4", False),
    ("x86_64-sie-ps5", False),
    ("x86_64-pc-windows-msvc", False),
    ("amdgcn-amd-amdhsa", False),
    ("ve-unknown-linux-gnu", False),
    ("aarch64-unknown-linux-ohos", False),
]


@pytest.mark.parametrize(("triple", "read"), SYSROOT_READ_PROBE)
def test_libclang_says_for_which_targets_it_reads_the_sysroot_beside_isysroot(
    triple: str, read: bool
) -> None:
    """The probe against the loaded libclang, every row of the table both tools carry:
    an in-memory parse (nothing on disk) of ``--sysroot=<S> -isysroot <I>``, whose
    header exists only under ``<S>/include`` and ``<S>/usr/include``, includes it for
    ``arm-none-eabi``, ``aarch64-none-elf``, ``riscv64-unknown-elf``, ``powerpc-eabi``,
    MinGW and WASI (from ``<S>/include`` only), Linux and Android (from both) and
    FreeBSD (from ``<S>/usr/include`` only, so each registration is needed); it does not for macOS, iOS, DriverKit and the ``*-darwin`` spellings (also
    those Apple's only once libclang normalises them: ``x86_64-darwin``,
    ``arm64-ios``), Cygwin, generic ELF, ``aarch64-unknown-none``, PS4, PS5 and MSVC,
    nor for ``amdgcn-amd-amdhsa``, whose parse fails on an error of its own (a missing
    ROCm library): "not read" on anything but the header among the inclusions. Run on
    every platform: a "read" row reading "not read" (Windows) would say the probe's
    unsaved files are spelled wrong."""
    if not target.modelled_by(triple):
        pytest.skip(f"the loaded libclang does not model {triple}")
    assert target.sysroot_read_beside_isysroot(triple) is read
    assert target.reads_the_sysroot_beside_isysroot_by(triple) is read


def test_a_refused_sysroot_probe_is_not_read() -> None:
    """A triple libclang refuses to parse for (``xtensa-esp32-elf``) is "not read": an
    entry's ``-isysroot`` then stays its own, the reading before the probe existed."""
    assert not target.modelled_by("xtensa-esp32-elf")
    assert not target.reads_the_sysroot_beside_isysroot_by("xtensa-esp32-elf")


@pytest.mark.skipif(
    sys.platform != "linux",
    reason="measured for the machine's own target on Linux only",
)
def test_the_machines_own_target_reads_the_sysroot_beside_isysroot_on_linux() -> None:
    """A parse with no ``--target`` is read for the machine itself, whose libclang
    driver on Linux reads ``--sysroot`` beside ``-isysroot``."""
    assert target.reads_the_sysroot_beside_isysroot_by(None)


#: where the probe's ``--sysroot`` directory registers its header
_PROBE_SYSROOT_HEADER = (
    f"{target._SYSROOT_PROBE_DIR}/usr/include/{target._SYSROOT_PROBE_HEADER}"
)


def _fake_libclang(
    monkeypatch: pytest.MonkeyPatch, included: list[str], diagnostics: list[str]
) -> None:
    """Make the probe's parse return a translation unit that includes ``included`` and
    reports ``diagnostics`` (each a fatal error), whatever its arguments."""
    cx = target.loader.load_clang_cindex()
    unit = SimpleNamespace(
        get_includes=lambda: [
            SimpleNamespace(include=SimpleNamespace(name=name)) for name in included
        ],
        diagnostics=[
            SimpleNamespace(severity=cx.Diagnostic.Fatal, spelling=spelling)
            for spelling in diagnostics
        ],
    )
    index = SimpleNamespace(parse=lambda *_args, **_kwargs: unit)
    fake = SimpleNamespace(
        Index=SimpleNamespace(create=lambda: index),
        TranslationUnitLoadError=cx.TranslationUnitLoadError,
        Diagnostic=cx.Diagnostic,
    )
    monkeypatch.setattr(target.loader, "load_clang_cindex", lambda: fake)


@pytest.mark.parametrize(
    ("included", "diagnostics", "read"),
    [
        pytest.param([], [], False, id="nothing_included_no_error"),
        pytest.param(
            [], ["cannot find ROCm device library"], False, id="unrelated_fatal"
        ),
        pytest.param([_PROBE_SYSROOT_HEADER], [], True, id="included"),
        pytest.param(
            [_PROBE_SYSROOT_HEADER],
            ["codelinks sysroot probe"],
            True,
            id="included_beside_an_error",
        ),
    ],
)
def test_the_probe_answers_by_the_inclusion_alone(
    monkeypatch: pytest.MonkeyPatch,
    included: list[str],
    diagnostics: list[str],
    read: bool,
) -> None:
    """The probe answers "read" only on its header among the inclusions: a parse that
    included nothing and reported no file-not-found error (none at all, or an unrelated
    fatal one) is "not read", and an inclusion beside any error is "read"."""
    _fake_libclang(monkeypatch, included, diagnostics)
    assert target.sysroot_read_beside_isysroot("arm-none-eabi") is read


@pytest.mark.parametrize(
    ("included", "read"),
    [
        pytest.param(
            [f"/elsewhere/include/{target._SYSROOT_PROBE_HEADER}"],
            False,
            id="same_name_elsewhere",
        ),
        pytest.param(
            [f"{target._SYSROOT_PROBE_DIR}-not/include/{target._SYSROOT_PROBE_HEADER}"],
            False,
            id="a_directory_with_the_same_prefix",
        ),
        pytest.param(
            [f"{target._SYSROOT_PROBE_DIR}\\include\\{target._SYSROOT_PROBE_HEADER}"],
            True,
            id="backslashes",
        ),
        pytest.param(
            [
                f"{target._SYSROOT_PROBE_DIR}/usr\\include/{target._SYSROOT_PROBE_HEADER}"
            ],
            True,
            id="mixed_separators",
        ),
        pytest.param(
            [f"C:{target._SYSROOT_PROBE_DIR}/include/{target._SYSROOT_PROBE_HEADER}"],
            True,
            id="drive_letter",
        ),
    ],
)
def test_the_probe_reads_its_header_only_under_its_sysroot(
    monkeypatch: pytest.MonkeyPatch, included: list[str], read: bool
) -> None:
    """A header of the probe's name found anywhere but under the probe's ``--sysroot``
    directory (through ``CPATH``, say) is not the setting read: "not read"; under it,
    with either separator, it is."""
    _fake_libclang(monkeypatch, included, [])
    assert target.sysroot_read_beside_isysroot("arm-none-eabi") is read


def test_the_sysroot_probe_is_memoised(monkeypatch: pytest.MonkeyPatch) -> None:
    """One probe per triple (or no triple) and libclang for the process."""
    calls: list[str | None] = []
    probe = target.sysroot_read_beside_isysroot

    def counting(triple: str | None) -> bool:
        calls.append(triple)
        return probe(triple)

    monkeypatch.setattr(target, "sysroot_read_beside_isysroot", counting)
    monkeypatch.setattr(target, "_SYSROOT_READ", {})
    for _ in range(3):
        target.reads_the_sysroot_beside_isysroot_by("arm-none-eabi")
        target.reads_the_sysroot_beside_isysroot_by("x86_64-elf")
        target.reads_the_sysroot_beside_isysroot_by(None)
    assert calls == ["arm-none-eabi", "x86_64-elf", None]


def test_the_loaded_libclang_says_which_triple_is_the_hosts() -> None:
    """The host check against the loaded libclang: the triple it parses for with no
    ``--target`` is the host's own; ``arm-none-eabi`` is no machine's."""
    own = target._probe([])
    assert own is not None
    assert target.host_by(target.triple_of(own))
    assert not target.host_by("arm-none-eabi")


@pytest.mark.skipif(
    not (sys.platform == "linux" and platform.machine() == "x86_64"),
    reason="x86_64-pc-linux-gnu is the host's own triple on an x86-64 Linux machine only",
)
def test_the_hosts_triple_with_another_vendor_is_the_host() -> None:
    """The host check reads the machine, not the spelling: libclang's own triple on an
    x86-64 Linux machine is ``x86_64-unknown-linux-gnu``, and ``x86_64-pc-linux-gnu``
    (another vendor) is that machine, so it takes no sysroot; ``x86_64-linux-musl``
    (another environment) is not. Asked only of a libclang whose own triple is that one:
    a build with another vendor, or a musl machine, proves nothing here."""
    own = target._probe([])
    assert own is not None
    if target.triple_of(own) != "x86_64-unknown-linux-gnu":
        pytest.skip(f"this libclang's own triple is {target.triple_of(own)}")
    assert target.host_by("x86_64-pc-linux-gnu")
    assert not target.host_by("x86_64-linux-musl")


@pytest.mark.skipif(
    not (sys.platform == "linux" and platform.machine() == "x86_64"),
    reason="x86_64-redhat-linux is the host's machine on an x86-64 Linux machine only",
)
def test_a_vendor_named_native_compiler_is_the_host() -> None:
    """The host check reads a Linux triple with no environment as ``gnu``:
    ``x86_64-redhat-linux`` (a Red Hat GCC's name) is the machine of a libclang whose
    own triple is ``x86_64-unknown-linux-gnu``; ``x86_64-alpine-linux-musl`` is not."""
    own = target._probe([])
    assert own is not None
    if target.triple_of(own) != "x86_64-unknown-linux-gnu":
        pytest.skip(f"this libclang's own triple is {target.triple_of(own)}")
    assert target.host_by("x86_64-redhat-linux")
    assert target.host_by("x86_64-suse-linux")
    assert not target.host_by("x86_64-alpine-linux-musl")


# --- a parse made again ----------------------------------------------------------------


def _given(
    args: list[str], argv0_target: str = "arm-none-eabi"
) -> tuple[list[str], Decision]:
    decision = Decision(TargetSource.compiler_name, argv0_target)
    return give(
        [WD, f"--target={argv0_target}", *args],
        decision,
        entry=True,
        setting=Path("/s"),
        host=_host,
        sysroot_read=_read,
    )


def test_a_parse_made_again_without_the_target_is_made_without_the_sysroot() -> None:
    """Without the entry's CPU flags, the parse keeps its target and the sysroot given
    for it; without the target (``target_refused``), the sysroot goes with it, and the
    decision says none was given, the inserted argument remembered."""
    args, decision = _given(["-mcpu=cortex-r52plus", "-mcmse"])
    inserted = f"--sysroot={Path('/s')}"
    [(flags_args, flags), (target_args, refused)] = again(args, decision)
    assert inserted in flags_args
    assert "--target=arm-none-eabi" in flags_args
    assert flags.sysroot == decision.sysroot
    assert flags.sysroot.source is SysrootSource.setting
    assert inserted not in target_args
    assert "--target=arm-none-eabi" not in target_args
    assert refused.unmodelled is not None
    assert refused.unmodelled.why is NotRead.target_refused
    assert refused.sysroot == Sysroot(inserted=inserted)
    assert refused.sysroot.source is SysrootSource.none
    assert refused.sysroot.dir is None


def test_an_entrys_own_sysroot_is_kept_by_every_parse_made_again() -> None:
    """An entry's own ``--sysroot`` is its own argument: a parse made without the
    declared target keeps it, as it keeps every other argument of the entry's."""
    args, decision = _given(["-mcmse", "--sysroot=/own"])
    assert decision.sysroot == Sysroot(SysrootSource.entry, "/own")
    [(without, refused)] = again(args, decision)
    assert "--sysroot=/own" in without
    assert refused.sysroot == decision.sysroot


def test_a_refused_command_lists_no_inserted_sysroot() -> None:
    """A command libclang refuses is listed as the entry gives it: without the
    ``--sysroot=`` the engine inserted, also when the decision that reports it was made
    again without the target, which dropped it (it remembers the argument)."""
    args, decision = _given(["-std=gnu2y"])
    [(_, refused)] = again(args, decision)
    for reported in (decision, refused):
        command = reported.after_every_refusal(args, command=True).command
        assert command == ("-std=gnu2y",), reported


# --- the setting -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [("/opt/newlib", Path("/opt/newlib")), ("newlib", Path("newlib")), ("", None)],
)
def test_the_sysroot_setting_is_read(value: str, expected: Path | None) -> None:
    """``[preprocessor] sysroot`` is a path; ``""`` is unset."""
    config = convert_analyse_config({"preprocessor": {"sysroot": value}})
    assert config.preprocessor is not None
    assert config.preprocessor.sysroot == expected
    unset = convert_analyse_config({"preprocessor": {}})
    assert unset.preprocessor is not None
    assert unset.preprocessor.sysroot is None


def test_a_sysroot_setting_that_is_not_a_string_is_rejected() -> None:
    with pytest.raises(TypeError, match=r"\[preprocessor\] sysroot must be a string"):
        convert_analyse_config({"preprocessor": {"sysroot": ["/opt/newlib"]}})


def test_a_relative_sysroot_resolves_against_the_configuration_file(
    tmp_path: Path,
) -> None:
    """A relative ``sysroot`` resolves against the configuration file's directory, as
    ``resource_dir`` does, not against the process's working directory."""
    base = tmp_path / "cfgdir"
    out = anchor_preproc_paths(PreprocessorConfig(sysroot=Path("newlib")), base)
    assert out.sysroot == (base / "newlib").resolve()
    assert anchor_preproc_paths(PreprocessorConfig(), base).sysroot is None


# --- through the engine ----------------------------------------------------------------

#: a source that names which C library its ``<stdio.h>`` came from
MAIN = (
    "#include <stdio.h>\n"
    "// @Always, IMPL_ALWAYS, impl\n"
    "#ifdef __NEWLIB__\n"
    "// @newlib, IMPL_NEWLIB, impl\n"
    "#elif defined(__OWN_LIBC__)\n"
    "// @own, IMPL_OWN, impl\n"
    "#else\n"
    "// @other, IMPL_OTHER, impl\n"
    "#endif\n"
)

#: every marker of :data:`MAIN`: the file read as written
ALL = {"IMPL_ALWAYS", "IMPL_NEWLIB", "IMPL_OWN", "IMPL_OTHER"}


def _fake_sysroot(root: Path, name: str, macro: str) -> Path:
    """A sysroot holding ``include/stdio.h`` that defines ``macro``, and an
    ``include/newlib.h``, under ``root/name``; its path."""
    sysroot = root / name
    (sysroot / "include").mkdir(parents=True)
    (sysroot / "include" / "stdio.h").write_text(f"#pragma once\n#define {macro} 1\n")
    (sysroot / "include" / "newlib.h").write_text("#pragma once\n")
    return sysroot


class _Run:
    """One libclang run: the ids extracted, the warnings, and the decision each file
    was read with (as :meth:`SourceAnalyse._warn_target` is given it)."""

    def __init__(self) -> None:
        self.ids: set[str] = set()
        self.warnings: list[tuple[str, str]] = []
        self.decisions: dict[str, Decision] = {}
        self.analyse: SourceAnalyse | None = None


def _run(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    files: dict[str, str],
    entries: list[tuple[str, list[str]]] | None,
    *,
    sysroot: Path | None,
    setting: str | None = None,
    analysed: list[str] | None = None,
) -> _Run:
    """Write ``files`` under ``root`` and a compilation database of ``entries`` (each
    a file and its compiler and flags, compiled with ``-c`` in ``root``; ``None``: no
    database), and run the libclang engine over ``analysed`` (default: every file)."""
    for name, text in files.items():
        (root / name).write_text(text)
    db = None
    if entries is not None:
        db = root / "compile_commands.json"
        db.write_text(
            json.dumps(
                [
                    {
                        "directory": str(root),
                        "file": name,
                        "arguments": [*argv, "-c", name],
                    }
                    for name, argv in entries
                ]
            )
        )
    run = _Run()
    recorder = _RecordingLogger()
    monkeypatch.setattr(analyse_module, "logger", recorder)
    warn = SourceAnalyse._warn_target

    def recording(
        self: SourceAnalyse,
        path: Path,
        decision: Decision,
        read_for: str,
        *,
        includer: bool,
    ) -> None:
        run.decisions[path.name] = decision
        warn(self, path, decision, read_for, includer=includer)

    monkeypatch.setattr(SourceAnalyse, "_warn_target", recording)
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / name for name in (analysed or list(files))],
            src_dir=root,
            comment_type=CommentType.cpp,
            get_oneline_needs=True,
            preprocessor=PreprocessorConfig(
                compile_commands=db, std="c11", target=setting, sysroot=sysroot
            ),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    run.ids = {need.need["id"] for need in analyse.oneline_needs}
    run.warnings = recorder.warnings
    run.analyse = analyse
    return run


def test_the_setting_gives_a_cross_entry_its_c_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The newlib case of useblocks/ubcode#4870: an ``arm-none-eabi-gcc`` entry with no
    sysroot of its own. With the setting, ``<stdio.h>`` is the sysroot's,
    ``__NEWLIB__`` is defined, the arm the build compiles is read and the ``#else`` one
    left out. Without it, the reading before the setting: ``<stdio.h>`` is not found and
    the ``#else`` arm is read."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    entries = [("main.c", ["arm-none-eabi-gcc"])]
    run = _run(root, monkeypatch, {"main.c": MAIN}, entries, sysroot=newlib)
    assert run.ids == {"IMPL_ALWAYS", "IMPL_NEWLIB"}
    assert run.warnings == []
    decision = run.decisions["main.c"]
    assert decision.source is TargetSource.compiler_name
    assert decision.sysroot.source is SysrootSource.setting
    assert decision.sysroot.dir == str(newlib)

    run = _run(root, monkeypatch, {"main.c": MAIN}, entries, sysroot=None)
    assert run.ids == {"IMPL_ALWAYS", "IMPL_OTHER"}
    assert run.decisions["main.c"].sysroot == NONE


@pytest.mark.parametrize(
    ("own", "read", "source", "reported"),
    [
        pytest.param(
            ["--sysroot=OWN"], "IMPL_OWN", "entry", "OWN", id="sysroot_joined"
        ),
        pytest.param(
            ["--sysroot", "OWN"], "IMPL_OWN", "entry", "OWN", id="sysroot_separate"
        ),
        pytest.param(
            ["-isysroot", "OWN"], "IMPL_NEWLIB", "setting", "NEWLIB", id="isysroot"
        ),
        pytest.param(
            ["-isysrootOWN"],
            "IMPL_NEWLIB",
            "setting",
            "NEWLIB",
            id="isysroot_joined",
        ),
        pytest.param(
            ["--sysroot=OWN", "-isysroot", "NEWLIB"],
            "IMPL_OWN",
            "entry",
            "OWN",
            id="sysroot_beside_isysroot",
        ),
        pytest.param(["-nostdinc"], "IMPL_OTHER", "entry", None, id="nostdinc"),
        pytest.param(
            ["--no-standard-includes"],
            "IMPL_OTHER",
            "entry",
            None,
            id="no_standard_includes",
        ),
        pytest.param(["-nostdlibinc"], "IMPL_OTHER", "entry", None, id="nostdlibinc"),
        pytest.param(
            ["-isystem", "OWN/include"], "IMPL_OWN", "setting", "NEWLIB", id="isystem"
        ),
        pytest.param(
            ["-isystemOWN/include"],
            "IMPL_OWN",
            "setting",
            "NEWLIB",
            id="isystem_joined",
        ),
    ],
)
def test_an_entrys_own_system_headers_are_not_overridden(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    own: list[str],
    read: str,
    source: str,
    reported: str | None,
) -> None:
    """An entry that replaces or removes its implicit system directories is never
    overridden by the setting: its own ``--sysroot`` (joined or separate, also beside
    an ``-isysroot``), or ``-nostdinc`` / ``--no-standard-includes`` /
    ``-nostdlibinc`` keeps its own reading.

    An ``-isysroot`` alone, for this target (not Apple's), is not one of them: GCC
    keeps reading its own C library, and libclang does not search the ``-isysroot``
    directory for headers, so the setting is given beside it and newlib's
    ``<stdio.h>`` is read.

    An entry's ``-isystem`` (joined or separate) replaces nothing: the build searches it
    first and still finds its C library after it, so the setting is given beside it,
    and the entry's own directory still wins: its ``<stdio.h>`` is read."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    own_root = str(_fake_sysroot(root, "own", "__OWN_LIBC__"))
    argv = ["arm-none-eabi-gcc", *(flag.replace("OWN", own_root) for flag in own)]
    run = _run(root, monkeypatch, {"main.c": MAIN}, [("main.c", argv)], sysroot=newlib)
    assert run.ids == {"IMPL_ALWAYS", read}
    sysroot = run.decisions["main.c"].sysroot
    assert sysroot.source == source
    expected = (
        None
        if reported is None
        else reported.replace("OWN", own_root).replace("NEWLIB", str(newlib))
    )
    assert sysroot.dir == expected


def test_an_apple_entrys_isysroot_is_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """For an Apple target ``-isysroot`` is the SDK, the entry's own: the setting is not
    given, and the SDK's ``<stdio.h>`` is read (with the setting beside it clang would
    read the SDK's all the same, measured, so only the decision tells the two apart).
    On an arm64 macOS machine the target is the machine's own, for which libclang does
    not read the setting beside ``-isysroot`` either: the same decision."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    sdk = root / "sdk" / "usr" / "include"
    sdk.mkdir(parents=True)
    (sdk / "stdio.h").write_text("#pragma once\n#define __OWN_LIBC__ 1\n")
    argv = ["clang", "--target=arm64-apple-macos14", "-isysroot", str(root / "sdk")]
    run = _run(root, monkeypatch, {"main.c": MAIN}, [("main.c", argv)], sysroot=newlib)
    assert run.ids == {"IMPL_ALWAYS", "IMPL_OWN"}
    assert run.decisions["main.c"].sysroot == Sysroot(
        SysrootSource.entry, str(root / "sdk")
    )


def test_a_generic_elf_entrys_isysroot_is_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``x86_64-elf-gcc``: a target that is not Apple's, for which libclang does not
    read the setting's sysroot beside an ``-isysroot`` (measured: it reads the
    ``-isysroot`` directory): the entry's ``-isysroot`` is its own, the setting is not
    given, and the ``-isysroot`` directory's ``<stdio.h>`` is read."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    sdk = root / "own" / "usr" / "include"
    sdk.mkdir(parents=True)
    (sdk / "stdio.h").write_text("#pragma once\n#define __OWN_LIBC__ 1\n")
    argv = ["x86_64-elf-gcc", "-isysroot", str(root / "own")]
    run = _run(root, monkeypatch, {"main.c": MAIN}, [("main.c", argv)], sysroot=newlib)
    assert run.ids == {"IMPL_ALWAYS", "IMPL_OWN"}
    decision = run.decisions["main.c"]
    assert decision.declared == "x86_64-elf"
    assert decision.sysroot == Sysroot(SysrootSource.entry, str(root / "own"))


@pytest.mark.parametrize(
    "triple", ["aarch64-apple-driverkit23", "x86_64-scei-ps4", "amdgcn-amd-amdhsa"]
)
def test_an_entrys_isysroot_stays_its_own_where_the_setting_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, triple: str
) -> None:
    """Targets whose driver reads an ``-isysroot`` under directories of its own
    (DriverKit, PS4) or whose parse fails on an error of its own (``amdgcn-amd-amdhsa``):
    the setting is not read beside the entry's ``-isysroot``, so the ``-isysroot`` stays
    the entry's own and the setting is not given, whatever else the parse finds. (A
    probe asking only whether an ``-isysroot`` directory is searched answered these
    wrongly, and gave them the setting.)"""
    if not target.modelled_by(triple):
        pytest.skip(f"the loaded libclang does not model {triple}")
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    own_root = str(_fake_sysroot(root, "own", "__OWN_LIBC__"))
    argv = ["clang", f"--target={triple}", "-isysroot", own_root]
    run = _run(root, monkeypatch, {"main.c": MAIN}, [("main.c", argv)], sysroot=newlib)
    assert "IMPL_NEWLIB" not in run.ids
    assert run.decisions["main.c"].sysroot == Sysroot(SysrootSource.entry, own_root)


@pytest.mark.skipif(
    sys.platform != "linux", reason="measured for the machine's own target on Linux"
)
def test_a_host_entrys_isysroot_names_no_sysroot_on_linux(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``gcc -isysroot d``: no declared target, read for the machine itself, whose
    libclang driver on Linux reads ``--sysroot`` beside ``-isysroot``: the entry's
    sysroot is none (not its own), and nothing else changes: a host parse takes no
    setting, and the machine's own ``<stdio.h>`` is read."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    own_root = str(_fake_sysroot(root, "own", "__OWN_LIBC__"))
    run = _run(
        root,
        monkeypatch,
        {"main.c": MAIN},
        [("main.c", ["gcc", "-isysroot", own_root])],
        sysroot=newlib,
    )
    assert run.ids == {"IMPL_ALWAYS", "IMPL_OTHER"}
    decision = run.decisions["main.c"]
    assert decision.source is TargetSource.host
    assert decision.sysroot == NONE


def test_an_entrys_isysroot_without_the_setting_names_no_sysroot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no setting, a cross entry whose only system-header flag is ``-isysroot``
    (its target not Apple's) is read as before, its ``<stdio.h>`` not found, and its
    sysroot is none, not the entry's: what would give it its C library is the
    setting."""
    root = tmp_path.resolve()
    own_root = str(_fake_sysroot(root, "own", "__OWN_LIBC__"))
    argv = ["arm-none-eabi-gcc", "-isysroot", own_root]
    run = _run(root, monkeypatch, {"main.c": MAIN}, [("main.c", argv)], sysroot=None)
    assert run.ids == {"IMPL_ALWAYS", "IMPL_OTHER"}
    assert run.decisions["main.c"].sysroot == NONE


@pytest.mark.skipif(
    not (sys.platform == "linux" and platform.machine() == "x86_64"),
    reason="x86_64-redhat-linux is the host's machine on an x86-64 Linux machine only",
)
def test_a_vendor_named_native_entry_ignores_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Red Hat GCC's name, ``x86_64-redhat-linux-gcc``, carries a triple with no
    environment, which libclang reads as the machine's own on an x86-64 Linux machine:
    the entry is not a cross one and is not given the setting, so the fake sysroot's
    ``__NEWLIB__`` is not defined and the machine's own ``<stdio.h>`` is read."""
    own = target._probe([])
    assert own is not None
    if target.triple_of(own) != "x86_64-unknown-linux-gnu":
        pytest.skip(f"this libclang's own triple is {target.triple_of(own)}")
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": MAIN},
        [("main.c", ["x86_64-redhat-linux-gcc"])],
        sysroot=newlib,
    )
    assert "IMPL_NEWLIB" not in run.ids
    decision = run.decisions["main.c"]
    assert decision.source is TargetSource.compiler_name
    assert decision.declared == "x86_64-redhat-linux"
    assert decision.sysroot == NONE


@pytest.mark.parametrize(
    "spelling", [["-isystem", "vendor"], ["-isystemvendor"]], ids=["separate", "joined"]
)
def test_an_entrys_vendor_isystem_still_takes_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spelling: list[str]
) -> None:
    """The CMake case (``SYSTEM`` include directories, a vendor SDK's or CMSIS's): an
    entry's ``-isystem`` directory that holds no C library. The build searches it first
    and then its own C library, newlib; so does the parse given the setting beside it.
    Blocking the setting on ``-isystem`` would read the ``#else`` arm."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    (root / "vendor").mkdir()
    (root / "vendor" / "cmsis.h").write_text("#pragma once\n")
    run = _run(
        root,
        monkeypatch,
        {"main.c": f"#include <cmsis.h>\n{MAIN}"},
        [("main.c", ["arm-none-eabi-gcc", *spelling])],
        sysroot=newlib,
    )
    assert run.ids == {"IMPL_ALWAYS", "IMPL_NEWLIB"}
    assert run.warnings == []
    assert run.decisions["main.c"].sysroot.source is SysrootSource.setting


#: a C++ source that names which headers its sysroot gave it: the C library's
#: ``<stdio.h>``, and a GNU toolchain's C++ ``<vector>``
CPP_MAIN = (
    "#include <stdio.h>\n"
    "#include <vector>\n"
    "#ifdef __NEWLIB__\n// @newlib, IMPL_CPP_NEWLIB, impl\n"
    "#else\n// @other, IMPL_CPP_OTHER, impl\n#endif\n"
    "#ifdef _GLIBCXX_VECTOR\n// @vector, IMPL_CPP_VECTOR, impl\n"
    "#else\n// @no vector, IMPL_CPP_NO_VECTOR, impl\n#endif\n"
)


def test_a_cross_cpp_entry_finds_the_c_library_but_no_gnu_cpp_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A measurement the docs state (libclang 18.1.1): a C++ entry for a bare-metal
    target (``arm-none-eabi-g++``) given a GNU toolchain's sysroot finds its C library
    (``include/stdio.h``) but not its C++ standard headers
    (``include/c++/<version>/vector``): clang's bare-metal driver looks for libc++
    under ``include/c++/v1``. So an ``#if`` on what ``<vector>`` defines is read as
    without it. A libclang that finds it turns this red: then correct the docs
    (:ref:`preprocessor_sysroot`)."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    (newlib / "include" / "c++" / "13.2.1").mkdir(parents=True)
    (newlib / "include" / "c++" / "13.2.1" / "vector").write_text(
        "#pragma once\n#define _GLIBCXX_VECTOR 1\n"
    )
    run = _run(
        root,
        monkeypatch,
        {"main.cpp": CPP_MAIN},
        [("main.cpp", ["arm-none-eabi-g++"])],
        sysroot=newlib,
    )
    assert run.ids == {"IMPL_CPP_NEWLIB", "IMPL_CPP_NO_VECTOR"}
    assert run.decisions["main.cpp"].sysroot.source is SysrootSource.setting


def test_a_refused_target_drops_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A declared target clang refuses even without the CPU flags (``arm-none-eabi``
    with ``-mcmse``, ``target_refused``) is dropped for the parse made again, for the
    comments only, and the setting's sysroot with it: the file is read as written, and
    the decision says no sysroot was given."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": MAIN},
        [("main.c", ["arm-none-eabi-gcc", "-mcmse"])],
        sysroot=newlib,
    )
    assert run.ids == ALL
    decision = run.decisions["main.c"]
    assert decision.not_read() == ("target_refused", "arm-none-eabi")
    assert decision.sysroot.source is SysrootSource.none
    assert decision.sysroot.dir is None
    [(message, subtype)] = run.warnings
    assert subtype == "preprocessor_target_unknown"
    assert "sysroot" not in message


def test_a_refused_cpu_keeps_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CPU clang refuses with the target (``-mcpu=cortex-r52plus``,
    ``flags_refused``) is left out of the parse made again, which keeps the target, and
    the setting's sysroot with it: newlib's ``<stdio.h>`` is read."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": MAIN},
        [("main.c", ["arm-none-eabi-gcc", "-mcpu=cortex-r52plus"])],
        sysroot=newlib,
    )
    assert run.ids == {"IMPL_ALWAYS", "IMPL_NEWLIB"}
    decision = run.decisions["main.c"]
    assert decision.not_read() == ("flags_refused", "arm-none-eabi")
    assert decision.sysroot.source is SysrootSource.setting
    assert decision.sysroot.dir == str(newlib)


def test_a_refused_commands_warning_lists_no_inserted_sysroot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command libclang refuses whatever the target (``-std=gnu2y``) is reported with
    the entry's arguments as the entry gives them: the ``--sysroot=`` the engine
    inserted is not among them, nor is its ``--target=``."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": MAIN},
        [("main.c", ["arm-none-eabi-gcc", "-std=gnu2y"])],
        sysroot=newlib,
    )
    assert run.ids == ALL
    [message] = [
        message
        for message, subtype in run.warnings
        if subtype == "preprocessor_parse_refused"
    ]
    assert "it does not take (libclang does not say which): `-std=gnu2y`." in message
    assert "--sysroot" not in message
    assert "--target" not in message


@pytest.mark.parametrize("compiler", ["gcc", "cc"])
def test_a_host_entry_ignores_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, compiler: str
) -> None:
    """A parse read for the machine the analysis runs on never takes the setting: a
    native compiler's entry names no target, and its ``<stdio.h>`` is the machine's
    (whatever that is, it is not the fake newlib)."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root, monkeypatch, {"main.c": MAIN}, [("main.c", [compiler])], sysroot=newlib
    )
    assert "IMPL_NEWLIB" not in run.ids
    decision = run.decisions["main.c"]
    assert decision.source is TargetSource.host
    assert decision.sysroot == NONE


@pytest.mark.skipif(
    not (sys.platform == "linux" and platform.machine() == "x86_64"),
    reason="x86_64-linux-gnu is the host's own triple on an x86-64 Linux machine only",
)
def test_a_declared_target_that_is_the_hosts_ignores_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A target declared by the build that is the machine's own is not a cross target
    either: a Debian-style native ``x86_64-linux-gnu-gcc``, on an x86-64 Linux machine,
    reads its compiler's name's target, the host's, and keeps the machine's
    ``<stdio.h>``."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": MAIN},
        [("main.c", ["x86_64-linux-gnu-gcc"])],
        sysroot=newlib,
    )
    assert "IMPL_NEWLIB" not in run.ids
    decision = run.decisions["main.c"]
    assert decision.source is TargetSource.compiler_name
    assert decision.sysroot == NONE


#: a header that names which C library its ``<stdio.h>`` came from
BOARD = (
    "#pragma once\n#include <stdio.h>\n"
    "#ifdef __NEWLIB__\n// @newlib, IMPL_H_NEWLIB, impl\n"
    "#else\n// @other, IMPL_H_OTHER, impl\n#endif\n"
)

INCLUDES_BOARD = '#include "board.h"\nint main(void) { return 0; }\n'


@pytest.mark.parametrize(
    ("with_setting", "expected"), [(True, "IMPL_H_NEWLIB"), (False, "IMPL_H_OTHER")]
)
def test_a_header_read_through_its_includer_takes_the_includers_sysroot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    with_setting: bool,
    expected: str,
) -> None:
    """A header read through the entry that includes it is read in that entry's parse,
    which takes the setting: its newlib arm is read; the unit it is read through
    records the sysroot."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": INCLUDES_BOARD, "board.h": BOARD},
        [("main.c", ["arm-none-eabi-gcc"])],
        sysroot=newlib if with_setting else None,
    )
    assert run.ids == {expected}
    assert run.analyse is not None
    [record] = run.analyse.unit_memo.values()
    if with_setting:
        assert record.decision.sysroot.source is SysrootSource.setting
        assert record.decision.sysroot.dir == str(newlib)
    else:
        assert record.decision.sysroot == NONE


def test_a_header_whose_includer_drops_the_setting_is_read_as_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A header whose only includer's target clang refuses (``-mcmse``,
    ``target_refused``) is read as written, by no parse that took the setting: the
    decision that includer's parse ended with dropped it."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"refused.c": INCLUDES_BOARD.replace("board.h", "rboard.h"), "rboard.h": BOARD},
        [("refused.c", ["arm-none-eabi-gcc", "-mcmse"])],
        sysroot=newlib,
    )
    assert run.ids == {"IMPL_H_NEWLIB", "IMPL_H_OTHER"}
    assert run.analyse is not None
    [record] = run.analyse.unit_memo.values()
    assert record.decision.not_read() == ("target_refused", "arm-none-eabi")
    assert record.decision.sysroot.source is SysrootSource.none


LONE = (
    "#pragma once\n#if __has_include(<newlib.h>)\n// @has, IMPL_L_HAS, impl\n"
    "#else\n// @not, IMPL_L_NOT, impl\n#endif\n"
)


@pytest.mark.parametrize(
    ("setting", "expected", "source"),
    [
        ("arm-none-eabi", "IMPL_L_HAS", SysrootSource.setting),
        (None, "IMPL_L_NOT", SysrootSource.none),
    ],
    ids=["cross_target", "host"],
)
def test_a_header_no_entry_includes_takes_the_setting_with_a_cross_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    setting: str | None,
    expected: str,
    source: SysrootSource,
) -> None:
    """A header no entry includes is read with the ``[preprocessor]`` table, for the
    ``target`` setting: a cross one takes the sysroot setting too, so its
    ``__has_include(<newlib.h>)`` (a condition that reading decides) is decided as the
    build decides it. Without a ``target`` setting it is read for the machine the
    analysis runs on, and the sysroot is not given."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": "int main(void) { return 0; }\n", "lone.h": LONE},
        [("main.c", ["arm-none-eabi-gcc"])],
        sysroot=newlib,
        setting=setting,
    )
    assert run.ids == {expected}
    assert run.decisions["lone.h"].sysroot.source is source


def test_a_file_no_entry_applies_to_takes_the_setting_with_a_cross_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file no compilation database applies to is read with the ``[preprocessor]``
    table, for the ``target`` setting, and takes the sysroot setting when that target
    is a cross one."""
    root = tmp_path.resolve()
    newlib = _fake_sysroot(root, "newlib", "__NEWLIB__")
    run = _run(
        root,
        monkeypatch,
        {"main.c": MAIN},
        None,
        sysroot=newlib,
        setting="arm-none-eabi",
    )
    assert run.ids == {"IMPL_ALWAYS", "IMPL_NEWLIB"}
    decision = run.decisions["main.c"]
    assert decision.source is TargetSource.setting
    assert decision.sysroot.source is SysrootSource.setting


def test_without_the_setting_every_entry_is_parsed_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unset, an entry's arguments are exactly those the target decision makes, and so
    is its decision but for the entry's own system headers, which it names: no
    argument is added to any parse, cross, own or host."""
    root = tmp_path.resolve()
    entries = [
        ("cross.c", ["arm-none-eabi-gcc", "-isystem", "vendor"]),
        ("own.c", ["arm-none-eabi-gcc", "--sysroot=/own"]),
        ("host.c", ["gcc"]),
    ]
    run = _run(
        root, monkeypatch, {name: MAIN for name, _ in entries}, entries, sysroot=None
    )
    assert run.analyse is not None
    database = root / "compile_commands.json"
    read = run.analyse._entries_for(database)
    assert read is not None
    assert len(read) == len(entries)
    for (path, _ordinal, args, decision), (_, entry) in zip(
        read, compile_db.load_entries(database), strict=True
    ):
        decided_args, decided = target.decide(
            entry.args,
            entry=True,
            compiler=entry.compiler_target,
            modelled=target.modelled_by,
            reads_the_rest=target.reads_the_rest,
        )
        assert args == decided_args
        assert replace(decision, sysroot=NONE) == decided
        own = path.name == "own.c"
        assert (decision.sysroot.source is SysrootSource.entry) is own


# --- through a Sphinx build -----------------------------------------------------------

#: a ``src-trace`` project whose database (in ``build/``) compiles ``refs.cpp`` for
#: ``arm-none-eabi``, with a fake newlib beside the docs
SYSROOT_PROJECT = {
    "toml_extra": (
        "\n[codelinks.projects.src.analyse.preprocessor]\n"
        'compile_commands = "../build/compile_commands.json"\n'
        'sysroot = "../newlib"\n'
    ),
    "files": {
        "build/compile_commands.json": json.dumps(
            [
                {
                    "directory": "../src",
                    "file": "refs.cpp",
                    "arguments": ["arm-none-eabi-g++", "-c", "refs.cpp"],
                }
            ]
        ),
        "newlib/include/stdio.h": "#pragma once\n#define __NEWLIB__ 1\n",
        "src/refs.cpp": (
            "#include <stdio.h>\n"
            "// @need-ids: REQ_001\nvoid implements_a() {}\n"
            "#ifdef __NEWLIB__\n// @newlib, S_NEWLIB, impl\n"
            "#else\n// @other, S_OTHER, impl\n#endif\n"
        ),
    },
}


def test_a_relative_sysroot_in_ubproject_toml_is_the_builds(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Through ``ubproject.toml`` and a Sphinx build: a relative ``sysroot`` is resolved
    against the configuration file's directory (not the entry's working directory,
    ``src/``, nor the process's), and the newlib arm is the one traced."""
    _project(tmp_path, **SYSROOT_PROJECT)
    app = _build(tmp_path, make_app)
    needs = _json(app)["needs"]
    assert "S_NEWLIB" in needs
    assert "S_OTHER" not in needs


def test_a_relative_sysroot_in_an_inherited_table_is_the_base_files(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """A ``[codelinks]`` table that ``ubproject.toml`` inherits through ``extend``
    resolves ``sysroot`` where it resolves its other paths: at the directory of the
    file the table came from. ``sysroot = "newlib"`` in ``shared/base.toml`` is
    ``shared/newlib``, not the ``docs/newlib`` beside the file the build names (there
    is none, and with no ``<stdio.h>`` the other arm would be the one traced).
    ``shared/`` sits beside ``docs/``, so the table's ``../`` paths name the same
    files from either directory and only ``sysroot`` tells the two apart."""
    _project(tmp_path, **SYSROOT_PROJECT)
    docs, shared = tmp_path / "docs", tmp_path / "shared"
    table = (docs / "ubproject.toml").read_text(encoding="utf-8")
    assert 'sysroot = "../newlib"' in table
    shared.mkdir()
    (shared / "base.toml").write_text(
        table.replace('sysroot = "../newlib"', 'sysroot = "newlib"'), encoding="utf-8"
    )
    (docs / "ubproject.toml").write_text(
        'extend = "../shared/base.toml"\n', encoding="utf-8"
    )
    shutil.move(tmp_path / "newlib", shared / "newlib")

    app = _build(tmp_path, make_app)

    needs = _json(app)["needs"]
    assert "S_NEWLIB" in needs
    assert "S_OTHER" not in needs


def test_an_environment_pickled_at_env_version_11_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """The extension declares ``env_version`` 12 or later, and an environment pickled at 11 is
    not loaded: the build discards it and reads every document again. (It proves the
    bump takes effect, not that an environment at 11 would be read wrongly: its unit
    records' target decisions carry no sysroot.)"""
    _project(tmp_path, **SYSROOT_PROJECT)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 12
    env.version["sphinx_codelinks"] = 11
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(tmp_path, make_app, freshenv=False)

    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )


#: :data:`SYSROOT_PROJECT` whose entry carries an ``-isysroot`` of its own, a
#: directory with a ``<stdio.h>`` that is not newlib's
ISYSROOT_PROJECT = {
    "toml_extra": SYSROOT_PROJECT["toml_extra"],
    "files": {
        **SYSROOT_PROJECT["files"],
        "build/compile_commands.json": json.dumps(
            [
                {
                    "directory": "../src",
                    "file": "refs.cpp",
                    "arguments": [
                        "arm-none-eabi-g++",
                        "-isysroot",
                        "../own",
                        "-c",
                        "refs.cpp",
                    ],
                }
            ]
        ),
        "own/include/stdio.h": "#pragma once\n#define OWN_LIBC 1\n",
    },
}


def test_an_entrys_isysroot_takes_the_setting_and_a_second_build_reads_nothing(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Through a Sphinx build: an ``arm-none-eabi-g++`` entry with an ``-isysroot`` of
    its own is given the setting beside it, and the newlib arm is the one traced. An
    incremental build with nothing changed reads no document again."""
    _project(tmp_path, **ISYSROOT_PROJECT)
    app = _build(tmp_path, make_app)
    needs = _json(app)["needs"]
    assert "S_NEWLIB" in needs
    assert "S_OTHER" not in needs

    app = _build(tmp_path, make_app, freshenv=False)
    assert "0 changed" in strip_colors(app._status.getvalue())
    assert "S_NEWLIB" in _json(app)["needs"]


def test_an_environment_pickled_at_env_version_16_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """An environment of ``env_version`` 16 holds what an entry with an ``-isysroot``
    of its own, or a compiler named for a Linux triple with no environment
    (``x86_64-redhat-linux-gcc``), read before the rules changed which parses take the
    ``sysroot`` setting. Nothing in the sources or the configuration changed, and no
    record keys a document by its parses' arguments: ``env_version`` 17 is what has the
    build discard it and read every document again."""
    _project(tmp_path, **ISYSROOT_PROJECT)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 17
    env.version["sphinx_codelinks"] = 16
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(tmp_path, make_app, freshenv=False)

    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )


#: :data:`SYSROOT_PROJECT` whose entry's compiler is named for a Linux triple with no
#: environment, a Red Hat GCC's
VENDOR_NAMED_PROJECT = {
    "toml_extra": SYSROOT_PROJECT["toml_extra"],
    "files": {
        **SYSROOT_PROJECT["files"],
        "build/compile_commands.json": json.dumps(
            [
                {
                    "directory": "../src",
                    "file": "refs.cpp",
                    "arguments": ["x86_64-redhat-linux-g++", "-c", "refs.cpp"],
                }
            ]
        ),
    },
}


@pytest.mark.skipif(
    not (sys.platform == "linux" and platform.machine() == "x86_64"),
    reason="x86_64-redhat-linux is the host's machine on an x86-64 Linux machine only",
)
def test_a_vendor_named_native_entry_ignores_the_setting_and_a_second_build_reads_nothing(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Through a Sphinx build: an ``x86_64-redhat-linux-g++`` entry on an x86-64 Linux
    machine is the machine itself, takes no sysroot, and the newlib arm is not traced.
    An incremental build with nothing changed reads no document again."""
    own = target._probe([])
    assert own is not None
    if target.triple_of(own) != "x86_64-unknown-linux-gnu":
        pytest.skip(f"this libclang's own triple is {target.triple_of(own)}")
    _project(tmp_path, **VENDOR_NAMED_PROJECT)
    app = _build(tmp_path, make_app)
    needs = _json(app)["needs"]
    assert "S_OTHER" in needs
    assert "S_NEWLIB" not in needs

    app = _build(tmp_path, make_app, freshenv=False)
    assert "0 changed" in strip_colors(app._status.getvalue())
    assert "S_OTHER" in _json(app)["needs"]
