"""The ``--specs`` files an entry names, read where a sysroot is derived from its
compiler's path (:mod:`.toolchain`; the twin of ubCode's ``preproc/specs.rs``).

GCC reads a spec file named by ``--specs=NAME`` (or ``-specs=NAME``) before it runs, and
a spec file can change everything GCC does, the headers it reads included:
``nano.specs`` puts newlib-nano's ``include/newlib-nano`` first, ``picolibc.specs``
replaces the C library. Most shipped files (``nosys.specs``, ``rdimon.specs``) only
change linking. So an entry with spec words derives its sysroot only when every one of
its spec files is PROVEN not to change which headers are read, or to change them only in
the one measured way ``nano.specs`` does; everything else derives nothing.

Which toolchains (:func:`reads_spec_files`): an Arm bare-metal EABI one only, the target
whose GCC's own spec names were measured (:data:`BUILTIN`); for any other an entry with a
spec word derives nothing.

Where the file is (:func:`read_spec_file`): NAME is a bare file name (no ``/``, ``\\``
or ``:``), looked for in the places GCC 13.2 itself searches for it, measured per layout
(:func:`_places`), and nowhere else (not GCC's working-directory fallback). Those places
name GCC's version directory, so ``<top>/lib/gcc/<triple>`` must hold exactly one
directory. Found in none, a copy in any place whose bytes differ from another's, a file
over 64 KiB, bytes that are not UTF-8, or any file-system failure: not accepted.

What it may hold (:func:`classify`, an allow-list; anything else is not accepted):

- lines as GCC reads them: a NUL anywhere refuses, and so does a CR anywhere but
  directly before an LF (GCC also drops a CR right after an LF, which is not
  modelled: no shipped file holds one); a CR before an LF is dropped; a
  definition's body ends only at an EMPTY line, and inside a body every line is body
  text; outside a body only empty lines, ``#`` comments, ``%rename OLD NEW`` and
  ``*NAME:`` lines (names ``[A-Za-z][A-Za-z0-9_]*``);
- the line directly after a ``*NAME:`` line exists and, after its leading spaces and
  tabs, is not empty and does not start with ``#``: GCC skips white space, empty lines
  and comments after ``*NAME:`` up to two empty lines in a row, so its body could
  otherwise begin in the next block (measured);
- renames and definitions of the link-time specs (:data:`LINK`) and of names local to
  the file (renamed from a link-time or local name, or defined and referenced as
  ``%(NAME)`` from a link-time or local definition); their bodies are only used when
  linking and are not read;
- once, the ``nano.specs`` form: ``%rename cpp_unique_options X`` and, after it, a
  ``*cpp_unique_options:`` whose body is ONE line of one or more ``-isystem DIR`` then
  ``%(X)``, separated by spaces and tabs only, X named nowhere else in the file. DIR is
  a path starting with ``/`` of the characters
  ``A-Z a-z 0-9 _ . / + -``, no ``..`` component, optionally after ``=`` (GCC's
  sysroot). The file then adds those directories, searched first among the system
  directories.

An ``=`` DIR is the derived sysroot joined with the rest, and only in the Arm GNU layout
(``<top>/<triple>``), whose GCC has its sysroot there (measured); Debian's GCC has none and
keeps ``=/...`` as written, so in the Debian layout it is not accepted. Every added
directory must exist.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sphinx_codelinks.analyse.preproc.toolchain import Toolchain

_LINK_TIME_UNDUMPED = frozenset(
    {
        "link_itm",
        "link_libasan",
        "link_libhwasan",
        "link_liblsan",
        "link_libtsan",
        "link_libubsan",
        "mflib",
        "mfwrap",
    }
)
"""The names GCC 13.2's built-in ``link_command`` references with ``%(...)`` without
listing them in ``-dumpspecs`` (measured, Arm GNU and Debian alike): referenced from
nowhere else, so they are link-time only."""

LINK = (
    frozenset({"link", "lib", "libgcc", "startfile", "endfile", "link_gcc_c_sequence"})
    | _LINK_TIME_UNDUMPED
)
"""The spec names a file may rename and define: only used when linking."""

BUILTIN = (
    frozenset(
        [
            "asm",
            "asm_debug",
            "asm_debug_option",
            "asm_final",
            "asm_options",
            "invoke_as",
            "cpp",
            "cpp_options",
            "cpp_debug_options",
            "cpp_unique_options",
            "trad_capable_cpp",
            "cc1",
            "cc1_options",
            "cc1plus",
            "link_gcc_c_sequence",
            "link_ssp",
            "endfile",
            "link",
            "lib",
            "link_gomp",
            "libgcc",
            "startfile",
            "cross_compile",
            "version",
            "multilib",
            "multilib_defaults",
            "multilib_extra",
            "multilib_matches",
            "multilib_exclusions",
            "multilib_options",
            "multilib_reuse",
            "linker",
            "linker_plugin_file",
            "lto_wrapper",
            "lto_gcc",
            "post_link",
            "link_libgcc",
            "md_exec_prefix",
            "md_startfile_prefix",
            "md_startfile_prefix_1",
            "startfile_prefix_spec",
            "sysroot_spec",
            "sysroot_suffix_spec",
            "sysroot_hdrs_suffix_spec",
            "self_spec",
            "subtarget_cpp_spec",
            "asm_cpu_spec",
            "subtarget_extra_asm_spec",
            "subtarget_asm_float_spec",
            "link_command",
        ]
    )
    | _LINK_TIME_UNDUMPED
)
"""GCC's own spec names: the 50 ``-dumpspecs`` prints (GCC 13.2, ``arm-none-eabi``, the
Arm GNU and Debian builds alike), and :data:`_LINK_TIME_UNDUMPED`. None of them is local
to a file."""

MAX_SPEC_FILE_BYTES = 64 * 1024
"""The largest spec file read (the shipped ones are under 1 KiB)."""

_NAME = r"[A-Za-z][A-Za-z0-9_]*"
_RENAME = re.compile(rf"%rename[ \t]+({_NAME})[ \t]+({_NAME})[ \t]*")
_DEFINITION = re.compile(rf"\*({_NAME}):[ \t]*")
_DIR = re.compile(r"=?/[A-Za-z0-9_./+\-]*")
_SEPARATORS = re.compile(r"[ \t]+")
_HEADERS = "cpp_unique_options"
"""The one compile-time spec a file may redefine, in ``nano.specs``' form."""


@dataclass(frozen=True)
class SpecFile:
    """What a spec file's text is (:func:`classify`)."""

    accepted: bool
    """It changes which headers are read in no way but :attr:`adds`."""
    adds: tuple[str, ...] = ()
    """The directories it searches first among the system directories, as written
    (``=/include/newlib-nano``)."""
    names: frozenset[str] = frozenset()
    """Every spec name the file names: defined (``*NAME:``), or renamed (``%rename``'s
    OLD and NEW)."""
    headers: frozenset[str] = frozenset()
    """For a file in ``nano.specs``' form, the two names its pair touches
    (``cpp_unique_options`` and its X); no other spec file of the same entry may name
    them, since GCC reads an entry's spec files into one namespace."""


NOT_ACCEPTED = SpecFile(accepted=False)


@dataclass(frozen=True)
class SpecRead:
    """What :func:`read_spec_file` gives for an accepted spec file of a toolchain."""

    adds: tuple[str, ...]
    """The directories it adds, resolved, each an existing directory."""
    sysroot_relative: bool
    """One of them was written in the ``=`` form (relative to GCC's sysroot), which an
    entry's ``-isysroot`` moves."""
    names: frozenset[str]
    """:attr:`SpecFile.names`."""
    headers: frozenset[str]
    """:attr:`SpecFile.headers`."""


def spec_name(word: str) -> str | None:
    """The NAME of a spec word: exactly ``--specs=NAME`` or ``-specs=NAME``, NAME not
    empty; ``None`` for every other word (``--specs NAME`` in two words, ``--spec=``,
    ...), which the word rule of :mod:`.toolchain` refuses as before."""
    for prefix in ("--specs=", "-specs="):
        if word.startswith(prefix) and len(word) > len(prefix):
            return word[len(prefix) :]
    return None


def bare_name(name: str) -> bool:
    """Whether a spec word's NAME is a bare file name: no ``/``, ``\\`` or ``:`` (a
    drive on Windows), not ``.`` or ``..``, no NUL."""
    return (
        "/" not in name
        and "\\" not in name
        and ":" not in name
        and "\0" not in name
        and name not in (".", "..")
    )


def reads_spec_files(prefix: str) -> bool:
    """Whether spec files are read for a toolchain whose triple prefix is ``prefix``:
    an Arm bare-metal EABI one, its first ``-``-separated component starting with
    ``arm`` and its last with ``eabi`` (ASCII, any case: ``arm-none-eabi``,
    ``armeb-none-eabi``, ``arm-zephyr-eabi``). :data:`BUILTIN` is that target's
    measured list (GCC 13.2); another target's GCC has spec names of its own a file
    could redefine to change the headers (``powerpc-eabi``'s ``cpp_os_default``)."""
    if not prefix.isascii():
        return False
    parts = prefix.lower().split("-")
    return parts[0].startswith("arm") and parts[-1].startswith("eabi")


_SHAPE_D = re.compile(r"-[fmWOg][A-Za-z0-9_+.\-]*")
_FLAGS = frozenset(
    {
        "-c",
        "-S",
        "-E",
        "-pipe",
        "-MD",
        "-MMD",
        "-MP",
        "-ansi",
        "-pedantic",
        "-nostdlib",
        "-nostartfiles",
        "-nodefaultlibs",
    }
)


def may_precede_an_adding_spec_word(word: str) -> bool:
    """Whether ``word``, standing directly before a spec word, cannot take that spec
    word as its value, by shape (the compiler word itself is the caller's case):

    - a word not starting with ``-`` (an operand, or some option's value);
    - a ``-`` word holding ``=`` with a character other than ``-`` and ``=`` before
      it (``-mcpu=cortex-m4``, ``--specs=nosys.specs``);
    - ``-f``, ``-m``, ``-W``, ``-O`` or ``-g`` followed only by
      ``A-Z a-z 0-9 _ + . -`` (``-mthumb``, ``-Wall``, ``-O2``), but not
      ``-fintrinsic-modules-path`` nor a word starting ``-gnat``: Fortran's and Ada's
      options that take the next word (GCC 13.2's ``--help=separate``, measured);
    - ``-D``, ``-U`` or ``-I`` with at least one more character;
    - one of ``-c``, ``-S``, ``-E``, ``-pipe``, ``-MD``, ``-MMD``, ``-MP``,
      ``-ansi``, ``-pedantic``, ``-nostdlib``, ``-nostartfiles``,
      ``-nodefaultlibs``.

    Measured on GCC 13.2 (every option its help listings print in each shape, and 300
    generated words per shape): after each, GCC reads the spec file, or fails. Any
    other word (``-Xlinker``, ``-isystem``, ``-o``, ``-I``) may hand the spec word to
    another option, which GCC then does not read."""
    if not word.startswith("-"):
        return True
    before, equals, _after = word.partition("=")
    if equals and any(c not in "-=" for c in before):
        return True
    if _SHAPE_D.fullmatch(word):
        return word != "-fintrinsic-modules-path" and not word.startswith("-gnat")
    if word[:2] in ("-D", "-U", "-I") and len(word) > 2:
        return True
    return word in _FLAGS


def _headers_body(lines: list[str], x: str) -> tuple[str, ...] | None:
    """The directories of a ``*cpp_unique_options:`` body in ``nano.specs``' form
    (one line: ``-isystem DIR`` pairs, then ``%(X)``, separated by spaces and tabs
    only: any other character, a form feed or a lone CR included, is inside a token,
    which then matches none), as written; ``None`` for any other body."""
    if len(lines) != 1:
        return None
    tokens = [t for t in _SEPARATORS.split(lines[0]) if t]
    if len(tokens) < 3 or len(tokens) % 2 == 0 or tokens[-1] != f"%({x})":
        return None
    dirs: list[str] = []
    for option, directory in zip(tokens[:-1:2], tokens[1:-1:2], strict=True):
        if option != "-isystem" or not _DIR.fullmatch(directory):
            return None
        if ".." in directory.removeprefix("=").split("/"):
            return None
        dirs.append(directory)
    return tuple(dirs)


def classify(text: str) -> SpecFile:
    """Whether a spec file's ``text`` changes which headers GCC reads in no way but the
    directories it adds first (the module docs): an allow-list, anything else
    :data:`NOT_ACCEPTED`."""
    if "\0" in text or "\r" in text.replace("\r\n", ""):
        return NOT_ACCEPTED
    renames: list[tuple[str, str]] = []
    definitions: list[tuple[str, list[str]]] = []
    body: list[str] | None = None
    for raw in text.split("\n"):
        line = raw.removesuffix("\r")
        if body is not None:
            if not body:
                # the first body line: GCC would skip it, and an empty line after it
                first = line.lstrip(" \t")
                if first == "" or first.startswith("#"):
                    return NOT_ACCEPTED
                body.append(line)
            elif line == "":
                body = None
            else:
                body.append(line)
            continue
        if line == "" or line.startswith("#"):
            continue
        if rename := _RENAME.fullmatch(line):
            renames.append((rename.group(1), rename.group(2)))
            continue
        if definition := _DEFINITION.fullmatch(line):
            body = []
            definitions.append((definition.group(1), body))
            if definition.group(1) == _HEADERS and not any(
                old == _HEADERS for old, _new in renames
            ):
                return NOT_ACCEPTED  # nano.specs' rename stands before its definition
            continue
        return NOT_ACCEPTED
    if body is not None and not body:
        return NOT_ACCEPTED  # a *NAME: line at the end of the file

    # the one header-changing form, at most once, both halves together
    headers_renames = [new for old, new in renames if old == _HEADERS]
    headers_definitions = [lines for name, lines in definitions if name == _HEADERS]
    if len(headers_renames) > 1 or len(headers_definitions) > 1:
        return NOT_ACCEPTED
    if len(headers_renames) != len(headers_definitions):
        return NOT_ACCEPTED
    x = headers_renames[0] if headers_renames else None
    adds: tuple[str, ...] = ()
    if x is not None:
        if x in BUILTIN:
            return NOT_ACCEPTED
        # X is named only by that rename: never defined, renamed or renamed into
        if any(name == x for name, _ in definitions) or any(
            x in (old, new) for old, new in renames if old != _HEADERS
        ):
            return NOT_ACCEPTED
        found = _headers_body(headers_definitions[0], x)
        if found is None:
            return NOT_ACCEPTED
        adds = found

    # the names local to the file, to a fixed point (X cannot be one: it is named
    # nowhere but in its rename, checked above)
    local: set[str] = set()
    changed = True
    while changed:
        changed = False
        for old, new in renames:
            if (
                new not in local
                and new not in BUILTIN
                and (old in LINK or old in local)
            ):
                local.add(new)
                changed = True
        for name, _lines in definitions:
            if name in local or name in BUILTIN:
                continue
            reference = f"%({name})"
            if any(
                (other in LINK or other in local) and reference in "\n".join(lines)
                for other, lines in definitions
            ):
                local.add(name)
                changed = True

    for old, new in renames:
        if old == _HEADERS:
            continue
        if not (old in LINK or old in local) or new in BUILTIN:
            return NOT_ACCEPTED
    for name, _lines in definitions:
        if name != _HEADERS and name not in LINK and name not in local:
            return NOT_ACCEPTED
    return SpecFile(
        accepted=True,
        adds=adds,
        names=frozenset(name for pair in renames for name in pair)
        | frozenset(name for name, _lines in definitions),
        headers=frozenset({_HEADERS, x}) if x is not None else frozenset(),
    )


# -- the file system: one seam per call, every failure "not accepted" ------------------


class _NotAccepted(Exception):
    """A file-system failure while looking for or reading a spec file."""


_stat = os.stat
_listdir = os.listdir


def _read(path: str) -> bytes:
    """The bytes of ``path``, at most one more than :data:`MAX_SPEC_FILE_BYTES`."""
    with open(path, "rb") as handle:
        return handle.read(MAX_SPEC_FILE_BYTES + 1)


def _file(path: str, seen: set[tuple[int, int]]) -> bytes | None:
    """The bytes of the spec file at ``path``, ``None`` when there is none or it is a
    file already in ``seen`` (its device and inode, where the system gives them: one
    file GCC's list names twice is read once); raises :class:`_NotAccepted` for a
    non-regular or too large file, or a failure."""
    try:
        status = _stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError) as error:
        raise _NotAccepted from error
    if not stat.S_ISREG(status.st_mode) or status.st_size > MAX_SPEC_FILE_BYTES:
        raise _NotAccepted
    if status.st_ino:
        identity = (status.st_dev, status.st_ino)
        if identity in seen:
            return None
        seen.add(identity)
    try:
        data = _read(path)
    except (OSError, ValueError) as error:
        raise _NotAccepted from error
    if len(data) > MAX_SPEC_FILE_BYTES:
        raise _NotAccepted
    return data


def _version(toolchain: Toolchain) -> str:
    """The name of GCC's version directory, the one directory in
    ``<top>/lib/gcc/<triple>``, in the Arm GNU layout only when
    ``<top>/libexec/gcc/<triple>/<it>`` is a directory too, where that GCC's cc1 is
    (Debian's GCC keeps cc1 in the version directory itself); raises
    :class:`_NotAccepted` when there is none, more than one, no such twin, or the
    directory cannot be listed or read: the compiler, not run, does not say which
    version it is."""
    base = os.path.join(toolchain.top, "lib", "gcc", toolchain.prefix)
    try:
        names = _listdir(base)
    except (OSError, ValueError) as error:
        raise _NotAccepted from error
    versions = [name for name in names if _is_dir(os.path.join(base, name))]
    if len(versions) != 1:
        raise _NotAccepted
    # the Arm GNU layout keeps cc1 in TOP/libexec/gcc/P/V: V is GCC's own only when
    # that is a directory too; Debian's keeps cc1 in V itself (measured)
    if toolchain.first and not _is_dir(
        os.path.join(toolchain.top, "libexec", "gcc", toolchain.prefix, versions[0])
    ):
        raise _NotAccepted
    return versions[0]


def _places(toolchain: Toolchain, version: str) -> list[str]:
    """The directories GCC 13.2 looks in for a spec file, in its order, before its
    working directory: what ``-print-search-dirs`` prints as its libraries, measured
    per layout by planting a file in one place at a time (TOP the toolchain's top, D the
    sysroot, P the triple, V the version). ``D/lib`` is spelled as GCC spells it,
    through V and ``..``, so a linked V resolves as GCC's does.

    - Arm GNU (candidate 1): ``TOP/lib/gcc/P/V``, ``TOP/lib/gcc``, ``D/lib/P/V``,
      ``D/lib`` (each spelled twice: through ``TOP/lib/gcc/P/V/../../../..`` and as
      ``TOP/P``), ``D/usr/lib/P/V``, ``D/usr/lib``.
    - Debian (candidate 2): ``TOP/lib/gcc/P/V``, ``TOP/lib/gcc``, ``D/lib/P/V``,
      ``D/lib`` (through ``TOP/lib/gcc/P/V/../../..``); not ``D/newlib`` by that name
      (the package reaches it through its link ``D/lib -> newlib``), no ``D/usr``.

    Never a multilib directory: GCC does not search one for a spec file (measured)."""
    gcc = os.path.join(toolchain.top, "lib", "gcc")
    v = os.path.join(gcc, toolchain.prefix, version)
    ups = ("..",) * (4 if toolchain.first else 3)
    up = os.path.join(v, *ups, toolchain.prefix, "lib")
    places = [v, gcc, os.path.join(up, toolchain.prefix, version), up]
    if toolchain.first:
        d = toolchain.sysroot
        places += [
            os.path.join(d, "lib", toolchain.prefix, version),
            os.path.join(d, "lib"),
            os.path.join(d, "usr", "lib", toolchain.prefix, version),
            os.path.join(d, "usr", "lib"),
        ]
    return places


def _is_dir(path: str) -> bool:
    try:
        return stat.S_ISDIR(_stat(path).st_mode)
    except (OSError, ValueError):
        return False


def read_spec_file(toolchain: Toolchain, name: str) -> SpecRead | None:
    """What the spec file ``name`` of ``toolchain`` is: the directories it adds,
    resolved (an ``=`` DIR joined to the sysroot, in the Arm GNU layout only), each an
    existing directory, and the names it touches; ``None`` when it is not accepted: not a bare name, GCC's version directory not
    one, found in none of :func:`_places`, copies that differ, a file :func:`classify` does not accept, an added directory that does not
    exist, or any file-system failure. Never raises."""
    if not bare_name(name):
        return None
    try:
        places = _places(toolchain, _version(toolchain))
        seen: set[tuple[int, int]] = set()
        found = [
            data
            for data in (_file(os.path.join(place, name), seen) for place in places)
            if data is not None
        ]
    except _NotAccepted:
        return None
    if not found or any(data != found[0] for data in found[1:]):
        return None
    try:
        text = found[0].decode("utf-8")
    except UnicodeDecodeError:
        return None
    verdict = classify(text)
    if not verdict.accepted:
        return None
    added: list[str] = []
    for written in verdict.adds:
        if written.startswith("="):
            if not toolchain.first:
                return None
            directory = toolchain.sysroot + written[1:]
        else:
            directory = written
        if not _is_dir(directory):
            return None
        added.append(directory)
    return SpecRead(
        adds=tuple(added),
        sysroot_relative=any(written.startswith("=") for written in verdict.adds),
        names=verdict.names,
        headers=verdict.headers,
    )
