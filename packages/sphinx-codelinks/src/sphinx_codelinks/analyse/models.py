from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from tree_sitter import Node as TreeSitterNode

from sphinx_codelinks.analyse.entity import CodeScope, CppNames

if TYPE_CHECKING:
    from sphinx_codelinks.analyse.cpp_lexer import BraceDepth
    from sphinx_codelinks.analyse.doxygen import MisreadHead


class MarkedContentType(str, Enum):  # noqa: UP042  # StrEnum changes str(member), which reaches CLI warnings and error messages
    need = "need"
    need_id_refs = "need-id-refs"
    multiline_need = "multiline-need"
    doxygen_block = "doxygen-block"
    """A Doxygen comment block that documents an entity, the file or a group."""
    code_definition = "code-definition"
    """A C or C++ function definition a documented declaration may pair with, recorded
    only while ``doxygen_needs.implementation`` is configured."""


class WarningSubTypeEnum(str, Enum):  # noqa: UP042  # StrEnum changes str(member), which reaches CLI warnings and error messages
    """The kinds of the analyser's warnings, one-line and multi-line alike.

    The values are a contract: the shared extraction corpus snapshots them.
    """

    too_many_fields = "too_many_fields"
    too_few_fields = "too_few_fields"
    missing_square_brackets = "missing_square_brackets"
    not_start_or_end_with_square_brackets = "not_start_or_end_with_square_brackets"
    newline_in_field = "newline_in_field"
    docstring_tag = "docstring_tag"
    """A Python docstring line holding a field-shaped tag, ``@param a: text``."""
    jsdoc_tag = "jsdoc_tag"
    """A line of a TypeScript or JavaScript JSDoc comment starting with a JSDoc tag."""
    doxygen_tag = "doxygen_tag"
    """A line of a VHDL ``--!`` Doxygen comment starting with a Doxygen command."""
    swift_attribute = "swift_attribute"
    """A line of a Swift comment starting with an attribute's shape, ``@name(``."""
    multiline_need_header = "multiline_need_header"
    """The open word starts a line that does not match the open-line grammar."""
    multiline_need_unterminated = "multiline_need_unterminated"
    """The comment run ends before a close line."""
    multiline_need_markup = "multiline_need_markup"
    """The markup tag is not in the project's ``markups`` table."""
    multiline_need_oneline_form = "multiline_need_oneline_form"
    """The open and the close are on one line."""
    multiline_need_duplicate_option = "multiline_need_duplicate_option"
    """An option key is given twice, or names a key the record sets itself."""
    multiline_need_nested_open = "multiline_need_nested_open"
    """The open word starts a line of a block's body."""
    marker_above_conditional = "marker_above_conditional"
    """A C or C++ marker directly above a preprocessor conditional's line, outside a
    function's body, or a Swift marker directly above an ``#if`` line among
    declarations, which is attached to no entity."""
    doxygen_unattached = "doxygen_unattached"
    """A Doxygen comment holding a trace, group or ID command documents nothing that
    becomes a need."""
    doxygen_unsupported_block = "doxygen_unsupported_block"
    """A Doxygen structural command documents an entity named elsewhere."""
    doxygen_empty_trace = "doxygen_empty_trace"
    """A trace command names no need ID."""
    doxygen_need_id = "doxygen_need_id"
    """The ID command names no ID, more than one, or comes twice."""
    doxygen_group_name = "doxygen_group_name"
    """A group command names no group."""
    doxygen_region = "doxygen_region"
    """A group region closes none, or stays open to the end of the file."""
    doxygen_unterminated = "doxygen_unterminated"
    """A verbatim region of a Doxygen comment has no end."""
    doxygen_unparsed = "doxygen_unparsed"
    """A Doxygen comment documents nothing because the code after it could not be
    parsed."""
    doxygen_unclosed_list = "doxygen_unclosed_list"
    """A trace command's ID list continued past its line ends without its ``]``."""
    doxygen_unknown_command = "doxygen_unknown_command"
    """An unknown command in a Doxygen comment resembles a configured trace command."""
    doxygen_oneline_ignored = "doxygen_oneline_ignored"
    """A line of a Doxygen comment holds a one-line need, which is not read there."""
    doxygen_doubtful = "doxygen_doubtful"
    """The file's parse and its recovery copy read the code after a Doxygen comment as
    two different things, and neither reading is sound."""


class SourceComment:
    def __init__(self, node: TreeSitterNode, column: int = 0) -> None:
        self.node: TreeSitterNode = node
        # The column, in characters, at which the comment's text starts on its
        # first line. A marker on that line is reported at this column plus its
        # offset into the text; a later line of the text starts at column 0.
        self.column: int = column
        self.source_file: SourceFile | None = None

    @property
    def text(self) -> bytes:
        """The comment's text as the file writes it (``SourceFile.node_text``): every
        reader of a comment reads it here, never ``node.text``, which in a C++ tree
        parsed from a prepared copy is the copy's."""
        if self.source_file is None:
            return self.node.text or b""
        return self.source_file.node_text(self.node)


class SourceFile:
    def __init__(self, filepath: Path) -> None:
        self.filepath: Path = filepath
        self.src_comments: list[SourceComment] = []
        self.lines: list[str] | None = None
        """The file's text split into rows (LF-normalised), when an extractor needs the
        rows themselves: multi-line needs read what precedes a comment on its row."""
        self.cpp_names: CppNames | None = None
        """What the whole C++ file decides about the names of its entities, for a C++
        file the analysis parsed (``utils.parse_source``)."""
        self.misread_heads: Sequence[MisreadHead] = ()
        """The class, struct and union heads with decorator macros a C or C++ file's
        parse misreads (``doxygen.misread_heads``), while Doxygen needs are on; for a
        recovery copy's parse, those it still misreads."""
        self.brace_depth: BraceDepth | None = None
        """For a C or C++ file with a recovery copy, and for the copy's parse, the
        lexical brace depth of its text (``cpp_lexer.BraceDepth``), which the Doxygen
        pass judges a parse's reading by; ``None`` otherwise."""

    def node_text(self, node: TreeSitterNode) -> bytes:
        """The text of ``node`` as the file writes it.

        A C++ tree may be parsed from a prepared copy of the file
        (:mod:`sphinx_codelinks.analyse.cpp_macros`), whose ``node.text`` is the copy's:
        the file as written is read instead.
        """
        if self.cpp_names is not None:
            return self.cpp_names.source[node.start_byte : node.end_byte]
        return node.text or b""

    def add_comment(self, comment: SourceComment) -> None:
        self.src_comments.append(comment)
        comment.source_file = self

    def add_comments(self, comments: list[SourceComment]) -> None:
        for comment in comments:
            self.add_comment(comment)


class Position(TypedDict):
    row: int
    column: int


class SourceMap(TypedDict):
    start: Position
    end: Position


@dataclass
class Metadata:
    filepath: Path
    remote_url: str | None
    source_map: SourceMap
    source_comment: SourceComment
    tagged_scope: TreeSitterNode | None
    type: MarkedContentType
    scope: CodeScope | None = field(default=None, kw_only=True)
    """The entity the marker is attached to (``tagged_scope``, named), if any.

    Keyword-only, so that its default does not precede the subclasses' own fields.
    A one-line need and a reference write it as ``scope``, right after
    ``tagged_scope``; a multi-line need carries it in ``source.scope`` instead."""

    def to_dict(self) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for key, value in self.__dict__.items():
            if key in ("source_comment", "scope"):
                continue
            obj[key] = value
            if key == "tagged_scope":
                written = self.tagged_scope_text()
                obj[key] = written.decode("utf-8") if written else None
                if self.type != MarkedContentType.multiline_need:
                    obj["scope"] = self.scope
        obj["filepath"] = str(self.filepath)
        obj["type"] = self.type.value
        return obj

    def tagged_scope_text(self) -> bytes | None:
        """The text of ``tagged_scope`` as the file writes it (``SourceFile.node_text``),
        ``None`` without one."""
        if self.tagged_scope is None:
            return None
        source_file = self.source_comment.source_file if self.source_comment else None
        if source_file is None:
            return self.tagged_scope.text
        return source_file.node_text(self.tagged_scope)

    def add_src_comment(self, src_comment: SourceComment) -> None:
        self.source_comment = src_comment


@dataclass
class NeedIdRefs(Metadata):
    need_ids: list[str]
    marker: str
    type: MarkedContentType = field(init=False, default=MarkedContentType.need_id_refs)


@dataclass
class OneLineNeed(Metadata):
    need: dict[str, str | list[str]]
    type: MarkedContentType = field(init=False, default=MarkedContentType.need)


@dataclass
class MultilineNeed(Metadata):
    """One multi-line need: a need written across the lines of a comment run.

    Plain JSON data apart from the ``Metadata`` fields every record shares (the
    tree-sitter scope node and the comment are dropped or flattened by ``to_dict``).
    """

    need: dict[str, str]
    """``type``, ``title`` (may be ``""``), the option keys as written mapped to the
    directive strings, ``content`` and ``doctype``."""
    markup: str
    """The markup tag as resolved (the project default when the open line names none or
    an unknown one), for diagnostics."""
    source: dict[str, Any]
    """Where the need is: ``project``, root-relative POSIX ``path``, ``root``, ``commit``,
    ``start``/``end``/``content_start`` (1-based ``line``, 0-based ``col``),
    ``option_lines`` and ``scope``."""
    type: MarkedContentType = field(
        init=False, default=MarkedContentType.multiline_need
    )


class DoxygenTrace(TypedDict):
    """A trace command of a Doxygen block that names IDs."""

    command: str
    """The command as configured, without its sigil."""
    ids: list[str]
    row: int
    """The 0-based row of the command."""


class DoxygenGroup(TypedDict):
    """A Doxygen group block's first group command."""

    command: str
    """``defgroup``, ``addtogroup`` or ``weakgroup``."""
    name: str | None
    title: str | None


@dataclass
class DoxygenBlock(Metadata):
    """A Doxygen comment block that documents an entity, the file or a group:
    everything the need made from it takes from the file it is in.

    Plain JSON data apart from the ``Metadata`` fields every record shares. ``to_dict``
    writes no ``tagged_scope`` (a need per documented entity would otherwise carry every
    entity's whole text): ``scope`` names the entity. ``source_map`` spans the block's
    lines, from its first (after the comment's prefix and the Doxygen markers) to one
    past the last character of its last line that holds one.
    """

    block: str
    """What the block documents: ``entity``, ``file`` or ``group``."""
    title: str
    """The need's title: plain text, never markup."""
    title_from: str
    """The title rule that gave it: ``group``, ``brief``, ``sentence`` or ``name``."""
    body: str
    """The rest of the block as reStructuredText, ``""`` when nothing is left."""
    declaration: str | None
    """The entity's declaration on one line; ``None`` for a file or group block, or
    when it is longer than 500 characters."""
    signature: str | None
    """A C or C++ function's normalised parameter types, ``None`` otherwise."""
    definition: bool
    """Whether the entity's node has a body."""
    linkage: str | None
    """A C or C++ entity's linkage, ``external`` or ``internal``; ``None`` in every other
    language."""
    need_id: str | None
    traces: list[DoxygenTrace]
    """The trace commands that name IDs, in source order."""
    ingroup: list[str]
    """The group names of every ``ingroup`` command, in source order, repeats kept."""
    group: DoxygenGroup | None
    region_group: str | None
    """The group of the innermost module region the block stands in (the region of a
    group between its opening and closing tokens; a member region is passed over), on
    every record kind; ``None`` outside every module region, or in that of a group
    command naming no group. A block's own opening token does not hold it, so a group
    block's is the group around it."""
    type: MarkedContentType = field(init=False, default=MarkedContentType.doxygen_block)

    def to_dict(self) -> dict[str, Any]:
        return {
            "filepath": str(self.filepath),
            "remote_url": self.remote_url,
            "source_map": self.source_map,
            "block": self.block,
            "title": self.title,
            "title_from": self.title_from,
            "body": self.body,
            "declaration": self.declaration,
            "signature": self.signature,
            "definition": self.definition,
            "linkage": self.linkage,
            "need_id": self.need_id,
            "traces": self.traces,
            "ingroup": self.ingroup,
            "group": self.group,
            "region_group": self.region_group,
            "scope": self.scope,
            "type": self.type.value,
        }


@dataclass
class CodeDefinition:
    """A C or C++ function definition (a ``function_definition`` with a body), named:
    what an implementation need is made from when it implements a documented
    declaration. Recorded for the files ``doxygen_needs.implementation.files`` matches,
    only while ``implementation`` is configured, whether or not a comment documents it.

    Plain JSON data apart from ``tagged_scope``, which ``to_dict`` does not write: the
    entity is ``scope``, its ``mechanism`` ``definition`` (no comment attached it). A
    block documenting the same definition carries the same ``scope`` but for its
    ``mechanism``, which is how the plan finds it.
    """

    filepath: Path
    remote_url: str | None
    source_map: SourceMap
    """The definition node's span: its first character to one past its last (0-based
    rows, columns in characters)."""
    tagged_scope: TreeSitterNode
    """The definition node."""
    signature: str | None
    """The normalised parameter types (:func:`~sphinx_codelinks.analyse.entity.
    cpp_signature`)."""
    linkage: str
    """``external``, or ``internal`` for a ``static`` function outside any class body
    and for one in an unnamed namespace."""
    declaration: str | None
    """The definition's head on one line, ``None`` past 500 characters."""
    scope: CodeScope
    type: MarkedContentType = field(
        init=False, default=MarkedContentType.code_definition
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "filepath": str(self.filepath),
            "remote_url": self.remote_url,
            "source_map": self.source_map,
            "signature": self.signature,
            "linkage": self.linkage,
            "declaration": self.declaration,
            "scope": self.scope,
            "type": self.type.value,
        }
