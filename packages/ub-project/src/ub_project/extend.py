"""Follow ``extend``: read a project file and the files it inherits from, and merge them.

ubCode's ``ubproject.toml`` may name ONE base file in a top-level ``extend`` key::

    extend = "../ubproject.toml"   # relative to THIS file's directory

    [needs]
    id_regex = "^[A-Z]{3,}"        # this file's value wins over the base's

The base may extend a further file, and so on: :func:`load_project` reads the whole
chain, nearest first, and :meth:`ProjectChain.merge` folds it into one document, with
ubCode's merge rule for each table the sphinx-needs family reads (:data:`MERGE_RULES`)
and, for every value it takes whole, the file that value came from
(:attr:`MergedProject.origins`). A relative path read from the merged document is
anchored at its ORIGIN's directory -- where ubCode anchors it, since it anchors every
file's paths before the fold -- through :meth:`MergedProject.anchor`.

The chain mirrors ubCode's loader (``rust/ubc_config/src/parsing.rs``,
``parse_toml_file_with_extends``): the path is joined onto the declaring file's
directory and normalised LEXICALLY (``..`` folded, symlinks not resolved, ``~`` not
expanded); a file reached twice is a cycle; there is no depth limit. Every refusal is a
:class:`~ub_project.project.ProjectConfigError`.

Only the TOP-LEVEL ``extend`` is followed. A consumer that reads its tables under a
prefix (``[tool.acme.needs]``) decides for itself whether to follow it at all; this
module has no notion of a prefixed ``extend``.
"""

from __future__ import annotations

import copy
import enum
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import takewhile
from pathlib import Path
from types import MappingProxyType
from typing import cast

from ub_project.project import (
    ProjectConfigError,
    anchor,
    load_toml,
    render_path,
    select_table,
    shown,
    table_path,
)

#: The top-level key naming the file a project extends.
EXTEND_KEY = "extend"

#: A key path inside the document: one segment per key, from the top level.
KeyPath = tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProjectFile:
    """One file of a :class:`ProjectChain`: where it is, and what it holds on its own."""

    path: Path
    """The file, absolute and lexically normalised (``..`` folded, symlinks kept)."""
    data: dict[str, object]
    """The file's own parsed document, its ``extend`` key included."""


class Merge(enum.Enum):
    """How a value is merged across the files of a chain (see :class:`Rule`)."""

    WHOLE = "whole"
    """The nearest file that sets the key wins, and its value is taken whole."""
    KEYS = "keys"
    """Key by key, each key by its own rule -- when the nearest value is a table. A
    nearest value that is not a table is taken whole, and a farther value that is not a
    table ends the merge there (the files beyond it are not merged in)."""
    DEEP = "deep"
    """Key by key at every level where both sides hold a table: ``deep_merge``."""
    CHAIN = "chain"
    """Arrays concatenated, the OUTERMOST file's elements first; each element keeps its
    file (:attr:`MergedProject.element_origins`)."""
    OWN = "own"
    """Never inherited: only the named file's own value is kept."""
    DROP = "drop"
    """Never inherited, and not kept either: absent from the merged document."""


@dataclass(frozen=True, slots=True)
class Rule:
    """The merge rule of one key, and of the keys below it."""

    merge: Merge
    keys: Mapping[str, Rule] = field(default_factory=lambda: MappingProxyType({}))
    """For :attr:`Merge.KEYS`: the rule of each named key below."""
    default: Rule | None = None
    """For :attr:`Merge.KEYS`: the rule of every key not in :attr:`keys`; ``None`` is
    :attr:`Merge.WHOLE`."""
    empty_is_unset: bool = False
    """For :attr:`Merge.WHOLE`: an empty string counts as not set, so a farther file's
    value is taken instead (ubCode's sentinel for ``[test_reports] report_template``)."""
    array_as_entries: bool = False
    """An array of strings is read as the table of those names, each ``true``, before the
    merge -- on every side (ubCode's list spelling of ``[parse] extensions``)."""

    def child(self, key: str) -> Rule:
        """The rule of *key* below this one."""
        if self.merge is Merge.DEEP:
            return self
        rule = self.keys.get(key, self.default)
        return _WHOLE if rule is None else rule


def _keys(default: Rule | None = None, **keys: Rule) -> Rule:
    return Rule(Merge.KEYS, keys=MappingProxyType(keys), default=default)


_WHOLE = Rule(Merge.WHOLE)
_DEEP = Rule(Merge.DEEP)
_CHAIN = Rule(Merge.CHAIN)
#: Key by key, each key taken whole: ubCode's dominant rule, and its by-entry-name rule
#: for a table of named entries (``[parse.parsers]``), whose entries are each one value.
_PER_KEY = _keys()

#: ubCode's merge rule for every table the sphinx-needs family reads, as one table.
#: Each row names the ``ExtendConfig`` impl it mirrors (``rust/ubc_config/src``, ubCode
#: e96caeec); ``design/reading-contract.md`` section 11.3 is the prose of the same table.
#: A table that is not listed is merged key by key, one level, each key whole -- ubCode's
#: dominant rule, but OUTSIDE the shared contract: ubCode may merge it otherwise.
MERGE_RULES = _keys(
    default=_PER_KEY,
    # top.rs:230-231 -- neither is inherited; the merged document has no `extend`, since
    # it has no further base
    extend=Rule(Merge.DROP),
    virtual=Rule(Merge.OWN),
    # top.rs:312 -- `replace_unset`
    build_tags=_WHOLE,
    # project.rs:151-176 -- every key `replace_unset`
    project=_PER_KEY,
    # needs/input.rs:498-627 -- every key `replace_unset`, so `types`, `links`, `fields`
    # and every other table or array is taken whole; `remote` too (needs/remote.rs:71-79,
    # a no-op `extend`: a child's table wins wholesale); `schema` is sphinx-needs' own
    # key, taken whole like any other; `variant_data` deep (input.rs:609-612)
    needs=_keys(variant_data=_DEEP),
    # variants.rs:149-168 -- `data` deep, `data_file` and unknown keys nearest
    variants=_keys(data=_DEEP),
    # parse.rs:1646-1709 -- every key `replace_unset`; `parsers` and `extensions` by
    # entry name, each entry whole (parse.rs:1622-1644); `extensions = ["x"]` is the
    # entries `{ x = true }` before the fold (parse.rs:1312-1331). `parsers` is a table only
    parse=_keys(
        parsers=_PER_KEY,
        extensions=Rule(Merge.KEYS, array_as_entries=True),
    ),
    # source.rs:215-273 -- every key `replace_unset` (`mounts` and `variant_sources` are
    # whole lists); `extend_exclude` and `extend_include` chain outermost first
    # (`chain_unset`, source.rs:187-213)
    source=_keys(extend_exclude=_CHAIN, extend_include=_CHAIN),
    # codelinks.rs:1201-1211 -- a no-op `extend`: the nearest file's table, whole
    codelinks=_WHOLE,
    # test_reports.rs:906-1031 -- key by key; `file`, `suite` and `case` fold key by key
    # when both are tables (`extend_entry`); `build` and `build.needs` key by key;
    # `report_template` carries its anchoring base with it (its origin), and `""` is unset
    test_reports=_keys(
        file=_PER_KEY,
        suite=_PER_KEY,
        case=_PER_KEY,
        build=_keys(needs=_PER_KEY),
        report_template=Rule(Merge.WHOLE, empty_is_unset=True),
    ),
)


@dataclass(frozen=True, slots=True)
class MergedProject:
    """A chain folded into one document, and where each value of it came from."""

    path: Path
    """The named file: the nearest of the chain."""
    data: dict[str, object]
    """The merged document. It has no ``extend`` key, and ``virtual`` only if the named
    file sets it. Its values are copies: changing them changes no file's document."""
    origins: Mapping[KeyPath, Path]
    """For every value taken whole from one file, that file, by its key path. A key
    inside such a value has no entry of its own (:meth:`origin` finds it), and neither
    has a table merged from several files, nor a chained array."""
    element_origins: Mapping[KeyPath, tuple[Path, ...]]
    """For every chained array (:attr:`Merge.CHAIN`), the file of each element, in the
    array's order."""

    def origin(self, key_path: str | Sequence[str]) -> Path | None:
        """The file the value at *key_path* came from.

        The value itself or the value it is inside -- a key of a table taken whole is
        that table's file. ``None`` when no single file holds it: the path is absent,
        names a table merged from several files, or a chained array.

        :param key_path: Dotted (``"needs.types"``) or a sequence of keys.
        """
        segments = _key_path(key_path)
        for end in range(len(segments), 0, -1):
            found = self.origins.get(segments[:end])
            if found is not None:
                return found
        return None

    def directory(
        self, key_path: str | Sequence[str], *, named_directory: Path | None = None
    ) -> Path | None:
        """The directory a relative path read at *key_path* is anchored at: its origin's.

        :param named_directory: The directory to use instead for a value the NAMED file
            set -- for a consumer that has always anchored the named file's paths
            somewhere of its own (sphinx-needs: the directory of the resolved file, where
            the chain follows ``extend`` from the link's). A base's values are anchored
            at the base's own directory either way.
        :return: ``None`` when *key_path* has no single origin (:meth:`origin`).
        """
        found = self.origin(key_path)
        if found is None:
            return None
        if named_directory is not None and found == self.path:
            return named_directory
        return found.parent

    def anchor(
        self,
        value: str | Path,
        key_path: str | Sequence[str],
        *,
        named_directory: Path | None = None,
    ) -> Path:
        """Anchor *value*, read at *key_path*, at the directory of its origin.

        The rule of :func:`~ub_project.project.anchor` -- joined, never normalised --
        with the base the file that set the value, not the named file
        (*named_directory* as for :meth:`directory`).

        :raises ValueError: If *key_path* has no single origin (:meth:`origin`): a
            caller's mistake, since only a value taken whole names a path.
        """
        base = self.directory(key_path, named_directory=named_directory)
        if base is None:
            msg = f"{render_path(_key_path(key_path))} has no single origin"
            raise ValueError(msg)
        return anchor(value, base)


@dataclass(frozen=True, slots=True)
class ProjectChain:
    """A project file and every file it extends, nearest first."""

    files: tuple[ProjectFile, ...]
    """The named file first, then its base, the base's base, and so on."""

    @property
    def path(self) -> Path:
        """The named file."""
        return self.files[0].path

    def nearest(self, key_path: str | Sequence[str]) -> Path | None:
        """The nearest file whose own document holds *key_path*, or ``None``.

        For a message about a value merged from several files -- a table, a chained
        array -- which :meth:`MergedProject.origin` cannot attribute to one file.

        :param key_path: Dotted (``"needs.types"``) or a sequence of keys.
        """
        segments = _key_path(key_path)
        for file in self.files:
            current: object = file.data
            for segment in segments:
                if not isinstance(current, dict) or segment not in current:
                    break
                current = cast("dict[str, object]", current)[segment]
            else:
                return file.path
        return None

    def check_types(
        self,
        table: str | Sequence[str],
        types: Mapping[str, type | tuple[type, ...]],
        *,
        describe: Mapping[str, str] | None = None,
    ) -> None:
        """Hold every file of the chain, on its own, to the types of *table*'s keys.

        ubCode reads each file against its typed schema before it merges any, so a value of
        the wrong type is refused there even where a nearer file replaces it; this is that
        check for the keys a consumer reads. It requires nothing: an absent table or key
        is fine. Only the top-level type is checked -- a table, an array, a string, a
        boolean, a number (``float`` admits an integer, as ubCode's ``f64`` does) -- and
        every table on the way to *table* must be a table;
        whether a value is valid is the merged value's question.

        :param table: The table, dotted or as a sequence of keys (§4.1).
        :param types: Each key, and the type (or tuple of types) its value must have. A
            ``bool`` is no ``int`` here unless ``bool`` is listed.
        :param describe: What a key must be, in words, for the message; by default the
            types' names.
        :raises ProjectConfigError: Naming THE FILE, the table and the key.
        """
        for file in self.files:
            check_types(file.data, file.path, table, types, describe=describe)

    def merge(self, rules: Rule = MERGE_RULES) -> MergedProject:
        """Fold the chain into one document, by *rules* (default :data:`MERGE_RULES`).

        Neither the files' documents nor any value in them is modified.
        """
        origins: dict[KeyPath, Path] = {}
        element_origins: dict[KeyPath, tuple[Path, ...]] = {}
        values: list[tuple[Path, object]] = [
            (file.path, file.data) for file in self.files
        ]
        merged = _merge(rules, (), values, self.path, origins, element_origins)
        data = merged if isinstance(merged, dict) else {}
        return MergedProject(
            path=self.path,
            data=data,
            origins=MappingProxyType(origins),
            element_origins=MappingProxyType(element_origins),
        )


#: The words for a type in :func:`check_types`' message.
_TYPE_WORDS: dict[type, str] = {
    dict: "a table",
    list: "an array",
    str: "a string",
    bool: "a boolean",
    int: "an integer",
    float: "a float",
}


def check_types(
    document: Mapping[str, object],
    source: Path,
    table: str | Sequence[str],
    types: Mapping[str, type | tuple[type, ...]],
    *,
    describe: Mapping[str, str] | None = None,
) -> None:
    """:meth:`ProjectChain.check_types` for one file's own *document*, read from *source*.

    :raises ProjectConfigError: Naming *source*, the table and the key.
    """
    segments = table_path(table)
    found = select_table(document, segments, source=source)
    if found is None:
        return
    for key, expected in types.items():
        value = found.get(key)
        if value is None or _is_a(value, expected):
            continue
        wanted = (describe or {}).get(key) or " or ".join(
            _TYPE_WORDS.get(kind, kind.__name__)
            for kind in (expected if isinstance(expected, tuple) else (expected,))
        )
        msg = (
            f"{source}: [{render_path(segments)}] {render_path((key,))} must be "
            f"{wanted}, got {type(value).__name__}"
        )
        raise ProjectConfigError(msg)


def _is_a(value: object, expected: type | tuple[type, ...]) -> bool:
    """``isinstance``, except that a ``bool`` is no ``int`` unless ``bool`` is listed, and
    an ``int`` is a ``float`` -- as ubCode's typed parse reads an integer for an ``f64``."""
    kinds = expected if isinstance(expected, tuple) else (expected,)
    if isinstance(value, bool):
        return bool in kinds
    if isinstance(value, int) and float in kinds:
        return True
    return isinstance(value, kinds)


def _key_path(key_path: str | Sequence[str]) -> KeyPath:
    """*key_path* as segments: a dotted string split at its dots, a sequence as given.

    Unlike a table path (:func:`~ub_project.project.table_path`), a segment may be empty:
    ``"" = 1`` is a TOML key, and a key path only looks one up.
    """
    return tuple(key_path.split(".")) if isinstance(key_path, str) else tuple(key_path)


def _normalise(path: Path, source: str | os.PathLike[str]) -> Path:
    """Absolute and lexically normalised: ``..`` folded, no symlink resolved.

    ubCode's ``canonicalize_path(.., false)``: the identity a cycle is detected on, and
    the directory a base's relative paths are anchored at.

    :raises ProjectConfigError: If a relative path cannot be made absolute (the working
        directory is gone), naming *source*.
    """
    try:
        return Path(os.path.normpath(os.path.abspath(path)))
    except OSError as error:
        msg = f"{shown(source)}: cannot resolve {os.fspath(path)!r}: {error}"
        raise ProjectConfigError(msg) from error


def _named(path: str | os.PathLike[str]) -> Path:
    """The name the NAMED file is read under: lexically normalised, as ubCode names it --
    unless the lexical name is another file than the system reads at *path*.

    ``a/link/../ubproject.toml`` is, for the system, the file beside ``link``'s TARGET,
    and every reader read that file before it followed ``extend``; folded lexically it
    would be ``a/ubproject.toml``, another file. Then the file keeps the system's
    answer: its directory resolved, the file itself left where it is, so a project
    without ``extend`` reads exactly the file it always read (reading contract, §11.1.4).
    """
    lexical = _normalise(Path(path), path)
    # as written, made absolute: only a `..` can make the two names two files
    literal = Path(path)
    if ".." not in literal.parts:
        return lexical
    if not literal.is_absolute():
        literal = Path(os.path.abspath(os.curdir)) / literal
    try:
        if os.path.samefile(lexical, literal):
            return lexical
    except (OSError, ValueError):
        pass
    return Path(os.path.realpath(literal.parent)) / literal.name


def load_project(path: str | os.PathLike[str], *, follow: bool = True) -> ProjectChain:
    """Read *path* and, with *follow*, every file its top-level ``extend`` names.

    Each ``extend`` is one path string, joined onto the directory of the file that
    declares it -- an absolute one is kept -- and normalised lexically: ``..`` is folded,
    no symlink is resolved, and ``~`` is a directory name like any other.

    :param path: The project file.
    :param follow: ``False`` reads *path* alone, whatever its ``extend`` says.
    :raises ProjectConfigError: If a file cannot be read or is not valid TOML (the message
        names that file, and for a base the file and value that named it); if an
        ``extend`` is not one non-empty path string, or names a directory; or if a file
        is reached a second time (a cycle, a file extending itself included).
    """
    current = _named(path)
    files = [ProjectFile(current, load_toml(current))]
    while follow:
        declaring = files[-1]
        value = declaring.data.get(EXTEND_KEY)
        if value is None:
            break
        if not isinstance(value, str) or not value:
            got = repr(value) if isinstance(value, str) else type(value).__name__
            msg = (
                f"{declaring.path}: `{EXTEND_KEY}` must be one non-empty path string, "
                f"got {got}"
            )
            raise ProjectConfigError(msg)
        current = _normalise(declaring.path.parent / value, declaring.path)
        if any(file.path == current for file in files):
            chain = " -> ".join([*(str(file.path) for file in files), str(current)])
            msg = f"circular `{EXTEND_KEY}`: {current} is extended again ({chain})"
            raise ProjectConfigError(msg)
        # `os.path.isdir` answers False for a path the system refuses (a NUL in it),
        # which `load_toml` then refuses by name
        if os.path.isdir(current):
            msg = (
                f"{declaring.path}: `{EXTEND_KEY} = {value!r}` names a directory, "
                f"{current}; it must name a file"
            )
            raise ProjectConfigError(msg)
        try:
            data = load_toml(current)
        except ProjectConfigError as error:
            msg = f"{error} (extended by {declaring.path}: `{EXTEND_KEY} = {value!r}`)"
            raise ProjectConfigError(msg) from error
        files.append(ProjectFile(current, data))
    return ProjectChain(tuple(files))


#: The result of :func:`_merge` for a key that the merged document does not hold.
_ABSENT = object()


def _merge(
    rule: Rule,
    key_path: KeyPath,
    values: list[tuple[Path, object]],
    named: Path,
    origins: dict[KeyPath, Path],
    element_origins: dict[KeyPath, tuple[Path, ...]],
) -> object:
    """Merge the *values* of one key -- each file that sets it, nearest first -- by *rule*.

    Records into *origins* and *element_origins* as it goes; returns :data:`_ABSENT`
    when the merged document does not hold the key.
    """
    if rule.merge is Merge.DROP:
        return _ABSENT
    if rule.merge is Merge.OWN:
        values = [(file, value) for file, value in values if file == named]
        if not values:
            return _ABSENT
        rule = _WHOLE
    if rule.array_as_entries:
        values = [(file, _as_entries(value)) for file, value in values]
    first = values[0][1]
    if rule.merge in (Merge.KEYS, Merge.DEEP) and isinstance(first, dict):
        tables = [
            (file, cast("dict[str, object]", value))
            for file, value in takewhile(lambda item: isinstance(item[1], dict), values)
        ]
        merged: dict[str, object] = {}
        for key in _union_of_keys(table for _, table in tables):
            below = [(file, table[key]) for file, table in tables if key in table]
            value = _merge(
                rule.child(key),
                (*key_path, key),
                below,
                named,
                origins,
                element_origins,
            )
            if value is not _ABSENT:
                merged[key] = value
        return merged
    if rule.merge is Merge.CHAIN and isinstance(first, list):
        arrays = [
            (file, cast("list[object]", value))
            for file, value in takewhile(lambda item: isinstance(item[1], list), values)
        ]
        chained: list[object] = []
        files: list[Path] = []
        for file, array in reversed(arrays):
            chained.extend(copy.deepcopy(array))
            files.extend([file] * len(array))
        element_origins[key_path] = tuple(files)
        return chained
    file, value = values[0]
    if rule.empty_is_unset:
        file, value = next(((f, v) for f, v in values if v != ""), values[0])
    origins[key_path] = file
    return copy.deepcopy(value)


def _as_entries(value: object) -> object:
    """An array of strings as the table of those names, each ``true``; else *value*."""
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return {cast("str", item): True for item in value}
    return value


def _union_of_keys(tables: Iterable[Mapping[str, object]]) -> list[str]:
    """Every key of *tables*, each once: the nearest table's order, then the farther
    tables' new keys in theirs."""
    seen: dict[str, None] = {}
    for table in tables:
        for key in table:
            seen.setdefault(key, None)
    return list(seen)
