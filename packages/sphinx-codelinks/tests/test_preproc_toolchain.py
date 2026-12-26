"""A sysroot derived from the compiler's path (``analyse/preproc/toolchain.py``): a
bare-metal GNU toolchain's C library, found beside the compiler an entry names, for an
entry with no ``sysroot`` setting.

A cross entry such as ``/opt/gcc-arm/bin/arm-none-eabi-gcc -c main.c`` names the
toolchain installation itself: GCC finds newlib's ``<stdio.h>`` at a fixed place beside
its own (symlink-resolved) binary, ``<bin>/../arm-none-eabi/include`` (the Arm GNU
toolchain) or ``<bin>/../lib/arm-none-eabi/include`` (Debian and Ubuntu). libclang,
given no sysroot, finds none. So, where the ``sysroot`` setting would be given and is
not set, the directory beside the compiler is given in its place, reported
``compiler``.

Each test builds a fake toolchain under its temporary directory: an empty compiler
file and an ``include/stdio.h`` defining a macro. The shared extraction cases of
``tests/data/extraction/preproc_target.yaml`` pin the markers; these tests pin the
rules one by one, the symlink cases (Unix only), the scope table both tools carry, and
the Sphinx builds that see a toolchain appear, go or move.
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
from sphinx_codelinks.analyse.preproc import target, toolchain
from sphinx_codelinks.analyse.preproc.sysroot import SysrootSource, give
from sphinx_codelinks.analyse.preproc.target import Decision, TargetSource, again
from sphinx_codelinks.config import PreprocessorConfig, SourceAnalyseConfig
from sphinx_codelinks.source_discover.config import CommentType

from .test_need_id_refs import _build, _json, _project

UNIX = pytest.mark.skipif(
    sys.platform == "win32", reason="symlinks need privileges on Windows"
)

# --- THE SHARED SCOPE TABLE -------------------------------------------------------------

#: ``(triple, NAME rule, in scope)``: both tools carry these rows, row for row, as one
#: test of the NAME rule alone and one of the whole predicate against the loaded
#: libclang. In scope = the NAME rule (the last component of the triple starts with
#: ``eabi`` or ``elf``) AND the evidence (libclang reads ``<S>/include`` under
#: ``--sysroot=<S>`` and not ``<S>/usr/include``), measured with libclang 18.1.1.
SHARED_SCOPE_TABLE = [
    # read <S>/include, not <S>/usr/include
    ("arm-none-eabi", True, True),
    ("arm-none-eabihf", True, True),
    ("armv7m-none-eabi", True, True),
    ("thumbv7em-none-eabihf", True, True),
    ("arm-eabi", True, True),
    ("aarch64-none-elf", True, True),
    ("riscv64-unknown-elf", True, True),
    ("riscv32-unknown-elf", True, True),
    ("powerpc-eabi", True, True),
    ("csky-none-elf", True, True),
    ("arm-zephyr-eabi", True, True),
    ("riscv64-zephyr-elf", True, True),
    # generic ELF: <S>/usr/include, not <S>/include (the evidence says no)
    ("x86_64-elf", True, False),
    ("i686-elf", True, False),
    ("x86_64-unknown-elf", True, False),
    ("mips-elf", True, False),
    ("m68k-elf", True, False),
    ("sparc-elf", True, False),
    ("arc-elf32", True, False),
    ("loongarch64-unknown-elf", True, False),
    # neither
    ("msp430-elf", True, False),
    # a parse libclang refuses: the evidence fails SAFE
    ("xtensa-esp32-elf", True, False),
    ("nios2-elf", True, False),
    ("tricore-elf", True, False),
    ("rx-elf", True, False),
    ("sh-elf", True, False),
    ("microblaze-elf", True, False),
    # Linux: both read; the NAME rule says no (a `none` component is not enough)
    ("arm-none-linux-gnueabihf", False, False),
    ("aarch64-none-linux-gnu", False, False),
    ("aarch64-linux-gnu", False, False),
    ("arm-linux-gnueabihf", False, False),
    # <S>/include read and not <S>/usr/include: the NAME rule ALONE keeps them out
    ("x86_64-w64-mingw32", False, False),
    ("wasm32-wasi", False, False),
    # the rest
    ("aarch64-unknown-none", False, False),
    ("avr", False, False),
    ("x86_64-unknown-freebsd14", False, False),
    ("arm64-apple-macos14", False, False),
]


@pytest.mark.parametrize(
    ("triple", "name"),
    [pytest.param(t, n, id=t) for t, n, _s in SHARED_SCOPE_TABLE],
)
def test_the_name_rule_the_shared_scope_table(triple: str, name: bool) -> None:
    """The NAME half of the scope (T2): the triple's last ``-`` component, lower-cased,
    starts with ``eabi`` or ``elf``. ``arm-none-linux-gnueabihf`` is the row a rule
    reading any ``none`` component would let in."""
    assert toolchain.bare_metal_name(triple) is name


@pytest.mark.parametrize(
    ("triple", "in_scope"),
    [pytest.param(t, s, id=t) for t, _n, s in SHARED_SCOPE_TABLE],
)
def test_the_whole_scope_the_shared_scope_table(triple: str, in_scope: bool) -> None:
    """The whole predicate against the loaded libclang: the NAME rule and the evidence.
    ``x86_64-w64-mingw32`` and ``wasm32-wasi`` are the rows the evidence alone would let
    in, ``x86_64-elf`` the row the NAME rule alone would let in; the Xtensa-like rows
    are parses libclang refuses, which say "not in scope"."""
    assert toolchain.in_scope(triple, target.bare_metal_sysroot_by) is in_scope


@pytest.mark.parametrize(
    ("triple", "read"),
    [
        ("arm-none-eabi", True),
        ("riscv64-unknown-elf", True),
        ("x86_64-w64-mingw32", True),
        ("wasm32-wasi", True),
        ("x86_64-elf", False),
        ("aarch64-linux-gnu", False),
        ("msp430-elf", False),
        ("xtensa-esp32-elf", False),
    ],
)
def test_the_evidence_alone(triple: str, read: bool) -> None:
    """The evidence half, asked of the loaded libclang in memory: it reads a header from
    ``<S>/include`` under ``--sysroot=<S>`` and none from ``<S>/usr/include``. MinGW
    and WASI pass it (the NAME rule keeps them out); a parse libclang refuses
    (``xtensa-esp32-elf``) does not: every failure is "not in scope"."""
    assert target.bare_metal_sysroot(triple) is read


def test_the_evidence_is_memoised(monkeypatch: pytest.MonkeyPatch) -> None:
    """The evidence is asked once per triple and libclang for the process."""
    asked: list[str | None] = []
    monkeypatch.setattr(target, "_BARE_METAL", {})
    monkeypatch.setattr(
        target, "bare_metal_sysroot", lambda triple: asked.append(triple) or True
    )
    for _ in range(3):
        assert target.bare_metal_sysroot_by("arm-none-eabi")
    assert target.bare_metal_sysroot_by("riscv64-unknown-elf")
    assert asked == ["arm-none-eabi", "riscv64-unknown-elf"]


@pytest.mark.parametrize(
    ("inclusions", "read"),
    [
        pytest.param(["include"], True, id="include_only"),
        pytest.param(["include", "usr/include"], False, id="both"),
        pytest.param(["usr/include"], False, id="usr_include_only"),
        pytest.param([], False, id="neither"),
        pytest.param(["elsewhere"], False, id="a_same_named_header_elsewhere"),
    ],
)
def test_the_evidence_reads_the_inclusions_under_its_sysroot(
    inclusions: list[str], read: bool
) -> None:
    """Positive evidence only: the ``include`` header among the inclusions FROM UNDER
    the probe's sysroot, the ``usr/include`` one not; a header of the same name found
    elsewhere (``CPATH``) is not the probe's."""
    root = target._BARE_METAL_PROBE_DIR
    paths = []
    for where in inclusions:
        if where == "include":
            paths.append(f"{root}/include/{target._BARE_METAL_INCLUDE_HEADER}")
        elif where == "usr/include":
            paths.append(f"{root}/usr/include/{target._BARE_METAL_USR_HEADER}")
        else:
            paths.append(f"/elsewhere/{target._BARE_METAL_INCLUDE_HEADER}")
    assert target.reads_include_not_usr_include(paths) is read


# --- the refusals of the entry's words (T5, A2.1 to A2.5, A3.1 to A3.4) ------------------

# THE SHARED ARGUMENTS TABLE: an entry's words as the database writes them (after its
# compiler), and whether they let a sysroot be derived. Every word is judged on its own,
# also where it is another option's separate value (A3.1).
# Where a row was measured against the Arm GNU Toolchain 13.2.Rel1's GCC, the comment says
# what GCC read: NEWLIB (the default C library), NANO (newlib-nano), PICO (a directory of
# the entry's own holding a picolibc stdio.h), or that GCC refused the command.
# ``--sysroot``, ``-isysroot`` and ``-nostdinc`` derive here and are decided by the
# precedence of :func:`.sysroot.give` (the entry's own system headers win).
SHARED_ARGUMENTS_TABLE = [
    # nothing that selects other headers: GCC NEWLIB
    ("nothing", [], True),
    ("compile_only", ["-c", "f.c"], True),
    ("isystem", ["-isystem", "/p/pico/include"], True),  # GCC PICO, engine PICO
    ("isystem_joined", ["-isystem/p/pico/include"], True),  # GCC PICO
    ("idirafter", ["-idirafter", "/p/pico/include"], True),  # GCC NEWLIB
    ("isysroot", ["-isysroot", "/p/pico"], True),  # the entry's own
    ("sysroot_joined", ["--sysroot=/p/pico"], True),  # the entry's own
    ("sysroot_separate", ["--sysroot", "/p/pico"], True),  # the entry's own
    ("nostdinc", ["-nostdinc"], True),  # the entry's own
    ("nostdlibinc", ["-nostdlibinc"], True),
    ("ffreestanding", ["-ffreestanding"], True),  # GCC NEWLIB
    ("cortex_m4_hard", ["-mcpu=cortex-m4", "-mthumb", "-mfloat-abi=hard"], True),
    ("unrelated", ["-I", "specs"], True),
    # a -Wl, or -Wa, list is one word, starting with no refused prefix: GCC NEWLIB
    ("wl_specs", ["-Wl,--specs=nano.specs"], True),
    ("wa_b", ["-Wa,-B"], True),
    ("wl_response_file", ["-Wl,@x.rsp"], True),  # one word, which GCC does not expand
    ("wa_long", ["-Wa,--x"], True),
    ("xlinker_map", ["-Xlinker", "-Map=out.map"], True),
    # a separate value is judged as a word too (A3.1): the price, on the safe side
    # a spec word (--specs=NAME, -specs=NAME) is left to its file and to the word before
    # it (the SHARED SPEC WORDS TABLE, tests/data/preproc/spec_words_table.json): the
    # word rule alone no longer refuses it
    ("xlinker_specs", ["-Xlinker", "--specs=nano.specs"], True),  # GCC NEWLIB
    ("xassembler_b", ["-Xassembler", "-B"], False),
    ("xclang_b", ["-Xclang", "-B"], False),
    ("isystem_value", ["-isystem", "-B"], False),
    ("isystem_value_joined", ["-isystem", "-Bdir"], False),
    ("iwithprefixbefore_value", ["-iwithprefixbefore", "-Bx"], False),
    ("define_value", ["-D", "--specs"], False),
    ("output_value", ["-o", "-B.o"], False),
    # clang takes a separate value for these, GCC reads a flag and then the next word as
    # an option of its own (GCC PICO with -B, NANO with --specs)
    ("isystem_after_b", ["-isystem-after", "-B/p/pico/"], False),
    ("undefined_specs", ["-undefined", "--specs=nano.specs"], True),  # spec word
    ("dependency_file_b", ["-dependency-file", "-B/p/pico/"], False),
    # a response file in a value position: GCC expands it before it reads any option
    ("define_response_file", ["-D", "@x.rsp"], False),  # GCC NANO
    ("output_response_file", ["-o", "@x.rsp"], False),  # GCC NANO
    ("xlinker_response_file", ["-Xlinker", "@x.rsp"], False),  # GCC NANO
    ("isystem_response_file", ["-isystem", "@b.rsp"], False),  # GCC PICO
    # -iwithprefixbefore is searched before the C library in GCC and clang alike
    ("iwithprefixbefore_separate", ["-iwithprefixbefore", "inc"], True),
    ("iwithprefixbefore_joined", ["-iwithprefixbeforeinc"], True),
    # --specs, -specs: GCC NANO (picolibc.specs: picolibc)
    ("specs_joined_long", ["--specs=nano.specs"], True),  # spec word
    ("specs_separate_long", ["--specs", "picolibc.specs"], False),  # GCC NANO
    ("specs_joined", ["-specs=nano.specs"], True),  # spec word
    ("specs_separate", ["-specs", "nano.specs"], False),  # GCC NANO
    ("spec_abbreviated", ["--spec", "nano.specs"], False),  # GCC NANO
    ("spe_abbreviated", ["--spe", "nano.specs"], False),  # GCC NANO
    ("sp_abbreviated", ["--sp", "nano.specs"], False),  # GCC NANO
    ("spec_x", ["--spec", "x"], False),
    ("s_ambiguous", ["--s", "nano.specs"], False),  # GCC: ambiguous, refused
    ("wp_specs", ["-Wp,--specs=nano.specs"], False),  # GCC: an error
    # -B, --prefix: GCC searches <prefix>/include first (PICO)
    ("b_joined", ["-B/p/pico/"], False),
    ("b_separate", ["-B", "/p/pico/"], False),  # GCC PICO
    ("prefix_joined", ["--prefix=/p/pico/"], False),  # GCC PICO
    ("prefix_separate", ["--prefix", "/p/pico/"], False),  # GCC PICO
    ("pref_abbreviated_joined", ["--pref=/p/pico/"], False),  # GCC: refused
    ("pref_abbreviated", ["--pref", "/p/pico/"], False),  # GCC PICO
    ("prefi_abbreviated", ["--prefi", "/p/pico/"], False),  # GCC PICO
    ("pre_ambiguous", ["--pre", "/p/pico/"], False),  # GCC: ambiguous, refused
    ("xpreprocessor_b", ["-Xpreprocessor", "-B/p/pico/"], False),  # GCC: an error
    # -iwithprefix and its long aliases: GCC searches <iprefix><dir> ahead of the C
    # library (PICO), clang after a sysroot's
    ("iwithprefix_joined", ["-iprefix", "p/", "-iwithprefixinc"], False),
    ("iwithprefix_separate", ["-iprefix", "p/", "-iwithprefix", "inc"], False),
    ("iwp_long_eq", ["-iprefix", "p/", "--include-with-prefix=inc"], False),
    ("iwp_long_sep", ["-iprefix", "p/", "--include-with-prefix", "inc"], False),
    ("iwp_after_eq", ["-iprefix", "p/", "--include-with-prefix-after=inc"], False),
    ("iwp_after_sep", ["-iprefix", "p/", "--include-with-prefix-after", "inc"], False),
    ("iwp_abbrev_joined", ["-iprefix", "p/", "--include-with-pre=inc"], False),
    ("iwp_after_abbrev", ["-iprefix", "p/", "--include-with-prefix-a", "inc"], False),
    ("iprefix_long", ["--include-prefix=p/", "-iwithprefix", "inc"], False),
    # GCC PICO in both, but a long option outside the allow-list: nothing derived
    (
        "iwp_before_long",
        ["--include-prefix=p/", "--include-with-prefix-before=inc"],
        False,
    ),
    # the items of a -Wp, list and the values of -Xpreprocessor, read as words
    (
        "xpreprocessor_iwithprefix",
        ["-iprefix", "p/", "-Xpreprocessor", "-iwithprefix", "-Xpreprocessor", "inc"],
        False,
    ),
    (
        "xpreprocessor_both",
        [
            "-Xpreprocessor",
            "-iprefix",
            "-Xpreprocessor",
            "p/",
            "-Xpreprocessor",
            "-iwithprefix",
            "-Xpreprocessor",
            "inc",
        ],
        False,
    ),
    ("wp_iwithprefix", ["-Wp,-iprefix,p/,-iwithprefix,inc"], False),
    ("wp_iwithprefix_only", ["-iprefix", "p/", "-Wp,-iwithprefix,inc"], False),
    ("wp_isystem", ["-Wp,-isystem,/p/pico/include"], True),  # GCC PICO, engine PICO
    (
        "xpreprocessor_isystem",
        ["-Xpreprocessor", "-isystem", "-Xpreprocessor", "/p/pico/include"],
        True,
    ),
    ("wp_md", ["-Wp,-MD,x.d"], True),
    ("wp_define", ["-Wp,-D,X"], True),
    # long options: only the allow-list derives
    ("dashdash", ["--", "f.c"], True),
    ("std_long", ["--std=c11"], True),
    ("std_long_separate", ["--std", "c11"], True),
    ("param", ["--param", "max-inline-insns-single=1"], True),
    ("param_joined", ["--param=max-inline-insns-single=1"], True),
    ("coverage", ["--coverage"], True),
    ("pedantic", ["--pedantic"], True),
    ("pedantic_errors", ["--pedantic-errors"], True),
    ("target_joined", ["--target=arm-none-eabi"], True),
    ("frobnicate", ["--frobnicate"], False),
    ("no_standard_includes", ["--no-standard-includes"], False),
    ("include_directory_after", ["--include-directory-after=/p/pico/include"], False),
    # GCC finds its directories from the path as written, not the resolved one
    ("no_canonical_prefixes", ["-no-canonical-prefixes"], False),
    # a response file: GCC reads it, the engine cannot
    ("response_file", ["@nano.rsp"], False),  # GCC NANO
    ("response_file_after_dashdash", ["-c", "f.c", "--", "@nano.rsp"], False),
    ("lone_at", ["@"], False),  # GCC NEWLIB: a derivation lost, nothing misread
    ("dash_at", ["-@nano.rsp"], True),  # GCC: an error
]


@pytest.mark.parametrize(
    ("words", "derives"),
    [pytest.param(w, d, id=i) for i, w, d in SHARED_ARGUMENTS_TABLE],
)
def test_the_shared_arguments_table(words: list[str], derives: bool) -> None:
    """The entry's words after its compiler, AS THE DATABASE WRITES THEM, decide (GCC
    saw those words), each judged on its own wherever it stands, also as another
    option's separate value: a response file (``@file``), ``-specs``, ``-B``,
    ``-iwithprefix`` (not ``-iwithprefixbefore``) and ``-no-canonical-prefixes``
    refuse; a long option derives only when it is on the short allow-list, since GCC
    reads any unique abbreviation of a long option and has long aliases of most short
    ones; the items of a ``-Wp,`` list are read as words of their own."""
    assert toolchain.selects_other_headers(words) is not derives


# THE SHARED LAUNCHER TABLE: the words of an entry BEFORE its compiler word, and whether
# they let a sysroot be derived (A3.3): only ccache, sccache and distcc, by their bare
# name or a path to it, the letter case and a final ``.exe`` aside.
SHARED_LAUNCHER_TABLE = [
    ("none", [], True),
    ("ccache", ["ccache"], True),
    ("ccache_path", ["/usr/bin/ccache"], True),
    ("sccache", ["sccache"], True),
    ("distcc", ["distcc"], True),
    ("ccache_exe_upper", ["CCACHE.EXE"], True),
    ("ccache_sccache", ["ccache", "sccache"], True),
    ("env", ["env"], False),
    ("env_cpath", ["env", "CPATH=/p/pico/include"], False),  # GCC PICO
    ("cpath", ["CPATH=/p/pico/include"], False),
    ("time", ["time"], False),
    ("nice", ["nice"], False),
    ("ccache_env", ["ccache", "env"], False),
    ("wrapper_script", ["./wrap.sh"], False),
    ("icecc", ["icecc"], False),
]


@pytest.mark.parametrize(
    ("words", "derives"),
    [pytest.param(w, d, id=i) for i, w, d in SHARED_LAUNCHER_TABLE],
)
def test_the_shared_launcher_table(words: list[str], derives: bool) -> None:
    """Every word before the compiler word must be a known compiler launcher: any other
    one (``env``, an environment assignment such as ``CPATH=<dir>``, ``time``, a wrapper
    script) can change what GCC reads, and derives nothing."""
    assert toolchain.known_launchers(words) is derives


# --- the compiler's path (T3) and the candidates (T4) -------------------------------------


def _toolchain(root: Path, layout: str = "tarball", *, stdio: bool = True) -> Path:
    """A fake toolchain under ``root``: ``bin/arm-none-eabi-gcc`` (empty) and, with
    ``stdio``, ``include/stdio.h`` in the C library directory of ``layout``
    (``tarball``: ``arm-none-eabi``; ``debian``: ``lib/arm-none-eabi``); the
    compiler's path."""
    compiler = root / "bin" / "arm-none-eabi-gcc"
    compiler.parent.mkdir(parents=True, exist_ok=True)
    compiler.write_text("")
    libc = root / ("arm-none-eabi" if layout == "tarball" else "lib/arm-none-eabi")
    (libc / "include").mkdir(parents=True, exist_ok=True)
    if stdio:
        (libc / "include" / "stdio.h").write_text(
            f"#pragma once\n#define {layout.upper()}_LIBC 1\n"
        )
    return compiler


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        pytest.param("arm-none-eabi-gcc", None, id="bare_name"),
        pytest.param("tc/bin/arm-none-eabi-gcc", "tc/bin/arm-none-eabi-gcc", id="rel"),
        pytest.param(
            "../tc/bin/arm-none-eabi-gcc", "../tc/bin/arm-none-eabi-gcc", id="up"
        ),
        pytest.param(
            "tc\\bin\\arm-none-eabi-gcc.exe",
            "tc\\bin\\arm-none-eabi-gcc.exe",
            id="backslash",
        ),
    ],
)
def test_the_compilers_path(word: str, expected: str | None, tmp_path: Path) -> None:
    """A bare name names no path (no ``PATH`` lookup: the read must not depend on the
    environment); a relative one is joined to the entry's directory."""
    path = toolchain.compiler_path(word, tmp_path)
    assert path == (None if expected is None else tmp_path / expected)


def test_an_absolute_compilers_path_is_as_written(tmp_path: Path) -> None:
    compiler = tmp_path / "tc" / "bin" / "arm-none-eabi-gcc"
    assert toolchain.compiler_path(str(compiler), Path("/elsewhere")) == compiler


def test_the_arm_tarball_layout(tmp_path: Path) -> None:
    """Candidate 1, ``<bin>/../<triple>`` (the Arm GNU toolchain), spelled
    ``parent(<bin>)/<triple>``."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    assert toolchain.derive(compiler) == str(root / "tc" / "arm-none-eabi")


def test_the_debian_layout(tmp_path: Path) -> None:
    """Candidate 2, ``<bin>/../lib/<triple>`` (Debian and Ubuntu)."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc", "debian")
    assert toolchain.derive(compiler) == str(root / "tc" / "lib" / "arm-none-eabi")


def test_both_layouts_the_first_wins(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    _toolchain(root / "tc", "debian")
    compiler = _toolchain(root / "tc")
    assert toolchain.derive(compiler) == str(root / "tc" / "arm-none-eabi")


def test_a_candidate_without_stdio_is_not_accepted(tmp_path: Path) -> None:
    """``include/`` alone is not enough (an A-profile tree holds ``include/c++`` with its
    C library elsewhere): ``include/stdio.h`` must exist."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc", stdio=False)
    (root / "tc" / "arm-none-eabi" / "include" / "newlib.h").write_text("")
    assert toolchain.derive(compiler) is None


def test_a_compiler_that_does_not_exist_derives_nothing(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    compiler.unlink()
    assert toolchain.derive(compiler) is None


def test_gccs_own_include_is_never_a_candidate(tmp_path: Path) -> None:
    """GCC's ``lib/gcc/<triple>/<v>/include`` is not a C library directory: never
    derived (clang's builtin headers must win)."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc", stdio=False)
    gcc = root / "tc" / "lib" / "gcc" / "arm-none-eabi" / "13.2.1" / "include"
    gcc.mkdir(parents=True)
    (gcc / "stdio.h").write_text("")
    assert toolchain.derive(compiler) is None


def test_an_exe_compiler_is_read(tmp_path: Path) -> None:
    """``arm-none-eabi-gcc.exe`` carries the same prefix."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    exe = compiler.with_name("arm-none-eabi-gcc.exe")
    compiler.rename(exe)
    assert toolchain.derive(exe) == str(root / "tc" / "arm-none-eabi")


@UNIX
def test_a_symlinked_compiler_is_resolved(tmp_path: Path) -> None:
    """GCC resolves its own path before it locates its installation (measured): a link
    in ``/usr/local/bin`` to the toolchain's compiler derives the toolchain's
    directory, not one beside the link."""
    root = tmp_path.resolve()
    real = _toolchain(root / "tc")
    link = root / "links" / "bin" / "arm-none-eabi-gcc"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)
    # a C library beside the link itself, which GCC would not read
    (root / "links" / "arm-none-eabi" / "include").mkdir(parents=True)
    (root / "links" / "arm-none-eabi" / "include" / "stdio.h").write_text("")
    assert toolchain.derive(link) == str(root / "tc" / "arm-none-eabi")


@UNIX
def test_a_link_to_a_versioned_compiler_is_resolved(tmp_path: Path) -> None:
    """``arm-none-eabi-gcc -> arm-none-eabi-gcc-13.2.1``: the resolved name still
    carries the prefix."""
    root = tmp_path.resolve()
    real = _toolchain(root / "tc")
    versioned = real.with_name("arm-none-eabi-gcc-13.2.1")
    real.rename(versioned)
    real.symlink_to(versioned.name)
    assert toolchain.derive(real) == str(root / "tc" / "arm-none-eabi")


@UNIX
def test_a_resolved_launcher_derives_nothing(tmp_path: Path) -> None:
    """``/usr/lib/ccache/arm-none-eabi-gcc -> ../../bin/ccache``: the resolved file's
    name no longer carries the prefix, so nothing is derived, though a toolchain sits
    beside the written path and beside the launcher."""
    root = tmp_path.resolve()
    _toolchain(root / "lib", stdio=True)  # beside the written path: lib/arm-none-eabi
    launcher = root / "bin" / "ccache"
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text("")
    _toolchain(root)  # beside the launcher too: <root>/arm-none-eabi
    masquerade = root / "lib" / "ccache" / "arm-none-eabi-gcc"
    masquerade.parent.mkdir(parents=True)
    masquerade.symlink_to(launcher)
    assert toolchain.derive(masquerade) is None


@UNIX
def test_a_compiler_resolving_to_another_targets_gcc_derives_nothing(
    tmp_path: Path,
) -> None:
    """``arm-none-eabi-gcc -> riscv64-unknown-elf-gcc``: both are GNU driver names, so
    only the comparison of the two prefixes refuses it -- the C library beside the
    resolved compiler is another target's."""
    root = tmp_path.resolve()
    other = root / "bin" / "riscv64-unknown-elf-gcc"
    other.parent.mkdir(parents=True)
    other.write_text("")
    for prefix in ("arm-none-eabi", "riscv64-unknown-elf"):
        (root / prefix / "include").mkdir(parents=True)
        (root / prefix / "include" / "stdio.h").write_text("")
    compiler = root / "bin" / "arm-none-eabi-gcc"
    compiler.symlink_to(other)
    assert toolchain.derive(compiler) is None


@UNIX
def test_a_symlinked_directory_is_spelled_resolved(tmp_path: Path) -> None:
    """The directory of the RESOLVED compiler, ``parent(D)/<triple>``: one spelling in
    both tools, however the compiler was reached."""
    root = tmp_path.resolve()
    _toolchain(root / "real")
    (root / "alias").symlink_to(root / "real")
    compiler = root / "alias" / "bin" / "arm-none-eabi-gcc"
    assert toolchain.derive(compiler) == str(root / "real" / "arm-none-eabi")


# --- the whole rule for one entry ---------------------------------------------------------


def test_sysroot_for_reads_the_name_the_arguments_the_path_and_the_evidence(
    tmp_path: Path,
) -> None:
    """:meth:`toolchain.Toolchains.sysroot_for`, cheapest test first: the NAME rule,
    the entry's arguments, the compiler's path, the candidates, then the evidence (asked
    only for an entry that passed every other test)."""
    root = tmp_path.resolve()
    _toolchain(root / "tc")
    asked: list[str] = []

    def evidence(triple: str) -> bool:
        asked.append(triple)
        return True

    chains = toolchain.Toolchains(evidence)
    word = "tc/bin/arm-none-eabi-gcc"
    expected = str(root / "tc" / "arm-none-eabi")
    assert chains.sysroot_for(word, root, "arm-none-eabi") == expected
    assert chains.sysroot_for(word, root, "arm-none-eabi", refused=True) is None
    assert chains.sysroot_for(word, root, "arm-none-eabi", refused=True) is None
    assert chains.sysroot_for("arm-none-eabi-gcc", root, "arm-none-eabi") is None
    assert chains.sysroot_for(word, root, "aarch64-linux-gnu") is None
    assert asked == ["arm-none-eabi"]
    assert chains.record() == ((str(root / word), expected),)


def test_sysroot_for_without_the_evidence_derives_nothing(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    _toolchain(root / "tc")
    chains = toolchain.Toolchains(lambda _triple: False)
    assert chains.sysroot_for("tc/bin/arm-none-eabi-gcc", root, "arm-none-eabi") is None


def test_sysroot_for_a_triple_libclang_refuses_derives_nothing(tmp_path: Path) -> None:
    """The probe fails SAFE: a tree that would be accepted, a NAME the rule accepts
    (``xtensa-esp32-elf``), and the loaded libclang refuses the probe for the triple:
    nothing is derived."""
    root = tmp_path.resolve()
    compiler = root / "tc" / "bin" / "xtensa-esp32-elf-gcc"
    compiler.parent.mkdir(parents=True)
    compiler.write_text("")
    (root / "tc" / "xtensa-esp32-elf" / "include").mkdir(parents=True)
    (root / "tc" / "xtensa-esp32-elf" / "include" / "stdio.h").write_text("")
    assert toolchain.derive(compiler) == str(root / "tc" / "xtensa-esp32-elf")
    chains = toolchain.Toolchains(target.bare_metal_sysroot_by)
    word = "tc/bin/xtensa-esp32-elf-gcc"
    assert chains.sysroot_for(word, root, "xtensa-esp32-elf") is None


def test_the_derivation_is_memoised_per_compiler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """10,000 entries over 3 compilers derive 3 times: the file system is read per
    distinct compiler, not per entry."""
    root = tmp_path.resolve()
    for name in ("a", "b", "c"):
        _toolchain(root / name)
    derived: list[Path] = []
    toolchain_of = toolchain.toolchain_of
    monkeypatch.setattr(
        toolchain,
        "toolchain_of",
        lambda path: derived.append(path) or toolchain_of(path),
    )
    chains = toolchain.Toolchains(lambda _triple: True)
    for index in range(10_000):
        word = f"{'abc'[index % 3]}/bin/arm-none-eabi-gcc"
        assert chains.sysroot_for(word, root, "arm-none-eabi") is not None
    assert len(derived) == 3


def test_the_memo_is_keyed_by_the_joined_compiler_path(tmp_path: Path) -> None:
    """Two entries write the same relative compiler, ``toolchain/bin/arm-none-eabi-gcc``,
    from two directories that each hold their own toolchain: the memo is keyed by the
    path joined to the entry's directory, never by the word as written, so each entry
    derives its own sysroot."""
    root = tmp_path.resolve()
    _toolchain(root / "a" / "toolchain")
    _toolchain(root / "b" / "toolchain", "debian")
    chains = toolchain.Toolchains(lambda _triple: True)
    word = "toolchain/bin/arm-none-eabi-gcc"
    assert chains.sysroot_for(word, root / "a", "arm-none-eabi") == str(
        root / "a" / "toolchain" / "arm-none-eabi"
    )
    assert chains.sysroot_for(word, root / "b", "arm-none-eabi") == str(
        root / "b" / "toolchain" / "lib" / "arm-none-eabi"
    )


def test_two_directories_derive_their_own_sysroot_through_the_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same as :func:`test_the_memo_is_keyed_by_the_joined_compiler_path`, end to
    end: one database, two entries, each read with its own toolchain's C library."""
    root = tmp_path.resolve()
    _toolchain(root / "a" / "toolchain")
    _toolchain(root / "b" / "toolchain", "debian")
    entries = []
    for name in ("a", "b"):
        (root / name / "main.c").write_text(MAIN)
        entries.append(
            {
                "directory": str(root / name),
                "file": "main.c",
                "arguments": ["toolchain/bin/arm-none-eabi-gcc", "-c", "main.c"],
            }
        )
    db = root / "compile_commands.json"
    db.write_text(json.dumps(entries))
    monkeypatch.setattr(analyse_module, "logger", _Logger())
    analyse_module.forget_reported_sysroots()
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / "a" / "main.c", root / "b" / "main.c"],
            src_dir=root,
            comment_type=CommentType.cpp,
            get_oneline_needs=True,
            preprocessor=PreprocessorConfig(compile_commands=db, std="c11"),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    derived = {
        path.parent.name: decision.sysroot.dir
        for path, _ordinal, _args, decision in analyse._entries_for(db)
    }
    assert derived == {
        "a": str(root / "a" / "toolchain" / "arm-none-eabi"),
        "b": str(root / "b" / "toolchain" / "lib" / "arm-none-eabi"),
    }
    ids = {need.need["id"] for need in analyse.oneline_needs}
    assert {"IMPL_TARBALL", "IMPL_DEBIAN"} <= ids


@pytest.mark.parametrize(
    "name",
    [
        # U+0130 lower-cases to two characters ("i" and a combining dot): a slice of
        # the written name as long as the prefix ends one character late
        pytest.param("arm-none-eab\u0130-gcc", id="dotted_capital_i_in_the_triple"),
        pytest.param("\u0130arm-none-eabi-gcc", id="dotted_capital_i_first"),
        # U+212A, the Kelvin sign, lower-cases to an ASCII "k": the written spelling
        # is no ASCII triple, which GCC's own directories always are
        pytest.param("\u212aarm-none-eabi-gcc", id="kelvin_sign"),
    ],
)
def test_a_name_whose_prefix_cannot_be_spelled_as_written_derives_nothing(
    tmp_path: Path, name: str
) -> None:
    """The candidate directories are spelled with the compiler's prefix as written; a
    name whose written prefix is not an ASCII spelling of its lower-cased triple gives
    no such spelling, so nothing is derived, whatever directories exist (the one a
    slice by characters would spell included)."""
    root = tmp_path.resolve()
    compiler = root / "tc" / "bin" / name
    compiler.parent.mkdir(parents=True)
    compiler.write_text("")
    for spelled in {name[:end] for end in range(len(name) - 6, len(name) - 1)}:
        (root / "tc" / spelled / "include").mkdir(parents=True, exist_ok=True)
        (root / "tc" / spelled / "include" / "stdio.h").write_text("")
    assert toolchain.derive(compiler) is None


# --- give: where a derived sysroot is used (T1) -------------------------------------------

WD = "-working-directory=/w"
DERIVED = "/tc/arm-none-eabi"


def _toolchain_fn(
    calls: list[str],
) -> Callable[[list[str], str], tuple[str, tuple[str, ...]] | None]:
    def derived(_args: list[str], triple: str) -> tuple[str, tuple[str, ...]]:
        calls.append(triple)
        return DERIVED, ()

    return derived


@pytest.mark.parametrize(
    ("args", "source", "triple", "entry", "setting", "host", "given", "reported"),
    [
        pytest.param(
            [WD, "-c"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            None,
            False,
            DERIVED,
            SysrootSource.compiler,
            id="derived",
        ),
        pytest.param(
            [WD, "-c"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            Path("/s"),
            False,
            # as the platform spells the setting's path: ``\s`` on Windows
            str(Path("/s")),
            SysrootSource.setting,
            id="the_setting_wins",
        ),
        pytest.param(
            [WD, "--sysroot=/own"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            None,
            False,
            None,
            SysrootSource.entry,
            id="the_entrys_own_wins",
        ),
        pytest.param(
            [WD, "-nostdinc"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            None,
            False,
            None,
            SysrootSource.entry,
            id="nostdinc",
        ),
        pytest.param(
            [WD, "--target=arm-none-eabi"],
            TargetSource.entry,
            "arm-none-eabi",
            True,
            None,
            False,
            None,
            SysrootSource.none,
            id="the_entrys_own_target",
        ),
        pytest.param(
            [WD, "--target=arm-none-eabi"],
            TargetSource.setting,
            "arm-none-eabi",
            True,
            None,
            False,
            None,
            SysrootSource.none,
            id="the_target_setting",
        ),
        pytest.param(
            [WD],
            TargetSource.compiler_name,
            "arm-none-eabi",
            True,
            None,
            True,
            None,
            SysrootSource.none,
            id="the_host",
        ),
        pytest.param(
            ["--target=arm-none-eabi"],
            TargetSource.compiler_name,
            "arm-none-eabi",
            False,
            None,
            False,
            None,
            SysrootSource.none,
            id="no_entry",
        ),
        pytest.param(
            [WD],
            TargetSource.host,
            None,
            True,
            None,
            False,
            None,
            SysrootSource.none,
            id="no_target",
        ),
    ],
)
def test_a_derived_sysroot_is_given_where_the_setting_would_be(
    args: list[str],
    source: TargetSource,
    triple: str | None,
    entry: bool,
    setting: Path | None,
    host: bool,
    given: str | None,
    reported: SysrootSource,
) -> None:
    """T1: the entry's own > the setting > derived from the compiler > none, and derived
    only for an entry's parse whose target was decided from its compiler's name, for a
    target that is not the machine's own. Inserted as ONE ``--sysroot=`` where the
    setting's would be (after ``-working-directory=``)."""
    calls: list[str] = []
    given_args, decision = give(
        args,
        Decision(source, triple),
        entry=entry,
        setting=setting,
        host=lambda _triple: host,
        sysroot_read=lambda _triple: False,
        toolchain=_toolchain_fn(calls),
    )
    assert decision.sysroot.source is reported
    assert bool(calls) is (reported is SysrootSource.compiler)
    if given is None:
        assert given_args == args
    else:
        inserted = f"--sysroot={given}"
        at = 1 if args[0] == WD else 0
        assert given_args == [*args[:at], inserted, *args[at:]]
        assert decision.sysroot.dir == given
        assert decision.sysroot.inserted == inserted


def test_without_a_derivation_the_parse_is_as_before() -> None:
    """``toolchain`` answering nothing leaves the arguments and the decision as they
    were without it."""
    args = [WD, "-c"]
    decision = Decision(TargetSource.compiler_name, "arm-none-eabi")
    assert give(
        args,
        decision,
        entry=True,
        setting=None,
        host=lambda _t: False,
        sysroot_read=lambda _t: False,
        toolchain=lambda _a, _t: None,
    ) == (args, decision)


def test_a_parse_made_again_without_the_target_drops_the_derived_sysroot() -> None:
    """Retry (b) drops the declared triple and the derived ``--sysroot=`` with it, as
    the setting's; retry (a) keeps it."""
    args, decision = give(
        [WD, "--target=arm-none-eabi", "-mcpu=bogus"],
        Decision(TargetSource.compiler_name, "arm-none-eabi"),
        entry=True,
        setting=None,
        host=lambda _t: False,
        sysroot_read=lambda _t: False,
        toolchain=lambda _a, _t: (DERIVED, ()),
    )
    (keep, kept), (drop, dropped) = again(args, decision)
    assert f"--sysroot={DERIVED}" in keep
    assert kept.sysroot.source is SysrootSource.compiler
    assert not any(a.startswith("--sysroot") for a in drop)
    assert dropped.sysroot.source is SysrootSource.none
    assert dropped.sysroot.inserted == f"--sysroot={DERIVED}"


# --- the engine -------------------------------------------------------------------------

#: a source that names which C library its ``<stdio.h>`` came from
MAIN = (
    "#include <stdio.h>\n"
    "// @Always, IMPL_ALWAYS, impl\n"
    "#ifdef TARBALL_LIBC\n"
    "// @tarball, IMPL_TARBALL, impl\n"
    "#elif defined(DEBIAN_LIBC)\n"
    "// @debian, IMPL_DEBIAN, impl\n"
    "#elif defined(SETTING_LIBC)\n"
    "// @setting, IMPL_SETTING, impl\n"
    "#else\n"
    "// @other, IMPL_OTHER, impl\n"
    "#endif\n"
)


class _Logger:
    """Records the module logger's debug lines and warnings."""

    def __init__(self) -> None:
        self.debug_lines: list[str] = []
        self.warnings: list[str] = []

    def warning(self, msg: str, **_k: object) -> None:
        self.warnings.append(msg)

    def info(self, *_a: object, **_k: object) -> None:
        pass

    def debug(self, msg: str, **_k: object) -> None:
        self.debug_lines.append(msg)


def _analyse(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    *,
    sysroot: Path | None = None,
    files: dict[str, str] | None = None,
) -> tuple[SourceAnalyse, set[str], _Logger]:
    """``main.c`` (:data:`MAIN`) compiled by ``argv`` in ``root``, read by the libclang
    engine."""
    (root / "main.c").write_text(MAIN)
    for name, text in (files or {}).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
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
    recorder = _Logger()
    monkeypatch.setattr(analyse_module, "logger", recorder)
    analyse_module.forget_reported_sysroots()
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / "main.c"],
            src_dir=root,
            comment_type=CommentType.cpp,
            get_oneline_needs=True,
            preprocessor=PreprocessorConfig(
                compile_commands=db, std="c11", sysroot=sysroot
            ),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return analyse, {need.need["id"] for need in analyse.oneline_needs}, recorder


def _decision(analyse: SourceAnalyse, root: Path) -> Decision:
    entries = analyse._entries_for(root / "compile_commands.json")
    assert entries is not None
    [(_path, _ordinal, _args, decision)] = entries
    return decision


@pytest.mark.parametrize(
    ("layout", "marker"), [("tarball", "IMPL_TARBALL"), ("debian", "IMPL_DEBIAN")]
)
def test_a_bare_metal_entry_reads_the_c_library_beside_its_compiler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layout: str, marker: str
) -> None:
    """The point of the slice: an absolute compiler path and no setting: the C library
    beside the compiler is read, reported ``compiler``, and one debug line says so."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc", layout)
    analyse, ids, recorder = _analyse(root, monkeypatch, [str(compiler)])
    assert ids == {"IMPL_ALWAYS", marker}
    decision = _decision(analyse, root)
    assert decision.sysroot.source is SysrootSource.compiler
    libc = (
        root / "tc" / ("arm-none-eabi" if layout == "tarball" else "lib/arm-none-eabi")
    )
    assert decision.sysroot.dir == str(libc)
    assert (
        recorder.debug_lines.count(
            f"codelinks: sysroot {libc} derived from the compiler {compiler}"
        )
        == 1
    )
    assert analyse.toolchains.record() == ((str(compiler), str(libc)),)


def test_the_setting_wins_over_a_derivable_toolchain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    (root / "setting" / "include").mkdir(parents=True)
    (root / "setting" / "include" / "stdio.h").write_text("#define SETTING_LIBC 1\n")
    analyse, ids, _ = _analyse(
        root, monkeypatch, [str(compiler)], sysroot=root / "setting"
    )
    assert ids == {"IMPL_ALWAYS", "IMPL_SETTING"}
    assert _decision(analyse, root).sysroot.source is SysrootSource.setting
    assert analyse.toolchains.record() == ()


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param(
            ["--std=c11", "--param", "max-inline-insns-single=1"], id="allowed"
        ),
        pytest.param(["-Wp,-MD,x.d", "-Wp,-D,X"], id="wp_items"),
    ],
)
def test_an_entry_whose_words_are_harmless_derives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """Words the allow-list lets through, and ``-Wp,`` items that refuse nothing:
    derived through the engine."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    analyse, ids, _ = _analyse(root, monkeypatch, [str(compiler), *flags])
    assert "IMPL_TARBALL" in ids
    assert _decision(analyse, root).sysroot.source is SysrootSource.compiler


_RESPONSE_FILES = {"x.rsp": "X --specs=nano.specs\n", "b.rsp": "X -Bpico/\n"}


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # review 3: each read another C library in GCC while a sysroot was derived
        pytest.param([], ["-D", "@x.rsp"], id="define_response_file"),
        pytest.param([], ["-I", "@x.rsp"], id="include_dir_response_file"),
        pytest.param([], ["-o", "@x.rsp"], id="output_response_file"),
        pytest.param([], ["-D", "@b.rsp"], id="define_response_file_b"),
        pytest.param([], ["-isystem", "@b.rsp"], id="isystem_response_file"),
        pytest.param([], ["-Xlinker", "@x.rsp"], id="xlinker_response_file"),
        pytest.param([], ["-isystem-after", "--specs=nano.specs"], id="isystem_after"),
        pytest.param([], ["-undefined", "--specs=nano.specs"], id="undefined"),
        pytest.param([], ["-isystem", "-B"], id="a_value"),
        pytest.param(["env", "CPATH=pico/include"], [], id="env_cpath"),
        pytest.param(
            ["env", "C_INCLUDE_PATH=pico/include"], [], id="env_c_include_path"
        ),
        pytest.param(["time"], [], id="time"),
    ],
)
def test_the_wrong_derived_entries_derive_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before: list[str], after: list[str]
) -> None:
    """The entries the third review measured as reading another C library in GCC (a
    response file in a value position, a value clang's table skips where GCC reads a
    flag, an ``env`` launcher setting ``CPATH``) while a sysroot was derived: nothing is
    derived for any of them, and no derivation is even tried."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    # the toolchain ships nano.specs and its directory: what refuses a spec word here
    # is the word before it (A2.1), not a missing file
    (root / "tc" / "arm-none-eabi" / "include" / "newlib-nano").mkdir()
    (root / "tc" / "arm-none-eabi" / "lib").mkdir()
    (root / "tc" / "lib" / "gcc" / "arm-none-eabi" / "13.2.1").mkdir(parents=True)
    (root / "tc" / "libexec" / "gcc" / "arm-none-eabi" / "13.2.1").mkdir(parents=True)
    (root / "tc" / "arm-none-eabi" / "lib" / "nano.specs").write_bytes(
        b"%rename cpp_unique_options nano_cpp_unique_options\n\n"
        b"*cpp_unique_options:\n-isystem =/include/newlib-nano %(nano_cpp_unique_options)\n"
    )
    analyse, _ids, _ = _analyse(
        root, monkeypatch, [*before, str(compiler), *after], files=_RESPONSE_FILES
    )
    assert _decision(analyse, root).sysroot.source is SysrootSource.none
    if not any(word.startswith("--specs=") for word in after):
        assert analyse.toolchains.record() == ()


def test_a_known_launcher_derives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``ccache <compiler>``: the launcher is known, so the sysroot is derived."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    analyse, ids, _ = _analyse(root, monkeypatch, ["ccache", str(compiler)])
    assert "IMPL_TARBALL" in ids
    assert _decision(analyse, root).sysroot.source is SysrootSource.compiler


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param(["--specs=nano.specs"], id="specs"),
        pytest.param(["-B", "elsewhere/"], id="b"),
        pytest.param(["--spec", "nano.specs"], id="specs_abbreviated"),
        pytest.param(["--frobnicate"], id="a_long_option_not_allowed"),
        pytest.param(["-no-canonical-prefixes"], id="no_canonical_prefixes"),
        pytest.param(["-Xpreprocessor", "-B", "-Xpreprocessor", "x/"], id="xpre_b"),
    ],
)
def test_an_entry_whose_flags_select_other_headers_derives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """A toolchain that WOULD be accepted, and an entry's words that refuse (the shared
    arguments table): nothing derived, the C library not found (today's reading)."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    analyse, ids, _ = _analyse(root, monkeypatch, [str(compiler), *flags])
    assert ids == {"IMPL_ALWAYS", "IMPL_OTHER"}
    assert _decision(analyse, root).sysroot.source is SysrootSource.none


def test_a_bare_compiler_name_derives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``arm-none-eabi-gcc`` with the toolchain's ``bin`` on ``PATH``: no ``PATH``
    lookup, nothing derived."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    compiler.chmod(0o755)  # a program a PATH lookup would find
    monkeypatch.setenv("PATH", f"{compiler.parent}{os.pathsep}{os.environ['PATH']}")
    analyse, ids, _ = _analyse(root, monkeypatch, ["arm-none-eabi-gcc"])
    assert ids == {"IMPL_ALWAYS", "IMPL_OTHER"}
    assert _decision(analyse, root).sysroot.source is SysrootSource.none
    assert analyse.toolchains.record() == ()


def test_a_linux_named_compiler_derives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Linux cross compiler with a tree that would match: not in this slice."""
    root = tmp_path.resolve()
    compiler = root / "tc" / "bin" / "aarch64-linux-gnu-gcc"
    compiler.parent.mkdir(parents=True)
    compiler.write_text("")
    (root / "tc" / "aarch64-linux-gnu" / "include").mkdir(parents=True)
    (root / "tc" / "aarch64-linux-gnu" / "include" / "stdio.h").write_text(
        "#define TARBALL_LIBC 1\n"
    )
    analyse, ids, _ = _analyse(root, monkeypatch, [str(compiler)])
    assert "IMPL_TARBALL" not in ids
    assert _decision(analyse, root).sysroot.source is SysrootSource.none


def test_a_launcher_before_the_compiler_derives_from_the_compiler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    _analyse_result = _analyse(root, monkeypatch, ["ccache", str(compiler)])
    assert _analyse_result[1] == {"IMPL_ALWAYS", "IMPL_TARBALL"}


def test_a_header_no_entry_includes_derives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A header no entry includes is read with the ``[preprocessor]`` table, for the
    ``target`` setting: nothing derived, though an entry of the database names a
    toolchain that would be accepted. (A source with no entry is skipped when a
    database applies; with none, no compiler is named at all.)"""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    (root / "main.c").write_text("int main(void) { return 0; }\n")
    (root / "lone.h").write_text(
        "#pragma once\n"
        "// @Always, IMPL_ALWAYS, impl\n"
        "#if __has_include(<stdio.h>)\n// @has, IMPL_HAS, impl\n"
        "#else\n// @other, IMPL_OTHER, impl\n#endif\n"
    )
    db = root / "compile_commands.json"
    db.write_text(
        json.dumps(
            [
                {
                    "directory": str(root),
                    "file": "main.c",
                    "arguments": [str(compiler), "-c", "main.c"],
                }
            ]
        )
    )
    monkeypatch.setattr(analyse_module, "logger", _Logger())
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[root / "lone.h"],
            src_dir=root,
            comment_type=CommentType.cpp,
            get_oneline_needs=True,
            preprocessor=PreprocessorConfig(
                compile_commands=db, std="c11", target="arm-none-eabi"
            ),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    assert {need.need["id"] for need in analyse.oneline_needs} == {
        "IMPL_ALWAYS",
        "IMPL_OTHER",
    }
    _args, decision = analyse._defines_args(root / "lone.h")
    assert decision.sysroot.source is SysrootSource.none


# --- through a Sphinx build: the scope record (T7) --------------------------------------

#: a ``src-trace`` project whose database (in ``build/``) compiles ``refs.cpp`` with
#: ``../toolchain/bin/arm-none-eabi-g++`` (relative to ``src/``), no ``sysroot``
TOOLCHAIN_PROJECT = {
    "toml_extra": (
        "\n[codelinks.projects.src.analyse.preprocessor]\n"
        'compile_commands = "../build/compile_commands.json"\n'
    ),
    "files": {
        "build/compile_commands.json": json.dumps(
            [
                {
                    "directory": "../src",
                    "file": "refs.cpp",
                    "arguments": [
                        "../toolchain/bin/arm-none-eabi-g++",
                        "-c",
                        "refs.cpp",
                    ],
                }
            ]
        ),
        "toolchain/bin/arm-none-eabi-g++": "",
        "toolchain/arm-none-eabi/include/stdio.h": "#pragma once\n#define __NEWLIB__ 1\n",
        "src/refs.cpp": (
            "#include <stdio.h>\n"
            "// @need-ids: REQ_001\nvoid implements_a() {}\n"
            "#ifdef __NEWLIB__\n// @newlib, S_NEWLIB, impl\n"
            "#elif defined(OTHER_LIBC)\n// @other libc, S_OTHER_LIBC, impl\n"
            "#else\n// @other, S_OTHER, impl\n#endif\n"
        ),
    },
}

STDIO = "toolchain/arm-none-eabi/include/stdio.h"


def _traced(app: SphinxTestApp) -> set[str]:
    return {need for need in _json(app)["needs"] if need.startswith("S_")}


def _no_change(app: SphinxTestApp, pickled_ns: int) -> None:
    """The INVARIANT: nothing changed, nothing read, the environment not rewritten."""
    assert "0 changed" in strip_colors(app._status.getvalue())
    assert Path(app.doctreedir, "environment.pickle").stat().st_mtime_ns == pickled_ns


def _pickled_ns(app: SphinxTestApp) -> int:
    return Path(app.doctreedir, "environment.pickle").stat().st_mtime_ns


def test_a_derived_sysroot_through_a_sphinx_build_and_a_second_build_reads_nothing(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """Through ``ubproject.toml`` and a Sphinx build: the newlib arm is traced with no
    ``sysroot`` set, and a build with nothing changed reads nothing and does not
    rewrite the environment."""
    _project(tmp_path, **TOOLCHAIN_PROJECT)
    app = _build(tmp_path, make_app)
    assert _traced(app) == {"S_NEWLIB"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)
    assert _traced(app) == {"S_NEWLIB"}


def test_e1_the_toolchains_c_library_appears(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """(e1) ``include/stdio.h`` appears after build 1: build 2 reads the document again
    and derives. Nothing else re-reads it: the database and the source are unchanged,
    and the header is a system header no record watches."""
    files = dict(TOOLCHAIN_PROJECT["files"])
    stdio = files.pop(STDIO)
    files["toolchain/arm-none-eabi/include/newlib.h"] = ""
    _project(tmp_path, toml_extra=TOOLCHAIN_PROJECT["toml_extra"], files=files)
    app = _build(tmp_path, make_app)
    assert _traced(app) == {"S_OTHER"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)

    (tmp_path / STDIO).write_text(stdio)
    app = _build(tmp_path, make_app, freshenv=False)
    assert _traced(app) == {"S_NEWLIB"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)


def test_e3_the_toolchain_is_removed(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """(e3) the toolchain directory is removed: build 2 reads again, nothing derived."""
    import shutil

    _project(tmp_path, **TOOLCHAIN_PROJECT)
    app = _build(tmp_path, make_app)
    assert _traced(app) == {"S_NEWLIB"}
    shutil.rmtree(tmp_path / "toolchain")
    app = _build(tmp_path, make_app, freshenv=False)
    assert _traced(app) == {"S_OTHER"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)


def test_e4_the_compiler_moves_to_another_installation(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """(e4) the database's compiler path changes to another installation: read again
    with the other directory."""
    files = {
        **TOOLCHAIN_PROJECT["files"],
        "toolchain2/bin/arm-none-eabi-g++": "",
        "toolchain2/arm-none-eabi/include/stdio.h": "#pragma once\n#define OTHER_LIBC 1\n",
    }
    _project(tmp_path, toml_extra=TOOLCHAIN_PROJECT["toml_extra"], files=files)
    app = _build(tmp_path, make_app)
    assert _traced(app) == {"S_NEWLIB"}
    database = tmp_path / "build" / "compile_commands.json"
    database.write_text(
        database.read_text().replace("../toolchain/", "../toolchain2/"),
        encoding="utf-8",
    )
    app = _build(tmp_path, make_app, freshenv=False)
    assert _traced(app) == {"S_OTHER_LIBC"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)


def test_an_environment_pickled_at_env_version_17_is_read_again(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """An environment of ``env_version`` 17 holds what a bare-metal entry with a
    path-named compiler read before its C library was derived, and scope records with
    no toolchain record. Nothing in the sources or the configuration changed:
    ``env_version`` 18 is what has the build discard it and read every document
    again."""
    _project(tmp_path, **TOOLCHAIN_PROJECT)
    app = _build(tmp_path, make_app)
    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    assert env.version["sphinx_codelinks"] >= 18
    env.version["sphinx_codelinks"] = 17
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(tmp_path, make_app, freshenv=False)

    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )


def test_e1_a_config_only_project_is_analysed_again(
    tmp_path: Path,
    make_app: Callable[..., SphinxTestApp],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(e1) for a project no ``src-trace`` directive traces: its config-only scan keeps
    the toolchain record too, and analyses the project again when the toolchain's
    ``include/stdio.h`` appears, and not when nothing changed."""
    from sphinx_codelinks.sphinx_extension.rediscovery import config_only_refs_store

    from .test_config_only_refs import NO_DIRECTIVE

    calls: list[str] = []
    run = SourceAnalyse.run

    def counting(self: SourceAnalyse, *args: Any, **kwargs: Any) -> None:
        calls.append(self.name)
        run(self, *args, **kwargs)

    monkeypatch.setattr(SourceAnalyse, "run", counting)
    files = {**TOOLCHAIN_PROJECT["files"], **NO_DIRECTIVE}
    stdio = files.pop(STDIO)
    files["toolchain/arm-none-eabi/include/newlib.h"] = ""
    _project(tmp_path, toml_extra=TOOLCHAIN_PROJECT["toml_extra"], files=files)
    app = _build(tmp_path, make_app)
    compiler = str(tmp_path / "src" / "../toolchain/bin/arm-none-eabi-g++")
    [scan] = config_only_refs_store(app.env).values()
    assert [(Path(c).resolve(), d) for c, d in scan.toolchains] == [
        (Path(compiler).resolve(), None)
    ]
    assert calls == ["src"]

    app = _build(tmp_path, make_app, freshenv=False)
    assert calls == ["src"]

    (tmp_path / STDIO).write_text(stdio)
    app = _build(tmp_path, make_app, freshenv=False)
    assert calls == ["src", "src"]
    [scan] = config_only_refs_store(app.env).values()
    assert [d for _c, d in scan.toolchains] == [
        str((tmp_path / "toolchain" / "arm-none-eabi").resolve())
    ]


# --- FIX ROUND 1 ------------------------------------------------------------------------

#: THE SHARED NAME TABLE: a compiler's program name, and whether a sysroot is derived for
#: it at all: a GNU driver's installed name after the triple (``gcc``, ``g++``, ``c++``,
#: ``cpp``), optionally with a version (``-13``, ``-13.2.1``) and ``.exe``. Not a clang
#: driver (a real clang named ``arm-none-eabi-clang`` reads
#: ``<bin>/../lib/clang-runtimes/<triple>``, never ``<bin>/../<triple>``), not ``cc``
#: (GCC installs no ``<triple>-cc``), not another GNU tool. Both tools carry these rows.
SHARED_NAME_TABLE = [
    ("arm-none-eabi-gcc", True),
    ("arm-none-eabi-g++", True),
    ("arm-none-eabi-c++", True),
    ("arm-none-eabi-cpp", True),
    ("arm-none-eabi-gcc-13.2.1", True),
    ("arm-none-eabi-gcc-13", True),
    ("arm-none-eabi-g++-13", True),
    ("arm-none-eabi-gcc.exe", True),
    ("arm-none-eabi-g++-13.exe", True),
    ("ARM-NONE-EABI-GCC.EXE", True),
    ("/opt/gcc-arm/bin/arm-none-eabi-gcc", True),
    ("C:\\gnu\\bin\\arm-none-eabi-gcc.exe", True),
    ("riscv64-unknown-elf-gcc", True),
    ("arm-none-eabi-clang", False),
    ("arm-none-eabi-clang++", False),
    ("arm-none-eabi-clang-18", False),
    ("arm-none-eabi-clang.exe", False),
    ("arm-none-eabi-clang-cl", False),
    ("arm-none-eabi-clang-cpp", False),
    ("arm-none-eabi-cc", False),
    ("arm-none-eabi-gcc-ar", False),
    ("arm-none-eabi-gccgo", False),
    ("gcc", False),
    ("g++-13", False),
]


@pytest.mark.parametrize(
    ("name", "derives"), [pytest.param(n, d, id=n) for n, d in SHARED_NAME_TABLE]
)
def test_the_gnu_driver_name_the_shared_name_table(name: str, derives: bool) -> None:
    """A sysroot is derived only for a GNU driver's name: ``arm-none-eabi-clang`` is the
    row a rule without it would let in."""
    assert toolchain.gnu_driver_name(name) is derives


def test_a_clang_named_compiler_derives_nothing(tmp_path: Path) -> None:
    """A tree that would be accepted beside ``bin/arm-none-eabi-clang``: clang never
    reads it, so nothing is derived."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    clang = compiler.with_name("arm-none-eabi-clang")
    compiler.rename(clang)
    chains = toolchain.Toolchains(lambda _triple: True)
    assert (
        chains.sysroot_for("tc/bin/arm-none-eabi-clang", root, "arm-none-eabi") is None
    )


@UNIX
def test_a_gcc_name_resolving_to_clang_derives_nothing(tmp_path: Path) -> None:
    """``arm-none-eabi-gcc -> arm-none-eabi-clang``: the resolved program is no GNU
    driver."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    clang = compiler.with_name("arm-none-eabi-clang")
    compiler.rename(clang)
    compiler.symlink_to(clang.name)
    assert toolchain.derive(compiler) is None


def test_an_entry_with_a_response_file_derives_nothing(tmp_path: Path) -> None:
    """An ``@file`` word among the entry's words as written: GCC reads the file (it can
    hold ``--specs``, ``-B`` or ``--sysroot``), the engine cannot, so nothing is
    derived."""
    root = tmp_path.resolve()
    _toolchain(root / "tc")
    chains = toolchain.Toolchains(lambda _triple: True)
    word = "tc/bin/arm-none-eabi-gcc"
    assert chains.sysroot_for(word, root, "arm-none-eabi") is not None
    assert chains.sysroot_for(word, root, "arm-none-eabi", refused=True) is None


def test_a_response_file_through_the_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``@nano.rsp`` holding ``--specs=nano.specs``: the engine does not see into it (the
    compile-command filter drops the word), GCC reads newlib-nano: nothing derived."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    (root / "nano.rsp").write_text("--specs=nano.specs\n")
    analyse, ids, _ = _analyse(root, monkeypatch, [str(compiler), "@nano.rsp"])
    assert ids == {"IMPL_ALWAYS", "IMPL_OTHER"}
    assert _decision(analyse, root).sysroot.source is SysrootSource.none
    assert analyse.toolchains.record() == ()


def test_iwithprefix_through_the_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``-iprefix p/ -iwithprefix inc``: GCC searches ``p/inc`` AHEAD of its C library,
    clang after the sysroot's: a derived sysroot would turn GCC's read into another, so
    nothing is derived and ``p/inc/stdio.h`` is read, as GCC reads it."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    analyse, ids, _ = _analyse(
        root,
        monkeypatch,
        [str(compiler), "-iprefix", f"{root}/p/", "-iwithprefix", "inc"],
        files={"p/inc/stdio.h": "#pragma once\n#define SETTING_LIBC 1\n"},
    )
    assert ids == {"IMPL_ALWAYS", "IMPL_SETTING"}
    assert _decision(analyse, root).sysroot.source is SysrootSource.none


def _failing_is_file(
    monkeypatch: pytest.MonkeyPatch,
    failing: Callable[[Path], bool],
    error: int = errno.EACCES,
) -> None:
    """``Path.is_file`` raising the ``OSError`` of ``error`` for the paths ``failing``
    names: ``PermissionError`` by default, as it does for an unreadable directory on
    Python 3.11 to 3.13 (root included)."""
    is_file = Path.is_file

    def raising(self: Path, *args: Any, **kwargs: Any) -> bool:
        if failing(self):
            raise OSError(error, os.strerror(error), str(self))
        return is_file(self, *args, **kwargs)

    monkeypatch.setattr(Path, "is_file", raising)


def test_an_unreadable_candidate_is_not_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A candidate whose ``include/stdio.h`` cannot be stat'ed is not accepted, and the
    next one is tried: no exception reaches the analysis."""
    root = tmp_path.resolve()
    _toolchain(root / "tc", "debian")
    compiler = _toolchain(root / "tc")
    _failing_is_file(
        monkeypatch, lambda path: path.name == "stdio.h" and "lib" not in path.parts
    )
    assert toolchain.derive(compiler) == str(root / "tc" / "lib" / "arm-none-eabi")


def test_an_unreadable_compiler_derives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    _failing_is_file(monkeypatch, lambda path: path.name == "arm-none-eabi-gcc")
    assert toolchain.derive(compiler) is None


@pytest.mark.parametrize(
    "error", [errno.ENAMETOOLONG, errno.EIO], ids=["enametoolong", "eio"]
)
def test_a_candidate_failing_otherwise_is_not_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: int
) -> None:
    """Not only a permission: any ``OSError`` that ``Path.is_file`` does not swallow
    itself (a name too long, an I/O error) is "not accepted", the next candidate is
    tried, and the staleness check raises nothing either."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc", "debian")
    _toolchain(root / "tc")
    record = ((str(compiler), str(root / "tc" / "arm-none-eabi")),)
    _failing_is_file(
        monkeypatch,
        lambda path: path.name == "stdio.h" and path.parent.parent.parent.name != "lib",
        error,
    )
    assert toolchain.derive(compiler) == str(root / "tc" / "lib" / "arm-none-eabi")
    assert toolchain.changed(record, {})


def test_a_nul_in_the_compilers_path_derives_nothing(tmp_path: Path) -> None:
    """A NUL in the compiler's directory, which a database may hold: resolving it
    raises ``ValueError``, which is "nothing derived" and no exception."""
    root = tmp_path.resolve()
    _toolchain(root / "tc")
    assert toolchain.derive(root / "tc\x00" / "bin" / "arm-none-eabi-gcc") is None
    assert not toolchain.changed(
        ((str(root / "tc\x00" / "bin" / "arm-none-eabi-gcc"), None),), {}
    )


def test_the_staleness_check_survives_an_unreadable_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The re-derivation of a later build (:func:`toolchain.changed`) meets the same
    failure: it reads "nothing derived" (so changed), and raises nothing."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    record = ((str(compiler), str(root / "tc" / "arm-none-eabi")),)
    assert not toolchain.changed(record, {})
    _failing_is_file(monkeypatch, lambda path: path.name == "stdio.h")
    assert toolchain.changed(record, {})


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions that bind the running user",
)
def test_a_candidate_that_cannot_be_read_is_not_accepted(tmp_path: Path) -> None:
    """The real thing: the candidate directory is mode 000."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc")
    locked = root / "tc" / "arm-none-eabi"
    locked.chmod(0)
    try:
        assert toolchain.derive(compiler) is None
        assert toolchain.changed(((str(compiler), str(locked)),), {})
    finally:
        locked.chmod(0o755)


def test_the_derived_directory_keeps_the_written_letter_case(tmp_path: Path) -> None:
    """The triple is read case-blind, but the directory is spelled as the compiler's
    name writes it (on a case-insensitive file system too)."""
    root = tmp_path.resolve()
    compiler = root / "tc" / "bin" / "ARM-none-eabi-gcc"
    compiler.parent.mkdir(parents=True)
    compiler.write_text("")
    (root / "tc" / "ARM-none-eabi" / "include").mkdir(parents=True)
    (root / "tc" / "ARM-none-eabi" / "include" / "stdio.h").write_text("")
    assert toolchain.derive(compiler) == str(root / "tc" / "ARM-none-eabi")


def test_a_stdio_directory_is_not_accepted(tmp_path: Path) -> None:
    """``include/stdio.h`` must be a file: a directory of that name is no C library."""
    root = tmp_path.resolve()
    compiler = _toolchain(root / "tc", stdio=False)
    (root / "tc" / "arm-none-eabi" / "include" / "stdio.h").mkdir()
    assert toolchain.derive(compiler) is None


def _derived_lines(app: SphinxTestApp) -> list[str]:
    out = strip_colors(app._status.getvalue()) + strip_colors(app._warning.getvalue())
    return [line for line in out.splitlines() if "derived from the compiler" in line]


def test_the_log_line_is_printed_again_by_the_next_build(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """At Sphinx's verbose level, the line ``sysroot <dir> derived from the compiler
    <path>`` is printed by each build that derives, also by a second build in the same
    process; none without ``-v``."""
    _project(tmp_path, **TOOLCHAIN_PROJECT)
    app = _build(tmp_path, make_app, verbosity=1)
    assert len(_derived_lines(app)) == 1
    app = _build(tmp_path, make_app, verbosity=1)
    assert len(_derived_lines(app)) == 1
    app = _build(tmp_path, make_app)
    assert _derived_lines(app) == []


def test_candidate_1_appears_while_candidate_2_was_derived(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """A derivation that moves from one directory to another, the database unchanged:
    the Debian layout was derived, then the tarball layout's ``stdio.h`` appears, which
    comes first: the document is read again with it."""
    files = dict(TOOLCHAIN_PROJECT["files"])
    files.pop(STDIO)
    files["toolchain/lib/arm-none-eabi/include/stdio.h"] = (
        "#pragma once\n#define __NEWLIB__ 1\n"
    )
    _project(tmp_path, toml_extra=TOOLCHAIN_PROJECT["toml_extra"], files=files)
    app = _build(tmp_path, make_app)
    assert _traced(app) == {"S_NEWLIB"}
    (tmp_path / STDIO).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / STDIO).write_text("#pragma once\n#define OTHER_LIBC 1\n")
    app = _build(tmp_path, make_app, freshenv=False)
    assert _traced(app) == {"S_OTHER_LIBC"}
    pickled = _pickled_ns(app)
    app = _build(tmp_path, make_app, freshenv=False)
    _no_change(app, pickled)


@UNIX
def test_a_symlinked_compiler_retargeted(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """The database names ``link/bin/arm-none-eabi-g++`` and ``link/bin`` is moved to
    another installation: the written path and the database are unchanged, the derived
    directory is not, and the document is read again."""
    files = {
        **TOOLCHAIN_PROJECT["files"],
        "toolchain2/bin/arm-none-eabi-g++": "",
        "toolchain2/arm-none-eabi/include/stdio.h": "#pragma once\n#define OTHER_LIBC 1\n",
    }
    files["build/compile_commands.json"] = files["build/compile_commands.json"].replace(
        "../toolchain/bin/", "../link/bin/"
    )
    _project(tmp_path, toml_extra=TOOLCHAIN_PROJECT["toml_extra"], files=files)
    (tmp_path / "link").mkdir()
    (tmp_path / "link" / "bin").symlink_to(tmp_path / "toolchain" / "bin")
    app = _build(tmp_path, make_app)
    assert _traced(app) == {"S_NEWLIB"}
    (tmp_path / "link" / "bin").unlink()
    (tmp_path / "link" / "bin").symlink_to(tmp_path / "toolchain2" / "bin")
    app = _build(tmp_path, make_app, freshenv=False)
    assert _traced(app) == {"S_OTHER_LIBC"}
