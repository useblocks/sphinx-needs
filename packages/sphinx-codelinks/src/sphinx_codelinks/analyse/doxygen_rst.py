"""One Doxygen block's text read into what its need is made of.

A Doxygen comment documents the code entity it stands above, and Doxygen needs mint one
need per documented entity, file and group from it. This module reads one comment's
text, a **block**, and is pure: no tree-sitter, no file, no configuration beyond
:class:`~sphinx_codelinks.analyse.doxygen_grammar.Syntax`. The engine hands
:func:`parse` a block's lines (as :func:`~sphinx_codelinks.analyse.doxygen.block_lines`
makes them) and gets a :class:`ParsedBlock` back: the commands it recognises, the trace
commands with their IDs, the ``need_id`` command, the group and region commands as data,
the title, and the body as reStructuredText. :func:`declaration_text` is the declaration
rule over an entity's source text.

The rules are a byte-level contract with ubCode's ``doxygen`` module, written down in
its design document, ``rust/ubc_codelinks/design/doxygen-needs.md``, sections 4.3 to 4.7
and 4.11:

- **Reading.** Each line is cut at its first reference-marker match (that text is the
  references'); a line continuing a trace command's open list is read by the list up to
  its ``]``, or up to the cut, which ends the list; a line inside a verbatim or removed
  region is read for the region's end only; any other line is checked at its start (a
  blank line ends the element, a fence opens a code region, a list-item marker starts a
  list item) and then read token by token. A block command ends the element and starts one where it stands; a removed
  command leaves with its arguments, and a line it leaves empty is dropped rather than
  read as a blank line.
- **Title.** A group block's command title; else the first brief element (which leaves
  the body even when empty); else the first sentence of the body's first element, when
  that is a paragraph; else the caller's name (:meth:`ParsedBlock.title_or`). A title is
  plain text, never markup.
- **Body.** Every piece of prose is escaped, so every construct in the result is one
  this module emits (the ``embed:rst`` verbatim aside): C prose such as a pointer's
  star, a trailing underscore or a bar cannot become markup by accident. Elements are
  written in source order with one blank line between them; a run of items of one kind
  stands under one rubric, and there is no trailing newline.

Whitespace is Python's (``str.isspace``) throughout, except inside the ID-list grammar
(:mod:`~sphinx_codelinks.analyse.id_list`), as in ubCode.
"""

from __future__ import annotations

import re
import string
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from typing import Literal, NamedTuple

from sphinx_codelinks.analyse import id_list
from sphinx_codelinks.analyse.doxygen_grammar import (
    Block,
    Command,
    CommandKind,
    Directive,
    Inline,
    Syntax,
    Token,
    TokenKind,
    argument_end,
    find_math_end,
    find_named,
    may_start_command,
    next_token,
    only_regions,
    trim_word,
    word_at,
)
from sphinx_codelinks.analyse.multiline_parser import LogicalLine
from sphinx_codelinks.analyse.oneline_parser import find_marker_matches
from sphinx_codelinks.config import edit_distance
from sphinx_codelinks.source_discover.config import CommentType

__all__ = [
    "MAX_DECLARATION_CHARS",
    "BlockClass",
    "GroupCommand",
    "GroupKind",
    "Issue",
    "IssueCode",
    "MemberItem",
    "Messages",
    "ParsedBlock",
    "RegionToken",
    "Section",
    "StructuralCommand",
    "Syntax",
    "Title",
    "TitleFrom",
    "Trace",
    "code_language",
    "declaration_text",
    "members_rubric",
    "parse",
    "parse_sections",
    "without_comments",
]


class BlockClass(StrEnum):
    """A block's class by the commands it holds, the first that applies."""

    GROUP = "group"
    """It holds ``defgroup``, ``addtogroup`` or ``weakgroup``."""
    MEMBER_GROUP = "member_group"
    """It holds ``name``: its region opens a member region, and it has no record."""
    GROUPING = "grouping"
    """It holds only region tokens and blank lines, or nothing: no record."""
    STRUCTURAL = "structural"
    """It holds a structural command: a record only when that command names the entity
    the block is placed on (:meth:`ParsedBlock.names_entity`)."""
    FILE = "file"
    """It holds ``file``, or (Python) ``package``."""
    CANDIDATE = "candidate"
    """Anything else: an entity block where it is placed on an entity."""


class TitleFrom(StrEnum):
    """The title rule that applied (the record's ``title_from``)."""

    GROUP = "group"
    BRIEF = "brief"
    SENTENCE = "sentence"
    NAME = "name"


@dataclass(frozen=True)
class Title:
    """A block's title: plain text, never markup."""

    text: str
    rule: TitleFrom


@dataclass(frozen=True)
class Trace:
    """One trace command that names IDs."""

    command: str
    """The command as configured, without its sigil."""
    ids: tuple[str, ...]
    row: int
    """The 0-based row of the command."""


class GroupKind(StrEnum):
    """The three group commands, by name."""

    DEFGROUP = "defgroup"
    ADDTOGROUP = "addtogroup"
    WEAKGROUP = "weakgroup"


@dataclass(frozen=True)
class GroupCommand:
    """A block's first group command."""

    kind: GroupKind
    name: str | None
    """The word after the command, ``None`` when there is none."""
    title: str | None
    """The rest of the command's argument as plain text, ``None`` when empty."""


@dataclass(frozen=True)
class RegionToken:
    """One region token: a sigil and ``{`` opens a region, a sigil and ``}`` closes one."""

    open: bool
    row: int
    spelling: str
    """The token as written."""


@dataclass(frozen=True)
class StructuralCommand:
    """A block's first structural command."""

    command: str
    """The command, without its sigil."""
    spelling: str
    """The command as written, for a warning."""
    word: str | None
    """Its first argument word, ``None`` when its line has none."""
    row: int


class IssueCode(StrEnum):
    """The warning codes of Doxygen needs. :func:`parse` raises those that come from a
    block's own text; the engine raises the others. The values are the
    ``WarningSubTypeEnum`` values the warnings are reported under."""

    UNATTACHED = "doxygen_unattached"
    """The block documents nothing that becomes a need (the engine's)."""
    UNSUPPORTED_BLOCK = "doxygen_unsupported_block"
    """A structural command documents an entity named elsewhere (the engine's)."""
    EMPTY_TRACE = "doxygen_empty_trace"
    NEED_ID = "doxygen_need_id"
    GROUP_NAME = "doxygen_group_name"
    REGION = "doxygen_region"
    """A region closes none or stays open (the engine's)."""
    UNTERMINATED = "doxygen_unterminated"
    UNPARSED = "doxygen_unparsed"
    """The code after a block that documents nothing could not be parsed (the
    engine's)."""
    UNCLOSED_LIST = "doxygen_unclosed_list"
    """A trace command's list continued past its line ends without its ``]``."""
    UNKNOWN_COMMAND = "doxygen_unknown_command"
    """An unknown command resembles a configured trace command."""
    ONELINE_IGNORED = "doxygen_oneline_ignored"
    """A line holds a one-line need, which a Doxygen comment does not hold (the
    engine's)."""
    DOUBTFUL = "doxygen_doubtful"
    """The file's parse and its recovery copy document different things after the
    comment, and neither reading is sound (the engine's)."""


@dataclass(frozen=True)
class Issue:
    """A warning a block raises."""

    code: IssueCode
    row: int
    """The 0-based row it is reported at."""
    message: str
    """The message, byte for byte the contract's."""


class Messages:
    """The warning texts, ``c`` the command as written (its sigil included)."""

    UNATTACHED = (
        "Doxygen comment documents no entity, file or group that becomes a need; "
        "its trace, group and ID commands are not read"
    )
    """``doxygen_unattached`` (the engine's)."""

    UNPARSED = (
        "the code after this comment could not be parsed, so the comment makes no need"
    )
    """``doxygen_unparsed`` (the engine's)."""

    @staticmethod
    def doubtful(taken: str, other: str) -> str:
        """``doxygen_doubtful`` (the engine's): the code after the comment reads as
        ``taken`` (the reading kept) or as ``other``."""
        return (
            f"the code around this comment reads as `{taken}` or as `{other}`, and "
            f"neither reading is certain: it is read as `{taken}`"
        )

    @staticmethod
    def macro_value_comment(marker: str) -> str:
        """``doxygen_unattached``: a member comment the grammar reads as a macro's value
        (the engine's)."""
        return (
            f"'{marker}' after a macro's value is part of the value to the parser, so "
            f"this comment documents nothing; write '/**< ... */' instead"
        )

    ONELINE_IGNORED = (
        "this line would be a one-line need, but a Doxygen comment holds none while "
        "get_doxygen_needs is on, so it is read as Doxygen text; move the marker to a "
        "comment that is no Doxygen comment"
    )
    """``doxygen_oneline_ignored`` (the engine's)."""

    @staticmethod
    def unsupported_block(c: str) -> str:
        """``doxygen_unsupported_block``, for the structural command ``c``."""
        return (
            f"'{c}' documents an entity named elsewhere, which is not read; "
            "write the comment above the entity"
        )

    @staticmethod
    def empty_trace(c: str) -> str:
        """``doxygen_empty_trace``."""
        return f"'{c}' names no need ID"

    @staticmethod
    def need_id_missing(c: str) -> str:
        """``doxygen_need_id``: no ID."""
        return f"'{c}' names no ID"

    @staticmethod
    def need_id_extra(c: str) -> str:
        """``doxygen_need_id``: more than one word."""
        return f"'{c}' takes one ID; the text after it is not read"

    @staticmethod
    def need_id_repeated(c: str) -> str:
        """``doxygen_need_id``: a second ID command."""
        return f"'{c}' is given more than once; the first one is read"

    @staticmethod
    def need_id_later_arm(c: str) -> str:
        """``doxygen_need_id``: in a later sibling arm, an ID the entity's need does not
        take (the engine's)."""
        return (
            f"'{c}' is not read: an earlier branch of the conditional documents the same "
            "entity, and the need takes its ID from that branch"
        )

    @staticmethod
    def group_name(c: str) -> str:
        """``doxygen_group_name``."""
        return f"'{c}' names no group"

    @staticmethod
    def region_unmatched(c: str) -> str:
        """``doxygen_region``: a region closed with none open (the engine's)."""
        return f"'{c}' closes no open region"

    @staticmethod
    def region_unclosed(c: str) -> str:
        """``doxygen_region``: a region still open at the file's end (the engine's)."""
        return f"'{c}' is not closed before the end of the file"

    @staticmethod
    def unclosed_list(c: str) -> str:
        """``doxygen_unclosed_list``."""
        return (
            f"'{c}' opens an ID list with '[' that no ']' closes; the list ends before "
            "the next blank line, command or reference marker, or at the end of the "
            "comment"
        )

    @staticmethod
    def unknown_command(c: str, trace: str) -> str:
        """``doxygen_unknown_command``: ``trace`` the trace command it resembles, its
        sigil the one ``c`` is written with."""
        return (
            f"'{c}' is no known command, so it is read as text; did you mean the trace "
            f"command '{c[0]}{trace}'?"
        )

    @staticmethod
    def unterminated(c: str) -> str:
        """``doxygen_unterminated``."""
        return (
            f"'{c}' has no end in its comment; "
            "the rest of the comment is read as its content"
        )


_NAMING_COMMANDS = frozenset(
    {
        "class",
        "struct",
        "union",
        "enum",
        "namespace",
        "interface",
        "def",
        "typedef",
        "var",
    }
)
"""The structural commands that may name the entity their block is placed on: a
class's, a namespace's, and a macro's, a typedef's and a variable's."""


@dataclass(frozen=True)
class ParsedBlock:
    """One Doxygen block as read: everything its need's record takes from its text."""

    block_class: BlockClass
    title: Title | None
    """The title by the group, brief or sentence rule; ``None`` leaves the name rule to
    the caller (:meth:`title_or`)."""
    body: str
    """The body as reStructuredText, ``""`` when nothing is left of it."""
    need_id: str | None
    need_id_command: tuple[str, int] | None
    """The first ``need_id`` command as written and its 0-based row, ``None`` when the
    block holds none."""
    traces: tuple[Trace, ...]
    """Each trace command that names an ID, in source order."""
    group: GroupCommand | None
    ingroup: tuple[str, ...]
    """The group names of every ``ingroup`` command, in source order."""
    regions: tuple[RegionToken, ...]
    structural: StructuralCommand | None
    """The first structural command, left out of the body with its first word."""
    issues: tuple[Issue, ...]
    """The warnings the block's text raises, in source order."""

    def title_or(self, name: str) -> Title:
        """The title, the name rule applied: ``name`` (the entity's qualified name, the
        file's name, the group's name, or an unnamed entity's ``need_id``) when no other
        rule gave one."""
        return self.title if self.title is not None else Title(name, TitleFrom.NAME)

    def holds_link_commands(self) -> bool:
        """Whether the block holds a trace command (with or without an ID), an
        ``ingroup`` or the ID command: the commands whose loss a block that becomes no
        need is warned about (``doxygen_unattached``)."""
        return (
            bool(self.traces)
            or any(issue.code is IssueCode.EMPTY_TRACE for issue in self.issues)
            or self.holds_group_or_id_commands()
        )

    def holds_group_or_id_commands(self) -> bool:
        """Whether the block holds an ``ingroup`` or the ID command (with or without a
        name or an ID): the commands a member's block cannot give its parent, so such a
        block lists no member."""
        return (
            bool(self.ingroup)
            or self.need_id is not None
            or any(
                issue.code is IssueCode.NEED_ID
                # outside a group block, only an ``ingroup`` names no group
                or (issue.code is IssueCode.GROUP_NAME and self.group is None)
                for issue in self.issues
            )
        )

    def names_entity(self, qualified_name: str, last_part: str) -> bool:
        """Whether a structural block documents the entity it is placed on: its command
        is ``class``, ``struct``, ``union``, ``enum``, ``namespace``, ``interface``,
        ``def``, ``typedef`` or ``var``, and its first word is the entity's qualified
        name or the last part of it."""
        structural = self.structural
        return (
            structural is not None
            and structural.command in _NAMING_COMMANDS
            and structural.word is not None
            and structural.word in (qualified_name, last_part)
        )


# --------------------------------------------------------------------------------------
# The body's pieces and elements


class PieceKind(Enum):
    """What a piece of a prose line is."""

    TEXT = "text"
    """Text, escaped as prose."""
    LITERAL = "literal"
    """An inline literal of the piece's text."""
    EMPHASIS = "emphasis"
    """Emphasis of the piece's text, escaped as prose."""
    STRONG = "strong"
    MATH = "math"
    """The ``math`` role of the piece's text."""
    ESCAPE = "escape"
    """An escape: the characters it stands for, each written as a backslash and itself."""
    SPACE = "space"
    """Backslash-space: a space that ends no sentence."""


class Piece(NamedTuple):
    """One piece of a prose line."""

    kind: PieceKind
    text: str
    """What the piece holds; its plain text (a title's rendering) too."""


_SPACE = Piece(PieceKind.SPACE, " ")


def _is_blank(piece: Piece) -> bool:
    """Whether the piece is whitespace only."""
    if piece.kind is PieceKind.SPACE:
        return True
    return piece.kind is PieceKind.TEXT and not piece.text.strip()


class ElementKind(Enum):
    """What an element of the body is."""

    PARAGRAPH = "paragraph"
    ITEM = "item"
    """An item under a rubric (:class:`ItemKind`)."""
    RETURNS = "returns"
    """A rubric, then a paragraph."""
    DIRECTIVE = "directive"
    PAR = "par"
    """The first line is a rubric's title, the rest a paragraph."""
    FIELD = "field"
    LIST_ITEM = "list_item"
    CODE = "code"
    LITERAL = "literal"
    MATH = "math"
    RAW = "raw"
    """Raw reStructuredText (an ``embed:rst`` verbatim)."""


class Opening(Enum):
    """How a paragraph was opened."""

    PROSE = "prose"
    DETAILS = "details"
    BRIEF = "brief"


class ItemKind(Enum):
    """The four kinds of item, each listed under its rubric (the value)."""

    PARAMETERS = "Parameters"
    TEMPLATE_PARAMETERS = "Template parameters"
    RETURN_VALUES = "Return values"
    EXCEPTIONS = "Exceptions"


@dataclass(eq=False)
class Element:
    """One element of a block's body."""

    kind: ElementKind
    lines: list[list[Piece]] = field(default_factory=list)
    """A prose element's lines: the text after its command on the command's line
    (possibly empty), then each line that continues it."""
    raw: list[str] = field(default_factory=list)
    """A verbatim element's lines, as written."""
    opening: Opening = Opening.PROSE
    item_kind: ItemKind = ItemKind.PARAMETERS
    head: list[Piece] = field(default_factory=list)
    """An item's head: its names and direction, or its value."""
    directive: Directive | None = None
    field_name: str = ""
    ordered: bool = False
    """Whether a list item is ``#.`` (else ``-``)."""
    language: str = ""
    """A code block's language."""
    nested: list[Element] = field(default_factory=list)
    """An item's list: the list items that follow it directly (:func:`_nest_lists`)."""

    def writes_something(self) -> bool:
        """Whether the element writes anything."""
        kind = self.kind
        if kind is ElementKind.ITEM:
            return bool(self.head) or self._has_text() or bool(self.nested)
        if kind is ElementKind.RETURNS or kind is ElementKind.DIRECTIVE:
            return True
        if kind in _VERBATIM_KINDS:
            return any(line.rstrip() for line in self.raw)
        return self._has_text()

    def _has_text(self) -> bool:
        return any(not _is_blank(piece) for line in self.lines for piece in line)

    def text(self, start: int = 0) -> list[str]:
        """The written prose lines from line ``start`` on."""
        written = (prose_line(line) for line in self.lines[start:])
        return [line for line in written if line is not None]


_VERBATIM_KINDS = frozenset(
    {ElementKind.CODE, ElementKind.LITERAL, ElementKind.MATH, ElementKind.RAW}
)


# --------------------------------------------------------------------------------------
# Reading


_SEE_ALSO = Directive(".. seealso::", "See also")
"""The directive a copy command's reference is written as."""

_EMBED_RST = frozenset(
    {"embed:rst", "embed:rst:leading-asterisk", "embed:rst:leading-slashes"}
)
"""The rest of a verbatim line that makes its content raw reStructuredText."""

_INGROUP_SEPARATOR = re.compile(r"[\s,]")

_DIGITS = re.compile(r"[0-9]*")


@dataclass(frozen=True)
class _End:
    """Where a verbatim or removed region ends."""

    kind: Literal["named", "math", "fence"]
    value: str
    """The end command's name, the character after the sigil and ``f``, or the fence
    character."""
    length: int = 0
    """The opening fence's length."""


@dataclass
class _Region:
    """A region the reader is inside."""

    kind: Literal["verbatim", "hidden", "cond"]
    end: _End | None = None
    element: Element | None = None
    """A verbatim region's element, which its lines go to."""
    opener: str = ""
    """The opening command as written, for a warning."""
    row: int = 0
    warn: bool = True
    """Whether a missing end is warned about (not for ``internal``)."""
    depth: int = 0
    """How many ``cond`` sections are open."""


@dataclass
class _Pending:
    """A trace command whose list continues on the lines below."""

    command: str
    ids: list[str]
    row: int
    spelling: str


class _Reader:
    """A block's lines read once, from top to bottom, into its commands and elements."""

    def __init__(self, syntax: Syntax) -> None:
        self.syntax = syntax
        self.elements: list[Element] = []
        self.traces: list[Trace] = []
        self.need_id: str | None = None
        self.need_id_seen = False
        self.need_id_command: tuple[str, int] | None = None
        self.group: GroupCommand | None = None
        self.ingroup: list[str] = []
        self.regions: list[RegionToken] = []
        self.structural: StructuralCommand | None = None
        self.member_group = False
        self.file = False
        self.issues: list[Issue] = []
        self.current: Element | None = None
        self.fresh = False
        """Whether the open element started on the line being read (its first line is
        then kept even when empty)."""
        self.pieces: list[Piece] = []
        """The pieces of the line being read, not yet given to an element."""
        self.region: _Region | None = None
        self.pending: _Pending | None = None
        self.row = 0
        self.index = 0
        """The index of the line being read among the block's lines."""
        self.sections: list[tuple[int, int]] = []
        """Where each section command starts: a group command, ``file`` (in Python
        ``package`` too) and a structural command, each as the index of its line and its
        offset in that line as read, in source order (:func:`parse_sections`)."""
        self.cut = False
        """Whether a reference marker cut the line being read: its text then does not
        run to the line's end, so a trace command's list on it does not continue."""

    # @Doxygen block reader and its commands, IMPL_DOXYGEN_READ_1, impl, [FE_DOXYGEN_NEEDS]
    def line(self, row: int, text: str, markers: Sequence[int]) -> None:
        """Read the next line, whose reference-marker matches start at ``markers``.

        A marker that is also a trace command's spelling, written where a named command
        may start, is read as one too, on the whole line.
        """
        self.row = row
        cut = text[: markers[0]] if markers else text
        self.cut = len(cut) < len(text)
        self._read(cut, self.cut)
        self.cut = False
        if self.region is None and self.pending is None:
            for start in markers:
                token = next_token(text, start, self.syntax)
                if (
                    token is not None
                    and token.start == start
                    and token.command is not None
                    and token.command.kind is CommandKind.TRACE
                ):
                    self._trace(text, token)
                    if self.pending is not None:
                        break
        self._flush()
        self.index += 1

    def finish(self) -> None:
        """The block is read: close what is open."""
        if self.pending is not None:
            self._finish_pending(closed=False)
        region, self.region = self.region, None
        if region is not None:
            if region.kind == "verbatim" and region.element is not None:
                self._warn_unterminated(region)
                self.elements.append(region.element)
            elif region.kind == "hidden" and region.warn:
                self._warn_unterminated(region)
        self._end_element()

    def _warn_unterminated(self, region: _Region) -> None:
        self.issues.append(
            Issue(
                IssueCode.UNTERMINATED,
                region.row,
                Messages.unterminated(region.opener),
            )
        )

    def _read(self, line: str, truncated: bool) -> None:
        """Read one line as cut (``truncated`` when a reference marker cut it)."""
        at = 0
        if self.pending is not None and self._ends_list(line, truncated):
            # a blank line, or a line that starts with a command, ends a list that
            # misses its ``]``; the line is then read as any other
            self._finish_pending(closed=False)
        if self.pending is not None:
            end = id_list.continuation_end(line)
            word = id_list.command_word(line if end is None else line[:end])
            if word is not None:
                # a word that starts with ``@`` or ``\`` ends the list before its ``]``:
                # the rest of the line is read as any line is
                self.pending.ids.extend(id_list.split_continuation(line[:word]))
                self._finish_pending(closed=False)
                at = word
                self._after_list(line, at)
            elif end is None:
                self.pending.ids.extend(id_list.split_continuation(line))
                if truncated:
                    # a reference marker cut the line: the references read the rest of
                    # it, so the list ends at the cut
                    self._finish_pending(closed=False)
                return
            else:
                self.pending.ids.extend(id_list.split_continuation(line[:end]))
                self._finish_pending()
                at = end
                self._after_list(line, at)
        elif self.region is None:
            if not line.strip():
                if not truncated:
                    self._end_element()
                return
            fence = _fence_opener(line)
            if fence is not None:
                character, length, info = fence
                self._end_element()
                word = _fence_word(info)
                self.region = _Region(
                    "verbatim",
                    _End("fence", character, length),
                    Element(
                        ElementKind.CODE,
                        language=code_language(word)
                        if word
                        else self.syntax.scope_language,
                    ),
                    line.lstrip()[:length],
                    self.row,
                )
                return
            marker = _list_marker(line)
            if marker is not None:
                ordered, at = marker
                self._start(Element(ElementKind.LIST_ITEM, ordered=ordered))
        while True:
            if self.region is not None:
                resume = self._in_region(line, at)
                if resume is None:
                    return
                at = resume
            content = self._scan(line, at)
            if content is None:
                return
            at = content

    def _ends_list(self, line: str, truncated: bool) -> bool:
        """Whether ``line`` ends the list a trace command continues before the list reads
        it: a blank line (not one a reference marker cut to nothing, which the cut
        ends), or a line whose first non-whitespace text is a named command or a region
        token."""
        text = line.lstrip()
        if not text:
            return not truncated
        start = len(line) - len(text)
        token = next_token(line, start, self.syntax)
        return (
            token is not None
            and token.start == start
            and token.kind in (TokenKind.NAMED, TokenKind.REGION)
        )

    def _in_region(self, line: str, at: int) -> int | None:
        """Read ``line`` from ``at`` inside the open region: the offset to go on from
        when the region ends on this line, ``None`` when the line is consumed."""
        region = self.region
        if region is None:
            return at
        if region.kind == "cond":
            start = at
            while (found := find_named(line, start, ("cond", "endcond"))) is not None:
                start = found[1]
                if found[2] == 0:
                    region.depth += 1
                else:
                    region.depth -= 1
                    if region.depth == 0:
                        self.region = None
                        return start
            return None
        end = region.end
        if end is None:
            return None
        if region.kind == "hidden":
            found_end = _find_end(line, at, end)
            if found_end is None:
                return None
            self.region = None
            return found_end[1]
        element = region.element
        if element is None:
            return None
        if end.kind == "fence":
            found_end = (
                (len(line), len(line))
                if _closes_fence(line, end.value, end.length)
                else None
            )
        else:
            found_end = _find_end(line, at, end)
        if found_end is None:
            element.raw.append(line[at:])
            return None
        if end.kind != "fence":
            element.raw.append(line[at : found_end[0]])
        self.region = None
        self.elements.append(element)
        return found_end[1]

    def _scan(self, line: str, at: int) -> int | None:
        """Read ``line`` from ``at`` token by token: where a region's content starts
        when one opens, ``None`` at the line's end."""
        while (token := next_token(line, at, self.syntax)) is not None:
            if token.start > at:
                self._prose(line, at, token.start)
            at = token.end
            kind = token.kind
            if kind is TokenKind.REGION:
                self.regions.append(
                    RegionToken(
                        token.flag, self.row, line[token.start] + line[token.start + 1]
                    )
                )
            elif kind is TokenKind.MATH_OPEN:
                self._end_element()
                self.region = _Region(
                    "verbatim",
                    _End("math", "}" if token.flag else "]"),
                    Element(ElementKind.MATH),
                    line[token.start : token.end],
                    self.row,
                )
                return _environment_end(line, token.end) if token.flag else token.end
            elif kind is TokenKind.NAMED and token.command is not None:
                at, opened = self._named(line, token, token.command)
                if opened:
                    return at
            else:
                piece, at = _inline_token(line, token, len(line))
                if piece is not None:
                    self.pieces.append(piece)
        if at < len(line):
            self._prose(line, at, len(line))
        return None

    def _prose(self, line: str, start: int, end: int) -> None:
        """The text of ``line`` from ``start`` to ``end`` as a piece of prose, and a
        warning for each unknown command in it that resembles a trace command
        (:func:`resembled_trace`)."""
        self.pieces.append(Piece(PieceKind.TEXT, line[start:end]))
        if not self.syntax.trace_commands:
            return
        for found in _SIGIL_NAME.finditer(line, start, end):
            if not may_start_command(line, found.start()):
                continue
            trace = resembled_trace(found.group(1), self.syntax)
            if trace is not None:
                self._issue(
                    IssueCode.UNKNOWN_COMMAND,
                    Messages.unknown_command(found.group(), trace),
                )

    def _named(self, line: str, token: Token, command: Command) -> tuple[int, bool]:
        """What the named command ``token`` does: where reading goes on, and whether a
        region opened (reading then goes on in it)."""
        spelling = line[token.start : token.end]
        kind = command.kind
        if kind is CommandKind.TRACE:
            end = self._trace(line, token)
            self._after_list(line, end)
            return end, False
        if kind is CommandKind.NEED_ID:
            return self._need_id(line, token), False
        if kind is CommandKind.GROUP:
            self.sections.append((self.index, token.start))
            return self._group(line, token, GroupKind(command.argument)), False
        if kind is CommandKind.INGROUP:
            end = argument_end(line, token.end, self.syntax)
            names = [
                name for name in _INGROUP_SEPARATOR.split(line[token.end : end]) if name
            ]
            if not names:
                self._issue(IssueCode.GROUP_NAME, Messages.group_name(spelling))
            self.ingroup.extend(names)
            return end, False
        if kind is CommandKind.NAME:
            self.member_group = True
            return argument_end(line, token.end, self.syntax), False
        if kind is CommandKind.FILE:
            if (
                command.argument != "package"
                or self.syntax.language == CommentType.python
            ):
                self.file = True
                self.sections.append((self.index, token.start))
            # One optional word, unless what follows is a command.
            word = word_at(line, token.end)
            if word is not None and not line.startswith(("@", "\\"), word[0]):
                return word[1], False
            return token.end, False
        if kind is CommandKind.COND:
            self.region = _Region("cond", depth=1)
            return token.end, True
        if kind is CommandKind.END_COND or kind is CommandKind.BARE:
            return token.end, False
        if kind is CommandKind.LABEL:
            return _label_end(line, token.end), False
        if kind is CommandKind.BLOCK:
            return self._block(line, token, command)
        if kind is CommandKind.INLINE and command.inline is not None:
            return self._inline(line, token, command.inline), False
        if kind is CommandKind.STRUCTURAL:
            self.sections.append((self.index, token.start))
        if kind is CommandKind.STRUCTURAL and self.structural is None:
            word = word_at(line, token.end)
            self.structural = StructuralCommand(
                token.name,
                spelling,
                None if word is None else line[word[0] : word[1]],
                self.row,
            )
            return (token.end if word is None else word[1]), False
        # An end command outside its region, a later structural command, any other.
        self.pieces.append(Piece(PieceKind.LITERAL, spelling))
        return token.end, False

    def _trace(self, line: str, token: Token) -> int:
        """A trace command: its list up to the next named command or region token,
        continued on the following lines when it runs to the line's end and leaves a
        ``[`` open. A line a reference marker cut does not run to its end: the
        references read the rest of it, so the list ends at the cut, on the command's
        line as on a line that continues the list."""
        end = argument_end(line, token.end, self.syntax)
        text = line[token.end : end]
        # a word that starts with ``@`` or ``\`` ends the list: it is a command, which
        # the line reads as such
        word = id_list.command_word(text)
        if word is not None:
            end = token.end + word
            text = text[:word]
        # the ``]`` that closes a list in the bracket form ends it: the rest of the line
        # is text, as after the ``]`` of a continued list
        closed = id_list.bracket_list_end(text)
        if closed is not None:
            end = token.end + closed
            text = text[:closed]
        pending = _Pending(
            token.name, id_list.split(text), self.row, line[token.start : token.end]
        )
        if end == len(line) and not self.cut and id_list.leaves_bracket_open(text):
            self.pending = pending
        else:
            self._finish_trace(pending)
        return end

    def _after_list(self, line: str, end: int) -> None:
        """After a trace command's list that ends at ``end`` on its row: when text
        follows on the row, the element ends, so that text starts a new paragraph of the
        body and never joins the title or the brief."""
        if self.pending is None and line[end:].strip():
            self._end_element()

    def _finish_pending(self, *, closed: bool = True) -> None:
        """End the continued list: ``closed`` when its ``]`` ended it."""
        pending, self.pending = self.pending, None
        if pending is not None:
            self._finish_trace(pending, closed=closed)

    def _finish_trace(self, trace: _Pending, *, closed: bool = True) -> None:
        """Keep a trace that names IDs; warn about one that names none, and about a
        continued list that ended without its ``]`` (not ``closed``)."""
        if not closed:
            self.issues.append(
                Issue(
                    IssueCode.UNCLOSED_LIST,
                    trace.row,
                    Messages.unclosed_list(trace.spelling),
                )
            )
        if trace.ids:
            self.traces.append(Trace(trace.command, tuple(trace.ids), trace.row))
        else:
            self.issues.append(
                Issue(
                    IssueCode.EMPTY_TRACE,
                    trace.row,
                    Messages.empty_trace(trace.spelling),
                )
            )

    def _need_id(self, line: str, token: Token) -> int:
        """``need_id``: the first word of its text, or of the text in the braces right
        after it."""
        spelling = line[token.start : token.end]
        end = argument_end(line, token.end, self.syntax)
        if self.need_id_seen:
            self._issue(IssueCode.NEED_ID, Messages.need_id_repeated(spelling))
            return end
        self.need_id_seen = True
        self.need_id_command = (spelling, self.row)
        text = line[token.end : end]
        after = ""
        if text.startswith("{"):
            words, _, after = text[1:].partition("}")
        else:
            words = text
        found = words.split()
        if not found:
            self._issue(IssueCode.NEED_ID, Messages.need_id_missing(spelling))
        else:
            self.need_id = found[0]
            if len(found) > 1 or after.strip():
                self._issue(IssueCode.NEED_ID, Messages.need_id_extra(spelling))
        return end

    def _group(self, line: str, token: Token, kind: GroupKind) -> int:
        """A group command: a name word and a title, the rest of the argument; only the
        block's first counts."""
        end = argument_end(line, token.end, self.syntax)
        if self.group is not None:
            return end
        word = word_at(line, token.end, end)
        if word is None:
            self._issue(
                IssueCode.GROUP_NAME,
                Messages.group_name(line[token.start : token.end]),
            )
        pieces = _inline_pieces(
            line, token.end if word is None else word[1], end, self.syntax
        )
        title = plain([pieces])
        self.group = GroupCommand(
            kind, None if word is None else line[word[0] : word[1]], title or None
        )
        return end

    def _block(self, line: str, token: Token, command: Command) -> tuple[int, bool]:
        """A block command: the element ends and a new one starts here, or a region
        opens."""
        spelling = line[token.start : token.end]
        after = token.end
        block = command.block
        if block is Block.BRIEF or block is Block.DETAILS:
            opening = Opening.BRIEF if block is Block.BRIEF else Opening.DETAILS
            self._start(Element(ElementKind.PARAGRAPH, opening=opening))
        elif block is Block.PARAM or block is Block.TPARAM:
            direction, names_start = (
                _direction(line, after) if block is Block.PARAM else (None, after)
            )
            head, resume = _names_head(line, names_start, direction)
            self._start(
                Element(
                    ElementKind.ITEM,
                    item_kind=ItemKind.PARAMETERS
                    if block is Block.PARAM
                    else ItemKind.TEMPLATE_PARAMETERS,
                    head=head,
                )
            )
            return resume, False
        elif block is Block.RETVAL or block is Block.EXCEPTION:
            word = word_at(line, after)
            value = "" if word is None else line[word[0] : word[1]]
            self._start(
                Element(
                    ElementKind.ITEM,
                    item_kind=ItemKind.RETURN_VALUES
                    if block is Block.RETVAL
                    else ItemKind.EXCEPTIONS,
                    head=[] if word is None else [_literal_or_text(value, value)],
                )
            )
            return (after if word is None else word[1]), False
        elif block is Block.RETURNS:
            self._start(Element(ElementKind.RETURNS))
        elif block is Block.DIRECTIVE:
            self._start(Element(ElementKind.DIRECTIVE, directive=command.directive))
        elif block is Block.PAR:
            self._start(Element(ElementKind.PAR))
        elif block is Block.FIELD:
            self._start(Element(ElementKind.FIELD, field_name=command.argument))
        elif block is Block.LIST_ITEM:
            self._start(Element(ElementKind.LIST_ITEM))
        elif block is Block.CODE:
            language, content = _code_language(line, after, self.syntax.scope_language)
            return self._open_verbatim(
                Element(ElementKind.CODE, language=language),
                _End("named", "endcode"),
                spelling,
                content,
            )
        elif block is Block.VERBATIM:
            if line[after:].strip() in _EMBED_RST:
                return self._open_verbatim(
                    Element(ElementKind.RAW),
                    _End("named", "endverbatim"),
                    spelling,
                    len(line),
                )
            return self._open_verbatim(
                Element(ElementKind.LITERAL),
                _End("named", "endverbatim"),
                spelling,
                after,
            )
        elif block is Block.DIAGRAM:
            return self._open_verbatim(
                Element(ElementKind.LITERAL),
                _End("named", command.argument),
                spelling,
                after,
            )
        elif block is Block.COPY:
            return self._copy(line, after), False
        else:  # ONLY, INTERNAL
            self._end_element()
            self.region = _Region(
                "hidden",
                _End("named", command.argument),
                opener=spelling,
                row=self.row,
                warn=block is not Block.INTERNAL,
            )
            return after, True
        return after, False

    def _copy(self, line: str, after: int) -> int:
        """``copydoc``, ``copybrief``, ``copydetails``: the element ends, and the word
        after the command (trimmed as an inline command's word is) is a see-also of
        its own, as an inline literal; nothing is copied. The command leaves with its
        whole word, and the text after it on the line starts a new paragraph; with no
        word it writes nothing."""
        self._end_element()
        word = word_at(line, after)
        if word is None:
            return after
        trimmed = trim_word(line[word[0] : word[1]])
        if trimmed:
            self.elements.append(
                Element(
                    ElementKind.DIRECTIVE,
                    lines=[[_literal_or_text(trimmed, trimmed)]],
                    directive=_SEE_ALSO,
                )
            )
        return word[1]

    def _open_verbatim(
        self, element: Element, end: _End, opener: str, content: int
    ) -> tuple[int, bool]:
        """End the element and open a verbatim region whose content starts at
        ``content``."""
        self._end_element()
        self.region = _Region("verbatim", end, element, opener, self.row)
        return content, True

    def _inline(self, line: str, token: Token, inline: Inline) -> int:
        """An inline command: where reading goes on."""
        after = token.end
        if inline is Inline.DROP:
            return after
        word = word_at(line, after)
        if word is None:
            return after
        if inline is Inline.LINK:
            return word[1]
        raw = line[word[0] : word[1]]
        trimmed = trim_word(raw)
        if not trimmed:
            return after
        if inline is Inline.EMPHASIS:
            piece = Piece(PieceKind.EMPHASIS, trimmed)
        elif inline is Inline.STRONG:
            piece = Piece(PieceKind.STRONG, trimmed)
        else:
            if inline is Inline.REF and len(trimmed) == len(raw):
                quoted = _quoted_text(line, word[1])
                if quoted is not None:
                    self.pieces.append(Piece(PieceKind.TEXT, quoted[0]))
                    return quoted[1]
            piece = _literal_or_text(trimmed, trimmed)
        self.pieces.append(piece)
        return word[0] + len(trimmed)

    def _start(self, element: Element) -> None:
        """End the element (as a block command does) and start ``element``."""
        self._end_element()
        self.current = element
        self.fresh = True

    def _flush(self) -> None:
        """Give the line's pieces so far to the open element (a new paragraph when none
        is open). An element that started on this line keeps the line even when empty;
        any other line that is empty is dropped."""
        pieces, self.pieces = self.pieces, []
        fresh, self.fresh = self.fresh, False
        if fresh:
            if self.current is not None:
                self.current.lines.append(pieces)
            return
        if all(_is_blank(piece) for piece in pieces):
            return
        if self.current is not None:
            self.current.lines.append(pieces)
        else:
            self.current = Element(ElementKind.PARAGRAPH, lines=[pieces])

    def _end_element(self) -> None:
        """End the open element: the line's pieces so far go to it first."""
        self._flush()
        if self.current is not None:
            self.elements.append(self.current)
            self.current = None

    def _issue(self, code: IssueCode, message: str) -> None:
        """Warn at the row being read."""
        self.issues.append(Issue(code, self.row, message))


_SIGIL_NAME = re.compile(r"[@\\]([A-Za-z0-9_]+)")
"""A sigil and the name after it: in prose, an unknown command (a known one would have
been read as a token)."""

MIN_RESEMBLING = 4
"""The shortest unknown command name that is compared with the trace commands."""

MAX_DISTANCE = 2
"""How many single-character edits apart an unknown command may be from a trace
command it resembles."""

SHARED_PREFIX = 5
"""How many first characters an unknown command and a trace command share when it
resembles it whatever the edits (``satisfy``, ``satisfies``)."""


def resembled_trace(name: str, syntax: Syntax) -> str | None:
    """The configured trace command an unknown command ``name`` resembles, if any.

    ``name`` (at least :data:`MIN_RESEMBLING` characters) resembles a trace command when
    the two are at most :data:`MAX_DISTANCE` edits apart (:func:`edit_distance`), or
    share their first :data:`SHARED_PREFIX` characters; of several, the fewest edits
    apart, then the first configured. Compared as written (ASCII, case sensitive).
    """
    if len(name) < MIN_RESEMBLING:
        return None
    best: tuple[int, str] | None = None
    for trace in syntax.trace_commands:
        command = trace.command
        distance = edit_distance(name, command)
        prefix = (
            len(name) >= SHARED_PREFIX
            and len(command) >= SHARED_PREFIX
            and name[:SHARED_PREFIX] == command[:SHARED_PREFIX]
        )
        if (distance <= MAX_DISTANCE or prefix) and (
            best is None or distance < best[0]
        ):
            best = (distance, command)
    return None if best is None else best[1]


def _inline_token(line: str, token: Token, limit: int) -> tuple[Piece | None, int]:
    """The piece an inline-level token gives (a code span, inline math, an escape,
    backslash-space, a stray math end), and where reading goes on; ``limit`` bounds the
    search for inline math's end."""
    written = line[token.start : token.end]
    kind = token.kind
    if kind is TokenKind.CODE_SPAN:
        start, end = token.content
        return _literal_or_text(line[start:end], written), token.end
    if kind is TokenKind.ESCAPE:
        return Piece(PieceKind.ESCAPE, token.text), token.end
    if kind is TokenKind.SPACE:
        return _SPACE, token.end
    if kind is TokenKind.INLINE_MATH:
        close = find_math_end(line, token.end, "$", limit)
        if close is None:
            return Piece(PieceKind.TEXT, written), token.end
        content = line[token.end : close[0]].strip()
        if not content:
            return None, close[1]
        if "`" in content or content.endswith("\\"):
            return Piece(PieceKind.TEXT, line[token.start : close[1]]), close[1]
        return Piece(PieceKind.MATH, content), close[1]
    # Not inline-level: written as it stands (only a group title, which no named
    # command or region token reaches, asks about these).
    return Piece(PieceKind.LITERAL, written), token.end


def _inline_pieces(line: str, start: int, end: int, syntax: Syntax) -> list[Piece]:
    """The pieces of ``line`` between ``start`` and ``end``, which hold no named command
    and no region token (a group command's title)."""
    bounded = line[:end]
    pieces: list[Piece] = []
    at = start
    while (token := next_token(bounded, at, syntax)) is not None:
        if token.start > at:
            pieces.append(Piece(PieceKind.TEXT, bounded[at : token.start]))
        piece, at = _inline_token(bounded, token, end)
        if piece is not None:
            pieces.append(piece)
    if at < end:
        pieces.append(Piece(PieceKind.TEXT, bounded[at:]))
    return pieces


def _literal_or_text(content: str, written: str) -> Piece:
    """An inline literal of ``content`` when it can be one, else ``written`` as prose: a
    literal's content is not empty, holds no backtick, does not start or end with
    whitespace and does not end with a backslash."""
    if (
        content
        and "`" not in content
        and not content[0].isspace()
        and not content[-1].isspace()
        and not content.endswith("\\")
    ):
        return Piece(PieceKind.LITERAL, content)
    return Piece(PieceKind.TEXT, written)


def _quoted_text(line: str, start: int) -> tuple[str, int] | None:
    """A reference's text: whitespace after ``start``, then the text between a ``"``
    and the next ``"`` on the line, when it is not blank; and where reading goes on."""
    rest = line[start:]
    opening = start + len(rest) - len(rest.lstrip())
    if not line.startswith('"', opening):
        return None
    close = line.find('"', opening + 1)
    if close == -1:
        return None
    text = line[opening + 1 : close]
    return (text, close + 1) if text.strip() else None


def _direction(line: str, after: int) -> tuple[list[str] | None, int]:
    """A parameter's direction: the parts between a ``[`` right after the command and
    the first ``]`` on the line, split on ``,`` and trimmed, empty parts dropped; and
    where the names start."""
    if not line.startswith("[", after):
        return None, after
    close = line.find("]", after + 1)
    if close == -1:
        return None, after
    parts = [part.strip() for part in line[after + 1 : close].split(",")]
    return [part for part in parts if part], close + 1


def _names_head(
    line: str, start: int, direction: list[str] | None
) -> tuple[list[Piece], int]:
    """A parameter item's head: the names (the next word split on ``,``, empty pieces
    dropped) as literals joined by ``, ``, then the direction's parts in parentheses;
    and where the item's text starts."""
    word = word_at(line, start)
    head: list[Piece] = []
    if word is not None:
        for name in line[word[0] : word[1]].split(","):
            if not name:
                continue
            if head:
                head.append(Piece(PieceKind.TEXT, ", "))
            head.append(_literal_or_text(name, name))
    if direction:
        head.append(Piece(PieceKind.TEXT, " (" if head else "("))
        for index, part in enumerate(direction):
            if index:
                head.append(Piece(PieceKind.TEXT, ", "))
            head.append(Piece(PieceKind.TEXT, part))
        head.append(Piece(PieceKind.TEXT, ")"))
    return head, (start if word is None else word[1])


def _code_language(line: str, after: int, scope_language: str) -> tuple[str, int]:
    """A code command's language, from the braces right after it (the text up to the
    first ``}`` on the line, trimmed, one leading ``.`` removed; empty or absent, the
    scope language), and where the code starts."""
    if not line.startswith("{", after):
        return scope_language, after
    close = line.find("}", after + 1)
    if close == -1:
        return scope_language, after
    word = line[after + 1 : close].strip().removeprefix(".")
    return (code_language(word) if word else scope_language), close + 1


def _environment_end(line: str, after: int) -> int:
    """Where a math block with an environment starts: past the environment name (up to
    the first ``}`` on the line) and one ``{`` right after it."""
    close = line.find("}", after)
    if close == -1:
        return after
    return close + 2 if line.startswith("{", close + 1) else close + 1


def _label_end(line: str, after: int) -> int:
    """Where reading goes on after a conditional's label: one word, or a parenthesised
    label up to the ``)`` that balances its ``(`` (or the line's end)."""
    word = word_at(line, after)
    if word is None:
        return after
    if not line.startswith("(", word[0]):
        return word[1]
    depth = 0
    for offset in range(word[0], len(line)):
        character = line[offset]
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return offset + 1
    return len(line)


def _find_end(line: str, at: int, end: _End) -> tuple[int, int] | None:
    """Where a region ends on ``line`` at or after ``at``."""
    if end.kind == "named":
        found = find_named(line, at, (end.value,))
        return None if found is None else (found[0], found[1])
    if end.kind == "math":
        return find_math_end(line, at, end.value)
    return None


def _fence_opener(line: str) -> tuple[str, int, str] | None:
    """A fence that opens a code region: the line, left-stripped, starts with three or
    more backticks or tildes, and a backtick fence's rest holds no backtick. The fence
    character, its length and the rest, stripped."""
    text = line.lstrip()
    if not text or text[0] not in "`~":
        return None
    fence = text[0]
    length = len(text) - len(text.lstrip(fence))
    info = text[length:].strip()
    if length < 3 or (fence == "`" and "`" in info):
        return None
    return fence, length, info


def _fence_word(info: str) -> str:
    """A fence's word: the first word of its rest, with one leading ``{``, then one
    leading ``.``, then one trailing ``}`` removed."""
    words = info.split(maxsplit=1)
    word = words[0] if words else ""
    return word.removeprefix("{").removeprefix(".").removesuffix("}")


def _closes_fence(line: str, fence: str, length: int) -> bool:
    """Whether ``line``, stripped, is a run of at least ``length`` of ``fence`` and
    nothing else: the fence that closes a code region."""
    text = line.strip()
    return len(text) >= length and not text.strip(fence)


def _list_marker(line: str) -> tuple[bool, int] | None:
    """A list-item line: after its leading whitespace, ``-#``, ``-``, ``*``, ``+``, or
    ASCII digits and ``.``, then a space or a tab. Whether the list is ordered, and
    where the item's text starts."""
    text = line.lstrip()
    lead = len(line) - len(text)
    if text.startswith("-#"):
        ordered, length = True, 2
    elif text.startswith(("-", "*", "+")):
        ordered, length = False, 1
    else:
        found = _DIGITS.match(text)
        digits = 0 if found is None else found.end()
        if digits == 0 or not text.startswith(".", digits):
            return None
        ordered, length = True, digits + 1
    if text.startswith((" ", "\t"), length):
        return ordered, lead + length
    return None


# --------------------------------------------------------------------------------------
# The title


_SENTENCE_END = re.compile(r"[.!?]")


# @Doxygen block title, IMPL_DOXYGEN_TITLE_1, impl, [FE_DOXYGEN_NEEDS]
def _take_title(elements: list[Element], group_title: str | None) -> Title | None:
    """The title of the block whose body is ``elements`` and whose group command's title
    is ``group_title``; the brief or the sentence it takes leaves ``elements``."""
    if group_title is not None:
        return Title(group_title, TitleFrom.GROUP)
    for index, element in enumerate(elements):
        if element.kind is ElementKind.PARAGRAPH and element.opening is Opening.BRIEF:
            del elements[index]
            text = plain(element.lines)
            if text:
                return Title(text, TitleFrom.BRIEF)
            break
    first = next((element for element in elements if element.writes_something()), None)
    if (
        first is None
        or first.kind is not ElementKind.PARAGRAPH
        or first.opening is Opening.BRIEF
    ):
        return None
    sentence, rest = _split_sentence(first.lines)
    text = plain(sentence)
    if not text:
        return None
    first.lines = rest
    return Title(text, TitleFrom.SENTENCE)


def _split_sentence(
    lines: list[list[Piece]],
) -> tuple[list[list[Piece]], list[list[Piece]]]:
    """A paragraph's lines split after its first sentence: the sentence's lines, and
    the lines that remain, the rest of the sentence's last line first (its leading
    whitespace goes when the line is written)."""
    for row, line in enumerate(lines):
        found = _sentence_end(line)
        if found is None:
            continue
        index, end = found
        text = line[index].text
        sentence = [*lines[:row], [*line[:index], Piece(PieceKind.TEXT, text[:end])]]
        rest_line = [Piece(PieceKind.TEXT, text[end:])] if end < len(text) else []
        rest_line.extend(line[index + 1 :])
        return sentence, [rest_line, *lines[row + 1 :]]
    return lines, []


def _sentence_end(line: list[Piece]) -> tuple[int, int] | None:
    """Where the first sentence of ``line`` ends: the index of the text piece and the
    offset in it just past the ``.``, ``!`` or ``?`` that ends it.

    Only text pieces are read (a code span, an inline command's argument, an escape
    never end a sentence). The character must be followed by whitespace in its piece,
    or be its piece's last character and be followed by a text piece that starts with
    whitespace or by nothing (the line's end); backslash-space after it keeps the
    sentence going.
    """
    for index, piece in enumerate(line):
        if piece.kind is not PieceKind.TEXT:
            continue
        text = piece.text
        for found in _SENTENCE_END.finditer(text):
            end = found.end()
            if end < len(text):
                followed = text[end].isspace()
            elif index + 1 == len(line):
                followed = True
            else:
                after = line[index + 1]
                followed = after.kind is PieceKind.TEXT and after.text[:1].isspace()
            if followed:
                return index, end
    return None


def plain(lines: Iterable[Sequence[Piece]]) -> str:
    """Lines of pieces as a title's plain text: each piece's text (an inline construct's
    argument, an escape's characters, backslash-space a space), the lines joined by a
    space, every run of whitespace one space, trimmed, and one trailing ``.`` removed
    unless the text ends in ``..``."""
    text = " ".join(
        " ".join("".join(piece.text for piece in line) for line in lines).split()
    )
    if text.endswith(".") and not text.endswith(".."):
        return text[:-1]
    return text


# --------------------------------------------------------------------------------------
# Writing reStructuredText


_ESCAPED = frozenset("\\*`_|")
"""The characters prose escapes everywhere."""

_ESCAPE = re.compile(r"([\\*`_|])")

_LINE_START = frozenset("-+#>:(/=\u2022\u2023\u2043")
"""The characters a line of prose is guarded at the start against (besides ``..``):
bullets, enumerators, field, option and table markers, block quotes."""

_MARKUP_OPENERS = frozenset("'\"([{<-/:")
"""The characters before inline markup that need no backslash-space before it."""

_MARKUP_CLOSERS = frozenset("'\")]}>-/:.,;!?\\")
"""The characters after inline markup that need no backslash-space after it."""

_ROMAN = re.compile(r"[ivxlcdmIVXLCDM]*")


def _escape(text: str) -> str:
    """``text`` escaped as prose."""
    return _ESCAPE.sub(r"\\\1", text)


def _first_written(piece: Piece) -> str | None:
    """The first character the piece writes."""
    kind = piece.kind
    if kind is PieceKind.TEXT:
        if not piece.text:
            return None
        first = piece.text[0]
        return "\\" if first in _ESCAPED else first
    if kind is PieceKind.ESCAPE:
        return "\\"
    if kind is PieceKind.SPACE:
        return " "
    if kind is PieceKind.LITERAL:
        return "`"
    if kind is PieceKind.MATH:
        return ":"
    return "*"


# @Doxygen body as reStructuredText, IMPL_DOXYGEN_RST_1, impl, [FE_DOXYGEN_NEEDS]
def prose_line(pieces: Sequence[Piece]) -> str | None:
    """One prose line as reStructuredText; ``None`` when nothing is left of it.

    1. The pieces lose whitespace at both ends (whitespace-only text and backslash-space
       pieces there are dropped).
    2. Text is escaped: a backslash goes before each backslash, star, backtick,
       underscore and bar. An escape is a backslash before each of its characters;
       backslash-space is a space.
    3. Inline markup gets a backslash-space before it when the character written before
       it is not whitespace or one of the openers, and after it when the next character
       written is not whitespace or one of the closers (after inline math a colon is
       none: it would start a second role); the line's ends count as whitespace.
    4. The line's leading text (its text pieces up to the first other piece) guards the
       line's start: a backslash goes before the first character when that character
       starts block markup, or when the whole line is that text and is one ASCII
       punctuation character repeated (one not escaped already); a backslash goes before
       the ``.`` or ``)`` of an enumerator the leading text starts with.
    5. The trailing text (its text pieces after the last other piece) ending in two
       colons makes the line end in a colon, a backslash and a colon.
    6. A line written as one backslash repeated (a text backslash, or the escapes of a
       backslash) is written after a backslash-space, which reStructuredText removes.
    """
    kept = [index for index, piece in enumerate(pieces) if not _is_blank(piece)]
    if not kept:
        return None
    line = list(pieces[kept[0] : kept[-1] + 1])
    if line[0].kind is PieceKind.TEXT:
        line[0] = Piece(PieceKind.TEXT, line[0].text.lstrip())
    if line[-1].kind is PieceKind.TEXT:
        line[-1] = Piece(PieceKind.TEXT, line[-1].text.rstrip())
    out = ""
    for index, piece in enumerate(line):
        kind = piece.kind
        if kind is PieceKind.TEXT:
            out += _escape(piece.text)
        elif kind is PieceKind.ESCAPE:
            out += "".join("\\" + character for character in piece.text)
        elif kind is PieceKind.SPACE:
            out += " "
        else:
            if out and not out[-1].isspace() and out[-1] not in _MARKUP_OPENERS:
                out += "\\ "
            if kind is PieceKind.LITERAL:
                out += f"``{piece.text}``"
            elif kind is PieceKind.EMPHASIS:
                out += f"*{_escape(piece.text)}*"
            elif kind is PieceKind.STRONG:
                out += f"**{_escape(piece.text)}**"
            else:
                out += f":math:`{piece.text}`"
            if index + 1 < len(line):
                after = _first_written(line[index + 1])
                if (
                    after is not None
                    and not after.isspace()
                    and (
                        after not in _MARKUP_CLOSERS
                        # A colon after inline math would start a second role.
                        or (kind is PieceKind.MATH and after == ":")
                    )
                ):
                    out += "\\ "
    trailing: list[str] = []
    for piece in reversed(line):
        if piece.kind is not PieceKind.TEXT:
            break
        trailing.append(piece.text)
    if "".join(reversed(trailing)).endswith("::"):
        out = out[:-1] + "\\:"
    leading: list[str] = []
    for piece in line:
        if piece.kind is not PieceKind.TEXT:
            break
        leading.append(piece.text)
    guard = _line_start_escape("".join(leading), len(leading) == len(line))
    if guard is not None:
        out = out[:guard] + "\\" + out[guard:]
    if out and not out.strip("\\"):
        # A line of backslashes alone would read as an adornment or a transition:
        # backslash-space, which reStructuredText removes, goes first.
        out = "\\ " + out
    return out


def _line_start_escape(leading: str, whole: bool) -> int | None:
    """Where a backslash goes in the written line (step 4 of :func:`prose_line`), from
    its leading text; ``whole`` when the line is that text alone. Only characters that
    prose does not escape are guarded, so the leading text's offsets are the written
    line's up to the guarded character."""
    if not leading:
        return None
    first = leading[0]
    if first in _LINE_START or leading.startswith(".."):
        return 0
    if (
        whole
        and first in string.punctuation
        and first not in _ESCAPED
        and not leading.strip(first)
    ):
        return 0
    return _enumerator_end(leading)


def _enumerator_end(text: str) -> int | None:
    """The offset of the ``.`` or ``)`` of the enumerator ``text`` starts with: ASCII
    digits, one ASCII letter, or Roman numeral letters, then ``.`` or ``)``, then
    whitespace or the text's end."""
    digits = _DIGITS.match(text)
    roman = _ROMAN.match(text)
    candidates = (
        0 if digits is None else digits.end(),
        1 if text[0] in string.ascii_letters else 0,
        0 if roman is None else roman.end(),
    )
    for length in candidates:
        if length and text.startswith((".", ")"), length):
            after = text[length + 1 : length + 2]
            if not after or after.isspace():
                return length
    return None


def _nest_lists(elements: Sequence[Element]) -> list[Element]:
    """The elements with each run of list items that directly follows an item (a
    parameter, a template parameter, a return value, an exception; elements that write
    nothing passed over) moved into that item (:attr:`Element.nested`): Doxygen keeps
    such a list in the item's description, and written after it on its own the list
    would read as more items of the rubric."""
    kept: list[Element] = []
    owner: Element | None = None
    for element in elements:
        if not element.writes_something():
            continue
        if element.kind is ElementKind.LIST_ITEM and owner is not None:
            owner.nested.append(element)
            continue
        owner = element if element.kind is ElementKind.ITEM else None
        kept.append(element)
    return kept


def render(elements: Sequence[Element]) -> str:
    """The body: ``elements`` written out and laid out."""
    parts: list[str] = []
    previous: tuple[str, object] | None = None
    nested_before = False
    for element in _nest_lists(elements):
        written = _write(element)
        if written is None:
            continue
        kind, key, text = written
        if previous is not None and kind != "block" and previous == (kind, key):
            # an item that ends with its list is set off from the next by a blank line
            parts.append("\n\n" if nested_before else "\n")
            parts.append(text)
        else:
            if previous is not None:
                parts.append("\n\n")
            if kind == "item" and isinstance(key, ItemKind):
                parts.append(f".. rubric:: {key.value}\n\n")
            parts.append(text)
        previous = (kind, key)
        nested_before = bool(element.nested)
    return "".join(parts)


def _indented(lines: Sequence[str], indent: str) -> str:
    """Each of ``lines`` on a line of its own, indented by ``indent`` (an empty line
    stays empty)."""
    return "".join(f"\n{indent}{line}" if line else "\n" for line in lines)


def _write(element: Element) -> tuple[str, object, str] | None:
    """What ``element`` writes: its layout kind (a block of its own, an item under a
    rubric, a list item), what makes consecutive ones one run, and its text."""
    kind = element.kind
    if kind is ElementKind.PARAGRAPH:
        return "block", None, "\n".join(element.text())
    if kind is ElementKind.ITEM:
        head = prose_line(element.head) or ""
        text = element.text()
        line = f"- {head}"
        if text:
            if head:
                line += ": "
            line += text[0] + _indented(text[1:], "  ")
        if element.nested:
            # the item's list, one level deeper: indented to the item's text, after a
            # blank line
            line = line.rstrip() + "\n" + _indented(_list_lines(element.nested), "  ")
        return "item", element.item_kind, line
    if kind is ElementKind.RETURNS:
        text = element.text()
        rubric = ".. rubric:: Returns"
        return "block", None, rubric + "\n\n" + "\n".join(text) if text else rubric
    if kind is ElementKind.DIRECTIVE:
        directive = element.directive
        if directive is None:
            return None
        text = element.text()
        if not text:
            return "block", None, f".. rubric:: {directive.title}"
        return "block", None, directive.opening + "\n" + _indented(text, "   ")
    if kind is ElementKind.PAR:
        title = prose_line(element.lines[0]) if element.lines else None
        rest = "\n".join(element.text(1))
        if title is None:
            return "block", None, rest
        return "block", None, f".. rubric:: {title}" + (f"\n\n{rest}" if rest else "")
    if kind is ElementKind.FIELD:
        text = element.text()
        if not text:
            return None
        return (
            "block",
            None,
            f":{element.field_name}: {text[0]}" + _indented(text[1:], "   "),
        )
    if kind is ElementKind.LIST_ITEM:
        text = element.text()
        if not text:
            return None
        marker, indent = ("#. ", "   ") if element.ordered else ("- ", "  ")
        return "list", element.ordered, marker + text[0] + _indented(text[1:], indent)
    if kind is ElementKind.RAW:
        lines = _code_lines(element.raw)
        return None if lines is None else ("block", None, "\n".join(lines))
    opening = {
        ElementKind.CODE: f".. code-block:: {element.language}",
        ElementKind.LITERAL: "::",
        ElementKind.MATH: ".. math::",
    }[kind]
    lines = _code_lines(element.raw)
    if lines is None:
        return None
    return "block", None, opening + "\n" + _indented(lines, "   ")


def _list_lines(items: Sequence[Element]) -> list[str]:
    """List items written as lists, each line on its own: consecutive items of one
    marker kind one list, a blank line between two lists."""
    lines: list[str] = []
    previous: bool | None = None
    for item in items:
        text = item.text()
        if not text:
            continue
        if previous is not None and previous != item.ordered:
            lines.append("")
        marker, indent = ("#. ", "   ") if item.ordered else ("- ", "  ")
        lines.append(marker + text[0])
        lines.extend(indent + line for line in text[1:])
        previous = item.ordered
    return lines


@dataclass(frozen=True)
class MemberItem:
    """One documented member (a data member or an enumerator) as its parent's record
    lists it."""

    head: str
    """Its declaration on one line (or its name), written as an inline literal."""
    text: str | None
    """Its block's title by the brief or the sentence rule, plain text; ``None`` when
    neither gives one."""
    body: str
    """The rest of its block, as reStructuredText; ``""`` when nothing is left."""


# @A documented parent lists its documented members, IMPL_DOXYGEN_MEMBERS_1, impl, [FE_DOXYGEN_NEEDS]
def members_rubric(title: str, members: Sequence[MemberItem]) -> str:
    """A documented parent's members under ``.. rubric:: {title}`` and one blank line:
    one item per member, ``- `` and its head as an inline literal (as ``@c`` writes one;
    as prose when it cannot be one), then, when it has a title, ``: `` and the title
    written as one prose line; when its body is not empty, a blank line and the body
    follow, each non-empty line indented two spaces. The items follow one another with
    no blank line between, except after an item with a body.

    :param title: The rubric's title (``Members``, ``Enumerators``).
    :param members: The members, in source order.
    """
    lines = [f".. rubric:: {title}", ""]
    after_body = False
    for member in members:
        if after_body:
            lines.append("")
        line = "- " + (prose_line([_literal_or_text(member.head, member.head)]) or "")
        text = (
            prose_line([Piece(PieceKind.TEXT, member.text)])
            if member.text is not None
            else None
        )
        if text:
            line += f": {text}"
        lines.append(line)
        after_body = bool(member.body)
        if member.body:
            lines.append("")
            lines.extend(f"  {row}" if row else "" for row in member.body.split("\n"))
    return "\n".join(lines)


TAB_STOP = 8
"""Every how many columns a tab in a verbatim line stops, as docutils reads a tab."""


def _code_lines(raw: Sequence[str]) -> list[str] | None:
    """A verbatim region's lines as written out: each has its tabs expanded to stops
    every :data:`TAB_STOP` columns (the columns counted in characters from the line's
    start, so no tab reaches the body) and loses trailing whitespace, leading and
    trailing empty lines are dropped, and the rest are dedented by their common leading
    spaces. ``None`` when no line is left."""
    lines = [line.expandtabs(TAB_STOP).rstrip() for line in raw]
    kept = [index for index, line in enumerate(lines) if line]
    if not kept:
        return None
    lines = lines[kept[0] : kept[-1] + 1]
    common = min(len(line) - len(line.lstrip(" ")) for line in lines if line)
    return [line[common:] if line else line for line in lines]


_CODE_LANGUAGES: dict[str, str] = {
    "c": "c",
    "h": "c",
    **dict.fromkeys(("cpp", "cc", "cxx", "hpp", "hh", "hxx"), "cpp"),
    "py": "python",
    "python": "python",
    "cs": "csharp",
    "csharp": "csharp",
    "vhd": "vhdl",
    "vhdl": "vhdl",
    "js": "javascript",
    "javascript": "javascript",
    "ts": "typescript",
    "typescript": "typescript",
    "rs": "rust",
    "rust": "rust",
    "sh": "bash",
    "bash": "bash",
    "json": "json",
    "xml": "xml",
    "yaml": "yaml",
    "yml": "yaml",
}


def code_language(word: str) -> str:
    """The ``code-block`` language a fence word or a code command's braces name: looked
    up as a file extension, then accepted when it is one of the languages the extensions
    name, else ``text``. Compared as written, so another case is ``text``."""
    return _CODE_LANGUAGES.get(word, "text")


_ENTITY = re.compile(r"&(?:lt|gt|amp|quot|apos);")

_ENTITIES = {"&lt;": "<", "&gt;": ">", "&amp;": "&", "&quot;": '"', "&apos;": "'"}

_TAG_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]*")
"""An XML tag's name."""

_ATTRIBUTE = re.compile(
    r"""([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)')"""
)
"""An XML attribute and its value, in double or single quotes."""

_XML_BLOCKS: dict[str, tuple[str, str | None]] = {
    "param": ("@param", "name"),
    "typeparam": ("@tparam", "name"),
    "returns": ("@return", None),
    "exception": ("@throws", "cref"),
    "remarks": ("@details", None),
    "example": ("@details", None),
}
"""The C# elements written as a block command, by their opening tag: the command, and
the attribute whose value is its first word (the parameter's name, the exception's
type). The closing tag is removed."""

_XML_REFERENCES: dict[str, tuple[str, ...]] = {
    "see": ("cref", "langword"),
    "seealso": ("cref", "langword"),
    "paramref": ("name",),
    "typeparamref": ("name",),
}
"""The C# elements that name something, written as a code span of the value of the
first of these attributes they carry, when they close themselves (``<see cref="X"/>``);
any other such tag is removed."""


def _xml_tag(
    line: str, opening: int
) -> tuple[int, str, bool, bool, dict[str, str]] | None:
    """The XML tag that starts at ``opening`` (a ``<``): where it ends (one past its
    ``>``), its name, whether it closes (``</``), whether it closes itself (``/>``),
    and its attributes; ``None`` when no tag starts there (``<``, an optional ``/``,
    an ASCII letter, then any characters but ``>`` up to the next ``>`` on the line)."""
    name_at = opening + 1
    closing = line.startswith("/", name_at)
    name_at += closing
    close = line.find(">", name_at)
    if close == -1 or name_at >= len(line) or line[name_at] not in string.ascii_letters:
        return None
    inside = line[name_at:close]
    found = _TAG_NAME.match(inside)
    name = found.group() if found is not None else ""
    attributes = {
        match.group(1): match.group(2) if match.group(2) is not None else match.group(3)
        for match in _ATTRIBUTE.finditer(inside, len(name))
    }
    return close + 1, name, closing, inside.rstrip().endswith("/"), attributes


# @C# XML documentation read as Doxygen commands, IMPL_DOXYGEN_CSHARP_1, impl, [FE_DOXYGEN_NEEDS]
def without_xml(line: str) -> str:
    """A C# block's line before anything else is read: its XML documentation tags
    written as the Doxygen commands that mean the same, every other tag removed, a line
    this leaves whitespace-only made blank, the five entities decoded in one pass from
    left to right, and trailing whitespace removed.

    A tag is ``<``, an optional ``/``, an ASCII letter, then any characters but ``>`` up
    to the next ``>`` on the line, read from left to right. Its name is the run of
    ``[A-Za-z0-9_.:-]`` after the letter's position, its attributes ``name="value"`` (or
    single quotes) after the name:

    - ``<param name="x">``, ``<typeparam name="T">``, ``<returns>``,
      ``<exception cref="E">``, ``<remarks>`` and ``<example>`` become the commands
      ``param x``, ``tparam T``, ``return``, ``throws E``, ``details`` and ``details``
      (with their sigil), a space before the command unless it starts the line or
      follows whitespace, and one after it; the attribute's value is the command's first
      word, and a ``param``,
      ``typeparam`` or ``exception`` tag whose attribute is missing or not one word is
      removed as any other tag; their closing tags are removed;
    - ``<code>`` and ``</code>`` become ``@code`` and ``@endcode``, spaced the same way;
    - ``<c>`` and ``</c>`` become a backtick each, so the text between is a code span;
    - a ``see``, ``seealso``, ``paramref`` or ``typeparamref`` tag that closes itself
      becomes a code span (one backtick on each side) of the value of its ``cref`` or
      ``langword`` (``name`` for the two ``ref`` tags; the first present), and is
      removed without one;
    - every other tag is removed (``<summary>``, ``<para>``, ``<list>``, …), its text
      kept, so a summary stays the paragraph whose first sentence is the title.
    """
    if "<" not in line and "&" not in line:
        return line
    parts: list[str] = []
    kept = 0
    at = 0

    def spaced(command: str) -> str:
        written = "".join(parts)
        before = "" if not written or written[-1].isspace() else " "
        return f"{before}{command} "

    while (opening := line.find("<", at)) != -1:
        tag = _xml_tag(line, opening)
        if tag is None:
            at = opening + 1
            continue
        end, name, closing, self_closing, attributes = tag
        parts.append(line[kept:opening])
        kept = at = end
        if name in _XML_BLOCKS:
            command, attribute = _XML_BLOCKS[name]
            value = "" if attribute is None else attributes.get(attribute, "")
            if attribute is None:
                if not closing:
                    parts.append(spaced(command))
            elif not closing and value.split() == [value]:
                # the command's first word is the value; without one word to give,
                # the tag is removed as any other
                parts.append(spaced(f"{command} {value}"))
        elif name == "code":
            parts.append(spaced("@endcode" if closing else "@code"))
        elif name == "c":
            if not self_closing:
                parts.append("`")
        elif name in _XML_REFERENCES and self_closing and not closing:
            value = next(
                (
                    attributes[key]
                    for key in _XML_REFERENCES[name]
                    if attributes.get(key)
                ),
                None,
            )
            if value is not None:
                parts.append(f"`{value}`")
    parts.append(line[kept:])
    untagged = "".join(parts)
    if not untagged.strip():
        return ""
    return _ENTITY.sub(lambda entity: _ENTITIES[entity.group()], untagged).rstrip()


# --------------------------------------------------------------------------------------
# The entry points


def parse(lines: Sequence[LogicalLine], syntax: Syntax) -> ParsedBlock:
    """Read one block's lines: its commands, title and body.

    Before anything else, a C# block's lines lose their XML tags and decode five
    entities, and every line is cut at its first reference-marker match (the marker's
    text leaves the body); then the lines are read once, the title is picked, and the
    rest is written as reStructuredText.

    :param lines: The block's lines, as :func:`~sphinx_codelinks.analyse.doxygen.
        block_lines` makes them; only their rows and texts are read.
    :param syntax: What the block is read with.
    :return: The block as read.
    """
    return _parse_with_sections(lines, syntax)[0]


@dataclass(frozen=True)
class Section:
    """One section of a block (:func:`parse_sections`)."""

    lines: list[LogicalLine]
    """Its lines: the block's, from the line its section command stands on (that line
    from the command on, its column moved past what it lost) to the line before the
    next section command's (that line up to the next command, trailing whitespace
    dropped, left out when nothing else is on it); the first section starts at the
    block's first line."""
    parsed: ParsedBlock
    """What its lines hold."""


# @A block split at its section commands, IMPL_DOXYGEN_SECTIONS_1, impl, [FE_DOXYGEN_NEEDS]
def parse_sections(lines: Sequence[LogicalLine], syntax: Syntax) -> list[Section]:
    """A block's sections: a block holding two or more section commands (a group
    command, ``file`` or, in Python, ``package``, or a structural command, each where
    :func:`parse` recognises a command: never in a verbatim, removed or ``cond``
    region, a code span or a list's continuation line) is split before each of them but
    the first, so each section holds one, and the text before the first belongs to the
    first. A block holding fewer is one section, the block itself.

    A split falls at the command's offset in its line as read (a C# line without its XML
    tags); when the C# step changed the line, the whole line goes to the new section.
    The part of the line before the command, trailing whitespace dropped, stays with the
    section before when it holds anything but whitespace, and the new section starts at
    the command, its column moved past the characters it lost. Each section is read
    again by :func:`parse`, as a block of its own.

    :param lines: The block's lines, as :func:`parse` takes them.
    :param syntax: What the block is read with.
    :return: The sections, in source order, none empty.
    """
    parsed, starts = _parse_with_sections(lines, syntax)
    if len(starts) < 2:
        return [Section(list(lines), parsed)]
    sections: list[list[LogicalLine]] = [[]]
    splits = iter(starts[1:])
    split = next(splits, None)
    for index, line in enumerate(lines):
        text, col = line.text, line.col
        as_read = _prepared(line.text, syntax) == line.text
        while split is not None and split[0] == index:
            # the offset is the line's as read, and an earlier split on the line may
            # have taken its start already
            cut = max(split[1] - (len(line.text) - len(text)), 0) if as_read else 0
            cut = min(cut, len(text))
            before = text[:cut].rstrip()
            if before:
                sections[-1].append(LogicalLine(line.row, col, before))
            col += cut
            text = text[cut:]
            sections.append([])
            split = next(splits, None)
        sections[-1].append(LogicalLine(line.row, col, text))
    return [Section(section, parse(section, syntax)) for section in sections if section]


def _prepared(text: str, syntax: Syntax) -> str:
    """A block's line as the reader reads it: a C# line without its XML tags, any other
    line as it is."""
    return without_xml(text) if syntax.language == CommentType.cs else text


def _parse_with_sections(
    lines: Sequence[LogicalLine], syntax: Syntax
) -> tuple[ParsedBlock, list[tuple[int, int]]]:
    """:func:`parse`, and where each section command starts (``_Reader.sections``)."""
    prepared = [(line.row, _prepared(line.text, syntax)) for line in lines]
    grouping = all(only_regions(text) for _, text in prepared)
    reader = _Reader(syntax)
    markers = syntax.reference_markers
    for row, text in prepared:
        starts = (
            [match[1] for match in find_marker_matches(text, markers)]
            if markers
            else []
        )
        reader.line(row, text, starts)
    reader.finish()
    group = reader.group
    title = _take_title(reader.elements, None if group is None else group.title)
    if group is not None:
        block_class = BlockClass.GROUP
    elif reader.member_group:
        block_class = BlockClass.MEMBER_GROUP
    elif grouping:
        block_class = BlockClass.GROUPING
    elif reader.structural is not None:
        block_class = BlockClass.STRUCTURAL
    elif reader.file:
        block_class = BlockClass.FILE
    else:
        block_class = BlockClass.CANDIDATE
    parsed = ParsedBlock(
        block_class=block_class,
        title=title,
        body=render(reader.elements),
        need_id=reader.need_id,
        need_id_command=reader.need_id_command,
        traces=tuple(reader.traces),
        group=group,
        ingroup=tuple(reader.ingroup),
        regions=tuple(reader.regions),
        structural=reader.structural,
        issues=tuple(reader.issues),
    )
    return parsed, reader.sections


MAX_DECLARATION_CHARS = 500
"""The longest declaration, in characters."""

_COLLAPSED = " \t\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
"""What a declaration writes as one space (:data:`_DECLARATION_WHITESPACE`)."""

_DECLARATION_WHITESPACE = re.compile(f"[{_COLLAPSED}]+")
"""A run of what a declaration writes as one space: ASCII whitespace (space, tab, line
feed, carriage return, vertical tab and form feed: ``string.whitespace``) and the other
characters ``str.splitlines`` breaks a line at (U+001C, U+001D, U+001E, U+0085, U+2028,
U+2029), mixed in any order. docutils would end the declaration's code block at any of
the line-breaking ones."""


def _word_character(text: str) -> bool:
    """Whether ``text`` is one ASCII letter, digit or ``_``."""
    return len(text) == 1 and (text in string.ascii_letters + string.digits + "_")


def without_comments(text: str, comments: Sequence[tuple[int, int]]) -> str:
    """An entity's cut source text without the comments inside it, before
    :func:`declaration_text` collapses its whitespace: each comment leaves with the run
    of whitespace directly before it (what a declaration collapses), and when the
    characters on either side of what left are both ASCII letters, digits or ``_``, one
    space stands between them. So ``int a, // mode``, a line break and ``int b`` reads
    ``int a,``, the line break and ``int b``; ``int f(int a /* x */)`` reads
    ``int f(int a)``; and ``int/*c*/a`` reads ``int a``.

    :param text: The cut source text.
    :param comments: Each comment's start and end, in characters of ``text``, in order
        and none overlapping.
    """
    if not comments:
        return text
    out = ""
    copied = 0
    for start, end in comments:
        start, end = max(start, copied), min(end, len(text))
        if start >= end:
            continue
        out = (out + text[copied:start]).rstrip(_COLLAPSED)
        if _word_character(out[-1:]) and _word_character(text[end : end + 1]):
            out += " "
        copied = end
    return out + text[copied:]


# @Doxygen declaration text, IMPL_DOXYGEN_DECLARATION_1, impl, [FE_DOXYGEN_NEEDS]
def declaration_text(text: str) -> str | None:
    """The declaration an entity need shows, from the entity's cut source text: every run
    of ASCII whitespace and of the other characters ``str.splitlines`` breaks a line at
    (U+001F and other whitespace stay) one space, trimmed; one trailing ``{`` or ``:``
    removed and the rest trimmed again.

    The engine cuts the text: from the entity node's first character (or that of the
    template declaration whose last named child it is) to its body, or to its field
    initializer list, whichever comes first, or to its end when it has neither.

    :param text: The cut source text.
    :return: The declaration, or ``None`` when it is empty or longer than
        :data:`MAX_DECLARATION_CHARS` characters.
    """
    declaration = _DECLARATION_WHITESPACE.sub(" ", text).strip(" ")
    if declaration.endswith(("{", ":")):
        declaration = declaration[:-1].rstrip(" ")
    if not declaration or len(declaration) > MAX_DECLARATION_CHARS:
        return None
    return declaration
