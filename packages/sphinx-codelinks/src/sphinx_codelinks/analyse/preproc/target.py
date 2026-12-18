"""Which target the libclang engine reads a C/C++ file for.

A target (a triple: ``thumbv7em-none-unknown-eabihf``, ``x86_64-pc-linux-gnu``) decides
which ``#if`` arms a file compiles (``__arm__``, ``__x86_64__``, ``__SIZEOF_LONG__``,
...). libclang reads none from a compile command's compiler: it parses with its own
``clang`` in ``argv[0]``, and the rule that reads a target from a program name
(``arm-none-eabi-gcc`` compiles for ``arm-none-eabi``) lives in clang's driver binary,
not in the library. A parse with no ``--target`` is read for the triple the libclang
build was configured with: the machine the analysis runs on.

The engine therefore decides the target of each parse itself, reading what the build
declares, in this order (:func:`decide`):

1. the entry's own ``--target=<triple>`` / ``-target <triple>`` (``entry``);
2. the target its compiler's name carries, by clang's own rule
   (:func:`.compile_db.target_of_compiler`), inserted as ``--target=``
   (``compiler_name``): only when the name's first part is an architecture the loaded
   libclang models, as clang's driver takes a prefix only when its architecture is a
   registered target (``my-arm-gcc``, ``musl-gcc`` and ``xtensa-esp32-elf-gcc``
   declare none);
3. the ``[preprocessor] target`` setting (``setting``), which is all a file with no
   entry of its own (a header, the ``defines`` path) reads;
4. else the machine the analysis runs on, a stated assumption (``host``).

Each triple is checked once per libclang against the loaded libclang
(:func:`modelled_by`): libclang refuses to parse at all for a triple it does not model
(``xtensa-esp32-elf``), so an unchecked one would drop every marker of the file. An
entry's own triple or the setting's that it does not model is left out of the parse and
reported once per file (:attr:`Decision.unmodelled`); its compiler's name is then not
read, nor, after an entry's own, the setting. A compiler's name whose first part
libclang does not model but whose rest it reads as a vendor, an OS or an environment
(``xtensa-esp32-elf-gcc``: ``elf``) is a target it cannot read, the build's: the file's
target is unknown, and the setting is not read either; one whose rest it does not
(``my-arm-gcc``, ``musl-gcc``) declares nothing and is not reported. A parse can still
be refused with the entry's own flags (``-mcpu=e200z4``, a CPU GCC knows and clang does
not): any refused parse is made again keeping its target and leaving out the entry's
``-mcpu=``, ``-march=``, ``-mtune=`` and ``-mabi=``, and, for a declared triple (the
entry's own or an inserted one), then without the triple and those flags
(:func:`parse_or_again`). So a declared target never leaves a file unread that would be
read without it. When its target is known (the host's own: a declared one is dropped by
the last parse made again) and what is left of its flags is refused for it too
(``-mfpmath=sse`` on an Arm64 machine, ``-mfpmath=vfp`` on every one), no parse reads it
(:meth:`Decision.refused`): it is read as written, as a file whose target is unknown is,
with a warning of its own (``preprocessor_parse_refused``, useblocks/ubcode#4862). So is
a file whose command libclang does not run at all, whatever the target (a second input
file, a ``-std`` it does not know): the warning then names the command's arguments,
not a target (:attr:`NotRead.command_refused`).

A file whose build declares a target the engine cannot read (an entry's own triple
libclang does not model, the setting's for a file that takes it, a compiler's name's GCC
triple whose architecture it does not model, a declared triple refused even without
those flags) has an unknown target (:attr:`Decision.unknown`): it
is read as written, no arm of any ``#if`` left out (useblocks/ubcode#4865 S2). The
machine the analysis runs on is not the build's target, and no other triple is: the
parse it is still given (for the comments libclang lexes) decides nothing, and when even
that parse is refused the file is read without libclang, by the tree-sitter engine. A
file whose build declares nothing is read for the host, stated (``host``).
"""

from __future__ import annotations

import ctypes
import enum
import itertools
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, TypeVar

from sphinx_codelinks.analyse.preproc import loader
from sphinx_codelinks.analyse.preproc.builtin_headers import passes_next_argument
from sphinx_codelinks.analyse.preproc.compile_db import WORKING_DIRECTORY_FLAG
from sphinx_codelinks.analyse.preproc.sysroot import NONE as NO_SYSROOT
from sphinx_codelinks.analyse.preproc.sysroot import Sysroot

T = TypeVar("T")


class TargetSource(enum.StrEnum):
    """Where the target of a parse was taken from."""

    entry = "entry"
    """The entry's own ``--target`` / ``-target``."""
    compiler_name = "compiler_name"
    """The target the entry's compiler's name declares."""
    setting = "setting"
    """The ``[preprocessor] target`` setting."""
    host = "host"
    """None declared: libclang's default, the machine the analysis runs on."""

    @property
    def inserted(self) -> bool:
        """Whether a triple from it is inserted into the parse's arguments (the
        entry's own one is there already)."""
        return self in (TargetSource.compiler_name, TargetSource.setting)


REFUSABLE_FLAGS = ("-mcpu=", "-march=", "-mtune=", "-mabi=")
"""The entry's own flags that a refused parse is made again without: those that pick a
CPU or an ABI within an architecture. clang refuses some of the values GCC knows for them
(``-mcpu=e200z4``, ``-mabi=lp64`` with ``aarch64-linux-gnu``), and has no two-word form
of any of them (``-mcpu cortex-m3`` is an unknown argument it ignores)."""


class NotRead(enum.StrEnum):
    """Why a declared target is not read as the build declares it
    (:attr:`Unmodelled.fallback` spells it as ubCode's report does)."""

    unmodelled = "unmodelled"
    """The loaded libclang does not model the triple (an entry's own, the setting's):
    the file is read for the next source."""
    prefix_unmodelled = "prefix_unmodelled"
    """The compiler's name's prefix, whose first part is not an architecture the loaded
    libclang models, and whose rest it reads as a vendor, an OS or an environment
    (:func:`reads_the_rest`): the file is read for the next source."""
    flags_refused = "flags_refused"
    """libclang refused the parse with the entry's own :data:`REFUSABLE_FLAGS`
    (:attr:`Decision.left_out`): the file is read for the target without them."""
    target_refused = "target_refused"
    """libclang refused the parse with the declared target (the entry's own or an
    inserted one), with the entry's flags and without its :data:`REFUSABLE_FLAGS` (none
    when the entry has none): the target is unknown, and the file is read as written."""
    parse_refused = "parse_refused"
    """libclang refused every parse of the file for a target it reads (the host's own: a
    declared one is left out of the last parse made again), with the entry's flags and
    without its :data:`REFUSABLE_FLAGS`, as it refuses a flag for a target
    (``CXError_Failure``: ``-mfpmath=vfp``) (:meth:`Decision.refused`): no parse decides
    an arm, and the file is read as written, without libclang. The target is known, not
    unknown."""
    command_refused = "command_refused"
    """libclang refused every parse of the file, as it refuses a command it cannot run at
    all, whatever the target (``CXError_ASTReadError`` or a crash: a second input file,
    a ``-std`` it does not know, a ``-Xclang`` flag); read as :attr:`parse_refused`
    is."""


@dataclass(frozen=True)
class Unmodelled:
    """A declared triple the file is not read for as declared
    (:attr:`Decision.unmodelled`)."""

    triple: str
    """The triple, as declared (a compiler's name's prefix, as the name rule gives it);
    empty for the host's own, whose flags were refused (:attr:`NotRead.flags_refused`
    with :attr:`TargetSource.host`)."""
    by: TargetSource
    """Who declared it."""
    flag: str = ""
    """How an entry wrote its own one: ``--target`` or ``-target``."""
    why: NotRead = NotRead.unmodelled
    """Why it is not read as declared."""

    @property
    def fallback(self) -> str:
        """Why, as ubCode's report spells it: ``unmodelled`` (an entry's own triple),
        ``setting_unmodelled``, ``prefix_unmodelled``, ``flags_refused``,
        ``target_refused``, ``parse_refused``, ``command_refused``."""
        if self.why is NotRead.unmodelled and self.by is TargetSource.setting:
            return "setting_unmodelled"
        return str(self.why)

    def as_written_message(
        self,
        file: str,
        with_and_without: tuple[tuple[str, ...], tuple[str, ...]],
        includer: bool,
    ) -> str:
        """The warning for ``file``, whose target is unknown because of this
        declaration (:attr:`Decision.unknown`) and which is read as written, through its
        includer when ``includer``. A target refused is said to be refused with the
        entry's flags, listing every ``-m`` flag among them (libclang does not say which
        one it refused), and without the :data:`REFUSABLE_FLAGS` (``with_and_without``);
        the flags left out of a parse for an unmodelled triple decide nothing and are not
        named.

        Nothing is hidden, so the remedy is to accept it, by suppressing the warning, or,
        when the setting declared the target, to set the setting to a triple libclang
        reads (the setting does not override what the build declares). Worded as
        ubCode's finding is, without its symbol inventory, which sphinx-codelinks does
        not have, and with Sphinx's ``suppress_warnings`` for its ``[lint]`` tables."""
        with_flags, left_out = with_and_without
        triple = self.triple
        declarer = self.declarer(includer)
        if self.why is NotRead.target_refused:
            refused_with = (
                f" (its `-m` flags: {_spelled(with_flags)})" if with_flags else ""
            )
            without = f", and without {_spelled(left_out)}" if left_out else ""
            why = (
                f"it refused the target {triple} that {declarer} names with the entry's "
                f"flags{refused_with}{without}"
            )
        elif self.why is NotRead.prefix_unmodelled:
            arch = triple.split("-", 1)[0]
            why = (
                f"{declarer} carries the target {triple}, whose architecture {arch} it "
                f"does not model"
            )
        else:
            why = f"the target {triple} that {declarer} names is not one it models"
        if self.by is TargetSource.setting and self.why is NotRead.target_refused:
            setting = (
                "; or set the `[preprocessor] target` setting to a triple that libclang "
                "accepts with the entry's flags"
            )
        elif self.by is TargetSource.setting:
            setting = (
                "; or set the `[preprocessor] target` setting to a triple that libclang "
                "models"
            )
        else:
            setting = (
                " (the `[preprocessor] target` setting does not override what the build "
                "declares)"
            )
        return (
            f"codelinks: {file} is read as written, no `#if` arm left out, as the libclang "
            f"sphinx-codelinks loaded cannot read its build's target: {why}. Nothing is "
            f"hidden: every marker is kept, only less precisely; to accept that, add "
            f"`codelinks.preprocessor_target_unknown` to Sphinx's `suppress_warnings`"
            f"{setting}"
        )

    def declarer(self, includer: bool) -> str:
        """Who declared it, as the finding names them; ``includer`` when the file is
        read through the entry that includes it."""
        whose = "its includer's" if includer else "its"
        if self.by is TargetSource.entry:
            return f"{whose} compilation-database entry's `{self.flag}`"
        if self.by is TargetSource.compiler_name:
            return f"{whose} compiler's name"
        return "the `[preprocessor] target` setting"


_UNKNOWN = frozenset(
    {NotRead.unmodelled, NotRead.prefix_unmodelled, NotRead.target_refused}
)
"""The reasons that leave a file's target unknown (:attr:`Decision.unknown`)."""

_REFUSED = frozenset({NotRead.parse_refused, NotRead.command_refused})
"""The reasons of a file whose every parse libclang refused for a target it reads
(:attr:`Decision.parse_refused`)."""


def _spelled(flags: tuple[str, ...]) -> str:
    """``flags`` as a finding names them: each in backticks, joined by ``, ``."""
    return ", ".join(f"`{_printable(flag)}`" for flag in flags)


def _printable(flag: str) -> str:
    """``flag`` with an undecodable byte a configuration file held (kept as a
    surrogate, :mod:`.config_file`) shown as the replacement character."""
    return flag.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


_LISTED_ARGUMENTS = 12
"""At most this many of a refused command's arguments are listed by its warning
(:func:`_listed`); the rest are counted."""


def _listed(args: tuple[str, ...]) -> str:
    """``args``, a refused command's, as its warning lists them: each in backticks, at
    most :data:`_LISTED_ARGUMENTS`, the rest counted; ``none`` when there are none."""
    if not args:
        return "none"
    shown = _spelled(args[:_LISTED_ARGUMENTS])
    more = len(args) - _LISTED_ARGUMENTS
    return f"{shown}, and {more} more" if more > 0 else shown


_SEPARATE_VALUE = frozenset(
    {
        "-D",
        "-U",
        "-I",
        "-F",
        "-include",
        "-imacros",
        "-isystem",
        "-iquote",
        "-idirafter",
        "-isysroot",
        "-iprefix",
        "-iwithprefix",
        "-iwithprefixbefore",
        "-x",
        "-target",
        "-arch",
        "-o",
        "-include-pch",
        "-iframework",
        "-isystem-after",
        "-iwithsysroot",
        "-imultilib",
        "--sysroot",
        "-B",
        "-L",
        "-l",
        "-T",
        "-u",
        # an entry's own ``-resource-dir`` is listed (the engine's is not passed)
        "-resource-dir",
    }
)
"""The options whose value is the next argument, as the driver reads them in a
compile's arguments: their value is not an input file."""


def _positional_inputs(args: tuple[str, ...]) -> tuple[str, ...]:
    """The input files among ``args`` (a compile's arguments, the entry's own file left
    out): every argument that is no option, nor an option's value (one that
    :data:`_SEPARATE_VALUE` names, or one an option hands on, ``-Xclang <arg>``)."""
    inputs: list[str] = []
    arguments = iter(args)
    for arg in arguments:
        if passes_next_argument(arg) or arg in _SEPARATE_VALUE:
            next(arguments, None)
        elif not arg.startswith("-"):
            inputs.append(arg)
    return tuple(inputs)


@dataclass(frozen=True)
class Decision:
    """The target decided for one parse (:func:`decide`)."""

    source: TargetSource
    """Where it was taken from."""
    declared: str | None = None
    """The triple as declared (the parse's own triple is libclang's normalised form of
    it, refined by flags such as ``-mcpu``); ``None`` for :attr:`TargetSource.host`."""
    flag: str = ""
    """How the entry wrote its own triple (:attr:`TargetSource.entry`): ``--target`` or
    ``-target``; empty otherwise."""
    unmodelled: Unmodelled | None = None
    """Why the file is not read for the target its build declares, as declared: the
    first declared triple libclang does not model (the file is read for :attr:`source`
    instead, or as written), else, on a parse made :func:`again`, the refusal: the
    declared triple (the entry's own or an inserted one) refused with and without the
    entry's :data:`REFUSABLE_FLAGS` (read as written), else those flags refused (read for the same target without them). A refusal that
    changes the target read wins over an unmodelled triple, one that leaves it does
    not; :attr:`left_out` names the flags either way."""
    left_out: tuple[str, ...] = ()
    """The entry's :data:`REFUSABLE_FLAGS` left out of the parse that read the file
    (:func:`again`); empty for a parse as decided."""
    refused_with: tuple[str, ...] = ()
    """Every ``-m`` flag of the entry (but the :data:`REFUSABLE_FLAGS`) in the parse that
    refused a declared triple (:attr:`NotRead.target_refused`), or every parse of the
    file (:attr:`NotRead.parse_refused`), listed by the warning: not the one clang
    refused, which libclang does not say; empty otherwise."""
    command: tuple[str, ...] = ()
    """The arguments of a command libclang refused (:attr:`NotRead.command_refused`), as
    the entry gives them (the engine's own left out), listed by the warning; empty
    otherwise."""
    sysroot: Sysroot = NO_SYSROOT
    """The system headers the parse is given (:func:`.sysroot.give`): the ``[preprocessor]
    sysroot`` setting, inserted for a cross target, or the entry's own; dropped, with the
    inserted argument remembered, by a parse made :func:`again` without the declared
    target."""

    @property
    def unknown(self) -> bool:
        """Whether the file's target is unknown, so that it is read as written (every
        arm of every ``#if`` kept): the build declares a triple the loaded libclang does
        not model (an entry's own, or the setting's for a file that takes it), its
        compiler's name carries one whose architecture it does not model
        (:attr:`NotRead.prefix_unmodelled`, ``xtensa-esp32-elf-gcc``), or libclang
        refused the declared triple (the entry's own, or one the engine
        inserted) with the entry's flags even without its :data:`REFUSABLE_FLAGS`. Not for flags refused with a target that is
        then read (:attr:`NotRead.flags_refused`), nor for a build that declares none
        (the host, stated), nor for a file whose every parse was refused for a target
        it reads (:attr:`parse_refused`: read as written too, its target known)."""
        return self.unmodelled is not None and self.unmodelled.why in _UNKNOWN

    @property
    def parse_refused(self) -> bool:
        """Whether libclang refused every parse of the file for a target it reads
        (:meth:`refused`), with a flag or its command."""
        return self.unmodelled is not None and self.unmodelled.why in _REFUSED

    def refused(self, args: list[str], *, command: bool) -> Decision:
        """The decision for a file whose every parse of ``args`` (the parse's own
        arguments, as decided) libclang refused, for a target it reads (:attr:`unknown`
        is not: a declared triple is left out of the last parse made again, which then
        leaves it unknown): no parse decides an arm, and the file is read as written
        without libclang, its source still where its target came from. ``command`` when
        libclang refused the command itself (:attr:`NotRead.command_refused`: it names
        the arguments, :attr:`command`), else the target with a flag of the entry's
        (:attr:`NotRead.parse_refused`: it names every ``-m`` flag of the entry,
        :attr:`refused_with`, and the :data:`REFUSABLE_FLAGS` left out of a parse made
        again, :attr:`left_out`)."""
        why = NotRead.command_refused if command else NotRead.parse_refused
        unmodelled = Unmodelled(self.declared or "", self.source, self.flag, why)
        if command:
            return replace(
                self,
                unmodelled=unmodelled,
                left_out=(),
                refused_with=(),
                command=self._entry_arguments(args),
            )
        kept, left_out = _without_refusable_flags(args)
        return replace(
            self,
            unmodelled=unmodelled,
            refused_with=_machine_flags(kept),
            left_out=left_out,
            command=(),
        )

    def _entry_arguments(self, args: list[str]) -> tuple[str, ...]:
        """``args``, a parse's arguments before the engine adds clang's builtin headers
        (its ``-resource-dir`` and value: an entry's own is kept), as the entry gives
        them: without the engine's own ``-working-directory=``, and a ``--target=`` and a
        ``--sysroot=`` it inserted. (``args`` are the entry's as first decided: the
        sysroot argument is remembered by a decision made again without it,
        :attr:`.sysroot.Sysroot.inserted`.)"""
        inserted = (
            f"--target={self.declared}"
            if self.declared is not None and self.source.inserted
            else None
        )
        sysroot = self.sysroot.inserted
        added = list(self.sysroot.added)
        kept: list[str] = []
        for arg in args:
            if arg in added:
                added.remove(arg)  # the first of each: the one give inserted
                continue
            if (
                not arg.startswith(WORKING_DIRECTORY_FLAG)
                and arg != inserted
                and arg != sysroot
            ):
                kept.append(arg)
        return tuple(kept)

    def after_every_refusal(self, args: list[str], *, command: bool) -> Decision:
        """The decision that reports a file whose every parse libclang refused, this
        being the last parse's, made with ``args`` (as for :meth:`refused`), and
        ``command`` when libclang refused that parse for its command
        (:func:`.loader.refused_by_command`). A known target gives :meth:`refused`. An
        unknown one stays unknown, read as written with the
        ``preprocessor_target_unknown`` warning, but for a declared triple whose last
        parse, without it, was refused for its command (a second input file, a ``-std``
        clang does not know): the command was refused, not the target, so it is
        :attr:`NotRead.command_refused`, its declared target kept as its source."""
        refused_target = (
            self.unmodelled is not None
            and self.unmodelled.why is NotRead.target_refused
        )
        if self.unknown and not (command and refused_target):
            return self
        return self.refused(args, command=command)

    def refused_message(
        self, file: str, whose: str, fix_in: str, *, includer: bool = False
    ) -> str | None:
        """The message of the ``preprocessor_parse_refused`` warning about ``file``,
        whose every parse libclang refused (:meth:`refused`), parsed with the arguments
        of what ``whose`` names (``its compilation-database entry``, ``the
        compilation-database entry of its includer <path>``, ``the `[preprocessor]`
        table``), which are set in ``fix_in`` (``the compilation database``, ``the
        `[preprocessor]` table``), through its includer when ``includer``; ``None`` when
        its parse was not refused. A command refused names the target its build
        declares, if any (:meth:`after_every_refusal`). Worded as ubCode's finding is,
        without its symbol inventory, which sphinx-codelinks does not have, and with
        Sphinx's ``suppress_warnings`` for its ``[lint]`` tables."""
        unmodelled = self.unmodelled
        if unmodelled is None or not self.parse_refused:
            return None
        tail = "Nothing is hidden: every marker is kept, only less precisely."
        accept = (
            "to accept it as written, add `codelinks.preprocessor_parse_refused` to "
            "Sphinx's `suppress_warnings`"
        )
        opening = (
            f"codelinks: {file} is read as written, no `#if` arm left out, without "
            f"libclang: the libclang sphinx-codelinks loaded refused"
        )
        if unmodelled.why is NotRead.command_refused:
            inputs = _positional_inputs(self.command)
            own = "the includer's own" if includer else "this one"
            besides = (
                f"; input files besides {own}: {_spelled(inputs)}" if inputs else ""
            )
            declared = (
                f" for {unmodelled.triple} ({unmodelled.declarer(includer)})"
                if unmodelled.triple
                else ""
            )
            return (
                f"{opening} the arguments of {whose}{declared}, which hold a flag or an "
                f"input file "
                f"it does not take (libclang does not say which{besides}): "
                f"{_listed(self.command)}. {tail} To read it, remove or change what "
                f"libclang does not take in {fix_in}; {accept}"
            )
        # A declared target is left out of the last parse made again, whose refusal
        # leaves the target unknown: this file's is the host's. The other spelling is
        # kept for a decision built some other way.
        read_for = (
            f"the target {unmodelled.triple}"
            if unmodelled.triple
            else "the machine sphinx-codelinks runs on (its build names no target)"
        )
        refused_with = (
            f" (its `-m` flags: {_spelled(self.refused_with)})"
            if self.refused_with
            else ""
        )
        without = f", and without {_spelled(self.left_out)}" if self.left_out else ""
        return (
            f"{opening} every parse of it for {read_for} with the flags of "
            f"{whose}{refused_with}{without} (libclang does not say which flag it "
            f"refused). {tail} To read it for its target, remove or change the refused "
            f"flag in {fix_in}; {accept}"
        )

    def not_read(self) -> tuple[str, str | None] | None:
        """Why the file is not read for the target its build declares, as ubCode's
        report spells it (:attr:`Unmodelled.fallback`), and that target (``None`` for
        the host's own); ``None`` when it is."""
        if self.unmodelled is None:
            return None
        return self.unmodelled.fallback, self.unmodelled.triple or None

    def message(self, file: str, read_for: str, includer: bool) -> str | None:
        """The message of the ``preprocessor_target_unknown`` finding about ``file``,
        read for ``read_for`` (the triple libclang parsed it for), through its includer
        when ``includer``; ``None`` when the file is read for the target its build
        declares, and for a file whose every parse was refused, whose warning is
        another (:meth:`refused_message`). Worded as ubCode's finding is."""
        unmodelled = self.unmodelled
        if unmodelled is None or self.parse_refused:
            return None
        if self.unknown:
            return unmodelled.as_written_message(
                file, (self.refused_with, self.left_out), includer
            )
        # known, the target is read: flags refused with it (every other reason leaves
        # the target unknown, decision 3 included)
        triple = unmodelled.triple
        declarer = unmodelled.declarer(includer)
        flags = _spelled(self.left_out)
        without = f", without {flags}" if self.left_out else ""
        if not triple:
            instead = f"the machine sphinx-codelinks runs on{without}"
            why = (
                f"the libclang sphinx-codelinks loaded refused {flags} for it, so the "
                f"`#if` arms of the file on the CPU and the ABI are its defaults, not its "
                f"build's"
            )
        else:
            instead = f"the target {triple} that {declarer} names{without}"
            why = (
                f"the libclang sphinx-codelinks loaded refused {flags} with that target, "
                f"so the `#if` arms of the file on the CPU and the ABI are the target's "
                f"defaults, not its build's"
            )
        return f"codelinks: {file} is read for {read_for} ({instead}): {why}"


HOST = Decision(TargetSource.host)
"""The host decision, nothing declared."""


def own_target(args: list[str]) -> tuple[str, str] | None:
    """The entry's own target in ``args`` (a compile's arguments): the last
    ``--target=<triple>`` or ``-target <triple>``, as clang takes it, with the flag it
    was written with. The value of an option whose next argument the driver hands on
    (``-Xclang -target``) is not one."""
    target = None
    arguments = iter(args)
    for arg in arguments:
        if arg.startswith("--target="):
            target = (arg.removeprefix("--target="), "--target")
        elif arg == "-target":
            triple = next(arguments, None)
            if triple is not None:
                target = (triple, "-target")
        elif passes_next_argument(arg):
            next(arguments, None)
    return target


def _without_own_target(args: list[str]) -> list[str]:
    """``args`` without the entry's own targets (:func:`own_target`, each one)."""
    kept: list[str] = []
    arguments = iter(args)
    for arg in arguments:
        if arg.startswith("--target="):
            continue
        if arg == "-target":
            next(arguments, None)
            continue
        kept.append(arg)
        if passes_next_argument(arg):
            value = next(arguments, None)
            if value is not None:
                kept.append(value)
    return kept


def _with_target(args: list[str], triple: str) -> list[str]:
    """``args`` with ``--target=<triple>`` inserted where the engine's own leading
    arguments end: after the ``-working-directory=`` an entry's arguments start with,
    else first. Before every argument of the entry's own, so that a pass-through option
    the entry leaves without its value (``-Xlinker`` last) does not take it."""
    at = 1 if args and args[0].startswith(WORKING_DIRECTORY_FLAG) else 0
    return [*args[:at], f"--target={triple}", *args[at:]]


def _without_refusable_flags(args: list[str]) -> tuple[list[str], tuple[str, ...]]:
    """``args`` without the entry's :data:`REFUSABLE_FLAGS`, and those left out; the
    value of an option that hands its argument on (``-Xclang``) is kept."""
    kept: list[str] = []
    left_out: list[str] = []
    arguments = iter(args)
    for arg in arguments:
        if arg.startswith(REFUSABLE_FLAGS):
            left_out.append(arg)
            continue
        kept.append(arg)
        if passes_next_argument(arg):
            value = next(arguments, None)
            if value is not None:
                kept.append(value)
    return kept, tuple(left_out)


def _names_an_architecture(prefix: str, modelled: Callable[[str], bool]) -> bool:
    """Whether the first part of ``prefix`` (the target a compiler's name carries) is
    an architecture ``modelled`` accepts as a target on its own (``arm``, ``aarch64``,
    ``x86_64``, ``riscv64``; not ``my``, ``musl``, ``xtensa``). clang's driver takes a
    name's prefix only when its architecture is a registered target; libclang, given
    any prefix, normalises it into some triple (``my-arm`` as ``armv4t-my-unknown``)."""
    arch = prefix.split("-", 1)[0]
    return bool(arch) and modelled(arch)


def _names_a_system(prefix: str, reads_the_rest: Callable[[str], bool]) -> bool:
    """Whether ``prefix`` (a compiler's name's, whose first part is not an architecture
    libclang models) has a rest after its first part that ``reads_the_rest`` reads a
    vendor, an OS or an environment in: a target libclang cannot read
    (``xtensa-esp32-elf``, ``tricore-elf``), not a wrapper's name (``my-arm``,
    ``foo-bar``; ``musl`` and ``my`` have no rest)."""
    _, _, rest = prefix.partition("-")
    return bool(rest) and reads_the_rest(rest)


def decide(
    args: list[str],
    *,
    entry: bool,
    compiler: str | None = None,
    setting: str | None = None,
    modelled: Callable[[str], bool],
    reads_the_rest: Callable[[str], bool] = lambda _rest: False,
) -> tuple[list[str], Decision]:
    """The arguments of a parse with its target decided, and the decision.

    :param args: The parse's own arguments: an entry's (``entry``: its own ``--target``
        is read from them, and ``compiler``) or the ``defines`` path's (the setting
        alone).
    :param compiler: The target the entry's compiler's name carries.
    :param setting: The ``[preprocessor] target`` setting (``""`` and spaces alone are
        unset; spaces around it are not part of it).
    :param modelled: Whether the loaded libclang models a triple (:func:`modelled_by`).
    :param reads_the_rest: Whether the loaded libclang reads a vendor, an OS or an
        environment in what follows the first part of a name's prefix
        (:func:`reads_the_rest`).

    The sources are tried in the order the module docs give; the first that names a
    triple ``modelled`` accepts wins, and is inserted unless it is the entry's own. An
    entry's own triple libclang does not model is removed from the arguments, since
    libclang refuses to parse for it, and the compiler's name is then not read.
    """
    setting = setting.strip() if setting is not None else None
    own = own_target(args) if entry else None
    unmodelled: Unmodelled | None = None
    candidates: list[tuple[str, TargetSource, str]] = []
    if own is not None:
        candidates.append((own[0], TargetSource.entry, own[1]))
    elif entry and compiler:
        if _names_an_architecture(compiler, modelled):
            candidates.append((compiler, TargetSource.compiler_name, ""))
        elif _names_a_system(compiler, reads_the_rest):
            # a GCC triple of an architecture libclang does not have (xtensa-esp32-elf):
            # declared, not read, and so reported; a wrapper's name (my-arm) is silent
            unmodelled = Unmodelled(
                compiler, TargetSource.compiler_name, why=NotRead.prefix_unmodelled
            )
    if setting:
        candidates.append((setting, TargetSource.setting, ""))
    for triple, source, flag in candidates:
        # the build's own declaration left the target unknown: nothing is read after it
        if unmodelled is not None and unmodelled.why in _UNKNOWN:
            break
        if modelled(triple):
            if source.inserted:
                args = _with_target(args, triple)
            return args, Decision(source, triple, flag, unmodelled)
        if source is TargetSource.entry:
            args = _without_own_target(args)
        if unmodelled is None:
            unmodelled = Unmodelled(triple, source, flag)
    return args, Decision(TargetSource.host, None, unmodelled=unmodelled)


def again(args: list[str], decision: Decision) -> list[tuple[list[str], Decision]]:
    """The parses to make again, in order, when the parse of ``args`` for ``decision``
    is refused, each with the decision that reports it.

    Whatever the target's source, keeping the target the parse had and leaving out the
    entry's :data:`REFUSABLE_FLAGS`, when it has any (:attr:`NotRead.flags_refused`:
    clang refuses CPUs and ABIs GCC knows, and the same ones on every machine, so the
    architecture is kept); then, for a declared triple (the entry's own or an inserted
    one), without the triple and those flags (:attr:`NotRead.target_refused`: another
    of the entry's flags refuses the triple, so the target is unknown, and that parse is
    for the file's comments only). The decision's source stays where the target came
    from. A sysroot the setting gave for the target (:func:`.sysroot.give`) goes with it:
    the first parse made again keeps it, the second leaves it out. None when the parse
    carries none of those flags and no declared triple: nothing is left to leave out but
    what the build itself passes.
    """
    kept, flags = _without_refusable_flags(args)
    attempts: list[tuple[list[str], Decision]] = []
    if flags:
        unmodelled = decision.unmodelled or Unmodelled(
            decision.declared or "",
            decision.source,
            decision.flag,
            NotRead.flags_refused,
        )
        attempts.append(
            (kept, replace(decision, unmodelled=unmodelled, left_out=flags))
        )
    triple = decision.declared
    if triple is not None:
        if decision.source.inserted:
            inserted = f"--target={triple}"
            without = [arg for arg in kept if arg != inserted]
        else:
            without = _without_own_target(kept)
        # a sysroot the setting gave for the target goes with it
        sysroot = decision.sysroot
        if sysroot.inserted is not None:
            if sysroot.inserted in without:
                without.remove(sysroot.inserted)
            for added in sysroot.added:
                if added in without:
                    without.remove(added)
            sysroot = sysroot.dropped()
        refused = Unmodelled(
            triple, decision.source, decision.flag, NotRead.target_refused
        )
        attempts.append(
            (
                without,
                replace(
                    decision,
                    unmodelled=refused,
                    left_out=flags,
                    refused_with=_machine_flags(kept),
                    sysroot=sysroot,
                ),
            )
        )
    return attempts


class AllRefused(Exception):
    """Every parse :func:`parse_or_again` made was refused; :attr:`decision` reports
    the last one made, which says whether the file's target is unknown or known (then
    :meth:`Decision.refused` gives the decision that reports it): either way it is read
    as written without libclang."""

    def __init__(self, decision: Decision, error: BaseException | None = None) -> None:
        super().__init__(f"every parse was refused ({decision.not_read()})")
        self.decision = decision
        """The decision of the last parse made."""
        self.error = error
        """The error the last parse made raised, which says why libclang refused it
        (:func:`.loader.refused_by_command`)."""


def parse_or_again(
    args: list[str],
    decision: Decision,
    parse: Callable[[list[str], Decision], T],
    refusal: type[Exception] | tuple[type[Exception], ...],
) -> tuple[T, list[str], Decision]:
    """``parse`` of ``args`` for ``decision``, made :func:`again` while it is refused
    (raises ``refusal``): the read, the arguments it was made with and the decision that
    reports it. Each parse is given the decision it is made for, so that one whose
    target is unknown reads the file as written (:attr:`Decision.unknown`). So a
    declared target never leaves a file unread that would be read without it.

    :raises AllRefused: When every parse is refused, with the decision of the last
        one made: the caller reads the file as written without libclang, its target
        unknown as that decision says, or, known, with the decision
        :meth:`Decision.refused` gives (useblocks/ubcode#4862).
    """
    try:
        return parse(args, decision), args, decision
    except refusal as error:
        last: BaseException = error
    refused = decision
    for attempt, refused in again(args, decision):
        try:
            return parse(attempt, refused), attempt, refused
        except refusal as error:
            last = error
    raise AllRefused(refused, last) from last


def _machine_flags(args: list[str]) -> tuple[str, ...]:
    """The ``-m`` flags of ``args`` (``-mcmse``, ``-mfpmath=vfp``), which pick the
    target's machine, in order; not an option that hands the next argument on
    (``-mllvm``), nor such an option's value."""
    flags: list[str] = []
    arguments = iter(args)
    for arg in arguments:
        if passes_next_argument(arg):
            next(arguments, None)
        elif arg.startswith("-m"):
            flags.append(arg)
    return tuple(flags)


_PROBE_FILE = "codelinks-target-probe.c"
"""The name of the empty in-memory file the libclang checks parse."""

_MODELLED: dict[tuple[str, str], bool] = {}
"""Whether a libclang (by its version string) models a triple: memoised."""

_SYSTEMS: dict[tuple[str, str], bool] = {}
"""Whether a libclang reads a vendor, an OS or an environment in a name prefix's rest."""

_VERSION: list[str] = []
"""The loaded libclang's version string, read once."""

_TARGET_INFO: list[Any] = []
"""The three ``clang_TargetInfo`` functions, bound once."""


def _probe(args: list[str]) -> Any:
    """An empty in-memory file parsed with ``args``; ``None`` when libclang refuses."""
    cx = loader.load_clang_cindex()
    try:
        return cx.Index.create().parse(
            _PROBE_FILE, args=args, unsaved_files=[(_PROBE_FILE, "")]
        )
    except cx.TranslationUnitLoadError:
        return None


def _version() -> str:
    """The loaded libclang's version string (``clang_getClangVersion``), read once: the
    ``clang.cindex`` binding of it returns no string, so it is bound here."""
    if not _VERSION:
        cx = loader.load_clang_cindex()
        # a function pointer of its own (``CDLL.__getitem__`` makes a new one)
        function = cx.conf.lib["clang_getClangVersion"]
        function.argtypes = []
        function.restype = cx._CXString
        _VERSION.append(str(cx._CXString.from_result(function())))
    return _VERSION[0]


def libclang_version() -> str:
    """The loaded libclang's version string: a record one libclang made is not another's
    (the units a header is read through, :mod:`.headers`)."""
    return _version()


def triple_of(tu: Any) -> str:
    """The triple libclang parsed ``tu`` for (``clang_getTranslationUnitTargetInfo``,
    which the ``clang.cindex`` bindings do not expose)."""
    cx = loader.load_clang_cindex()
    if not _TARGET_INFO:
        lib = cx.conf.lib
        # functions of their own (``CDLL.__getitem__`` makes a new pointer)
        info = lib["clang_getTranslationUnitTargetInfo"]
        info.argtypes = [cx.TranslationUnit]
        info.restype = ctypes.c_void_p
        get_triple = lib["clang_TargetInfo_getTriple"]
        get_triple.argtypes = [ctypes.c_void_p]
        get_triple.restype = cx._CXString
        dispose = lib["clang_TargetInfo_dispose"]
        dispose.argtypes = [ctypes.c_void_p]
        dispose.restype = None
        _TARGET_INFO.extend((info, get_triple, dispose))
    info, get_triple, dispose = _TARGET_INFO
    target_info = info(tu)
    try:
        return str(cx._CXString.from_result(get_triple(target_info)))
    finally:
        dispose(target_info)


def modelled_by(triple: str) -> bool:
    """Whether the loaded libclang models ``triple``: an empty in-memory file parses
    for ``--target=<triple>`` (libclang refuses to parse at all for a triple it does not
    model). Asked once per triple and libclang for the process."""
    key = (_version(), triple)
    if key not in _MODELLED:
        _MODELLED[key] = _probe([f"--target={triple}"]) is not None
    return _MODELLED[key]


_HOSTS: dict[tuple[str, str], bool] = {}
"""Whether a libclang reads a triple as the machine the analysis runs on: memoised."""


def host_by(triple: str) -> bool:
    """Whether the loaded libclang reads ``triple`` (one it models) as the machine the
    analysis runs on: the triple it parses an empty in-memory file for with
    ``--target=<triple>`` names the same architecture, operating system and environment
    as the one it parses it for with no ``--target`` (:func:`same_machine`: the vendor
    and an OS version aside). ``x86_64-linux-gnu`` is the host's own on an x86-64 Linux
    machine; ``arm-none-eabi`` is no machine's. A probe it refuses is not the host's.
    Asked once per triple and libclang for the process (as ubCode's ``host_by``)."""
    key = (_version(), triple)
    if key not in _HOSTS:
        own = _probe([])
        declared = _probe([f"--target={triple}"])
        _HOSTS[key] = (
            own is not None
            and declared is not None
            and same_machine(triple_of(own), triple_of(declared))
        )
    return _HOSTS[key]


def same_machine(a: str, b: str) -> bool:
    """Whether two triples as libclang normalises them name the same machine: the same
    architecture, operating system (its version left out: ``macosx14.0.0``) and
    environment; the vendor is not read (``x86_64-pc-linux-gnu`` and
    ``x86_64-unknown-linux-gnu`` are one machine). A ``linux`` triple (its version left
    out: ``linux5``) with no environment (``x86_64-redhat-linux``, a Red Hat, SUSE or
    Amazon GCC's name) is read as ``gnu``, as libclang reads it (the same search list and ``__GLIBC__`` as the
    machine's own on an x86-64 Linux machine): for that OS only, and as ``gnu``, not as
    the other triple's environment (as ubCode's ``same_machine``)."""

    def parts(triple: str) -> tuple[str, str, str]:
        arch, _vendor, os_name, environment, *_ = [*triple.split("-"), "", "", "", ""]
        os_name = os_name.rstrip("0123456789.")
        if os_name == "linux" and not environment:
            environment = "gnu"
        return arch, os_name, environment

    return parts(a) == parts(b)


_SYSROOT_PROBE_DIR = "/codelinks-sysroot-probe-does-not-exist"
"""The ``--sysroot`` directory :func:`sysroot_read_beside_isysroot` gives: a directory
that does not exist, whose header is an unsaved file, so the probe reads and writes
nothing on disk."""

_ISYSROOT_PROBE_DIR = "/codelinks-isysroot-probe-does-not-exist"
"""The ``-isysroot`` directory beside it: another directory that does not exist, which
holds nothing."""

_SYSROOT_PROBE_HEADER = "codelinks_sysroot_probe.h"
"""The header the probe includes, under the ``--sysroot`` directory's ``include`` and
``usr/include``, the two places a sysroot's headers are: with libclang 18.1.1, the
bare-metal, MinGW and WASI drivers read only ``include``, FreeBSD's only
``usr/include``, and Linux's both."""

_SYSROOT_READ: dict[tuple[str, str | None], bool] = {}
"""Whether a libclang reads ``--sysroot`` beside ``-isysroot`` for a triple (``None``: no
``--target``): memoised."""


def _spellings(root: str, parts: tuple[str, ...]) -> list[str]:
    """``root`` joined with ``parts`` by every combination of ``/`` and ``\\`` at each
    joint (clang joins path parts with ``\\`` on Windows)."""
    return [
        root
        + "".join(
            separator + part for separator, part in zip(joints, parts, strict=True)
        )
        for joints in itertools.product("/\\", repeat=len(parts))
    ]


def _sysroot_probe_files() -> list[tuple[str, str]]:
    """The probe's unsaved files: its main file, which includes the probe header and
    then raises an ``#error`` of its own (every probe parse has an error, so no answer
    can rest on a parse without one), and the header under the ``--sysroot``
    directory's ``usr/include`` (8 spellings) and ``include`` (4)."""
    files = [
        (
            _PROBE_FILE,
            f"#include <{_SYSROOT_PROBE_HEADER}>\n#error codelinks sysroot probe\n",
        )
    ]
    for parts in (
        ("usr", "include", _SYSROOT_PROBE_HEADER),
        ("include", _SYSROOT_PROBE_HEADER),
    ):
        files.extend((path, "\n") for path in _spellings(_SYSROOT_PROBE_DIR, parts))
    return files


def sysroot_read_beside_isysroot(triple: str | None) -> bool:
    """One probe, not memoised (:func:`reads_the_sysroot_beside_isysroot_by` is):
    whether the loaded libclang, parsing for ``--target=<triple>`` (no ``--target`` for
    ``None``) with ``--sysroot=<S> -isysroot <I>``, reads a system header from ``<S>``:
    only when the probe header, which exists only under ``<S>/include`` and
    ``<S>/usr/include``, is among the translation unit's inclusions, from under ``<S>``
    (:func:`_under_the_probe_sysroot`). Anything else (not
    found, a parse that fails on an error of its own, a parse libclang refuses) is
    "not read"."""
    cx = loader.load_clang_cindex()
    target = [f"--target={triple}"] if triple is not None else []
    args = [
        *target,
        f"--sysroot={_SYSROOT_PROBE_DIR}",
        "-isysroot",
        _ISYSROOT_PROBE_DIR,
    ]
    try:
        tu = cx.Index.create().parse(
            _PROBE_FILE, args=args, unsaved_files=_sysroot_probe_files()
        )
    except cx.TranslationUnitLoadError:
        return False
    return any(
        _under_the_probe_sysroot(str(inclusion.include.name))
        for inclusion in tu.get_includes()
    )


def _under_the_probe_sysroot(path: str) -> bool:
    """Whether ``path``, an inclusion of the probe's, is its header under its
    ``--sysroot`` directory (either separator, and on Windows a drive letter in front):
    a header of that name found anywhere else (through ``CPATH``, say) is not the
    setting read."""
    spelled = path.replace("\\", "/")
    if spelled[1:2] == ":":
        spelled = spelled[2:]
    return spelled.startswith(f"{_SYSROOT_PROBE_DIR}/") and spelled.endswith(
        f"/{_SYSROOT_PROBE_HEADER}"
    )


def reads_the_sysroot_beside_isysroot_by(triple: str | None) -> bool:
    """Whether the loaded libclang reads the system headers of a ``--sysroot`` given
    beside an ``-isysroot``, for the parse's target: ``triple``, a declared one, or
    ``None`` for a parse with no ``--target`` (the machine the analysis runs on), asked
    of libclang itself by an in-memory parse (:func:`sysroot_read_beside_isysroot`).
    With libclang 18.1.1 it does for ``arm-none-eabi``, ``aarch64-none-elf``,
    ``riscv64-unknown-elf``, ``powerpc-eabi``, Linux with the GNU and musl
    environments, Android, MinGW, FreeBSD, WASI and a glibc Linux machine's own, and
    does not for macOS, iOS, DriverKit, Cygwin, generic ELF (``x86_64-elf``),
    ``aarch64-unknown-none``, PS4, PS5, MSVC, ``ve-unknown-linux-gnu`` or
    ``aarch64-unknown-linux-ohos``. Anything but positive
    evidence is "not read": a probe that fails or is refused keeps an entry's
    ``-isysroot`` its own. Asked once per triple and libclang for the process, as
    :func:`host_by`."""
    key = (_version(), triple)
    if key not in _SYSROOT_READ:
        _SYSROOT_READ[key] = sysroot_read_beside_isysroot(triple)
    return _SYSROOT_READ[key]


_BARE_METAL_PROBE_DIR = "/codelinks-toolchain-probe-does-not-exist"
"""The ``--sysroot`` directory :func:`bare_metal_sysroot` gives: a directory that does
not exist, whose headers are unsaved files, so the probe reads and writes nothing on
disk."""

_BARE_METAL_INCLUDE_HEADER = "codelinks_toolchain_probe.h"
"""The header the probe includes, only under the probe sysroot's ``include``."""

_BARE_METAL_USR_HEADER = "codelinks_toolchain_probe_usr.h"
"""The header the probe asks after, only under the probe sysroot's ``usr/include``."""

_BARE_METAL: dict[tuple[str, str], bool] = {}
"""Whether a libclang reads a bare-metal sysroot for a triple: memoised."""


def _bare_metal_probe_files() -> list[tuple[str, str]]:
    """The probe's unsaved files: its main file, which includes the ``include`` header,
    includes the ``usr/include`` one only where ``__has_include`` finds it, and then
    raises an ``#error`` of its own (no answer rests on a parse without an error), and
    the two headers, each under every spelling of its joints (``/`` and ``\\``)."""
    files = [
        (
            _PROBE_FILE,
            f"#include <{_BARE_METAL_INCLUDE_HEADER}>\n"
            f"#if __has_include(<{_BARE_METAL_USR_HEADER}>)\n"
            f"#include <{_BARE_METAL_USR_HEADER}>\n"
            "#endif\n"
            "#error codelinks toolchain probe\n",
        )
    ]
    for parts in (
        ("include", _BARE_METAL_INCLUDE_HEADER),
        ("usr", "include", _BARE_METAL_USR_HEADER),
    ):
        files.extend((path, "\n") for path in _spellings(_BARE_METAL_PROBE_DIR, parts))
    return files


def _under_the_bare_metal_probe(path: str, header: str) -> bool:
    """Whether ``path``, an inclusion of the probe's, is ``header`` from under the
    probe's ``--sysroot`` directory (either separator, and on Windows a drive letter
    in front)."""
    spelled = path.replace("\\", "/")
    if spelled[1:2] == ":":
        spelled = spelled[2:]
    return spelled.startswith(f"{_BARE_METAL_PROBE_DIR}/") and spelled.endswith(
        f"/{header}"
    )


def reads_include_not_usr_include(inclusions: list[str]) -> bool:
    """The probe's answer from the paths of its translation unit's inclusions: the
    ``include`` header among them from under the probe's sysroot (positive evidence),
    and the ``usr/include`` one not."""
    return any(
        _under_the_bare_metal_probe(path, _BARE_METAL_INCLUDE_HEADER)
        for path in inclusions
    ) and not any(
        _under_the_bare_metal_probe(path, _BARE_METAL_USR_HEADER) for path in inclusions
    )


def bare_metal_sysroot(triple: str) -> bool:
    """One probe, not memoised (:func:`bare_metal_sysroot_by` is): whether the loaded
    libclang, parsing for ``--target=<triple>`` with ``--sysroot=<S>``, reads a header
    from ``<S>/include`` and none from ``<S>/usr/include``: the layout of a bare-metal
    GNU toolchain's C library (:mod:`.toolchain`). Only positive evidence counts (the
    ``include`` header among the inclusions, from under ``<S>``); a parse libclang
    refuses, or that finds no header there, is "no"."""
    cx = loader.load_clang_cindex()
    args = [f"--target={triple}", f"--sysroot={_BARE_METAL_PROBE_DIR}"]
    try:
        tu = cx.Index.create().parse(
            _PROBE_FILE, args=args, unsaved_files=_bare_metal_probe_files()
        )
    except cx.TranslationUnitLoadError:
        return False
    return reads_include_not_usr_include(
        [str(inclusion.include.name) for inclusion in tu.get_includes()]
    )


def bare_metal_sysroot_by(triple: str) -> bool:
    """Whether the loaded libclang reads a bare-metal sysroot for ``triple``
    (:func:`bare_metal_sysroot`), asked once per triple and libclang for the process.
    With libclang 18.1.1 it does for ``arm-none-eabi``, ``aarch64-none-elf``,
    ``riscv64-unknown-elf``, ``powerpc-eabi``, ``csky-none-elf`` and the Zephyr
    triples, and also for MinGW and WASI (which the NAME rule keeps out); it does not
    for generic ELF (``x86_64-elf``, ``mips-elf``), ``msp430-elf``, Linux, FreeBSD or
    macOS, nor for a triple it refuses (``xtensa-esp32-elf``)."""
    key = (_version(), triple)
    if key not in _BARE_METAL:
        _BARE_METAL[key] = bare_metal_sysroot(triple)
    return _BARE_METAL[key]


_REST_PROBE = "x86_64-unknown-unknown-unknown"
"""What :func:`reads_the_rest` puts a prefix's rest behind: an architecture libclang
models, and its vendor, OS and environment as ``unknown``, which libclang reads as no
word (as ubCode's ``REST_PROBE``)."""


def reads_the_rest(rest: str) -> bool:
    """Whether the loaded libclang reads a word of ``rest`` (what follows the first part
    of a compiler's name's prefix) as a vendor, an OS or an environment.

    It normalises ``<_REST_PROBE>-<rest>``, and a word it reads moves into its slot
    (``x86_64-unknown-unknown-unknown-esp32-elf`` is
    ``x86_64-unknown-unknown-elf-unknown-esp32``), while words it does not read stay
    where they are (``...-unknown-arm``). A probe it refuses to parse for is read too: a
    word it reads made it refuse. Asked once per rest and libclang for the process."""
    key = (_version(), rest)
    if key not in _SYSTEMS:
        probe = f"{_REST_PROBE}-{rest}"
        tu = _probe([f"--target={probe}"])
        _SYSTEMS[key] = tu is None or triple_of(tu) != probe
    return _SYSTEMS[key]
