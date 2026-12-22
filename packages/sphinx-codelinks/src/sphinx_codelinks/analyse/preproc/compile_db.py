"""Discover, read, and filter compile_commands.json for libclang."""

from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sphinx_codelinks.analyse.preproc.builtin_headers import passes_next_argument
from sphinx_codelinks.analyse.preproc.cc1_options import (
    CC1_PLUGIN_ARG_PREFIX,
    CC1_TAKES_A_VALUE,
)
from sphinx_codelinks.analyse.preproc.config_file import (
    Budget,
    ConfigFileError,
    names_a_path,
    read_config_file,
)
from sphinx_codelinks.analyse.preproc.driver_options import (
    CL_IGNORES,
    CL_TAKES_A_VALUE,
    GNU_TAKES_A_VALUE,
)
from sphinx_codelinks.config import (
    DEFAULT_C_STD,
    DEFAULT_HEADER_LANGUAGE,
    PreprocessorConfig,
)

_DB_NAME = "compile_commands.json"
_BOUNDARY_MARKERS = (".git", "ubproject.toml", "pyproject.toml")

# The rule table: which arguments of a compile command are left out of the parse, and
# which arguments handed on to the compiler are kept. An analysis only reads: an
# argument passed on must not make the parse write, modify or delete a file, print on
# the process' standard output (a language server's protocol channel) or read its
# standard input. design/preproc-compile-command-filter.md states the table as a whole,
# with the rules that live in filter_args' control flow, and the audit of every option
# of clang 18.1.1 that hands an argument on.

# Driver options left out with the argument after them, their value.
_DROP_WITH_VALUE = {
    # an output, or the dependency file and its target names
    "-o",
    "-MF",
    "-MT",
    "-MQ",
    "-MJ",
    # a configuration file that is not read in its place (named without a directory,
    # or one clang would not read: _filter reads the others): clang applies every
    # option in it, unseen by this filter
    "--config",
    # driver writers: a compilation-database fragment into the directory named, a
    # diagnostic log into the file named
    "-gen-cdb-fragment-path",
    "-diagnostic-log-file",
    # a precompiled header: a binary file of the repository the parse would load
    "-include-pch",
    # the entry's own working directory: the engine gives every parse its own, the
    # entry's directory, first
    "-working-directory",
    # the separate-valued members of the modules family (see _DROP_PREFIXES)
    "-fmodule-implementation-of",
    "-fmodule-feature",
    "-fmodules-user-build-path",
    # driver queries that print their answer on standard output (see _DROP_PREFIXES)
    "--print-file-name",
    "--print-prog-name",
}
# Exact driver options left out: -c, and the dependency options, with which the parse
# would write a dependency file (-MD, --write-dependencies, ...) or print the dependency
# rule on the process' standard output (-M, --dependencies, ...).
_DROP_EXACT = {
    "-c",
    "-MMD",
    "-MD",
    "-MG",
    "-MP",
    "-M",
    "-MM",
    "-MV",
    "--dependencies",
    "--user-dependencies",
    "--print-missing-file-dependencies",
    "--write-dependencies",
    "--write-user-dependencies",
    # the CPU and tuning lists: the driver prints them, and the parse reads its
    # translation unit from standard input instead of the entry's file
    "-mcpu=help",
    "-mtune=help",
    # the driver's immediate queries (Driver::HandleImmediateArgs) that print their
    # answer on standard output and refuse the parse
    "--help",
    "--help-hidden",
    "-help",
    "--version",
    "-dumpmachine",
    "-dumpversion",
    # clang-cl's help, in its spellings (/help and /? also read as input paths in the
    # GNU driver mode, which no entry has a use for)
    "/help",
    "/HELP",
    "-HELP",
    "/?",
    "-?",
    # actions with which the driver plans several jobs, and creates and removes a
    # temporary file in the temporary directory (the parse is refused)
    "-emit-interface-stubs",
    "-rewrite-objc",
    "-rewrite-legacy-objc",
}
# Prefixes of driver options left out, joined values included.
_DROP_PREFIXES = (
    # a configuration file, joined (--config=<file>), not read in its place (see
    # _DROP_WITH_VALUE), and the directories the driver loads a default configuration
    # file from (clang.cfg, <triple>-clang.cfg)
    "--config=",
    "--config-user-dir=",
    "--config-system-dir=",
    # the entry's own working directory, joined (see _DROP_WITH_VALUE)
    "-working-directory=",
    # every driver query named -print-... (most print their answer and refuse the
    # parse; -print-supported-cpus also reads the translation unit from standard
    # input), and --autocomplete=, which prints the options that complete a prefix
    "-print-",
    "--print-",
    "--autocomplete=",
    # clang-cl's /showIncludes (and :user), which prints every include on standard output
    "/showIncludes",
    "-showIncludes",
    # the modules family: with modules on, the parse writes a module cache (under the
    # user's cache directory when no path is named) and prunes old modules from it.
    # A modular build is read with textual inclusion instead.
    "-fmodules",
    "-fmodule-",
    "-fcxx-modules",
    "-fimplicit-module-maps",
    "-fimplicit-modules",
    "-fprebuilt-module-path=",
    "-fprebuilt-implicit-modules",
    "-fapinotes-modules",
    "-fbuild-session-",
    "-fbuiltin-module-map",
)

# The options that hand the argument after them to the compiler (cc1) as it is,
# unread by the driver; -Xclang=<value> is the same carrier with its value joined, and
# a -Wp,<values> argument does the same with each of its comma-separated values.
# Behind them only what changes what the parse READS is kept (an allowlist): a carried
# option that is not one is left out with its carrier, and with the carried value
# after it when it takes one (cc1_options.CC1_TAKES_A_VALUE).
_CARRIERS = frozenset({"-Xclang", "-Xpreprocessor"})
# A configuration file, separate and joined: one named by a path is read in its place
# (config_file); one named without a directory is left out.
_CONFIG = "--config"
_CONFIG_EQ = "--config="
_JOINED_XCLANG = "-Xclang="
_WP = "-Wp,"
# The options whose value the DRIVER reads as one of its own options, one argument:
# for one architecture's compile, for an OpenMP offloading target, and clang-cl's
# /clang:<option> (-clang:<option>). Their value goes through the rules a bare option
# does.
_CL_PASS_THROUGH = ("/clang:", "-clang:")
# Carried options kept, that take no value.
_CARRIED_FLAGS = frozenset(
    {
        # language extensions and dialect switches, which predefine macros or change
        # what the preprocessor reads (each measured to change an #if arm as the
        # compile does; -fsigned-char, -frtti, -fno-exceptions and -fno-cxx-exceptions
        # are no cc1 options, and a compile given them is refused)
        "-fms-extensions",
        "-fno-ms-extensions",
        "-fms-compatibility",
        "-fno-ms-compatibility",
        "-fdeclspec",
        "-fno-declspec",
        "-fblocks",
        "-fno-blocks",
        "-fchar8_t",
        "-fno-char8_t",
        "-fopenmp",
        "-undef",
        "-fno-signed-char",
        "-fsigned-wchar",
        "-fno-signed-wchar",
        "-fdeprecated-macro",
        "-fno-deprecated-macro",
        "-ffreestanding",
        "-fgnu89-inline",
        "-fno-rtti",
        "-fexceptions",
        "-fcxx-exceptions",
        # the system include search left out
        "-nostdsysteminc",
        "-nostdinc++",
        # clang's builtin headers left out (see builtin_headers)
        "-nobuiltininc",
    }
)
# Carried options kept, whose value is the next carried argument.
_CARRIED_SEPARATE = frozenset(
    {
        # macros
        "-D",
        "-U",
        # the include search
        "-I",
        "-isystem",
        "-iquote",
        "-idirafter",
        "-isysroot",
        "-iprefix",
        "-iwithprefix",
        "-iwithprefixbefore",
        "-internal-isystem",
        "-internal-externc-isystem",
        # files read before the source
        "-include",
        "-imacros",
        # the language, the target CPU, a target feature
        "-x",
        "-target-cpu",
        "-target-feature",
        # clang's builtin headers (see builtin_headers)
        "-resource-dir",
    }
)
# Carried options kept, with their value joined (-DX, -Idir, -std=c11); the value must
# not be empty.
_CARRIED_JOINED = (
    "-D",
    "-U",
    "-I",
    "-isystem",
    "-iquote",
    "-idirafter",
    "-isysroot",
    "-iprefix",
    "-iwithprefix",
    "-iwithprefixbefore",
    "-include",
    "-imacros",
    "-x",
    "-std=",
    "-fms-compatibility-version=",
    "-fgnuc-version=",
    "-fopenmp-version=",
    "-fwchar-type=",
)
# Other options that start like a joined one above and are not it: -include-pch reads
# a precompiled header, and -isystem-after is a driver option.
_NOT_JOINED = ("-include-pch", "-isystem-after")
# The options that read a file before the source, separate and joined (their carried,
# -Wp, and driver-value forms too): _Paths reads their value through every directory a
# kept argument names.
_FORCED_READ_SEPARATE = frozenset(
    {"-include", "-imacros", "--include", "--imacros", "/FI", "-FI"}
)
_FORCED_READ_JOINED = ("-include", "-imacros", "--include=", "--imacros=", "/FI", "-FI")
# The value-taking options of a -Wp, list besides cc1's: the dependency options in
# their -Wp, form.
_WP_TAKES_A_VALUE = frozenset({"-MD", "-MMD", "-MF", "-MT", "-MQ"})
# A -Wp, list whose first non-empty value is one of these is a dependency-file request
# the driver reads itself, discarding the other values.
_WP_DEPENDENCY_VALUES = frozenset({"-MD", "-MMD"})
# Separate-form flags whose following VALUE token must be kept verbatim (never
# treated as the input source and stripped by basename).
_KEEP_WITH_VALUE = {
    "-include",
    "-isystem",
    "-iquote",
    "-idirafter",
    "-isysroot",
    "-x",
    "-I",
}
# The argument after which the driver reads every argument as an input file.
END_OF_OPTIONS = "--"
# Minimum length for joined-form flags like -MFdep.d (prefix length = 3)
_MIN_JOINED_FLAG_LEN = 3

# Suffixes a compiler builds as a translation unit. A discovered C/C++ file
# absent from compile_commands.json is skipped only when it is a TU source
# (build-excluded); all other discovered files (headers) are parsed standalone.
TU_SOURCE_SUFFIXES = {".c", ".cpp", ".cc", ".cxx"}


# @Discover compile_commands.json by walking up from the source file, IMPL_PREPROC_3, impl, [FE_PREPROC]
def find_compile_db(start: Path, project_root: Path | None = None) -> Path | None:
    """Walk up from ``start`` looking for compile_commands.json.

    Stops at (inclusive) the directory that contains the db, or at
    ``project_root`` / a directory containing a boundary marker / fs root.
    """
    current = start if start.is_dir() else start.parent
    current = current.resolve()
    root = project_root.resolve() if project_root else None
    while True:
        candidate = current / _DB_NAME
        if candidate.is_file():
            return candidate
        if root is not None and current == root:
            return None
        if any((current / m).exists() for m in _BOUNDARY_MARKERS):
            return None
        if current.parent == current:  # filesystem root
            return None
        current = current.parent


def _carried(value: str) -> int:
    """Whether a value handed on to the compiler (behind ``-Xclang`` or
    ``-Xpreprocessor``, or in a ``-Wp,`` list) is kept: 0 when it is not, 1 when it is
    kept alone (``-fms-extensions``, ``-DX``, ``-Idir``, ``-std=c11``), 2 when it is
    kept with the carried value after it, its value (``-include``, ``-I``, ``-x``)."""
    if value in _CARRIED_FLAGS:
        return 1
    if value in _CARRIED_SEPARATE:
        return 2
    if value.startswith(_NOT_JOINED):
        return 0
    joined = any(
        value.startswith(option) and len(value) > len(option)
        for option in _CARRIED_JOINED
    )
    return 1 if joined else 0


def _takes_a_value(option: str) -> bool:
    """Whether the compiler (cc1) option ``option`` takes the next argument as its
    value (:data:`.CC1_TAKES_A_VALUE`, ``-plugin-arg-<name>``)."""
    return option in CC1_TAKES_A_VALUE or option.startswith(CC1_PLUGIN_ARG_PREFIX)


def _wp_split(arg: str) -> str | None:
    """What is kept of the ``-Wp,<values>`` argument ``arg``, a ``-Wp,`` of its own, or
    ``None`` when nothing is.

    A list whose first non-empty value is ``-MD`` or ``-MMD`` is the driver's
    dependency-file request, which discards the other values: none is kept. Otherwise
    each non-empty value is judged as a carried one (:func:`_carried`): kept with its
    value where it takes one, else left out with the value it takes (``-MF,dep.d``,
    ``-MT,t``, ``-MD,dep.d``, a cc1 option of :data:`.CC1_TAKES_A_VALUE`). When every
    value is kept the argument is kept as written; else the kept values make a ``-Wp,``
    of their own, in their order."""
    values = [value for value in arg[len(_WP) :].split(",") if value]
    if not values or values[0] in _WP_DEPENDENCY_VALUES:
        return None
    kept: list[str] = []
    index = 0
    while index < len(values):
        value = values[index]
        kind = _carried(value)
        if kind == 2 and index + 1 < len(values):
            kept += [value, values[index + 1]]
            index += 2
            continue
        if kind == 1:
            kept.append(value)
            index += 1
            continue
        takes = kind == 2 or value in _WP_TAKES_A_VALUE or _takes_a_value(value)
        index += 2 if takes else 1
    if kept == values:
        return arg
    return _WP + ",".join(kept) if kept else None


def _left_out(arg: str, input_file: str) -> int:
    """How many arguments, ``arg`` first, :func:`filter_args` leaves out at ``arg``:
    2 for an option whose separate value it leaves out with it (``-o out.o``,
    ``-MF dep.d``, ``--config file.cfg``; :data:`_DROP_WITH_VALUE`), 1 for one left
    out alone (``-c``, ``-MD``, ``-MFdep.d``, ``--config=file.cfg``, ``-fmodules``,
    ``-print-search-dirs``: :data:`_DROP_EXACT`, :data:`_DROP_PREFIXES`) and for the
    entry's own input, else 0. Checked in this order."""
    if arg in _DROP_WITH_VALUE:
        return 2
    if arg in _DROP_EXACT or arg.startswith(_DROP_PREFIXES):
        return 1
    if arg.startswith(("-MF", "-MT", "-MQ", "-MJ")) and len(arg) > _MIN_JOINED_FLAG_LEN:
        return 1  # joined form, e.g. -MFdep.d
    # the TU source positional (exact match, or same basename)
    if is_input(arg, input_file):
        return 1
    return 0


def _hands_on(arg: str) -> bool:
    """Whether ``arg`` hands an argument on (:func:`.passes_next_argument`), with its
    value joined or not (``-Xclang=<v>``, ``/clang:<v>``), or is a ``-Wp,`` list."""
    return passes_next_argument(arg) or arg.startswith(
        (_JOINED_XCLANG, _WP, *_CL_PASS_THROUGH)
    )


def _carrier_at(argv: list[str], index: int) -> tuple[str, str | None, int] | None:
    """The carrier ``argv[index]`` is, the value it carries (``None`` when it has none)
    and how many arguments the two take: ``-Xclang <v>`` and ``-Xpreprocessor <v>``
    (two), ``-Xclang=<v>`` (one: the same carrier, its value joined). ``None`` for an
    argument that is no carrier. This is the one place a carrier is recognised, so a
    carrier read as an option is read the same whatever led there."""
    arg = argv[index]
    if arg.startswith(_JOINED_XCLANG):
        return "-Xclang", arg[len(_JOINED_XCLANG) :], 1
    if arg in _CARRIERS:
        if index + 1 < len(argv):
            return arg, argv[index + 1], 2
        return arg, None, 1
    return None


def _carry(argv: list[str], index: int, groups: list[list[str]]) -> int:
    """Read the carrier at ``argv[index]`` (:func:`_carrier_at`) and its value; append
    what is kept of them to ``groups``, written as pairs (``-Xclang <v>``), and return
    how many arguments were read.

    A carried option that is kept (:func:`_carried`) is kept with its carrier, and,
    when it takes a value, with the next carrier of the same kind and its value, which
    holds it (``-Xclang -include -Xclang pch.h``, or ``-Xclang=pch.h``); without that
    pair it is left out, and with a ``--`` there (which libclang would take for the end
    of the options) it is left out with that pair. Any other is left out with its
    carrier, and with the next pair of the same carrier when it takes a value
    (:func:`_takes_a_value`), whatever that value looks like (``-Xclang -plugin-arg-p
    -Xclang -DX`` defines nothing, as the compile does). A ``--`` value is left out
    with its carrier, and a carrier with no value is left out."""
    found = _carrier_at(argv, index)
    if found is None:  # pragma: no cover - callers check
        return 1
    carrier, value, width = found
    if value is None:
        return width
    if value == END_OF_OPTIONS:
        return width
    after = index + width
    pair = _carrier_at(argv, after) if after < len(argv) else None
    following = pair[1] if pair is not None and pair[0] == carrier else None
    kind = _carried(value)
    if kind == 1:
        groups.append([carrier, value])
        return width
    if kind == 2:
        if pair is None or following is None:
            return width
        if following != END_OF_OPTIONS:
            groups.append([carrier, value, carrier, following])
        return width + pair[2]
    if following is not None and pair is not None and _takes_a_value(value):
        return width + pair[2]
    return width


def is_input(arg: str, input_file: str) -> bool:
    """Whether the argument ``arg`` is the entry's own input ``input_file``: a word
    that is not an option and names it, as written or by its file name."""
    input_base = Path(input_file).name
    return not arg.startswith("-") and (
        arg in (input_file, input_base) or Path(arg).name == input_base
    )


#: The driver mode option. clang reads the last one among all of a command line's
#: words, a pass-through option's value included (``getDriverMode``).
_DRIVER_MODE = "--driver-mode="
#: The driver modes the filter models; an entry in another (``dxc``, ``flang``, an
#: unknown value) is read in the GNU mode.
MODELLED_DRIVER_MODES = ("gcc", "g++", "cpp", "cl")


def driver_mode(argv: list[str]) -> str:
    """The driver mode the filtered arguments of ``argv`` are read in: the value of its
    last ``--driver-mode=`` word (wherever it is, as clang finds it), when that is one
    of :data:`MODELLED_DRIVER_MODES`, else ``gcc``."""
    modes = [arg[len(_DRIVER_MODE) :] for arg in argv if arg.startswith(_DRIVER_MODE)]
    mode = modes[-1] if modes else "gcc"
    return mode if mode in MODELLED_DRIVER_MODES else "gcc"


def filter_args(
    argv: list[str], input_file: str, directory: Path | None = None
) -> list[str]:
    """Keep only flags libclang needs; drop the compiler, -c/-o, depfiles, input.

    Every word read as an option goes through one dispatch (:func:`_filter`), whatever
    led to it being read so. What is left out there (the rule table above it, and
    design/preproc-compile-command-filter.md, the port contract):

    - ``-c``, ``-o`` and the dependency options, with which the parse would write a
      dependency file or a compilation-database fragment (``-MD``, ``-MF dep.d``,
      ``-MJ cdb.json``), or print the dependency rule (``-M``);
    - ``--config`` naming its file without a directory (clang looks for it in its own
      folders) or naming one clang would not read; one named by a path is read in its
      place (:mod:`.config_file`), and its options come first, each file a unit of its
      own; ``--config-user-dir=`` and ``--config-system-dir=``; the entry's own
      ``-working-directory`` (the engine sets its own); ``-gen-cdb-fragment-path``
      and ``-diagnostic-log-file``, which write; ``-include-pch``;
    - the driver's queries, which print their answer, clang-cl's printers, three
      actions that make the driver create a temporary file, and the modules family;
    - behind ``-Xclang`` (``-Xclang=``) and ``-Xpreprocessor``, every option that does
      not change what the parse reads (:func:`_carry`), with its value; in a ``-Wp,``
      list, the same values (:func:`_wp_split`);
    - every ``--driver-mode=`` word: the arguments are read in :func:`driver_mode`'s
      mode, which is put first again when it is not ``gcc``;
    - an option that waits for its value at the end of a unit (the command line, one
      configuration file, the ``/clang:`` values), which would otherwise take the next
      unit's first word.

    ``-Xarch_<arch>``, ``-Xopenmp-target`` (``-Xopenmp-target=<triple>``) and
    clang-cl's ``/clang:`` (``-clang:``) hand the driver one of its own options: that
    value goes through the same rules as a bare option, one argument; the values of
    ``/clang:`` are read as one command line of their own, after the others. In
    clang-cl mode an option clang-cl ignores is left out alone, and the argument after
    it is read as an option. A driver option that takes a separate value
    (:mod:`.driver_options`) takes the argument after it, which is never read as an
    option.

    In clang-cl mode, ``/Tp <file>`` and ``/Tc <file>`` (:data:`_INPUT_VALUED`) naming the
    entry's own file become ``/TP`` and ``/TC``: libclang appends that file itself.

    Then, on POSIX (:data:`PATH_RULES`), two rules over what is kept, whatever the
    option (:class:`_Paths`): an option
    whose argument names an existing path that is neither a regular file, a directory
    nor the null device is left out with its value; and a forced read (``-include``,
    ``-imacros``, ``/FI``) whose relative value names such a path in a directory any
    kept argument names is left out. They harden the parse against reading standard
    input or waiting on a pipe; they are no guarantee, since a source file can include
    such a path itself.

    A ``--`` ends the options: every argument after it is an input, so it is left
    out with them. A ``--`` that is the value of a pass-through option or of a driver
    option that takes a value is left out with it; ``-I``, ``-include``, ``-isystem``,
    ``-iquote``, ``-idirafter``, ``-isysroot`` and ``-x`` are joined to their ``--``
    (``-I--``), which the driver reads the same.

    :param argv: The compile command, its compiler (and any launcher) first.
    :param input_file: The entry's ``file``.
    :param directory: The entry's ``directory``, against which a relative path is
        looked up; the process' working directory when not given.
    """
    # Skip leading non-flag tokens. argv[0] is the compiler, but a build may prefix
    # it with a launcher (ccache/sccache/distcc), so drop every leading non-flag
    # token up to the first flag — otherwise the real compiler leaks in as a
    # positional and libclang treats it as a second input (a NULL TU that silently
    # drops the file). The input source (also a non-flag positional) is stripped by
    # name below.
    start = 0
    while start < len(argv) and not argv[start].startswith("-"):
        start += 1
    arguments = argv[start:]
    base = directory if directory is not None else Path.cwd()
    mode = driver_mode(argv[1:])
    cl = mode == "cl"
    configs: list[str] = []
    cl_values: list[str] = []
    groups = _filter(arguments, input_file, cl=cl, cl_values=cl_values, configs=configs)
    from_files: list[list[str]] = []
    file_values: list[str] = []
    budget = Budget()
    for name in configs:
        try:
            words = read_config_file(name, base, budget)
        except ConfigFileError:
            continue  # left out, as clang would refuse the compile
        # the configuration files' options come first, as clang puts them, each file a
        # unit of its own (clang parses each on its own), and their /clang: values
        # ahead of the command line's
        from_files += _filter(
            words, input_file, cl=cl, cl_values=file_values, configs=None
        )
    groups = from_files + groups
    values = file_values + cl_values
    passed = (
        _filter(values, input_file, cl=False, cl_values=None, configs=None)
        if values
        else []
    )
    if PATH_RULES:
        groups, passed = _apply_path_rules(_Paths.at(base), groups, passed, cl=cl)
    out = [f"{_DRIVER_MODE}{mode}"] if mode != "gcc" else []
    for group in groups:
        out += group
    for group in passed:
        out += [f"{_CL_PASS_THROUGH[0]}{word}" for word in group]
    return out


#: Whether the path rules G1 and G2 apply: on POSIX only. On Windows every folder
#: holds the reserved device names (``con``, ``aux``, ``nul``, ``com1``, ...), so a
#: suffix of an ordinary word (``-Ithird_party/silicon``) would name a device, and the
#: null device has no identity to compare. Keeping standard input unread is hardening,
#: not a guarantee, so it is not attempted there; G0 and every rule that keeps the
#: parse from writing or printing apply everywhere.
PATH_RULES = os.name == "posix"


def _apply_path_rules(
    paths: _Paths, groups: list[list[str]], passed: list[list[str]], *, cl: bool
) -> tuple[list[list[str]], list[list[str]]]:
    """G1 over the kept groups (``passed``: the ``/clang:`` values, read as GNU
    words), then G2 over what G1 kept."""
    groups = [g for g in groups if not paths.names_a_special_file(g, cl=cl)]
    passed = [g for g in passed if not paths.names_a_special_file(g, cl=False)]
    directories = tuple(
        dict.fromkeys(
            paths.directories(groups, cl=cl) + paths.directories(passed, cl=False)
        )
    )
    return (
        [g for g in groups if not paths.reads_a_special_file(g, directories)],
        [g for g in passed if not paths.reads_a_special_file(g, directories)],
    )


#: Of the options :func:`_filter` takes a separate value for, those clang-cl knows
#: (measured with clang 18: every other one it ignores as an unknown argument, and
#: reads the argument after it as an option of its own).
_CL_KNOWN_SEPARATE = frozenset({"-Xclang", "-mllvm", "-I", "-x", "/FI", "-FI"})


def _cl_ignores(arg: str) -> bool:
    """Whether clang-cl ignores ``arg``, an option the GNU driver takes the next
    argument as the value of (a pass-through option, ``-Xpreprocessor``, ``-include``,
    ``-isystem``, :data:`.CL_IGNORES`): clang-cl does not know it, so the next argument
    is one of clang-cl's own options and goes through the rules as one."""
    takes_a_value = (
        arg in _CARRIERS
        or passes_next_argument(arg)
        or arg in _KEEP_WITH_VALUE
        or arg in _FORCED_READ_SEPARATE
        or arg in CL_IGNORES
    )
    return takes_a_value and arg not in _CL_KNOWN_SEPARATE


def _waits_for_a_value(arg: str, *, cl: bool) -> bool:
    """Whether ``arg`` takes the argument after it as its value in the mode (a driver
    option of :mod:`.driver_options`, a pass-through option, ``-include`` and the
    others of :data:`_KEEP_WITH_VALUE`)."""
    table = CL_TAKES_A_VALUE if cl else GNU_TAKES_A_VALUE
    return arg in table or passes_next_argument(arg) or arg in _KEEP_WITH_VALUE


def _filter(
    argv: list[str],
    input_file: str,
    *,
    cl: bool,
    cl_values: list[str] | None,
    configs: list[str] | None,
) -> list[list[str]]:
    """What :func:`filter_args` keeps of the unit ``argv`` (its leading words already
    left out), as groups of arguments that stand or fall together (an option and its
    value, a carried pair). Every argument read as an option goes through this one
    dispatch, whatever led to it being read so. In clang-cl mode (``cl``) an option
    clang-cl ignores (:func:`_cl_ignores`) is left out alone, and the argument after it
    is read as an option. The values of ``/clang:`` are put in ``cl_values`` (``None``:
    they are not read here, and are left out), and the configuration files named by a
    path in ``configs`` (``None``: every ``--config`` is left out). An option still
    waiting for its value at the end of the unit is left out."""
    groups: list[list[str]] = []
    count = len(argv)
    index = 0
    while index < count:
        arg = argv[index]
        if arg == END_OF_OPTIONS:
            break
        if arg.startswith(_DRIVER_MODE):
            index += 1  # filter_args puts the mode it models first
            continue
        if cl_values is not None and arg.startswith(_CL_PASS_THROUGH):
            cl_values.append(arg.split(":", 1)[1])
            index += 1
            continue
        if cl and _cl_ignores(arg):
            index += 1
            continue
        if configs is not None and (named := _config_named(argv, index, cl=cl)):
            configs.append(named[0])
            index += named[1]
            continue
        if _carrier_at(argv, index) is not None:
            index += _carry(argv, index, groups)
            continue
        if passes_next_argument(arg):
            if index + 1 >= count:
                break  # missing its value at the end of the unit: left out
            value = argv[index + 1]
            index += 2
            # the value of -Xlinker/-mllvm/... is kept verbatim with its option, or
            # left out with it when it is a `--` or a driver mode (which clang finds
            # among every word); that of -Xarch_<arch> and -Xopenmp-target is one of
            # the driver's own options, one argument
            if value == END_OF_OPTIONS or value.startswith(_DRIVER_MODE):
                continue
            if _reads_a_driver_option(arg):
                kept = _driver_value(value, input_file)
                if kept is not None:
                    groups.append([arg, kept])
                continue
            groups.append([arg, value])
            continue
        if cl and (taken := _names_the_input(argv, index, input_file)):
            # /Tp a.c, /Tpa.c: the option's value is the entry's input, which libclang
            # appends itself (kept, the source would be read twice and the parse
            # refused): /TP (/TC), the language for every input, which is the same
            # for an entry whose one input is its source, wherever it stands
            groups.append([taken[0]])
            index += taken[1]
            continue
        if left_out := _left_out(arg, input_file):
            index += left_out
            continue
        if arg.startswith(_WP):
            kept = _wp_split(arg)
            if kept is not None:
                groups.append([kept])
            index += 1
            continue
        if arg in _KEEP_WITH_VALUE:
            # a separate-form -include/-isystem/-I/... and its value, kept verbatim,
            # joined to its option when it is a `--` (see the docstring)
            if index + 1 >= count:
                break  # missing its value at the end of the unit: left out
            value = argv[index + 1]
            if value == END_OF_OPTIONS:
                groups.append([arg + value])
            elif not value.startswith(_DRIVER_MODE):
                groups.append([arg, value])
            index += 2
            continue
        if _waits_for_a_value(arg, cl=cl):
            if index + 1 >= count:
                break  # missing its value at the end of the unit: left out
            value = argv[index + 1]
            if value != END_OF_OPTIONS and not value.startswith(_DRIVER_MODE):
                groups.append([arg, value])
            index += 2
            continue
        groups.append([arg])
        index += 1
    return groups


#: The clang-cl options whose value is an input file, of the language they name, and
#: the option that gives every input that language (measured: of every option that
#: takes a separate value in either mode, clang 18's driver reads only these four's
#: value as an input).
_INPUT_VALUED = {"/Tp": "/TP", "/Tc": "/TC", "-Tp": "/TP", "-Tc": "/TC"}


def _names_the_input(
    argv: list[str], index: int, input_file: str
) -> tuple[str, int] | None:
    """What stands for the option of :data:`_INPUT_VALUED` at ``argv[index]`` (``/TP``,
    ``/TC``) and how many arguments it takes, when its value (separate or joined) is
    the entry's input; else ``None``."""
    arg = argv[index]
    for option in _INPUT_VALUED:
        if arg == option and index + 1 < len(argv):
            if is_input(argv[index + 1], input_file):
                return _INPUT_VALUED[option], 2
            return None
        if arg.startswith(option) and len(arg) > len(option):
            value = arg[len(option) :]
            return (_INPUT_VALUED[option], 1) if is_input(value, input_file) else None
    return None


def _config_named(argv: list[str], index: int, *, cl: bool) -> tuple[str, int] | None:
    """The configuration file the option ``argv[index]`` names by a path, and how many
    arguments it takes: ``--config=<path>``, or ``--config <path>`` (which clang-cl
    does not know). ``None`` for another argument, and for a file named without a
    directory, which clang looks for in its own program's folders."""
    arg = argv[index]
    if arg.startswith(_CONFIG_EQ):
        name, taken = arg[len(_CONFIG_EQ) :], 1
    elif arg == _CONFIG and not cl and index + 1 < len(argv):
        name, taken = argv[index + 1], 2
    else:
        return None
    return (name, taken) if names_a_path(name) else None


def _reads_a_driver_option(option: str) -> bool:
    """Whether the driver reads the value of the pass-through ``option`` as one of its
    own options: ``-Xarch_<arch>``, ``-Xopenmp-target``, ``-Xopenmp-target=<triple>``."""
    return option.startswith(("-Xarch_", "-Xopenmp-target"))


def _driver_value(value: str, input_file: str) -> str | None:
    """What is kept of ``value``, the driver option an ``-Xarch_<arch>`` or
    ``-Xopenmp-target`` hands the driver: ``None`` when it is left out (by the rules of
    a bare option, when it hands an argument on, or a driver mode), what is kept of it
    when it is a ``-Wp,`` list, else itself."""
    if value.startswith(_WP):
        return _wp_split(value)
    if _hands_on(value) or _left_out(value, input_file):
        return None
    if value.startswith(_DRIVER_MODE):
        return None
    return value


def _forced_reads(group: list[str]) -> list[str]:
    """The files the forced reads of ``group`` name (separate or joined, carried, in a
    ``-Wp,`` list, or the value of ``-Xarch_<arch>``)."""
    words: list[str] = []
    for word in group:
        if word in _CARRIERS:
            continue
        if word.startswith(_WP):
            words += [value for value in word[len(_WP) :].split(",") if value]
        else:
            words.append(word)
    names: list[str] = []
    for index, word in enumerate(words):
        if word in _FORCED_READ_SEPARATE:
            if index + 1 < len(words):
                names.append(words[index + 1])
            continue
        if word.startswith(_NOT_JOINED):
            continue
        for option in _FORCED_READ_JOINED:
            if word.startswith(option) and len(word) > len(option):
                names.append(word[len(option) :])
                break
    return names


#: Options whose value is text, never a path: a macro definition or undefinition never
#: opens its value, so the path rules (:class:`_Paths`) do not look at it
#: (``-DTTY=/dev/tty`` is kept). Separate, then joined; the clang-cl spellings only in
#: clang-cl mode, where a word starting with ``/D`` or ``/U`` is an option rather than
#: a path.
_TEXT_VALUED_SEPARATE = frozenset({"-D", "-U", "--define-macro", "--undefine-macro"})
_TEXT_VALUED_JOINED = ("-D", "-U", "--define-macro=", "--undefine-macro=")
_CL_TEXT_VALUED_SEPARATE = frozenset({"/D", "/U", "-D", "-U"})
_CL_TEXT_VALUED_JOINED = ("/D", "/U")


def _path_words(group: list[str], *, cl: bool) -> list[str]:
    """The words of ``group`` the path rules look at: every word, carriers and a
    ``-Wp,`` list read through, except an option whose value is text
    (:data:`_TEXT_VALUED_SEPARATE`, :data:`_TEXT_VALUED_JOINED`) with its value."""
    words: list[str] = []
    for word in group:
        if word in _CARRIERS:
            continue
        if word.startswith(_WP):
            words += [value for value in word[len(_WP) :].split(",") if value]
        else:
            words.append(word)
    separate = _TEXT_VALUED_SEPARATE | (_CL_TEXT_VALUED_SEPARATE if cl else frozenset())
    joined = _TEXT_VALUED_JOINED + (_CL_TEXT_VALUED_JOINED if cl else ())
    kept: list[str] = []
    skip = False
    for word in words:
        if skip:
            skip = False
            continue
        if word in separate:
            skip = True
            continue
        if word.startswith(joined):
            continue
        kept.append(word)
    return kept


@dataclass(frozen=True)
class _Kind:
    """What a path names: ``special`` (it exists and is neither a regular file, a
    directory nor the null device) and ``directory``."""

    special: bool
    directory: bool


_NOTHING = _Kind(special=False, directory=False)


def _null_device() -> tuple[int, int] | None:
    try:
        info = os.stat(os.devnull)
    except OSError:  # pragma: no cover - every system has one
        return None
    return (info.st_dev, info.st_ino)


_NULL_DEVICE = _null_device()


@lru_cache(maxsize=1 << 16)
def _kind(path: str) -> _Kind:
    """What the path ``path`` names, symbolic links followed (memoised for one read of a
    database, since most arguments repeat across its entries: see
    :func:`clear_path_checks`)."""
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return _NOTHING
    if stat.S_ISDIR(info.st_mode):
        return _Kind(special=False, directory=True)
    if stat.S_ISREG(info.st_mode) or (info.st_dev, info.st_ino) == _NULL_DEVICE:
        return _NOTHING
    return _Kind(special=True, directory=False)


@lru_cache(maxsize=1 << 16)
def _word_paths(base: str, word: str) -> tuple[bool, tuple[str, ...]]:
    """Whether a candidate path of ``word`` names a special file, and the directories
    its candidates name. The candidates are every suffix of the word (the word itself,
    the part after its first ``=``, the part from a path separator, the part after an
    option's letters: ``-Iinc``), each taken against ``base`` when relative; derived
    without knowing the option (memoised for one read of a database)."""
    special = False
    directories: list[str] = []
    for start in range(len(word)):
        candidate = os.path.join(base, word[start:])
        kind = _kind(candidate)
        special = special or kind.special
        if kind.directory:
            directories.append(candidate)
    return special, tuple(directories)


def clear_path_checks() -> None:
    """Forget every path check (:func:`_kind`, :func:`_word_paths`), so that a path
    made or replaced since (a FIFO created after a first build) is seen as it is:
    :func:`load_entries` calls it at each read of a database."""
    _kind.cache_clear()
    _word_paths.cache_clear()


@dataclass(frozen=True)
class _Paths:
    """The two rules over the kept arguments of an entry whose directory is ``base``:
    G1 (:meth:`names_a_special_file`) and G2 (:meth:`reads_a_special_file`)."""

    base: str

    @classmethod
    def at(cls, base: Path) -> _Paths:
        return cls(str(base))

    def names_a_special_file(self, group: list[str], *, cl: bool) -> bool:
        """G1: whether a candidate path of an argument of ``group`` names an existing
        path that is neither a regular file, a directory nor the null device (standard
        input, a pipe, a device), symbolic links followed."""
        return any(
            _word_paths(self.base, word)[0] for word in _path_words(group, cl=cl)
        )

    def directories(self, groups: list[list[str]], *, cl: bool) -> tuple[str, ...]:
        """The entry's directory, and every directory a candidate path of a kept
        argument names (not the value of an option whose value is text)."""
        found = dict.fromkeys([self.base])
        for group in groups:
            for word in _path_words(group, cl=cl):
                found.update(dict.fromkeys(_word_paths(self.base, word)[1]))
        return tuple(found)

    def reads_a_special_file(
        self, group: list[str], directories: tuple[str, ...]
    ) -> bool:
        """G2: whether a forced read of ``group`` names, relative to one of
        ``directories``, an existing path that is neither a regular file, a directory
        nor the null device."""
        for name in _forced_reads(group):
            if not name or os.path.isabs(name):
                continue  # an absolute one is G1's
            if any(_kind(os.path.join(d, name)).special for d in directories):
                return True
        return False


WORKING_DIRECTORY_FLAG = "-working-directory="
"""The libclang flag every database entry's arguments start with (see
:func:`load_flags_map`)."""


@dataclass(frozen=True)
class DatabaseEntry:
    """One entry of a compilation database, as the engine reads it."""

    args: list[str]
    """Its arguments as libclang is given them: ``-working-directory=<directory>``
    first, then :func:`filter_args`' (its compiler, its input and its outputs left
    out)."""
    compiler_target: str | None
    """The target its compiler's name carries (:func:`target_of_compiler`), whether
    or not the loaded libclang models it."""
    compiler: str | None = None
    """Its compiler as written (:func:`compiler_of`: a launcher before it skipped), for
    the sysroot its path may hold (:mod:`.toolchain`)."""
    directory: Path | None = None
    """Its ``directory``, resolved: where a relative compiler path is joined."""
    derivation_refused: bool = False
    """Whether its words AS THE DATABASE WRITES THEM refuse a sysroot derived from its
    compiler's path (:func:`.toolchain.refuses`: a word before the compiler that is no
    known launcher, or a word after it that selects other headers, such as a response
    file, which GCC expands and :func:`filter_args` leaves out). The verdict is kept,
    not the words."""
    specs: tuple[tuple[str, bool], ...] = ()
    """Its spec words (``--specs=NAME``, ``-specs=NAME``) after the compiler word, as
    :func:`.toolchain.spec_words` reads them: each NAME and whether the word before it
    may precede a spec file that adds directories. Read only where a sysroot is
    derived (:meth:`.toolchain.Toolchains.derivation_for`)."""
    isysroot: bool = False
    """Whether its words give the preprocessor an ``-isysroot``
    (:func:`.toolchain.names_an_isysroot`), which moves a spec file's ``=``
    directories."""


# @Resolve per-file compiler flags from the compilation database, IMPL_PREPROC_4, impl, [FE_PREPROC]
def load_database(db_path: Path) -> dict[Path, DatabaseEntry]:
    """Parse compile_commands.json -> {absolute file path: its entry}: the entries of
    :func:`load_entries`, the last one kept of a file compiled more than once."""
    return dict(load_entries(db_path))


def load_entries(db_path: Path) -> list[tuple[Path, DatabaseEntry]]:
    """Every entry of compile_commands.json, in the database's order, each with its
    absolute (canonical) file path: a file compiled more than once has one entry each
    time (where :func:`load_database` keeps the last).

    Each entry's arguments start with ``-working-directory=<directory>``, the entry's
    ``directory`` (a relative one is taken against the database file's own directory),
    so that a relative ``-I``, ``-iquote``, ``-isystem``, ``-include`` or ``-imacros``
    resolves as the build resolves it, not against the process' working directory.
    Its compiler, which :func:`filter_args` leaves out, is read for the target its name
    carries.
    """
    # toolchain imports this module
    from sphinx_codelinks.analyse.preproc.toolchain import (
        names_an_isysroot,
        refuses,
        spec_words,
    )

    entries = json.loads(db_path.read_text())
    clear_path_checks()  # each read of a database sees the file system as it is now
    db_dir = db_path.absolute().parent
    database: list[tuple[Path, DatabaseEntry]] = []
    for entry in entries:
        if "file" not in entry or "directory" not in entry:
            continue  # malformed entry: skip, keep going
        if "arguments" in entry:
            argv = list(entry["arguments"])
        elif "command" in entry:
            argv = split_command(entry["command"])
        else:
            continue
        # an absolute ``directory`` replaces ``db_dir`` in the join
        directory = (db_dir / entry["directory"]).resolve()
        file_field = entry["file"]
        abs_file = (directory / file_field).resolve()
        index = compiler_index(argv, file_field)
        compiler = argv[index] if index is not None else None
        database.append(
            (
                abs_file,
                DatabaseEntry(
                    [
                        f"{WORKING_DIRECTORY_FLAG}{directory}",
                        *filter_args(argv, file_field, directory),
                    ],
                    target_of_compiler(compiler) if compiler is not None else None,
                    compiler,
                    directory,
                    refuses(argv, index),
                    spec_words(argv, index),
                    names_an_isysroot(argv, index),
                ),
            )
        )
    return database


_WHITESPACE = frozenset(" \t\n\r")
"""The characters that separate words of a ``command``: ASCII space, tab, line feed and
carriage return, as POSIX ``shlex`` and a shell split them. Any other character (a
no-break space in a path, ``\\v``, ``\\f``) stays inside its word."""

_ESCAPABLE = frozenset("\"'\\") | _WHITESPACE
"""What a backslash escapes in a ``command``; before any other character it is kept."""


def split_command(command: str) -> list[str]:
    """A compilation database's ``command`` string split into its arguments, one rule
    on every machine (#2692).

    Words are separated by ASCII space, tab, line feed and carriage return
    (:data:`_WHITESPACE`); quotes group (``"a b"``, ``'a b'``); inside single quotes
    everything is literal. A backslash, outside single quotes, escapes a quote, a
    backslash or one of those four whitespace characters, and is KEPT before any other
    character, so that a path written on Windows (``C:\\gnu\\bin\\gcc.exe``) keeps its
    separators where POSIX ``shlex`` removes them.

    Against POSIX ``shlex``, a command a POSIX shell could have written splits
    differently in exactly these ways: a backslash before any other character is kept
    (``a\\b`` is ``a\\b``, not ``ab``); inside double quotes a backslash before a single
    quote or one of the four whitespace characters escapes it (``"a\\ b"`` is ``a b``, not ``a\\ b``; ``"a\\'b"`` is
    ``a'b``); a word made only of empty quotes (``''``, ``""``) is no argument; and a
    trailing backslash (dropped) or an unclosed quote (running to the end of the string)
    is read, where ``shlex`` raises. Everything else splits as ``shlex`` splits it.
    """
    out: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    for char in command:
        if escaped:
            if char not in _ESCAPABLE:
                current.append("\\")
            current.append(char)
            escaped = False
        elif quote == "'":
            if char == "'":
                quote = None
            else:
                current.append(char)
        elif quote == '"':
            if char == '"':
                quote = None
            elif char == "\\":
                escaped = True
            else:
                current.append(char)
        elif char == "\\":
            escaped = True
        elif char in ('"', "'"):
            quote = char
        elif char in _WHITESPACE:
            if current:
                out.append("".join(current))
                current = []
        else:
            current.append(char)
    if current:
        out.append("".join(current))
    return out


def load_flags_map(db_path: Path) -> dict[Path, list[str]]:
    """Parse compile_commands.json -> {absolute file path: filtered args}: each entry's
    :attr:`DatabaseEntry.args` (see :func:`load_database`)."""
    return {path: entry.args for path, entry in load_database(db_path).items()}


def compiler_of(argv: list[str], input_file: str) -> str | None:
    """The compiler of a compile command ``argv`` whose input is ``input_file``
    (:func:`compiler_index`)."""
    index = compiler_index(argv, input_file)
    return argv[index] if index is not None else None


def compiler_index(argv: list[str], input_file: str) -> int | None:
    """The index in ``argv`` of the compiler of a compile command whose input is
    ``input_file``.

    The last of its leading words that are not options (a launcher, ``ccache``,
    ``sccache``, ``distcc``, comes before it) that is neither the input itself (``gcc
    a.c -c`` puts it there) nor a response file (``gcc @args.rsp``, whose contents
    libclang does not read).
    """
    compiler = None
    for index, arg in enumerate(argv):
        if arg.startswith("-"):
            break
        if not arg.startswith("@") and not is_input(arg, input_file):
            compiler = index
    return compiler


_DRIVER_SUFFIXES = (
    "clang",
    "clang++",
    "clang-c++",
    "clang-cc",
    "clang-cpp",
    "clang-g++",
    "clang-gcc",
    "clang-cl",
    "cc",
    "cpp",
    "cl",
    "++",
    "flang",
    "clang-dxc",
)
"""The suffixes clang's driver recognises at the end of its program name, in the order
it tries them (``DriverSuffixes`` in clang's ``ToolChain.cpp``; ``gcc`` and ``g++``
match through ``cc`` and ``++``)."""


def _suffix_start(name: str) -> int | None:
    """Where a driver suffix starts in ``name``: the first of :data:`_DRIVER_SUFFIXES`
    it ends with."""
    for suffix in _DRIVER_SUFFIXES:
        if name.endswith(suffix):
            return len(name) - len(suffix)
    return None


def target_of_compiler(compiler: str) -> str | None:
    """The target a compiler's program name declares, by the rule of clang's driver
    (``ToolChain::getTargetAndModeFromProgramName``).

    The name's last path component (by ``/`` or ``\\``, on every machine); a driver
    suffix found at its end, else after removing ``.exe``, else after removing a
    trailing version (``-12``, ``-13.2.1``, ``3.5``), else after removing its last
    ``-`` component; the target is everything before the last ``-`` ahead of that
    suffix.

    ``arm-none-eabi-gcc``, ``arm-none-eabi-gcc-13.2.1``, ``/opt/bin/aarch64-linux-gnu-g++``
    and ``C:\\sdk\\thumbv7em-none-eabihf-clang.exe`` declare one; ``gcc``,
    ``clang++``, ``cc``, ``clang-18``, ``iccarm``, ``armcl`` and ``cl.exe`` declare
    none. Unlike the driver, which lowercases the name on Windows only, the name is
    lowercased on every machine, so that one database reads alike everywhere. Whether
    the loaded libclang models the target is not checked here.
    """
    name = compiler.replace("\\", "/").rsplit("/", 1)[-1].lower()
    tried = name
    start = _suffix_start(tried)
    if start is None and tried.endswith(".exe"):
        tried = tried.removesuffix(".exe")
        start = _suffix_start(tried)
    if start is None:
        tried = tried.rstrip("0123456789.")
        start = _suffix_start(tried)
    if start is None:
        dash = tried.rfind("-")
        tried = tried[:dash] if dash != -1 else tried
        start = _suffix_start(tried)
    if start is None:
        return None
    dash = name.rfind("-", 0, start)
    if dash <= 0:
        return None
    return name[:dash]


def working_directory(args: list[str]) -> Path:
    """The working directory ``args`` name with ``-working-directory=``, or, without
    one, the process' working directory, as libclang takes it: the last one wins, so
    an entry whose own arguments carry one overrides the one :func:`load_flags_map`
    puts first."""
    for arg in reversed(args):
        if arg.startswith(WORKING_DIRECTORY_FLAG):
            return Path(arg[len(WORKING_DIRECTORY_FLAG) :])
    return Path.cwd()


C_SOURCE_SUFFIX = ".c"
"""The suffix of a C source, in this case only (a ``.C`` file is C++, as compilers
read it)."""

CXX_SUFFIXES = frozenset({".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"})
"""The suffixes of a C++ source or header, in any case (``.CPP``, ``.Hpp``)."""

CXX_CASED_SUFFIXES = frozenset({".C", ".H"})
"""The suffixes that name C++ in upper case only, as compilers read them: a ``.C``
source and a ``.H`` header (``.c`` is C, and ``.h`` names no language)."""


def is_cxx_std(std: str) -> bool:
    """Whether ``std`` names a C++ standard (``c++17``, ``gnu++20``); any other value is
    taken for a C one (``c17``, ``gnu11``), as clang's ``-std`` spells them."""
    return std.startswith(("c++", "gnu++"))


def standalone_language(
    path: Path,
    std: str,
    c_std: str = DEFAULT_C_STD,
    header_language: str = DEFAULT_HEADER_LANGUAGE,
) -> tuple[str, str]:
    """The language (``-x``) and the standard (``-std``) a file outside every
    compilation-database entry is read in: the ``[preprocessor]`` settings ``std``,
    ``c_std`` and ``header_language`` and the file's suffix (useblocks/ubcode#4863).

    With a C++ ``std`` (:func:`is_cxx_std`), the suffix decides:

    - ``.c`` (:data:`C_SOURCE_SUFFIX`): C, with ``c_std``;
    - a C++ source or header (:data:`CXX_SUFFIXES` in any case, :data:`CXX_CASED_SUFFIXES`):
      C++, with ``std``;
    - every other file, whose suffix names no language (a ``.h`` header, a ``.ci`` or
      ``.ihl`` file): ``header_language``, with ``c_std`` for ``c`` and ``std`` for
      ``c++``.

    With a C ``std``, every file is C with ``std``, its suffix, ``c_std`` and
    ``header_language`` aside.

    :return: ``("c", <standard>)`` or ``("c++", <standard>)``.
    """
    if not is_cxx_std(std):
        return "c", std
    suffix = path.suffix
    if suffix == C_SOURCE_SUFFIX:
        return "c", c_std
    if suffix in CXX_CASED_SUFFIXES or suffix.lower() in CXX_SUFFIXES:
        return "c++", std
    if header_language == "c":
        return "c", c_std
    return "c++", std


# @Parse headers standalone from configured defines and includes, IMPL_PREPROC_5, impl, [FE_PREPROC]
def defines_to_args(path: Path, preproc: PreprocessorConfig) -> list[str]:
    """The arguments ``path``, a file outside every compilation-database entry, is
    parsed with: its language and standard (:func:`standalone_language`), then the
    ``[preprocessor]`` ``defines`` and ``includes``.

    The one place the language of such a parse is decided: a file no entry applies to,
    a header no entry includes, and every file when the database cannot be read. The
    language is always given with ``-x``: libclang infers it from the suffix, which
    reads a ``.h`` as C (refusing a C++ ``-std`` with a NULL translation unit,
    ``TranslationUnitLoadError``) and a ``.ci`` or ``.ihl`` as no source at all.
    """
    lang, std = standalone_language(
        path, preproc.std, preproc.c_std, preproc.header_language
    )
    args = ["-x", lang, f"-std={std}"]
    args += [f"-D{d}" for d in preproc.defines]
    args += [f"-I{inc}" for inc in preproc.includes]
    return args


def is_translation_unit_source(path: Path) -> bool:
    """True if ``path`` is a compiled translation-unit source (not a header).

    compile_commands.json lists one entry per compiled TU; headers are never
    entries. So a discovered file absent from the DB is read through an entry that
    includes it, or skipped, only when it is a TU source; header-like files are
    parsed standalone (see _resolve_preproc_args).
    """
    return path.suffix.lower() in TU_SOURCE_SUFFIXES
