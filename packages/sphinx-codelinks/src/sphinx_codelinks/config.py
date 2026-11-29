import difflib
import re
from collections import deque
from collections.abc import Collection, Mapping
from dataclasses import MISSING, dataclass, field, fields, replace
from enum import Enum, StrEnum
from pathlib import Path
from typing import Any, Literal, Required, TypedDict, TypeVar, cast, get_args

from jsonschema import ValidationError, validate
from sphinx.application import Sphinx
from sphinx.config import Config as _SphinxConfig

from sphinx_codelinks.analyse.entity import EntityKind
from sphinx_codelinks.source_discover.config import (
    CommentType,
    SourceDiscoverConfig,
    SourceDiscoverSectionConfigType,
)
from sphinx_codelinks.source_discover.source_discover import (
    SourceDiscover,
    glob_problem,
)
from ub_project import anchor, load_toml, select_table

UNIX_NEWLINE = "\n"

_T = TypeVar("_T")


COMMENT_MARKERS = {
    # @Support C and C++ style comments, IMPL_C_1, impl, [FE_C_SUPPORT, FE_CPP]
    CommentType.cpp: ["//", "/*"],
    # @Support Python style comments, IMPL_PY_1, impl, [FE_PY]
    CommentType.python: ["#"],
    CommentType.cs: ["//", "/*", "///"],
    # @Support Go style comments, IMPL_GO_2, impl, [FE_GO]
    CommentType.go: ["//", "/*"],
}
ESCAPE = "\\"

# Default C/C++ standard for the standalone/defines parse path when no
# compile_commands.json entry supplies one.
DEFAULT_CPP_STD = "c++17"


class CommentCategory(str, Enum):  # noqa: UP042  # StrEnum changes str(member), which reaches CLI warnings and error messages
    comment = "comment"
    docstring = "expression_statement"


class NeedIdRefsMarkerType(TypedDict):
    """A reference marker given as a table: its text and the field its URLs go to."""

    marker: str
    field: str


class NeedIdRefsConfigType(TypedDict):
    markers: list[str | NeedIdRefsMarkerType]


MARKER_TABLE_KEYS: tuple[str, ...] = ("marker", "field")
"""The keys of a reference marker given as a table, every one required."""


def _marker_table(index: int, entry: dict[Any, Any]) -> tuple[str, str]:
    """The ``(marker, field)`` of the marker table at ``markers[index]``.

    :raises TypeError: If the table lacks a key, has another key, its ``marker`` is not
        a non-empty string or its ``field`` not a string.
    """
    where = f"markers[{index}]"
    unknown = [key for key in entry if key not in MARKER_TABLE_KEYS]
    if unknown:
        names = ", ".join(repr(key) for key in unknown)
        raise TypeError(
            f"{where}: unknown key {names}; a marker table takes 'marker' and 'field'"
        )
    missing = [key for key in MARKER_TABLE_KEYS if key not in entry]
    if missing:
        names = " and ".join(repr(key) for key in missing)
        raise TypeError(
            f"{where}: missing {names}; a marker table takes 'marker' and 'field'"
        )
    marker, field_name = entry["marker"], entry["field"]
    if not isinstance(marker, str) or not marker:
        raise TypeError(f"{where}: 'marker' must be a non-empty string")
    if not isinstance(field_name, str):
        raise TypeError(f"{where}: 'field' must be a string")
    return marker, field_name


@dataclass
class NeedIdRefsConfig:
    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    markers: list[str] = field(
        default_factory=lambda: ["@need-ids:"],
        metadata={
            "schema": {
                "type": "array",
                "items": {
                    "anyOf": [
                        {"type": "string"},
                        {
                            "type": "object",
                            "properties": {
                                "marker": {"type": "string", "minLength": 1},
                                "field": {"type": "string"},
                            },
                            "required": list(MARKER_TABLE_KEYS),
                            "additionalProperties": False,
                        },
                    ]
                },
            }
        },
    )
    """The markers to extract need ids from.

    Each entry is a marker string, whose references go to the project's
    ``ref_url_field``, or a table ``{"marker": ..., "field": ...}``, whose references go
    to ``field`` instead (``""``: to no field). Once constructed, this is the list of
    the marker texts, and :attr:`fields` holds the tables' fields.
    """
    fields: dict[str, str] = field(default_factory=dict, init=False)
    """Each marker given as a table, mapped to its field (resolved from ``markers``)."""

    def __post_init__(self) -> None:
        """Split the marker tables of ``markers`` into their texts and :attr:`fields`.

        :raises TypeError: For a malformed marker table (see :func:`_marker_table`).
        """
        if not isinstance(self.markers, list):
            return  # reported by check_schema
        texts: list[str] = []
        for index, entry in enumerate(self.markers):
            if isinstance(entry, dict):
                marker, field_name = _marker_table(index, entry)
                texts.append(marker)
                self.fields.setdefault(marker, field_name)
            else:
                texts.append(entry)
        self.markers = texts

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        _field = next(_field for _field in fields(cls) if _field.name is name)
        if _field.metadata and "schema" in _field.metadata:
            return cast(dict[str, Any], _field.metadata["schema"])
        return None

    def check_schema(self) -> list[str]:
        errors = []
        for _field_name in self.field_names():
            schema = self.get_schema(_field_name)
            if schema is None:
                # no schema to check against; `validate` would raise TypeError
                continue
            value = getattr(self, _field_name)
            try:
                validate(
                    instance=value,
                    schema=schema,
                )
            except ValidationError as e:
                errors.append(
                    f"Schema validation error in field '{_field_name}': {e.message}"
                )
        return errors


class MultilineNeedsConfigType(TypedDict, total=False):
    start_sequence: str
    end_sequence: str
    default_markup: str
    markups: dict[str, str]


DEFAULT_MARKUPS: dict[str, str] = {"rst": ".rst", "md": ".md"}
"""The default ``markups`` table: markup tag -> the ``doctype`` suffix of the need."""


@dataclass
class MultilineNeedsConfig:
    """The markers and markups of multi-line needs (``[analyse.multiline_needs]``)."""

    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    start_sequence: str = field(
        default="@need", metadata={"schema": {"type": "string", "minLength": 1}}
    )
    """The word that opens a multi-line need, at the start of its line."""
    end_sequence: str = field(
        default="@endneed", metadata={"schema": {"type": "string", "minLength": 1}}
    )
    """The word that closes a multi-line need, alone on its line."""
    default_markup: str = field(
        default="rst", metadata={"schema": {"type": "string", "minLength": 1}}
    )
    """The markup tag of a block whose open line names none; a key of ``markups``."""
    markups: dict[str, str] = field(
        default_factory=lambda: dict(DEFAULT_MARKUPS),
        metadata={
            "schema": {
                "type": "object",
                "additionalProperties": {"type": "string", "minLength": 1},
                "minProperties": 1,
            }
        },
    )
    """Markup tag -> the ``doctype`` suffix the need's content is parsed with. Not
    checked against any parser: the consumer decides what it can parse."""

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        _field = next(_field for _field in fields(cls) if _field.name is name)
        if _field.metadata and "schema" in _field.metadata:
            return cast(dict[str, Any], _field.metadata["schema"])
        return None

    def check_schema(self) -> list[str]:
        errors = []
        for _field_name in self.field_names():
            schema = self.get_schema(_field_name)
            if schema is None:
                # no schema to check against; `validate` would raise TypeError
                continue
            value = getattr(self, _field_name)
            try:
                validate(
                    instance=value,
                    schema=schema,
                )
            except ValidationError as e:
                errors.append(
                    f"Schema validation error in field '{_field_name}': {e.message}"
                )
        return errors

    def check_fields_configuration(self) -> list[str]:
        errors = self.check_schema()
        if self.start_sequence == self.end_sequence:
            errors.append("start_sequence and end_sequence cannot be the same.")
        if isinstance(self.markups, dict) and self.default_markup not in self.markups:
            errors.append(
                f"default_markup {self.default_markup!r} is not a key of markups "
                f"({', '.join(repr(tag) for tag in sorted(self.markups))})."
            )
        return errors


# Needs from Doxygen comments: ``get_doxygen_needs`` and ``[analyse.doxygen_needs]``.
# The keys, their defaults and their checks are ubCode's (``ubc_config::codelinks::
# doxygen``), rule for rule and message for message, so one ``ubproject.toml`` means the
# same to both tools. The command vocabulary is here, as it is in ubCode's
# configuration crate, because the trace-command check refuses its names.

DOXYGEN_COMMENT_TYPES: tuple[CommentType, ...] = (
    CommentType.cpp,
    CommentType.cs,
    CommentType.python,
    CommentType.vhdl,
)
"""The comment types whose comments hold Doxygen documentation."""

DOXYGEN_RULE_KINDS: tuple[str, ...] = (
    *get_args(EntityKind),
    "file",
    "group",
    "implementation",
)
"""The kinds a rule's ``kinds`` may name: every entity kind a comment can document
(:data:`~sphinx_codelinks.analyse.entity.EntityKind`), then ``file``, for the need of a
file's own documentation, ``group``, for a group's need, and ``implementation``, for an
implementation need (only a rule that names ``group`` or ``implementation`` selects
one)."""

DOXYGEN_UNSELECTED_KINDS: tuple[str, ...] = ("group", "implementation")
"""The kinds a rule without ``kinds`` does not select: only a rule that names one of
them selects its needs, so no rule written before them changes those needs."""

DOXYGEN_PLANNED_FIELDS: tuple[str, ...] = ("id", "title", "type", "content")
"""The need fields a ``fields`` table cannot set: the plan gives each need its own."""

DOXYGEN_ALWAYS_FIELDS: tuple[str, ...] = ("status", "tags")
"""The need fields a ``fields`` table may set whatever the needs configuration
declares (``tags`` adds to the kind tags, :func:`field_tags`)."""

_TAG_SEPARATORS = re.compile(r"[,;]")


def field_tags(value: str) -> list[str]:
    """The tags a ``fields`` table's ``tags`` value gives: the value split at each ``,``
    and ``;``, each part without the spaces, tabs, carriage returns and line feeds
    around it, the empty parts left out (``"safety, asil_d"`` is ``safety`` and
    ``asil_d``)."""
    parts = (part.strip(" \t\r\n") for part in _TAG_SEPARATORS.split(value))
    return [part for part in parts if part]


def usable_field(name: str, declared: Mapping[str, str | None]) -> bool:
    """Whether a ``fields`` table's key ``name`` reaches the needs: ``status`` and
    ``tags`` always; any other only when the needs configuration declares it as a need
    field (``declared``: each declared field that is no link type, mapped to its schema
    ``type``, ``None`` when it gives none) with no schema type or the type ``string``,
    since a ``fields`` table gives text."""
    if name in DOXYGEN_ALWAYS_FIELDS:
        return True
    return name in declared and declared[name] in (None, "string")


NEAREST_KIND_DISTANCE = 2
"""How many single-character edits apart an unknown kind may be from the kind a
finding suggests for it (:func:`nearest_kind`)."""


def edit_distance(a: str, b: str) -> int:
    """The edit distance of ``a`` and ``b`` under the optimal string alignment rule, by
    characters (ubCode's ``ubc_common::levenshtein_distance``): an insertion, a
    deletion, a substitution of one character, and a transposition of two adjacent
    characters each cost one edit, and no substring is edited twice (``ca`` to ``abc``
    is 3)."""
    if a == b:
        return 0
    if not a or not b:
        return len(a) + len(b)
    two_above: list[int] = []
    above = list(range(len(a) + 1))
    for index_b, char_b in enumerate(b):
        current = [index_b + 1]
        for index_a, char_a in enumerate(a):
            best = min(
                above[index_a] + (char_a != char_b),
                above[index_a + 1] + 1,
                current[index_a] + 1,
            )
            if (
                index_a > 0
                and index_b > 0
                and char_a == b[index_b - 1]
                and a[index_a - 1] == char_b
            ):
                best = min(best, two_above[index_a - 1] + 1)
            current.append(best)
        two_above, above = above, current
    return above[-1]


def nearest_kind(name: str) -> str | None:
    """The kind of :data:`DOXYGEN_RULE_KINDS` an unknown kind ``name`` is nearest, if
    any: the one the fewest edits apart (:func:`edit_distance`), at most
    :data:`NEAREST_KIND_DISTANCE`, the first listed of several; compared as written."""
    best: tuple[int, str] | None = None
    for kind in DOXYGEN_RULE_KINDS:
        distance = edit_distance(name, kind)
        if distance <= NEAREST_KIND_DISTANCE and (best is None or distance < best[0]):
            best = (distance, kind)
    return best[1] if best is not None else None


DOXYGEN_REMOVED_COMMANDS: tuple[str, ...] = (
    "need_id",
    "defgroup",
    "addtogroup",
    "weakgroup",
    "ingroup",
    "name",
    "file",
    "package",
    "cond",
    "endcond",
    "if",
    "ifnot",
    "elseif",
    "else",
    "endif",
)
"""The named commands that leave a block's body with their arguments, besides the
configured trace commands (the symbol commands ``{`` and ``}`` after the sigil belong to
this set too, and are no names)."""

DOXYGEN_BLOCK_COMMANDS: tuple[str, ...] = (
    "brief",
    "short",
    "details",
    "param",
    "tparam",
    "retval",
    "throw",
    "throws",
    "exception",
    "return",
    "returns",
    "result",
    "see",
    "sa",
    "note",
    "warning",
    "attention",
    "important",
    "remark",
    "remarks",
    "pre",
    "post",
    "invariant",
    "since",
    "deprecated",
    "todo",
    "bug",
    "test",
    "par",
    "author",
    "authors",
    "version",
    "date",
    "copyright",
    "li",
    "arg",
    "code",
    "verbatim",
    "dot",
    "msc",
    "startuml",
    "mermaid",
    "htmlonly",
    "latexonly",
    "xmlonly",
    "rtfonly",
    "manonly",
    "docbookonly",
    "internal",
    "copydoc",
    "copybrief",
    "copydetails",
)
"""The named commands that start an element of a block's body (the symbol commands
``f[`` and ``f{`` after the sigil belong to this set too)."""

DOXYGEN_END_COMMANDS: tuple[str, ...] = (
    "endcode",
    "endverbatim",
    "enddot",
    "endmsc",
    "enduml",
    "endmermaid",
    "endhtmlonly",
    "endlatexonly",
    "endxmlonly",
    "endrtfonly",
    "endmanonly",
    "enddocbookonly",
    "endinternal",
)
"""The named commands that close a region of a block's body (the symbol commands ``f]``
and ``f}`` after the sigil belong to this set too)."""

DOXYGEN_INLINE_COMMANDS: tuple[str, ...] = (
    "a",
    "e",
    "em",
    "b",
    "c",
    "p",
    "ref",
    "link",
    "endlink",
    "n",
)
"""The named commands that mark up text inside a line (the symbol command ``f$`` after
the sigil belongs to this set too)."""

DOXYGEN_STRUCTURAL_COMMANDS: tuple[str, ...] = (
    "fn",
    "var",
    "def",
    "typedef",
    "class",
    "struct",
    "union",
    "enum",
    "namespace",
    "interface",
    "protocol",
    "category",
    "property",
    "concept",
    "module",
    "page",
    "mainpage",
    "subpage",
    "dir",
    "example",
    "requirement",
)
"""The commands that document an entity named elsewhere than where the comment stands,
or a page."""

_RESERVED_COMMANDS = frozenset(
    DOXYGEN_REMOVED_COMMANDS
    + DOXYGEN_BLOCK_COMMANDS
    + DOXYGEN_END_COMMANDS
    + DOXYGEN_INLINE_COMMANDS
    + DOXYGEN_STRUCTURAL_COMMANDS
)


def is_reserved_command(name: str) -> bool:
    """Whether ``name`` is a reserved command, which no trace command may be: a command
    of the five sets, each read for its own meaning. A name in another case is not."""
    return name in _RESERVED_COMMANDS


DOXYGEN_ID_PLACEHOLDERS: tuple[str, ...] = ("prefix", "name", "file", "path")
"""The placeholders of an entity, file or implementation need's ID template."""

DOXYGEN_GROUP_ID_PLACEHOLDERS: tuple[str, ...] = ("prefix", "name")
"""The placeholders of a group need's ID template: a group belongs to no file."""

DOXYGEN_TITLE_PLACEHOLDERS: tuple[str, ...] = ("name", "file", "title")
"""The placeholders of an implementation need's title template."""

DEFAULT_DOXYGEN_ID_TEMPLATE = "{prefix}{name}"
"""The default of every ID template."""

_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
"""A template's placeholder: a ``{``, text holding no brace, then a ``}``."""

_ID_TEXT = re.compile(r"[A-Za-z0-9_-]*")
"""What an ID template's literal text may hold."""

_COMMAND_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
"""What a trace command's name is: an ASCII letter, then ASCII letters, digits or ``_``."""

_DOXYGEN_TABLE = "doxygen_needs"
"""The key path of the table, relative to ``analyse``."""


@dataclass(frozen=True)
class TemplatePiece:
    """One piece of a template: literal text, or a placeholder's name."""

    text: str
    """The literal text, or the placeholder's name without its braces."""
    placeholder: bool
    """Whether the piece is a placeholder."""


def template_pieces(template: str) -> list[TemplatePiece]:
    """The pieces of ``template``, in order.

    A placeholder is a ``{``, then text holding no ``{`` or ``}``, then a ``}``; every
    other character, a brace included, is literal text (``{{name}}`` is the literal
    ``{``, the placeholder ``name`` and the literal ``}``).
    """
    pieces: list[TemplatePiece] = []
    at = 0
    for match in _PLACEHOLDER.finditer(template):
        if at < match.start():
            pieces.append(
                TemplatePiece(template[at : match.start()], placeholder=False)
            )
        pieces.append(TemplatePiece(match.group(1), placeholder=True))
        at = match.end()
    if at < len(template):
        pieces.append(TemplatePiece(template[at:], placeholder=False))
    return pieces


def _uses_placeholder(template: str, name: str) -> bool:
    return TemplatePiece(name, placeholder=True) in template_pieces(template)


def _template_errors(
    path: str, template: str, allowed: tuple[str, ...], *, is_id: bool
) -> list[str]:
    """The errors of the template at ``path``: each placeholder it may not use, once
    per name; and, for an ID template, a missing ``{name}`` and literal text that is no
    ID text."""
    listed = ", ".join(f"`{{{name}}}`" for name in allowed)
    pieces = template_pieces(template)
    errors: list[str] = []
    reported: set[str] = set()
    for piece in pieces:
        if (
            piece.placeholder
            and piece.text not in allowed
            and piece.text not in reported
        ):
            reported.add(piece.text)
            errors.append(
                f"`{path}` uses `{{{piece.text}}}`, which is not one of {listed}"
            )
    if is_id:
        if TemplatePiece("name", placeholder=True) not in pieces:
            errors.append(f"`{path}` must use `{{name}}`")
        if not all(
            piece.placeholder or _ID_TEXT.fullmatch(piece.text) for piece in pieces
        ):
            errors.append(
                f"`{path}` may hold only ASCII letters, digits, `_` and `-` outside "
                "its placeholders"
            )
    return errors


def _empty_error(path: str) -> str:
    return f"`{path}` must not be empty"


def _no_pattern(glob: str) -> str | None:
    """Why the entry ``glob`` is a line that selects nothing, or ``None`` when it is a
    pattern: one starting with ``#`` is a comment; one that is empty once its trailing
    whitespace is removed (unless it ends in ``\\ ``) is empty; one that is then ``!``
    negates nothing. Such a line compiles to no pattern, so a list holding only such
    lines would select every file."""
    if glob.startswith("#"):
        return "a comment (write `\\#` for a pattern that starts with `#`)"
    line = glob if glob.endswith("\\ ") else glob.rstrip()
    if not line:
        return "empty"
    if line == "!":
        return "a `!` that negates nothing"
    return None


def _field_table_errors(path: str, table: Mapping[str, str]) -> list[str]:
    """An error for each name of the ``fields`` table at ``path`` that cannot be set,
    in code-point order: an empty name, and a field the plan gives each need itself
    (:data:`DOXYGEN_PLANNED_FIELDS`)."""
    planned = ", ".join(f"`{name}`" for name in DOXYGEN_PLANNED_FIELDS[:-1])
    errors = []
    for name in sorted(table):
        if not name:
            errors.append(f"`{path}` holds an empty field name")
        elif name in DOXYGEN_PLANNED_FIELDS:
            errors.append(
                f"`{path}` sets `{name}`, which codelinks sets itself; a field table "
                f"cannot set {planned} or `{DOXYGEN_PLANNED_FIELDS[-1]}`"
            )
    return errors


def _glob_errors(path: str, globs: list[str]) -> list[str]:
    """An error for an empty list of globs at ``path``, one per entry that is no
    pattern (:func:`_no_pattern`), and one per glob that does not compile, with the glob
    library's reason."""
    errors = [] if globs else [_empty_error(path)]
    for glob in globs:
        if (why := _no_pattern(glob)) is not None:
            errors.append(
                f"`{path}` holds `{glob}`, which selects nothing: it is {why}"
            )
        elif (reason := glob_problem(glob)) is not None:
            errors.append(
                f"`{path}` holds `{glob}`, which is not a valid glob: {reason}"
            )
    return errors


@dataclass(frozen=True)
class DoxygenConfigFinding:
    """One mistake in ``[analyse.doxygen_needs]``: the key it is at, and what is wrong.

    Each finding refuses the codelinks project: a Sphinx build warns it as
    ``codelinks.config`` at ``codelinks.projects.<name>.analyse.<path>``
    (:func:`doxygen_config_findings`) and traces nothing of the project; ``codelinks
    analyse`` refuses the configuration.
    """

    path: str
    """The key's path below ``analyse``, a list entry by its 0-based index
    (``doxygen_needs.rules[0].type``)."""
    message: str
    """What is wrong, naming the key (the same text in ubCode)."""


def _findings(path: str, messages: list[str]) -> list[DoxygenConfigFinding]:
    return [DoxygenConfigFinding(path, message) for message in messages]


def _field_schema_errors(instance: Any, path: str) -> list[DoxygenConfigFinding]:
    """The schema errors of each field of the dataclass ``instance`` that declares a
    ``metadata["schema"]``, each at its field's key path, ``<path>.<field>``."""
    errors = []
    for item in fields(instance):
        schema = item.metadata.get("schema")
        if schema is None:
            continue
        try:
            validate(instance=getattr(instance, item.name), schema=schema)
        except ValidationError as error:
            errors.append(
                DoxygenConfigFinding(
                    f"{path}.{item.name}",
                    f"Schema validation error in field '{path}.{item.name}': "
                    f"{error.message}",
                )
            )
    return errors


class DoxygenIdCase(StrEnum):
    """The case of a derived need ID."""

    upper = "upper"
    """Upper case."""
    lower = "lower"
    """Lower case."""
    keep = "keep"
    """As the template and the code spell it."""


_ID_CASES: list[str] = [case.value for case in DoxygenIdCase]


class DoxygenTraceCommandType(TypedDict):
    """A trace command given as a table: its name and the link type of its IDs."""

    command: str
    link: str


class DoxygenRuleType(TypedDict, total=False):
    files: list[str]
    kinds: list[str]
    groups: list[str]
    type: str
    id_template: str
    skip: bool
    fields: dict[str, str]


class DoxygenGroupsConfigType(TypedDict, total=False):
    type: Required[str]
    link: Required[str]
    id_template: str
    fields: dict[str, str]


class DoxygenImplementationConfigType(TypedDict, total=False):
    type: Required[str]
    link: Required[str]
    id_template: str
    title: str
    files: list[str]
    fields: dict[str, str]


class DoxygenNeedsConfigType(TypedDict, total=False):
    """The ``[analyse.doxygen_needs]`` table as a TOML file holds it."""

    type: str
    id_template: str
    id_case: str
    declaration: bool
    trace_commands: list[str | DoxygenTraceCommandType]
    rules: list[DoxygenRuleType]
    groups: DoxygenGroupsConfigType
    implementation: DoxygenImplementationConfigType
    scope_link: str
    tags: bool
    fields: dict[str, str]


_STRING = {"type": "string"}
_STRINGS = {"type": "array", "items": {"type": "string"}}
_FIELDS = {"type": "object", "additionalProperties": _STRING}
"""A ``fields`` table: need field names mapped to text."""


@dataclass(frozen=True)
class DoxygenTraceCommand:
    """A trace command and the link type its IDs become. A command given by its name
    alone (``"satisfies"``) is this pair with the name for both."""

    command: str = field(metadata={"schema": _STRING})
    """The command's name, without ``@`` or ``\\``."""
    link: str = field(metadata={"schema": _STRING})
    """The link type the command's IDs become."""


@dataclass(frozen=True)
class DoxygenRule:
    """A rule for the needs of some comments (the first that matches wins): the type and
    ID template it gives, or, with ``skip``, no need at all."""

    files: list[str] | None = field(
        default=None,
        metadata={"schema": {"type": ["array", "null"], "items": _STRING}},
    )
    """The files the rule selects: globs read as the lines of a ``.gitignore`` file
    against a file's path relative to ``src_dir`` (:class:`~sphinx_codelinks.
    source_discover.source_discover.GitignoreGlobs`: a pattern that matches a directory
    selects everything below it). At least one. ``None``: every file. A group's need is
    selected by the file of the comment it is made from."""
    kinds: list[str] | None = field(
        default=None,
        metadata={"schema": {"type": ["array", "null"], "items": _STRING}},
    )
    """The kinds the rule selects (:data:`DOXYGEN_RULE_KINDS`; in C and C++ ``macro``,
    ``typedef`` and ``variable`` for a documented ``#define``, typedef or alias and
    variable): ``file`` for the need of a file's own documentation, ``group`` for a
    group's need. ``None``: every kind but ``group``, so only a rule that names ``group``
    selects a group's need."""
    groups: list[str] | None = field(
        default=None,
        metadata={"schema": {"type": ["array", "null"], "items": _STRING}},
    )
    """The Doxygen groups the rule selects by name: a comment whose entity or file is a
    member of one of them, directly or through groups nested in it, and a group's need
    of one of these names or of a group nested in one of them. At least one. ``None``:
    whatever the groups."""
    type: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The need type the rule gives. ``None``: the table's."""
    id_template: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The ID template the rule gives. ``None``: the table's."""
    skip: bool = field(default=False, metadata={"schema": {"type": "boolean"}})
    """Whether a comment the rule selects makes no need: it is then, for the needs and
    their links, as if it were a plain comment; an implementation need it selects is
    not made. Such a rule gives no ``type``, ``id_template`` or ``fields``."""
    fields: dict[str, str] | None = field(
        default=None,
        metadata={
            "schema": {"type": ["object", "null"], "additionalProperties": _STRING}
        },
    )
    """Need fields the rule gives its needs, merged key by key over the table's
    (``groups``' for a group's need, ``implementation``'s for an implementation need).
    ``None``: the table's alone."""


@dataclass(frozen=True)
class DoxygenGroupsConfig:
    """Doxygen groups as needs, and membership as links."""

    type: str = field(metadata={"schema": _STRING})
    """The need type of a group's need."""
    link: str = field(metadata={"schema": _STRING})
    """The link type from a member (an entity, a file or a subgroup) to its group."""
    id_template: str = field(
        default=DEFAULT_DOXYGEN_ID_TEMPLATE, metadata={"schema": _STRING}
    )
    """The ID of a group's need: a template of ``{prefix}`` and ``{name}``."""
    fields: dict[str, str] = field(default_factory=dict, metadata={"schema": _FIELDS})
    """Need fields every group's need gets, unless a rule that selects it gives
    another value."""


@dataclass(frozen=True)
class DoxygenImplementationConfig:
    """Needs for the C and C++ function definitions that implement documented
    declarations."""

    type: str = field(metadata={"schema": _STRING})
    """The need type of an implementation need."""
    link: str = field(metadata={"schema": _STRING})
    """The link type from an implementation need to each declaration need it
    implements."""
    id_template: str = field(
        default=DEFAULT_DOXYGEN_ID_TEMPLATE, metadata={"schema": _STRING}
    )
    """The ID of an implementation need, a template of the table's placeholders."""
    title: str = field(default="{name}", metadata={"schema": _STRING})
    """The title of an implementation need whose definition is not documented: a
    template of ``{name}``, ``{file}`` and ``{title}``."""
    files: list[str] = field(
        default_factory=lambda: ["**"], metadata={"schema": _STRINGS}
    )
    """The files whose function definitions may implement a declaration, as globs."""
    fields: dict[str, str] = field(default_factory=dict, metadata={"schema": _FIELDS})
    """Need fields every implementation need gets, unless a rule that selects it gives
    another value."""


@dataclass
class DoxygenNeedsConfig:
    """How needs are made from Doxygen comments (``[analyse.doxygen_needs]``).

    Read and checked while ``get_doxygen_needs`` is on, when the Doxygen pass reads the
    comments (:mod:`~sphinx_codelinks.analyse.doxygen`) and the ``src-trace`` directive
    creates the needs planned from them (:mod:`~sphinx_codelinks.sphinx_extension.doxygen_mint`).
    The nested tables are built by :func:`convert_doxygen_needs_config`.
    """

    type: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The need type of a documented entity's or file's need when no rule gives one.
    Required when ``get_doxygen_needs`` is on."""
    id_template: str = field(
        default=DEFAULT_DOXYGEN_ID_TEMPLATE, metadata={"schema": _STRING}
    )
    """The ID of such a need: a template of :data:`DOXYGEN_ID_PLACEHOLDERS`."""
    id_case: DoxygenIdCase = field(
        default=DoxygenIdCase.upper,
        metadata={"schema": {"type": "string", "enum": _ID_CASES}},
    )
    """The case of every derived ID."""
    declaration: bool = field(default=True, metadata={"schema": {"type": "boolean"}})
    """Whether an entity need's content starts with the entity's declaration."""
    trace_commands: list[DoxygenTraceCommand] = field(default_factory=list)
    """The commands whose IDs become links, in the order written."""
    rules: list[DoxygenRule] = field(default_factory=list)
    """The typing rules, in the order written."""
    groups: DoxygenGroupsConfig | None = None
    """Groups as needs, when configured."""
    implementation: DoxygenImplementationConfig | None = None
    """Implementation needs, when configured."""
    scope_link: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The link type from an entity's need to the need of the nearest documented class,
    struct, union or interface around the entity, so the class need lists its members'
    needs through the back link; unset: no such links."""
    tags: bool = field(default=True, metadata={"schema": {"type": "boolean"}})
    """Whether every need made from the comments carries tags that say what it is: its
    entity kind (``function``, ``class``, …, ``file``, ``group``), for a function-like
    entity ``declaration`` or ``definition``, and for an implementation need
    ``implementation``."""
    fields: dict[str, str] = field(default_factory=dict, metadata={"schema": _FIELDS})
    """Need fields every entity's and file's need gets, unless a rule that selects it
    gives another value."""
    structure_findings: tuple[DoxygenConfigFinding, ...] = ()
    """What reading the table found wrong with its structure
    (:func:`convert_doxygen_needs_config`): a key a table does not know, a required key
    missing, a value of another shape. Such a key is left out of the other fields."""

    def __post_init__(self) -> None:
        # a valid spelling becomes the enum member; any other value is kept for the
        # schema check to report, as an unknown comment_type is
        if self.id_case in _ID_CASES:
            self.id_case = DoxygenIdCase(self.id_case)

    def check_schema(self) -> list[str]:
        """The type errors of every key of the table, nested tables included."""
        return [finding.message for finding in self._schema_findings()]

    def _schema_findings(self) -> list[DoxygenConfigFinding]:
        errors = _field_schema_errors(self, _DOXYGEN_TABLE)
        for index, trace in enumerate(self.trace_commands):
            errors += _field_schema_errors(
                trace, f"{_DOXYGEN_TABLE}.trace_commands[{index}]"
            )
        for index, rule in enumerate(self.rules):
            errors += _field_schema_errors(rule, f"{_DOXYGEN_TABLE}.rules[{index}]")
        if self.groups is not None:
            errors += _field_schema_errors(self.groups, f"{_DOXYGEN_TABLE}.groups")
        if self.implementation is not None:
            errors += _field_schema_errors(
                self.implementation, f"{_DOXYGEN_TABLE}.implementation"
            )
        return errors

    def findings(self, *, on: bool = True) -> list[DoxygenConfigFinding]:
        """The table's findings, each fatal for the codelinks project.

        Those of its structure (:attr:`structure_findings`) whether or not
        ``get_doxygen_needs`` is ``on``: every codelinks table refuses a key it does not
        know. When the structure is right and the switch ``on``, the type errors
        (:meth:`check_schema`), and when every type is right, the rules of
        :meth:`check_fields_configuration`.
        """
        if self.structure_findings:
            return list(self.structure_findings)
        if not on:
            return []
        return self._schema_findings() or self._rule_findings()

    # @Doxygen needs configuration and its checks, IMPL_DOXYGEN_CONFIG_1, impl, [FE_DOXYGEN_NEEDS]
    def check_fields_configuration(self) -> list[str]:
        """The table's errors, fatal for the project while ``get_doxygen_needs`` is on.

        The structure's first (:attr:`structure_findings`), then the type errors
        (:meth:`check_schema`); when there are none, the rules, in the order of the
        keys: ``type`` unset; a key that must not be empty empty (every need type and
        link type, a rule's ``files`` and ``kinds``, ``implementation.files``); a
        template with a placeholder its key does not take, an ID template without
        ``{name}`` or with literal text other than ``[A-Za-z0-9_-]``; a trace command
        that is no command name, is reserved (:func:`is_reserved_command`) or is listed
        twice; a rule's kind that is none of :data:`DOXYGEN_RULE_KINDS`; a glob that
        does not compile; a rule that skips and gives a ``type`` or an ``id_template``.
        Each with its key path: :meth:`findings`.
        """
        return [finding.message for finding in self.findings()]

    def _rule_findings(self) -> list[DoxygenConfigFinding]:
        table = _DOXYGEN_TABLE
        errors: list[DoxygenConfigFinding] = []
        if self.type is None:
            errors.append(
                DoxygenConfigFinding(
                    f"{table}.type",
                    f"`{table}.type` is required when `get_doxygen_needs` is on",
                )
            )
        elif not self.type:
            errors += _findings(f"{table}.type", [_empty_error(f"{table}.type")])
        path = f"{table}.id_template"
        errors += _findings(
            path,
            _template_errors(
                path, self.id_template, DOXYGEN_ID_PLACEHOLDERS, is_id=True
            ),
        )
        errors += _findings(f"{table}.trace_commands", self._trace_command_errors())
        for index, rule in enumerate(self.rules):
            base = f"{table}.rules[{index}]"
            if rule.files is not None:
                errors += _findings(
                    f"{base}.files", _glob_errors(f"{base}.files", rule.files)
                )
            if rule.kinds is not None:
                path = f"{base}.kinds"
                if not rule.kinds:
                    errors += _findings(path, [_empty_error(path)])
                errors += _findings(
                    path,
                    [
                        f"`{path}` names `{kind}`, which is no entity kind"
                        + (
                            f"; did you mean `{nearest}`?"
                            if (nearest := nearest_kind(kind)) is not None
                            else ""
                        )
                        for kind in rule.kinds
                        if kind not in DOXYGEN_RULE_KINDS
                    ],
                )
            if rule.groups is not None:
                path = f"{base}.groups"
                if not rule.groups:
                    errors += _findings(path, [_empty_error(path)])
                errors += _findings(
                    path,
                    [
                        f"`{path}` names `{name}`, which is no group name: a group "
                        "name is one word"
                        for name in rule.groups
                        if not name or any(char.isspace() for char in name)
                    ],
                )
            if rule.type is not None and not rule.type:
                errors += _findings(f"{base}.type", [_empty_error(f"{base}.type")])
            if rule.id_template is not None:
                path = f"{base}.id_template"
                # a group belongs to no file: a rule that selects groups' needs takes
                # the placeholders of ``groups.id_template``
                allowed = (
                    DOXYGEN_GROUP_ID_PLACEHOLDERS
                    if rule.kinds is not None and "group" in rule.kinds
                    else DOXYGEN_ID_PLACEHOLDERS
                )
                errors += _findings(
                    path,
                    _template_errors(path, rule.id_template, allowed, is_id=True),
                )
            if rule.skip and (rule.type is not None or rule.id_template is not None):
                path = f"{base}.skip"
                errors.append(
                    DoxygenConfigFinding(
                        path,
                        f"`{path}` is true, so the rule must not give `type` or "
                        "`id_template`: it makes no need",
                    )
                )
            if rule.fields is not None:
                path = f"{base}.fields"
                errors += _findings(path, _field_table_errors(path, rule.fields))
                if rule.skip:
                    errors.append(
                        DoxygenConfigFinding(
                            f"{base}.skip",
                            f"`{base}.skip` is true, so the rule must not give "
                            "`fields`: it makes no need",
                        )
                    )
        if self.groups is not None:
            base = f"{table}.groups"
            for key, value in (("type", self.groups.type), ("link", self.groups.link)):
                if not value:
                    errors += _findings(
                        f"{base}.{key}", [_empty_error(f"{base}.{key}")]
                    )
            path = f"{base}.id_template"
            errors += _findings(
                path,
                _template_errors(
                    path,
                    self.groups.id_template,
                    DOXYGEN_GROUP_ID_PLACEHOLDERS,
                    is_id=True,
                ),
            )
            path = f"{base}.fields"
            errors += _findings(path, _field_table_errors(path, self.groups.fields))
        if self.scope_link is not None and not self.scope_link:
            path = f"{table}.scope_link"
            errors += _findings(path, [_empty_error(path)])
        if self.implementation is not None:
            implementation = self.implementation
            base = f"{table}.implementation"
            for key, value in (
                ("type", implementation.type),
                ("link", implementation.link),
            ):
                if not value:
                    errors += _findings(
                        f"{base}.{key}", [_empty_error(f"{base}.{key}")]
                    )
            path = f"{base}.id_template"
            errors += _findings(
                path,
                _template_errors(
                    path,
                    implementation.id_template,
                    DOXYGEN_ID_PLACEHOLDERS,
                    is_id=True,
                ),
            )
            path = f"{base}.title"
            errors += _findings(
                path,
                _template_errors(
                    path,
                    implementation.title,
                    DOXYGEN_TITLE_PLACEHOLDERS,
                    is_id=False,
                ),
            )
            errors += _findings(
                f"{base}.files", _glob_errors(f"{base}.files", implementation.files)
            )
            path = f"{base}.fields"
            errors += _findings(path, _field_table_errors(path, implementation.fields))
        path = f"{table}.fields"
        errors += _findings(path, _field_table_errors(path, self.fields))
        return errors

    def _trace_command_errors(self) -> list[str]:
        """A name that is not an ASCII letter followed by ASCII letters, digits or
        ``_``; a reserved name; a name listed twice (once, whatever its links); an
        empty link type."""
        errors: list[str] = []
        seen: set[str] = set()
        repeated: set[str] = set()
        for trace in self.trace_commands:
            command = trace.command
            if not _COMMAND_NAME.fullmatch(command):
                errors.append(
                    f"trace command `{command}` must be an ASCII letter followed by "
                    "ASCII letters, digits or `_`, written without `@` or `\\`"
                )
            elif is_reserved_command(command):
                errors.append(
                    f"trace command `{command}` is a Doxygen command that is read for "
                    "its own meaning, so it cannot be a trace command"
                )
            if command in seen and command not in repeated:
                repeated.add(command)
                errors.append(f"trace command `{command}` is listed more than once")
            seen.add(command)
            if not trace.link:
                errors.append(f"trace command `{command}` has an empty `link`")
        return errors

    def comment_type_warnings(self, comment_type: str) -> list[str]:
        """The warnings the project's ``comment_type`` gives while ``get_doxygen_needs``
        is on: a language with no Doxygen comments, where nothing is read; and
        ``implementation`` outside C and C++, where it is ignored."""
        warnings = []
        if comment_type not in DOXYGEN_COMMENT_TYPES:
            readable = ", ".join(f"`{kind.value}`" for kind in DOXYGEN_COMMENT_TYPES)
            warnings.append(
                f"`get_doxygen_needs` is on, but comment_type `{comment_type}` has no "
                f"Doxygen comments, so nothing is read (Doxygen comments are read for "
                f"{readable})"
            )
        if self.implementation is not None and comment_type != CommentType.cpp:
            warnings.append(
                f"`{_DOXYGEN_TABLE}.implementation` is ignored: only comment_type "
                "`cpp` pairs declarations with definitions, and this project's is "
                f"`{comment_type}`"
            )
        return warnings

    def cross_validate(
        self,
        need_types: Mapping[str, str],
        link_types: Collection[str],
        declared_fields: Mapping[str, str | None] | None = None,
    ) -> list[str]:
        """The warnings of the table against the needs configuration.

        :param need_types: Each declared need type, mapped to its ``prefix``.
        :param link_types: The declared link types.
        :param declared_fields: Each declared need field that is no link type, mapped
            to its schema ``type`` (:func:`declared_need_fields`); ``None``: none.
        :return: A need type not declared, whose needs are not created; a link type not
            declared, whose links are dropped; a declared type's prefix a template
            uses as ``{prefix}`` that holds a character other than ``[A-Za-z0-9_-]``,
            once per template and type; and a ``fields`` key that does not reach the
            needs (:meth:`field_warnings`).
        """
        warnings = [
            f"need type `{need_type}` of `{path}` is not declared in [needs.types]; "
            "its Doxygen needs are not created"
            for path, need_type in self._need_types()
            if need_type not in need_types
        ]
        warnings += [
            f"link type `{link}` of `{path}` is not declared in [needs.links]; those "
            "links are dropped"
            for path, link in self._link_types()
            if link not in link_types
        ]
        reported: set[tuple[str, str]] = set()
        for path, need_type, template in self._id_templates():
            prefix = need_types.get(need_type)
            if (
                prefix is None
                or (path, need_type) in reported
                or not _uses_placeholder(template, "prefix")
                or _ID_TEXT.fullmatch(prefix)
            ):
                continue
            reported.add((path, need_type))
            warnings.append(
                f"`{path}` uses `{{prefix}}`, but the prefix `{prefix}` of need type "
                f"`{need_type}` holds characters other than ASCII letters, digits, `_` "
                "and `-`; write the prefix in the template instead"
            )
        return warnings + self.field_warnings(declared_fields or {}, link_types)

    def field_warnings(
        self, declared_fields: Mapping[str, str | None], link_types: Collection[str]
    ) -> list[str]:
        """A warning for each ``fields`` key that does not reach the needs
        (:func:`usable_field`), table by table in the order of the keys
        (:meth:`_field_tables`), each table's names in code-point order: a link type or a link type's back links, whose links come
        from trace commands; a field the needs configuration does not declare; a
        declared field whose schema type is not ``string``. Each such key is dropped.
        A name the table check refuses (:data:`DOXYGEN_PLANNED_FIELDS`, an empty one)
        is not repeated here."""
        warnings = []
        for path, table in self._field_tables():
            for name in sorted(table):
                if not name or name in DOXYGEN_PLANNED_FIELDS:
                    continue
                if name in link_types or is_back_link_name(name, link_types):
                    warnings.append(
                        f"field `{name}` of `{path}` is a link type; a Doxygen need's "
                        "links come from its trace commands, so it is dropped"
                    )
                elif name in DOXYGEN_ALWAYS_FIELDS:
                    continue
                elif name not in declared_fields:
                    warnings.append(
                        f"field `{name}` of `{path}` is not declared in "
                        "[needs.fields]; it is dropped"
                    )
                elif not usable_field(name, declared_fields):
                    warnings.append(
                        f"field `{name}` of `{path}` is declared with the type "
                        f"`{declared_fields[name]}`, but a field table gives text; it "
                        "is dropped"
                    )
        return warnings

    def _field_tables(self) -> list[tuple[str, Mapping[str, str]]]:
        """Every ``fields`` table, with its key path, in the order of the keys: each
        rule's, ``groups``', ``implementation``'s, then the table's own (its last
        key)."""
        table = _DOXYGEN_TABLE
        tables: list[tuple[str, Mapping[str, str]]] = [
            (f"{table}.rules[{index}].fields", rule.fields)
            for index, rule in enumerate(self.rules)
            if rule.fields is not None
        ]
        if self.groups is not None:
            tables.append((f"{table}.groups.fields", self.groups.fields))
        if self.implementation is not None:
            tables.append(
                (f"{table}.implementation.fields", self.implementation.fields)
            )
        tables.append((f"{table}.fields", self.fields))
        return tables

    def _need_types(self) -> list[tuple[str, str]]:
        """Every need type the table names, with its key path."""
        table = _DOXYGEN_TABLE
        need_types = [] if self.type is None else [(f"{table}.type", self.type)]
        need_types += [
            (f"{table}.rules[{index}].type", rule.type)
            for index, rule in enumerate(self.rules)
            if rule.type is not None
        ]
        if self.groups is not None:
            need_types.append((f"{table}.groups.type", self.groups.type))
        if self.implementation is not None:
            need_types.append(
                (f"{table}.implementation.type", self.implementation.type)
            )
        return need_types

    def _link_types(self) -> list[tuple[str, str]]:
        """Every link type the table names, with its key path."""
        table = _DOXYGEN_TABLE
        link_types = [
            (f"{table}.trace_commands", trace.link) for trace in self.trace_commands
        ]
        if self.groups is not None:
            link_types.append((f"{table}.groups.link", self.groups.link))
        if self.implementation is not None:
            link_types.append(
                (f"{table}.implementation.link", self.implementation.link)
            )
        if self.scope_link:
            link_types.append((f"{table}.scope_link", self.scope_link))
        return link_types

    def _id_templates(self) -> list[tuple[str, str, str]]:
        """Every ID template with the need type whose ``prefix`` fills it, keyed by the
        template's path: the table's; each rule's that gives a type or a template, the
        other taken from the table; ``groups``'; ``implementation``'s."""
        table = _DOXYGEN_TABLE
        templates: list[tuple[str, str, str]] = []
        if self.type is not None:
            templates.append((f"{table}.id_template", self.type, self.id_template))
        for index, rule in enumerate(self.rules):
            need_type = rule.type if rule.type is not None else self.type
            if need_type is None:
                continue
            if rule.id_template is not None:
                templates.append(
                    (f"{table}.rules[{index}].id_template", need_type, rule.id_template)
                )
            elif rule.type is not None:
                templates.append((f"{table}.id_template", need_type, self.id_template))
        if self.groups is not None:
            templates.append(
                (
                    f"{table}.groups.id_template",
                    self.groups.type,
                    self.groups.id_template,
                )
            )
        if self.implementation is not None:
            templates.append(
                (
                    f"{table}.implementation.id_template",
                    self.implementation.type,
                    self.implementation.id_template,
                )
            )
        return templates


@dataclass
class PreprocessorConfig:
    """Opt-in libclang engine config. Presence => libclang engine for C/C++."""

    compile_commands: Path | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """Explicit path to compile_commands.json. If None, walk-up auto-discovery."""

    defines: list[str] = field(
        default_factory=list,
        metadata={"schema": {"type": "array", "items": {"type": "string"}}},
    )
    """Fallback -D defines applied globally when no compile_commands.json applies."""

    includes: list[Path] = field(
        default_factory=list,
        metadata={"schema": {"type": "array", "items": {"type": "string"}}},
    )
    """Fallback -I include dirs for the defines path."""

    std: str = field(
        default=DEFAULT_CPP_STD,
        metadata={"schema": {"type": "string"}},
    )
    """C/C++ standard for the standalone/defines parse path (e.g. ``c++17``,
    ``c++20``, ``c11``); libclang pins ``-x`` to match it. Files resolved from a
    ``compile_commands.json`` entry use that entry's own ``-std`` instead."""

    resource_dir: Path | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """A clang resource directory (``clang -print-resource-dir``), passed to every parse
    as ``-resource-dir``. If None, the builtin headers that ship with the package are
    passed, unless a compile command chooses its own (``-resource-dir``, ``-nostdinc``,
    ``-nobuiltininc``)."""

    target: str | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """The target triple to read C/C++ files for when their build names none
    (``thumbv7em-none-eabihf``). A compilation-database entry that names its own
    ``--target``, or whose compiler's name carries one (``arm-none-eabi-gcc``), is read
    for that target, never for this one; a header, and a file no entry applies to,
    reads this one. If None, those files are read for the machine the analysis runs on.
    A triple the loaded libclang does not model is not used: a file that would take it is
    read as written, every ``#if`` branch kept. Spaces around it are not part of it, and
    ``""`` is None."""


def anchor_preproc_paths(preproc: PreprocessorConfig, base: Path) -> PreprocessorConfig:
    """Resolve a preprocessor config's ``compile_commands``, ``includes`` and
    ``resource_dir`` against ``base`` (the config file's directory), so a relative path resolves
    against the TOML file rather than the process CWD — matching ``src_dir`` /
    ``git_root``. An absolute path is not anchored, but it is resolved too
    (symlinks followed, ``..`` folded), like every other path here.
    """
    return replace(
        preproc,
        compile_commands=(
            anchor(preproc.compile_commands, base).resolve()
            if preproc.compile_commands is not None
            else None
        ),
        includes=[anchor(inc, base).resolve() for inc in preproc.includes],
        resource_dir=(
            anchor(preproc.resource_dir, base).resolve()
            if preproc.resource_dir is not None
            else None
        ),
    )


class FieldConfig(TypedDict, total=False):
    name: str
    type: Literal["str", "list[str]"]
    default: str | list[str] | None


class OneLineCommentStyleType(TypedDict):
    start_sequence: str
    end_sequence: str
    field_split_char: str
    needs_fields: list[FieldConfig]


@dataclass
class OneLineCommentStyle:
    def __setattr__(self, name: str, value: Any) -> None:
        if name == "needs_fields":
            # apply default to fields
            self.apply_needs_field_default(value)
        return super().__setattr__(name, value)

    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    start_sequence: str = field(default="@", metadata={"schema": {"type": "string"}})
    """Chars sequence to indicate the start of the one-line comment."""

    end_sequence: str = field(
        default=UNIX_NEWLINE, metadata={"schema": {"type": "string"}}
    )
    """Chars sequence to indicate the end of the one-line comment."""

    field_split_char: str = field(default=",", metadata={"schema": {"type": "string"}})
    """Char sequence to split the fields."""

    needs_fields: list[FieldConfig] = field(
        default_factory=lambda: [
            {"name": "title"},
            {"name": "id"},
            {"name": "type", "default": "impl"},
            {"name": "links", "type": "list[str]", "default": []},
        ],
        metadata={
            "required_fields": ["title", "type"],
            "field_default": {
                "type": "str",
            },
            "schema": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "type": {
                            "type": "string",
                            "enum": ["str", "list[str]"],
                            "default": "str",
                        },
                        "default": {
                            "anyOf": [
                                {"type": "string"},
                                {"type": "array", "items": {"type": "string"}},
                            ]
                        },
                    },
                    "required": ["name"],
                    "additionalProperties": False,
                    "allOf": [
                        {
                            "if": {"properties": {"type": {"const": "list[str]"}}},
                            "then": {
                                "properties": {
                                    "default": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    }
                                }
                            },
                        },
                        {
                            "if": {"properties": {"type": {"const": "str"}}},
                            "then": {"properties": {"default": {"type": "string"}}},
                        },
                    ],
                },
            },
        },
    )

    @classmethod
    def apply_needs_field_default(cls, given_fields: list[FieldConfig]) -> None:
        field_default = next(
            _field.metadata["field_default"]
            for _field in fields(cls)
            if _field.name == "needs_fields"
        )

        for _field in given_fields:
            for _default in field_default:
                if _default not in _field:
                    _field[_default] = field_default[
                        _default
                    ]  # dynamically assign keys

    @classmethod
    def get_required_fields(cls, name: str) -> list[str] | None:
        _field = next(_field for _field in fields(cls) if _field.name is name)
        if _field.metadata:
            return cast(list[str], _field.metadata["required_fields"])
        return None

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        _field = next(_field for _field in fields(cls) if _field.name is name)
        if _field.metadata and "schema" in _field.metadata:
            return cast(dict[str, Any], _field.metadata["schema"])
        return None

    def check_schema(self) -> list[str]:
        errors = []
        for _field_name in self.field_names():
            schema = self.get_schema(_field_name)
            if schema is None:
                # no schema to check against; `validate` would raise TypeError
                continue
            value = getattr(self, _field_name)
            try:
                validate(
                    instance=value,
                    schema=schema,
                )  # validate has no type specified
            except ValidationError as e:
                if _field_name == "needs_fields":
                    need_field_name = value[e.path[0]]["name"]
                    errors.append(
                        f"Schema validation error in need_fields '{need_field_name}': {e.message}"
                    )
                else:
                    errors.append(
                        f"Schema validation error in field '{_field_name}': {e.message}"
                    )
        return errors

    def check_required_fields(self) -> list[str]:
        errors = []
        required_fields = self.get_required_fields("needs_fields")
        if required_fields is None:
            errors.append("No required fields specified.")
            return errors
        given_field_names = [_field["name"] for _field in self.needs_fields]
        missing_fields = set(required_fields) - set(given_field_names)
        if len(missing_fields) != 0:
            errors.append(f"Missing required fields: {sorted(missing_fields)}")

        return errors

    def check_fields_mutually_exclusive(self) -> list[str]:
        errors = []
        needs_field_names = set()
        for _field in self.needs_fields:
            if _field["name"] in needs_field_names:
                errors.append(f"Field '{_field['name']}' is defined multiple times.")
            needs_field_names.add(_field["name"])
        return errors

    def check_fields_default_order(self) -> list[str]:
        errors = []
        seen_default = False
        first_default_field = ""
        for _field in self.needs_fields:
            has_default = _field.get("default") is not None
            if has_default and not seen_default:
                seen_default = True
                first_default_field = _field["name"]
            elif not has_default and seen_default:
                errors.append(
                    f"Field '{_field['name']}' without a default follows "
                    f"field '{first_default_field}' which has a default. "
                    f"Fields without defaults must be defined before fields with defaults."
                )
        return errors

    def check_fields_configuration(self) -> list[str]:
        return (
            self.check_schema()
            + self.check_required_fields()
            + self.check_fields_mutually_exclusive()
            + self.check_fields_default_order()
        )

    def get_cnt_required_fields(self) -> int:
        cnt_required_fields = 0
        for _field in self.needs_fields:
            if _field.get("default") is None:
                cnt_required_fields += 1
        return cnt_required_fields

    def get_pos_list_str(self) -> list[int]:
        pos_list_str = []
        for idx, _field in enumerate(self.needs_fields):
            if _field["type"] == "list[str]":
                pos_list_str.append(idx + 1)
        return pos_list_str


class AnalyseSectionConfigType(TypedDict, total=False):
    """Define typing for loading `analyse` section from the file."""

    get_need_id_refs: bool
    get_oneline_needs: bool
    get_multiline_needs: bool
    get_doxygen_needs: bool
    outdir: str
    git_root: str
    need_id_refs: NeedIdRefsConfigType
    multiline_needs: MultilineNeedsConfigType
    doxygen_needs: DoxygenNeedsConfigType
    oneline_comment_style: OneLineCommentStyleType
    preprocessor: dict[str, object]


class SourceAnalyseConfigType(TypedDict, total=False):
    """Define typing for its API configuration."""

    src_files: list[Path]
    src_dir: Path
    comment_type: CommentType
    get_need_id_refs: bool
    get_oneline_needs: bool
    get_multiline_needs: bool
    get_doxygen_needs: bool
    git_root: Path | None
    need_id_refs_config: NeedIdRefsConfig
    multiline_needs_config: MultilineNeedsConfig
    doxygen_needs_config: DoxygenNeedsConfig
    oneline_comment_style: OneLineCommentStyle
    preprocessor: PreprocessorConfig | None


class ProjectsAnalyseConfigType(TypedDict, total=False):
    projects_config: dict[str, SourceAnalyseConfigType]


@dataclass
class SourceAnalyseConfig:
    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    src_files: list[Path] = field(
        default_factory=list,
        metadata={"schema": {"type": "array", "items": {"type": "string"}}},
    )
    """A list of source files to be  processed."""
    src_dir: Path = field(
        default_factory=lambda: Path("./"), metadata={"schema": {"type": "string"}}
    )

    comment_type: CommentType = field(
        default=CommentType.cpp, metadata={"schema": {"type": "string"}}
    )
    """The type of comment to be processed."""

    get_need_id_refs: bool = field(
        default=True, metadata={"schema": {"type": "boolean"}}
    )
    """Whether to extract need id references from comments"""

    get_oneline_needs: bool = field(
        default=False, metadata={"schema": {"type": "boolean"}}
    )
    """Whether to extract oneline needs from comments. Read from a configuration file
    (:func:`generate_project_configs`), it is ``True`` unless the file sets it."""

    get_multiline_needs: bool = field(
        default=False, metadata={"schema": {"type": "boolean"}}
    )
    """Whether to extract multi-line needs (``@need`` … ``@endneed``) from comments"""

    get_doxygen_needs: bool = field(
        default=False, metadata={"schema": {"type": "boolean"}}
    )
    """Whether to make needs from Doxygen comments, as ``doxygen_needs_config`` says."""

    git_root: Path | None = field(
        default=None, metadata={"schema": {"type": ["string", "null"]}}
    )
    """Explicit path to the Git repository root. If not set, it will be auto-detected
    by traversing parent directories. Useful for Bazel builds or deeply nested configs."""

    need_id_refs_config: NeedIdRefsConfig = field(default_factory=NeedIdRefsConfig)
    """Configuration for extracting need id references from comments."""

    multiline_needs_config: MultilineNeedsConfig = field(
        default_factory=MultilineNeedsConfig
    )
    """Configuration for extracting multi-line needs from comments."""

    doxygen_needs_config: DoxygenNeedsConfig = field(default_factory=DoxygenNeedsConfig)
    """Configuration of the needs made from Doxygen comments (``[analyse.doxygen_needs]``),
    checked while ``get_doxygen_needs`` is on."""

    oneline_comment_style: OneLineCommentStyle = field(
        default_factory=OneLineCommentStyle
    )
    """Configuration for extracting oneline needs from comments."""

    preprocessor: PreprocessorConfig | None = field(default=None)
    """Opt-in libclang preprocessor engine. None => tree-sitter (default).

    No flat ``metadata["schema"]`` here: this is a nested dataclass, like the
    sibling ``need_id_refs_config`` / ``multiline_needs_config`` /
    ``oneline_comment_style`` fields. ``check_schema`` only validates fields that
    declare a flat schema; giving this field one made it validate the constructed
    ``PreprocessorConfig`` instance against JSON type ``object`` and fail at
    ``config-inited``. Its structure is enforced by ``convert_analyse_config``.
    """

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        _field = next(_field for _field in fields(cls) if _field.name is name)
        if _field.metadata and "schema" in _field.metadata:
            return cast(dict[str, Any], _field.metadata["schema"])
        return None

    def check_schema(self) -> list[str]:
        errors = []
        for _field_name in self.field_names():
            schema = self.get_schema(_field_name)
            if not schema:
                continue
            value = getattr(self, _field_name)
            if isinstance(value, Path):  # adapt to json schema restriction
                value = str(value)
            if _field_name == "src_files" and isinstance(
                value, list
            ):  # adapt to json schema restriction
                value: list[str] = [
                    str(src_file) for src_file in value
                ]  # only for value adaptation
            try:
                validate(instance=value, schema=schema)
            except ValidationError as e:
                errors.append(
                    f"Schema validation error in field '{_field_name}': {e.message}"
                )
        return errors

    def check_markers_mutually_exclusive(self) -> list[str]:
        errors = set()
        markers = set()
        markers.add(self.oneline_comment_style.start_sequence)
        markers.add(self.oneline_comment_style.end_sequence)
        # equality only: the default one-line start ``@`` is a PREFIX of ``@need``, and
        # what keeps the two apart is that a block's lines are hidden from the one-line
        # parser, not this check. The two words are checked only when the feature is
        # on: off, they are no markers of the project.
        multiline_markers = (
            (
                self.multiline_needs_config.start_sequence,
                self.multiline_needs_config.end_sequence,
            )
            if self.get_multiline_needs
            else ()
        )
        for marker in multiline_markers:
            if marker in markers:
                errors.add(f"Marker {marker} is defined multiple times")
            else:
                markers.add(marker)

        # a reference marker listed twice is an error too, in whichever form (a string,
        # a table, or one of each): one text cannot name two fields
        for marker in self.need_id_refs_config.markers:
            if not isinstance(marker, str):
                continue  # reported by the schema check
            if marker in markers:
                errors.add(f"Marker {marker} is defined multiple times")
            else:
                markers.add(marker)
        return list(errors)

    def check_fields_configuration(self, *, doxygen: bool = True) -> list[str]:
        """The configuration's errors, each extractor's under its heading.

        :param doxygen: Whether the ``[analyse.doxygen_needs]`` table's are among them
            (:meth:`DoxygenNeedsConfig.findings`). A Sphinx build reports those apart,
            as warnings that refuse only the project (:func:`doxygen_config_findings`).
        """
        errors: deque[str] = deque()
        if self.get_need_id_refs:
            need_id_refs_errors = self.need_id_refs_config.check_schema()
            if need_id_refs_errors:
                errors.appendleft("NeedIdRefs configuration errors:")
                errors.extend(need_id_refs_errors)
        if self.get_oneline_needs:
            oneline_needs_errors = (
                self.oneline_comment_style.check_fields_configuration()
            )
            if oneline_needs_errors:
                errors.appendleft("OneLineCommentStyle configuration errors:")
                errors.extend(oneline_needs_errors)
        if self.get_multiline_needs:
            multiline_errors = self.multiline_needs_config.check_fields_configuration()
            if multiline_errors:
                errors.appendleft("MultilineNeeds configuration errors:")
                errors.extend(multiline_errors)
        if doxygen:
            doxygen_errors = [
                finding.message
                for finding in self.doxygen_needs_config.findings(
                    on=bool(self.get_doxygen_needs)
                )
            ]
            if doxygen_errors:
                errors.appendleft("DoxygenNeeds configuration errors:")
                errors.extend(doxygen_errors)
        analyse_errors = self.check_markers_mutually_exclusive() + self.check_schema()
        if analyse_errors:
            errors.appendleft("analyse configuration errors:")
            errors.extend(analyse_errors)
        return list(errors)


# Shared ubCode project file, which other useblocks tools (sphinx-needs,
# ubCode checker, ...) read as well, so all tools see the same projects.
DEFAULT_CONFIG_TOML: str = "ubproject.toml"

DEFAULT_REF_URL_FIELD: str = "code_url"
"""The need field ``@need-ids:`` references are attached to, unless a project's
``ref_url_field`` names another (``""`` disables the attach), or a marker table names
the field of its own references."""

#: The table of the TOML file that both readers, the Sphinx extension and the CLI,
#: take their configuration from.
CODELINKS_TABLE: str = "codelinks"


def load_codelinks_table(path: Path) -> dict[str, object] | None:
    """Parse *path* and return its ``[codelinks]`` table, through ub-project.

    The values are returned RAW: relative paths are anchored where they are used
    (the Sphinx extension anchors at ``confdir / Path(config_from_toml).parent``,
    unresolved), never here.

    :param path: The TOML file.
    :return: The table, or ``None`` when the file has no ``codelinks`` key.
    :raises ub_project.ProjectConfigError: If the file cannot be read, is not UTF-8
        or not valid TOML, or if ``codelinks`` is not a table.
    :raises RecursionError: For a pathologically nested file, which ``load_toml``
        does not wrap -- why both callers also catch ``Exception``.
    """
    return select_table(load_toml(path), CODELINKS_TABLE, source=path)


class CodeLinksProjectConfigType(TypedDict, total=False):
    """TypedDict defining the configuration structure for individual SrcTrace projects.

    Contains both user-provided configuration:
    - source_discover
    - remote_url_pattern
    - ref_url_field
    - analyse
    and runtime-generated configuration objects
    - source_discover_config
    - analyse_config
    """

    source_discover: SourceDiscoverSectionConfigType
    remote_url_pattern: str
    ref_url_field: str
    analyse: AnalyseSectionConfigType
    source_discover_config: SourceDiscoverConfig
    analyse_config: SourceAnalyseConfig


class CodeLinksConfigType(TypedDict):
    config_from_toml: str | None
    set_local_url: bool
    local_url_field: str
    set_remote_url: bool
    remote_url_field: str
    outdir: Path
    projects: dict[str, CodeLinksProjectConfigType]
    debug_measurement: bool
    debug_filters: bool


@dataclass
class CodeLinksConfig:
    @classmethod
    def from_sphinx(cls, sphinx_config: _SphinxConfig) -> "CodeLinksConfig":
        obj = cls()
        src_trace_projects = getattr(sphinx_config, "src_trace_projects", None)
        if isinstance(src_trace_projects, dict):
            generate_project_configs(src_trace_projects)
        super().__setattr__(obj, "_sphinx_config", sphinx_config)
        return obj

    def __getattribute__(self, name: str) -> Any:
        if name.startswith("__") or name == "_sphinx_config":
            return super().__getattribute__(name)
        sphinx_config = (
            object.__getattribute__(self, "_sphinx_config")
            if "_sphinx_config" in self.__dict__
            else None
        )
        if sphinx_config:
            return getattr(
                super().__getattribute__("_sphinx_config"), f"src_trace_{name}"
            )

        return object.__getattribute__(self, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_sphinx_config" and "src_trace_projects" in value:
            src_trace_projects: dict[str, CodeLinksProjectConfigType] = value[
                "src_trace_projects"
            ]
            generate_project_configs(src_trace_projects)

        if name.startswith("__") or name == "_sphinx_config":
            return super().__setattr__(name, value)

        sphinx_config = (
            object.__getattribute__(self, "_sphinx_config")
            if "_sphinx_config" in self.__dict__
            else None
        )

        if sphinx_config:
            setattr(
                super().__getattribute__("_sphinx_config"), f"src_trace_{name}", value
            )

        if name == "outdir" and isinstance(value, str):
            # Ensure outdir is a Path object
            value = Path(value)
        return object.__setattr__(self, name, value)

    @classmethod
    def add_config_values(cls, app: Sphinx) -> None:
        """Add all config values to Sphinx application"""
        for item in fields(cls):
            if item.default_factory is not MISSING:
                default = item.default_factory()
            elif item.default is not MISSING:
                default = item.default
            else:
                raise Exception(f"Field {item.name} has no default value or factory")

            name = item.name
            app.add_config_value(
                f"src_trace_{name}",
                default,
                item.metadata["rebuild"],
                types=item.metadata["types"],
            )

    @classmethod
    def field_names(cls) -> set[str]:
        return {item.name for item in fields(cls)}

    @classmethod
    def get_schema(cls, name: str) -> dict[str, Any] | None:
        """Get the schema for a config item."""
        _field = next(field for field in fields(cls) if field.name is name)
        if _field.metadata and "schema" in _field.metadata:
            return _field.metadata["schema"]
        return None

    config_from_toml: str | None = field(
        default=DEFAULT_CONFIG_TOML,
        metadata={
            "rebuild": "env",
            "types": (str, type(None)),
            "schema": {
                "type": ["string", "null"],
                "examples": [DEFAULT_CONFIG_TOML, None],
            },
        },
    )
    """Path to a TOML file to load configuration from.

    Defaults to ``ubproject.toml`` next to :file:`conf.py`. The default is the
    value ``ubproject.toml`` exactly -- left unset, or written in conf.py as that
    string: missing, or without a ``[codelinks]`` table, it is silently ignored.
    Any other value, ``./ubproject.toml`` included, is an explicit file and warns
    in both cases. A file that exists but cannot be read or parsed warns
    (``codelinks.config``) either way, as any configured file did at 1.4.0.
    """

    set_local_url: bool = field(
        default=False,
        metadata={
            "rebuild": "env",
            "types": (bool,),
            "schema": {
                "type": "boolean",
            },
        },
    )
    """Set the file URL in the extracted need."""

    local_url_field: str = field(
        default="local-url",
        metadata={
            "rebuild": "env",
            "types": (str,),
            "schema": {
                "type": "string",
            },
        },
    )
    """The field name for the file URL in the extracted need."""

    set_remote_url: bool = field(
        default=False,
        metadata={
            "rebuild": "env",
            "types": (bool,),
            "schema": {
                "type": "boolean",
            },
        },
    )
    remote_url_field: str = field(
        default="remote-url",
        metadata={
            "rebuild": "env",
            "types": (str,),
            "schema": {
                "type": "string",
            },
        },
    )
    """The field name for the remote URL in the extracted need."""

    outdir: Path = field(
        default=Path("output"),
        metadata={"rebuild": "env", "types": (str), "schema": {"type": "string"}},
    )
    """The directory where  the generated artifacts and their caches will be stored."""

    projects: dict[str, CodeLinksProjectConfigType] = field(
        default_factory=dict,
        metadata={
            "rebuild": "env",
            "types": (),
            "schema": {
                "type": "object",
                "additionalProperties": {
                    "type": "object",
                    "properties": {
                        "source_discover": {},
                        "analyse": {},
                        "remote_url_pattern": {},
                        "ref_url_field": {},
                        "source_discover_config": {},
                        "analyse_config": {},
                    },
                    "additionalProperties": False,
                },
            },
        },
    )
    """The configuration for the source tracing projects."""

    debug_measurement: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, log runtime information for various functions."""
    debug_filters: bool = field(
        default=False, metadata={"rebuild": "html", "types": (bool,)}
    )
    """If True, log filter processing runtime information."""


def check_schema(config: CodeLinksConfig) -> list[str]:
    """Check only first layer's of schema, so that the nested dict is not validated here."""
    errors = []
    for _field_name in CodeLinksConfig.field_names():
        schema = CodeLinksConfig.get_schema(_field_name)
        if not schema:
            continue
        value = getattr(config, _field_name)
        if isinstance(value, Path):  # adapt to json schema restriction
            value = str(value)
        try:
            validate(instance=value, schema=schema)
        except ValidationError as e:
            errors.append(
                f"Schema validation error in filed '{_field_name}': {e.message}"
            )
    return errors


def check_project_configuration(
    config: CodeLinksConfig, link_types: Collection[str] = ()
) -> list[str]:
    """Check nested project configurations.

    :param config: The configuration.
    :param link_types: The declared need link types, which no reference field may name
        (:func:`declared_link_types`; empty where no Sphinx-Needs configuration exists).
    """
    errors = []

    for project_name, project_config in config.projects.items():
        project_errors: list[str] = []

        # validate source_discover config
        src_discover_config: SourceDiscoverConfig | None = project_config.get(
            "source_discover_config"
        )
        src_discover_errors = []
        if src_discover_config:
            src_discover_errors.extend(src_discover_config.check_schema())

        # validate analyse config
        analyse_config: SourceAnalyseConfig | None = project_config.get(
            "analyse_config"
        )
        analyse_errors = []
        if analyse_config:
            # the Doxygen table's findings refuse the project alone, as warnings
            # (``doxygen_config_findings``), not the build
            analyse_errors = analyse_config.check_fields_configuration(doxygen=False)

        # validate src-trace config
        if config.set_remote_url and "remote_url_pattern" not in project_config:
            project_errors.append(
                "remote_url_pattern must be given, as set_remote_url is enabled"
            )

        if "remote_url_pattern" in project_config and not isinstance(
            project_config["remote_url_pattern"], str
        ):
            project_errors.append("remote_url_pattern must be a string")

        ref_url_field = project_config.get("ref_url_field", DEFAULT_REF_URL_FIELD)
        if not isinstance(ref_url_field, str):
            project_errors.append("ref_url_field must be a string")
        # a field is checked where it can be written: URLs on, and ``ref_url_field``
        # while a plain-string marker exists, or a marker table's non-empty field
        if config.set_local_url or config.set_remote_url:
            refs_config = (
                analyse_config.need_id_refs_config
                if analyse_config
                else NeedIdRefsConfig()
            )
            has_plain_marker = any(
                isinstance(marker, str) and marker not in refs_config.fields
                for marker in refs_config.markers
            )
            if (
                has_plain_marker
                and isinstance(ref_url_field, str)
                and (
                    problem := reference_field_problem(
                        ref_url_field, config, link_types
                    )
                )
            ):
                project_errors.append(f"ref_url_field {ref_url_field!r} {problem}")
            for marker, field_name in refs_config.fields.items():
                if problem := reference_field_problem(field_name, config, link_types):
                    project_errors.append(
                        f"need_id_refs marker {marker!r}: field {field_name!r} {problem}"
                    )

        if analyse_errors or src_discover_errors or project_errors:
            errors.append(f"Project '{project_name}' has the following errors:")
            errors.extend(analyse_errors)
            errors.extend(src_discover_errors)
            errors.extend(project_errors)

    return errors


def config_base_dir(confdir: str | Path, config: CodeLinksConfig) -> Path:
    """The directory a project's relative paths are anchored at.

    The configuration file's directory when ``src_trace_config_from_toml`` names one
    (itself anchored at ``confdir``), else ``confdir``: ``src_dir``, ``git_root`` and
    the preprocessor paths all resolve against it.
    """
    base = Path(confdir)
    if config.config_from_toml:
        base = anchor(Path(config.config_from_toml).parent, base)
    return base


def locate_src_dir(
    confdir: str | Path,
    config: CodeLinksConfig,
    discover_config: SourceDiscoverConfig,
) -> Path:
    """A project's source directory, anchored (see :func:`config_base_dir`) and resolved."""
    return anchor(discover_config.src_dir, config_base_dir(confdir, config)).resolve()


def git_root_problem(git_root: Path, src_dir: Path) -> str | None:
    """Why a configured ``git_root`` cannot be a project's git root, or ``None``.

    Every source path is relative to the git root, so it must be ``src_dir`` or a
    directory above it (#2062). Both paths anchored and resolved by the caller: the
    Sphinx extension (``project_analysis.configured_git_root``) and ``codelinks
    analyse`` alike, each treating a value with a problem as unset.
    """
    try:
        if not git_root.exists():
            return f"git_root {git_root.as_posix()} does not exist"
        if not git_root.is_dir():
            return f"git_root {git_root.as_posix()} is not a directory"
    except OSError:
        return f"git_root {git_root.as_posix()} cannot be read"
    if not src_dir.is_relative_to(git_root):
        return (
            f"git_root {git_root.as_posix()} does not contain src_dir "
            f"{src_dir.as_posix()}"
        )
    return None


def git_root_warning(project: str, problem: str) -> str:
    """The one warning text for a project's ignored ``git_root`` (``codelinks.git_root``)."""
    return (
        f"project {project!r}: {problem}; it is ignored, and the repository root is "
        "detected from src_dir instead"
    )


def remote_url_pattern_warnings(config: CodeLinksConfig) -> list[str]:
    """Why a project's remote URL pattern will not render as one link, if it will not.

    The ``remote-url`` value is the pattern filled in, and Sphinx-Needs splits every
    string-linked value on ``,`` and ``;`` before turning the parts into links. A
    pattern containing either -- gitweb's ``?p=repo.git;a=blob;f={path}`` is the
    classic -- therefore renders as several links, none of them right.
    """
    if not config.set_remote_url or not isinstance(config.projects, dict):
        return []
    warnings = []
    for name, project_config in config.projects.items():
        if not isinstance(project_config, dict):
            continue
        pattern = project_config.get("remote_url_pattern")
        if isinstance(pattern, str) and ("," in pattern or ";" in pattern):
            warnings.append(
                f"Project {name!r}: remote_url_pattern {pattern!r} contains ',' or "
                "';'. Sphinx-Needs splits string-linked values on ',' and ';', so this "
                "pattern's links will not render as one link."
            )
    return warnings


def _url_fields(config: CodeLinksConfig) -> set[str]:
    """The names of the URL fields the extension registers (when switched on)."""
    names: set[str] = set()
    if config.set_local_url:
        names.add(config.local_url_field)
    if config.set_remote_url:
        names.add(config.remote_url_field)
    return names


CORE_LINK_TYPES: frozenset[str] = frozenset({"links", "parent_needs"})
"""The link types every Sphinx-Needs project has."""


def declared_link_types(sphinx_config: _SphinxConfig) -> frozenset[str]:
    """The need link types a Sphinx configuration declares.

    The core ones, ``needs_links``' keys and ``needs_extra_links``' ``option`` names:
    the link types Sphinx-Needs itself checks a field name against. Read from the
    configuration values, so it is complete once ``needs_from_toml`` has been loaded
    (early in ``config-inited``).
    """
    names = set(CORE_LINK_TYPES)
    links = getattr(sphinx_config, "needs_links", None)
    if isinstance(links, dict):
        names.update(name for name in links if isinstance(name, str))
    extra_links = getattr(sphinx_config, "needs_extra_links", None)
    if isinstance(extra_links, list | tuple):
        names.update(
            link["option"]
            for link in extra_links
            if isinstance(link, dict) and isinstance(link.get("option"), str)
        )
    return frozenset(names)


def reference_field_problem(
    field_name: str, config: CodeLinksConfig, link_types: Collection[str] = ()
) -> str | None:
    """Why a field cannot hold reference URLs, or ``None``.

    The one check of every field references are attached to, ``ref_url_field`` and a
    marker table's ``field`` alike. ``""`` (attach nowhere) has no problem.

    :param field_name: The field.
    :param config: The configuration, for the URL fields.
    :param link_types: The declared need link types (:func:`declared_link_types`).
    :return: The rest of a sentence naming the field, or ``None``.
    """
    if not field_name:
        return None
    if field_name in _url_fields(config):
        return "must differ from local_url_field and remote_url_field"
    if field_name in link_types:
        return "names a need link type, which cannot hold URLs"
    if is_back_link_name(field_name, link_types):
        return "names the back links of a need link type, which cannot hold URLs"
    return None


def declared_field_entries(sphinx_config: _SphinxConfig) -> dict[str, str | None]:
    """Each field name a user declares in ``needs_fields`` (a key) or
    ``needs_extra_options`` (a name, or a table's ``name``), mapped to its schema
    ``type`` when the declaration gives one as text, else ``None``; a later declaration
    of a name replaces an earlier one, ``needs_fields`` read last. Read from the
    configuration values, so complete once ``needs_from_toml`` has been loaded."""
    declared: dict[str, str | None] = {}
    extra_options = getattr(sphinx_config, "needs_extra_options", None)
    if isinstance(extra_options, list | tuple):
        for option in extra_options:
            if isinstance(option, str):
                declared[option] = None
            elif isinstance(option, dict) and isinstance(option.get("name"), str):
                declared[option["name"]] = _schema_type(option.get("schema"))
    needs_fields = getattr(sphinx_config, "needs_fields", None)
    if isinstance(needs_fields, dict):
        for name, params in needs_fields.items():
            declared[str(name)] = _schema_type(
                params.get("schema") if isinstance(params, dict) else None
            )
    return declared


def _schema_type(schema: object) -> str | None:
    """A field schema's ``type``, when it is text."""
    if isinstance(schema, dict) and isinstance(schema.get("type"), str):
        return schema["type"]
    return None


def declared_need_fields(sphinx_config: _SphinxConfig) -> dict[str, str | None]:
    """The need fields a Sphinx configuration declares, each mapped to its schema type
    (:func:`declared_field_entries`), but a name that is a link type or a link type's
    back links (:func:`declared_link_types`): Sphinx-Needs makes no field of it. What a
    ``fields`` table of ``[analyse.doxygen_needs]`` may set beside ``status`` and
    ``tags`` (:func:`usable_field`)."""
    link_types = declared_link_types(sphinx_config)
    return {
        name: schema_type
        for name, schema_type in declared_field_entries(sphinx_config).items()
        if name not in link_types and not is_back_link_name(name, link_types)
    }


def is_back_link_name(field_name: str, link_types: Collection[str]) -> bool:
    """Whether ``field_name`` is the back links of one of ``link_types``
    (``<link type>_back``, as Sphinx-Needs names them), core or declared."""
    return field_name.endswith("_back") and field_name[: -len("_back")] in link_types


def need_id_refs_marker_fields(
    config: CodeLinksConfig, project_config: CodeLinksProjectConfigType
) -> dict[str, str]:
    """Each marker of a project whose references are attached, mapped to its field.

    The gate: URLs are on (local or remote) and references are extracted. A marker
    given as a table takes its own ``field``; a marker string takes the project's
    ``ref_url_field``. A marker whose field is ``""``, not a string, or one of the URL
    fields attaches nothing and is left out -- the last two are configuration errors
    reported by :func:`check_project_configuration`, as is a field naming a link type.
    An empty mapping: the project attaches no reference, as a project the findings of
    its ``[analyse.doxygen_needs]`` table refuse (:func:`doxygen_needs_refused`) does.
    """
    if not (config.set_remote_url or config.set_local_url):
        return {}
    analyse_config = project_config.get("analyse_config")
    if analyse_config is None or not analyse_config.get_need_id_refs:
        return {}
    if doxygen_needs_refused(project_config):
        return {}  # a refused project traces nothing
    refs_config = analyse_config.need_id_refs_config
    ref_url_field = project_config.get("ref_url_field", DEFAULT_REF_URL_FIELD)
    url_fields = _url_fields(config)
    marker_fields: dict[str, str] = {}
    for marker in refs_config.markers:
        if not isinstance(marker, str):
            continue
        field_name = refs_config.fields.get(marker, ref_url_field)
        if isinstance(field_name, str) and field_name and field_name not in url_fields:
            marker_fields[marker] = field_name
    return marker_fields


def need_id_refs_fields(config: CodeLinksConfig) -> dict[str, dict[str, str]]:
    """Each project whose references are attached, mapped to its markers' fields
    (:func:`need_id_refs_marker_fields`)."""
    projects = config.projects
    if not isinstance(projects, dict):
        return {}
    fields_by_project: dict[str, dict[str, str]] = {}
    for name, project_config in projects.items():
        if not isinstance(project_config, dict):
            continue
        marker_fields = need_id_refs_marker_fields(config, project_config)
        if marker_fields:
            fields_by_project[name] = marker_fields
    return fields_by_project


def need_id_refs_field_names(config: CodeLinksConfig) -> set[str]:
    """Every field some project attaches references to: the fields to register."""
    return {
        field_name
        for marker_fields in need_id_refs_fields(config).values()
        for field_name in marker_fields.values()
    }


def check_configuration(
    config: CodeLinksConfig, link_types: Collection[str] = ()
) -> list[str]:
    errors = []
    errors.extend(check_schema(config))
    errors.extend(check_project_configuration(config, link_types))
    return errors


def convert_src_discovery_config(
    config_dict: SourceDiscoverSectionConfigType | None,
) -> SourceDiscoverConfig:
    if config_dict:
        src_discover_dict = {
            key: (Path(value) if key == "src_dir" and isinstance(value, str) else value)
            for key, value in config_dict.items()
        }
        src_discover_config = SourceDiscoverConfig(**src_discover_dict)  # ty: ignore[invalid-argument-type]
    else:
        src_discover_config = SourceDiscoverConfig()

    return src_discover_config


def _validate_preprocessor_dict(preproc: dict[str, object]) -> None:
    """Validate the schema-less ``[preprocessor]`` TOML section.

    The section has no ``TypedDict``, so a mistyped scalar would otherwise be
    coerced into garbage instead of reported: e.g. ``defines = "X"`` (a bare
    string) becomes ``list("X") == ["X"]`` — or worse, ``defines = "cpp17"``
    becomes ``["c", "p", "p", "1", "7"]`` → five bogus ``-D`` flags. Fail loud.

    :param preproc: the raw ``[preprocessor]`` mapping from TOML.
    :raises TypeError: if a key has the wrong type.
    """
    for key in ("defines", "includes"):
        value = preproc.get(key)
        if value is not None and (
            not isinstance(value, list) or not all(isinstance(x, str) for x in value)
        ):
            raise TypeError(
                f"[preprocessor] {key} must be a list of strings, "
                f"got {type(value).__name__}: {value!r}"
            )
    for key in ("compile_commands", "std", "resource_dir", "target"):
        value = preproc.get(key)
        if value is not None and not isinstance(value, str):
            raise TypeError(
                f"[preprocessor] {key} must be a string, "
                f"got {type(value).__name__}: {value!r}"
            )


REMOVED_ANALYSE_KEYS: dict[str, str] = {
    "get_rst": "get_multiline_needs",
    "marked_rst": "[analyse.multiline_needs]",
}
"""``[analyse]`` keys of the removed marked-rst blocks -> what replaces each."""


def check_removed_analyse_keys(config_dict: AnalyseSectionConfigType) -> None:
    """Refuse the keys of the removed ``@rst`` blocks with one message naming the cure.

    Any other unknown key keeps failing as before, in the dataclass constructor. The one
    exception: ``get_rst = false`` alone asks for nothing the blocks did, and
    configuration scaffolds wrote it into ``ubproject.toml`` files ubCode reads too, so
    it passes here silently -- this runs on every configuration read -- and the build
    and the CLI warn once per project (:func:`get_rst_ignored_warning`).

    :raises TypeError: through the channel every other configuration error of the
        section takes (``typer.BadParameter`` in the CLI, the ``config-inited`` error of
        a Sphinx build).
    """
    found = [key for key in REMOVED_ANALYSE_KEYS if key in config_dict]
    if not found:
        return
    removed = " and ".join(
        f"'{key}'" if key == "get_rst" else f"'[analyse.{key}]'" for key in found
    )
    replacements = " and ".join(REMOVED_ANALYSE_KEYS[key] for key in found)
    if _tolerated_get_rst(config_dict):
        return
    raise TypeError(
        f"analyse: {removed} {'is' if len(found) == 1 else 'are'} no longer supported: "
        "the marked-rst blocks were replaced by multi-line needs (the @need and "
        f"@endneed markers); use {replacements} instead"
    )


GET_RST_IGNORED = (
    "analyse: 'get_rst' is no longer read: the marked-rst blocks were replaced by "
    "multi-line needs (the @need and @endneed markers); get_rst = false asks for "
    "nothing and can be removed"
)
"""The warning for a tolerated ``get_rst = false``."""


def _tolerated_get_rst(config_dict: Any) -> bool:
    """Whether an ``[analyse]`` section's only removed key is ``get_rst = false``."""
    return (
        isinstance(config_dict, dict)
        and config_dict.get("get_rst") is False
        and not any(
            key in config_dict for key in REMOVED_ANALYSE_KEYS if key != "get_rst"
        )
    )


def get_rst_ignored_warning(name: str, project_config: Any) -> str | None:
    """The warning for a project whose ``[analyse]`` section sets ``get_rst = false``
    (tolerated, and dropped, by :func:`check_removed_analyse_keys`), else ``None``.

    It names the project, as :func:`remote_url_pattern_warnings` does; the rest is
    :data:`GET_RST_IGNORED`. Called once per project where a configuration is loaded --
    a Sphinx build's ``config-inited``, the CLI before it analyses -- never per read
    of it.
    """
    if isinstance(project_config, dict) and _tolerated_get_rst(
        project_config.get("analyse")
    ):
        return f"Project {name!r}: {GET_RST_IGNORED}"
    return None


DOXYGEN_SWITCH_UNSET = (
    "analyse: the [analyse.doxygen_needs] table is not read while "
    "'get_doxygen_needs' is unset, so no Doxygen comment becomes a need; set "
    "get_doxygen_needs = true to read it (or false to keep it unread)"
)
"""The hint for an ``[analyse.doxygen_needs]`` table whose switch is unset."""


def doxygen_switch_unset_hint(name: str, project_config: Any) -> str | None:
    """The hint for a project whose ``[analyse]`` section holds a ``doxygen_needs``
    table but does not set ``get_doxygen_needs`` (an explicit ``false`` is no mistake),
    else ``None``.

    It names the project, as :func:`get_rst_ignored_warning` does; the rest is
    :data:`DOXYGEN_SWITCH_UNSET`. Called once per project where a configuration is
    loaded -- a Sphinx build's ``config-inited``, the CLI before it analyses.
    """
    if not isinstance(project_config, dict):
        return None
    section = project_config.get("analyse")
    if (
        isinstance(section, dict)
        and "doxygen_needs" in section
        and "get_doxygen_needs" not in section
    ):
        return f"Project {name!r}: {DOXYGEN_SWITCH_UNSET}"
    return None


def convert_analyse_config(
    config_dict: AnalyseSectionConfigType | None,
    src_discover: SourceDiscover | None = None,
) -> SourceAnalyseConfig:
    analyse_config_dict: SourceAnalyseConfigType = {}
    if config_dict:
        check_removed_analyse_keys(config_dict)
        for k, v in config_dict.items():
            if k not in {
                "oneline_comment_style",
                "need_id_refs",
                "multiline_needs",
                "doxygen_needs",
                "preprocessor",
                # tolerated (``check_removed_analyse_keys``) and ignored
                "get_rst",
            }:
                # Convert string paths to Path objects
                if k in {"src_dir", "git_root"} and isinstance(v, str):
                    analyse_config_dict[k] = Path(v)
                else:
                    # dynamical assignment
                    analyse_config_dict[k] = v  # ty: ignore[invalid-key]

        # Get oneline_comment_style configuration
        oneline_comment_style_dict: OneLineCommentStyleType | None = config_dict.get(
            "oneline_comment_style"
        )
        oneline_comment_style: OneLineCommentStyle = (
            convert_oneline_comment_style_config(oneline_comment_style_dict)
        )

        # Get need_id_refs configuration
        need_id_refs_config_dict: NeedIdRefsConfigType | None = config_dict.get(
            "need_id_refs"
        )
        need_id_refs_config = convert_need_id_refs_config(need_id_refs_config_dict)

        # Get multiline_needs configuration
        multiline_needs_config_dict: MultilineNeedsConfigType | None = config_dict.get(
            "multiline_needs"
        )
        multiline_needs_config = convert_multiline_needs_config(
            multiline_needs_config_dict
        )

        analyse_config_dict["need_id_refs_config"] = need_id_refs_config
        analyse_config_dict["multiline_needs_config"] = multiline_needs_config
        analyse_config_dict["doxygen_needs_config"] = convert_doxygen_needs_config(
            config_dict.get("doxygen_needs")
        )
        analyse_config_dict["oneline_comment_style"] = oneline_comment_style

        preprocessor_dict = config_dict.get("preprocessor")
        if preprocessor_dict is not None:
            # The preprocessor section has no TypedDict; its values are dynamic
            # TOML (typed ``object``), so validate the shapes up front -- a mistyped
            # scalar would otherwise coerce into garbage flags.
            _validate_preprocessor_dict(preprocessor_dict)
            analyse_config_dict["preprocessor"] = PreprocessorConfig(
                compile_commands=(
                    Path(str(preprocessor_dict["compile_commands"]))
                    if preprocessor_dict.get("compile_commands")
                    else None
                ),
                defines=list(preprocessor_dict.get("defines", [])),  # ty: ignore[invalid-argument-type]
                includes=[Path(str(p)) for p in preprocessor_dict.get("includes", [])],  # ty: ignore[not-iterable]
                std=str(preprocessor_dict.get("std", DEFAULT_CPP_STD)),
                resource_dir=(
                    Path(str(preprocessor_dict["resource_dir"]))
                    if preprocessor_dict.get("resource_dir")
                    else None
                ),
                target=str(preprocessor_dict.get("target") or "").strip() or None,
            )

    if src_discover:
        analyse_config_dict["src_files"] = src_discover.source_paths
        analyse_config_dict["src_dir"] = src_discover.src_discover_config.src_dir
        try:
            analyse_config_dict["comment_type"] = CommentType(
                src_discover.src_discover_config.comment_type
            )
        except ValueError:
            # If invalid comment_type, keep the string value
            # Validation will catch this error later
            comment_type_str: str = src_discover.src_discover_config.comment_type
            analyse_config_dict["comment_type"] = comment_type_str  # ty: ignore[invalid-assignment]

    return SourceAnalyseConfig(**analyse_config_dict)


def convert_oneline_comment_style_config(
    config_dict: OneLineCommentStyleType | None,
) -> OneLineCommentStyle:
    if config_dict is None:
        oneline_comment_style = OneLineCommentStyle()
    else:
        try:
            oneline_comment_style = OneLineCommentStyle(**config_dict)
        except TypeError as e:
            raise TypeError(f"Invalid oneline comment style configuration: {e}") from e
    return oneline_comment_style


def convert_need_id_refs_config(
    config_dict: NeedIdRefsConfigType | None,
) -> NeedIdRefsConfig:
    if not config_dict:
        need_id_refs_config = NeedIdRefsConfig()
    else:
        try:
            # a marker table is resolved to its text by ``__post_init__``
            need_id_refs_config = NeedIdRefsConfig(**config_dict)  # ty: ignore[invalid-argument-type]
        except TypeError as e:
            raise TypeError(f"Invalid need_id_refs configuration: {e}") from e
    return need_id_refs_config


def convert_multiline_needs_config(
    config_dict: MultilineNeedsConfigType | None,
) -> MultilineNeedsConfig:
    if not config_dict:
        return MultilineNeedsConfig()
    try:
        return MultilineNeedsConfig(**config_dict)
    except TypeError as e:
        raise TypeError(f"Invalid multiline_needs configuration: {e}") from e


def _unknown_key(where: str, key: str, keys: list[str]) -> DoxygenConfigFinding:
    """The finding of a key the table at ``where`` does not know, naming the closest of
    its ``keys`` when one is close, then every one of them."""
    close = difflib.get_close_matches(key, keys, n=1)
    hint = f"; did you mean `{close[0]}`?" if close else "."
    listed = ", ".join(f"`{name}`" for name in keys)
    return DoxygenConfigFinding(
        f"{where}.{key}", f"`{where}` has no key `{key}`{hint} Its keys are {listed}"
    )


def _read_table(
    cls: type[_T], where: str, value: object, findings: list[DoxygenConfigFinding]
) -> _T | None:
    """The dataclass ``cls`` built from the table ``value`` at ``where``, or ``None``
    when ``value`` is no table or lacks a required key; a key the table does not know
    is left out. Each mistake is added to ``findings``."""
    if not isinstance(value, dict):
        findings.append(DoxygenConfigFinding(where, f"`{where}` must be a table"))
        return None
    keys = [item.name for item in fields(cls) if item.name != "structure_findings"]  # ty: ignore[invalid-argument-type]
    known: dict[str, Any] = {}
    for key, item in value.items():
        if key in keys:
            known[key] = item
        else:
            findings.append(_unknown_key(where, str(key), keys))
    missing = [
        item.name
        for item in fields(cls)  # ty: ignore[invalid-argument-type]
        if item.default is MISSING
        and item.default_factory is MISSING
        and item.name not in known
    ]
    findings.extend(
        DoxygenConfigFinding(f"{where}.{name}", f"`{where}.{name}` is required")
        for name in missing
    )
    return None if missing else cls(**known)


def _read_list(
    where: str, value: object, findings: list[DoxygenConfigFinding]
) -> list[Any]:
    """``value``, the list at ``where``; an empty one, with a finding, when it is no
    list."""
    if isinstance(value, list):
        return value
    findings.append(DoxygenConfigFinding(where, f"`{where}` must be a list"))
    return []


def _read_trace_commands(
    value: object, findings: list[DoxygenConfigFinding]
) -> list[DoxygenTraceCommand]:
    """The trace commands of ``trace_commands``: a name, whose link type is the name,
    or a ``{ command, link }`` table; an entry of neither shape is left out, with a
    finding."""
    where = f"{_DOXYGEN_TABLE}.trace_commands"
    commands = []
    for index, entry in enumerate(_read_list(where, value, findings)):
        at = f"{where}[{index}]"
        if isinstance(entry, str):
            commands.append(DoxygenTraceCommand(command=entry, link=entry))
        elif isinstance(entry, dict):
            command = _read_table(DoxygenTraceCommand, at, entry, findings)
            if command is not None:
                commands.append(command)
        else:
            findings.append(
                DoxygenConfigFinding(
                    at,
                    f"`{at}` must be a command name, or a `{{ command, link }}` table",
                )
            )
    return commands


def convert_doxygen_needs_config(
    config_dict: DoxygenNeedsConfigType | None,
) -> DoxygenNeedsConfig:
    """The ``[analyse.doxygen_needs]`` table as a :class:`DoxygenNeedsConfig`.

    The structure is read here, whether or not ``get_doxygen_needs`` is on, as every
    other table's keys are: a key the table or a nested table does not know, a required
    key missing, or a nested table or list of another shape is a finding of the table
    (:attr:`DoxygenNeedsConfig.structure_findings`, each at its key path), and the key
    it concerns is left out. Nothing is raised: the findings refuse the project where
    they are reported (:meth:`DoxygenNeedsConfig.findings`). The values are checked by
    :meth:`DoxygenNeedsConfig.check_fields_configuration`.
    """
    if config_dict is None:
        return DoxygenNeedsConfig()
    table = _DOXYGEN_TABLE
    findings: list[DoxygenConfigFinding] = []
    if not isinstance(config_dict, dict):
        findings.append(DoxygenConfigFinding(table, f"`{table}` must be a table"))
        return DoxygenNeedsConfig(structure_findings=tuple(findings))
    keys = [
        item.name
        for item in fields(DoxygenNeedsConfig)
        if item.name != "structure_findings"
    ]
    known: dict[str, Any] = {}
    for key, value in config_dict.items():
        if key not in keys:
            findings.append(_unknown_key(table, str(key), keys))
        elif key == "trace_commands":
            known[key] = _read_trace_commands(value, findings)
        elif key == "rules":
            rules = (
                _read_table(DoxygenRule, f"{table}.rules[{index}]", entry, findings)
                for index, entry in enumerate(
                    _read_list(f"{table}.rules", value, findings)
                )
            )
            known[key] = [rule for rule in rules if rule is not None]
        elif key == "groups":
            known[key] = _read_table(
                DoxygenGroupsConfig, f"{table}.groups", value, findings
            )
        elif key == "implementation":
            known[key] = _read_table(
                DoxygenImplementationConfig, f"{table}.implementation", value, findings
            )
        else:
            known[key] = value
    return DoxygenNeedsConfig(**known, structure_findings=tuple(findings))


def _analyse_config(project_config: object) -> SourceAnalyseConfig | None:
    if not isinstance(project_config, dict):
        return None
    analyse_config = project_config.get("analyse_config")
    return analyse_config if isinstance(analyse_config, SourceAnalyseConfig) else None


def doxygen_config_findings(name: str, project_config: object) -> list[str]:
    """The findings of a project's ``[analyse.doxygen_needs]`` table
    (:meth:`DoxygenNeedsConfig.findings`), each as
    ``codelinks.projects.<name>.analyse.<path>: <message>``: the warnings a Sphinx build
    gives (``codelinks.config``) for a project it then does not trace.

    :param name: The project's name.
    :param project_config: The project's configuration, its ``analyse_config`` built.
    """
    analyse_config = _analyse_config(project_config)
    if analyse_config is None:
        return []
    return [
        f"codelinks.projects.{name}.analyse.{finding.path}: {finding.message}"
        for finding in analyse_config.doxygen_needs_config.findings(
            on=bool(analyse_config.get_doxygen_needs)
        )
    ]


def doxygen_needs_refused(project_config: object) -> bool:
    """Whether the findings of a project's ``[analyse.doxygen_needs]`` table refuse it:
    a Sphinx build then traces nothing of it, and its ``src-trace`` directives say so."""
    analyse_config = _analyse_config(project_config)
    return analyse_config is not None and bool(
        analyse_config.doxygen_needs_config.findings(
            on=bool(analyse_config.get_doxygen_needs)
        )
    )


def doxygen_needs_warnings(
    name: str,
    project_config: CodeLinksProjectConfigType,
    need_types: Mapping[str, str] | None = None,
    link_types: Collection[str] | None = None,
    declared_fields: Mapping[str, str | None] | None = None,
) -> list[str]:
    """The warnings of a project's Doxygen-needs configuration, each naming the project
    (as :func:`get_rst_ignored_warning`), or none while ``get_doxygen_needs`` is off.

    What the project's ``comment_type`` reads of the table
    (:meth:`DoxygenNeedsConfig.comment_type_warnings`); then, given the needs
    configuration, the checks against it (:meth:`DoxygenNeedsConfig.cross_validate`):
    a Sphinx build gives it, ``codelinks analyse`` has none. Called once per project
    where a configuration is loaded, after its errors were checked.

    :param name: The project's name.
    :param project_config: The project's configuration, its ``analyse_config`` built.
    :param need_types: Each declared need type, mapped to its ``prefix``.
    :param link_types: The declared link types.
    :param declared_fields: The declared need fields (:func:`declared_need_fields`).
    """
    analyse_config = project_config.get("analyse_config")
    if analyse_config is None or not analyse_config.get_doxygen_needs:
        return []
    if doxygen_needs_refused(project_config):
        return []  # its findings are reported instead
    doxygen = analyse_config.doxygen_needs_config
    comment_type = analyse_config.comment_type
    warnings = doxygen.comment_type_warnings(
        comment_type.value
        if isinstance(comment_type, CommentType)
        else str(comment_type)
    )
    if need_types is not None and link_types is not None:
        warnings += doxygen.cross_validate(need_types, link_types, declared_fields)
    return [f"Project {name!r}: {warning}" for warning in warnings]


def generate_project_configs(
    project_configs: dict[str, CodeLinksProjectConfigType],
) -> None:
    """Generate configs of source discover and analyse from their classes dynamically."""
    for project_config in project_configs.values():
        # overwrite the config into different types on purpose
        # covert dicts to their own classes
        src_discover_section: SourceDiscoverSectionConfigType | None = cast(
            SourceDiscoverSectionConfigType,
            project_config.get("source_discover"),
        )
        source_discover_config = convert_src_discovery_config(src_discover_section)
        project_config["source_discover_config"] = source_discover_config

        analyse_section_config: AnalyseSectionConfigType | None = cast(
            AnalyseSectionConfigType, project_config.get("analyse")
        )
        analyse_config = convert_analyse_config(analyse_section_config)
        # one-line needs are read unless the section switches them off (#1889): the
        # dataclass' default is ``False``, a configuration file's ``True``
        if not (
            isinstance(analyse_section_config, dict)
            and "get_oneline_needs" in analyse_section_config
        ):
            analyse_config.get_oneline_needs = True
        # Copy comment_type from source_discover_config to analyse_config
        try:
            analyse_config.comment_type = CommentType(
                source_discover_config.comment_type
            )
        except ValueError:
            # If invalid comment_type, keep the string value
            # Validation will catch this error later
            analyse_config.comment_type = source_discover_config.comment_type  # ty: ignore[invalid-assignment]
        project_config["analyse_config"] = analyse_config
