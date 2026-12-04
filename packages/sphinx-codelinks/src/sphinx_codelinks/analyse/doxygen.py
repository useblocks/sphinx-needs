"""Needs from Doxygen comments: the Doxygen pass over one file's comments.

The Doxygen pass reads a file's documentation comments and makes one record per
documented entity, file and group; it is the twin of ubCode's
(``parse/common/doxygen_pass.rs``, ``doxygen/block.rs`` and ``doxygen/regions.rs``), held
to the shared corpus
``tests/data/extraction/doxygen_needs.yaml``. A block's text is read by
:func:`~sphinx_codelinks.analyse.doxygen_rst.parse`; everything around that is here:

- :func:`file_runs`: the file's Doxygen runs (the multi-line pass's comment runs, cut
  where a comment's documentation verdict changes, or before a Python ``##`` line), the
  plain comments that are region markers, and the comments the one-line parser skips;
- :func:`block_lines`: a block's lines from its run's logical lines;
- :func:`regions`: the file's regions, opened and closed by the region tokens of its
  blocks and region markers: the group each block stands in, and the tokens that close
  nothing or stay open;
- :func:`extract_blocks`: each run read, classified and attached, the blocks on one
  entity merged, the regions run over the blocks and the region markers, and the blocks
  that document an entity, the file or a group recorded, with their warnings;
- :func:`extract_definitions`: a C or C++ file's function definitions, documented or
  not, which the plan (:mod:`~sphinx_codelinks.analyse.doxygen_plan`) pairs with the
  documented declarations they implement.

:func:`~sphinx_codelinks.analyse.multiline_parser.form_runs` has stripped each line's
comment prefix already (a line comment's delimiter and one space, a block comment's
delimiters and ``*`` leaders when every line carries one, a docstring's quotes and
margin); :func:`block_lines` adds only what a Doxygen block strips beyond that, and is
never a second prefix stripper.

Where a comment is attached is the engine's (:func:`~sphinx_codelinks.analyse.utils.
associate`, through the analysis' memo, so a comment is placed at most once whichever
pass asks): :func:`extract_blocks` asks it only for the first comment of a block that
may document an entity, never for a group, file or grouping block or a plain comment.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum, IntEnum
from functools import cache
from typing import TYPE_CHECKING, Any, cast

import tree_sitter_cpp
from tree_sitter import Language, Query, QueryCursor

from sphinx_codelinks.analyse import cpp_lexer
from sphinx_codelinks.analyse.doxygen_grammar import Syntax, TokenKind, next_token
from sphinx_codelinks.analyse.doxygen_rst import (
    BlockClass,
    Issue,
    IssueCode,
    MemberItem,
    Messages,
    ParsedBlock,
    RegionToken,
    declaration_text,
    members_rubric,
    parse,
    parse_sections,
    without_comments,
)
from sphinx_codelinks.analyse.entity import (
    COMMENT_TYPES,
    Association,
    code_scope,
    cpp_declares_function,
    cpp_signature,
    describe_cpp_data,
    in_function_body,
    is_doc_comment,
    scope_language,
)
from sphinx_codelinks.analyse.models import (
    CodeDefinition,
    DoxygenBlock,
    DoxygenGroup,
    DoxygenTrace,
    SourceComment,
    SourceFile,
    SourceMap,
)
from sphinx_codelinks.analyse.multiline_parser import (
    CommentRun,
    LogicalLine,
    alone_on_row,
    form_runs,
)
from sphinx_codelinks.analyse.utils import is_first_statement
from sphinx_codelinks.config import DOXYGEN_COMMENT_TYPES, CommentCategory
from sphinx_codelinks.source_discover.config import CommentType

if TYPE_CHECKING:
    from tree_sitter import Node as TreeSitterNode
    from tree_sitter import Tree

    from sphinx_codelinks.analyse.entity import CodeScope, EntityKind

_MEMBER_MARKERS = ("///<", "//!<", "/**<", "/*!<", "--!<")
"""A comment delimiter directly followed by ``<``: the comment documents the member
before it."""

_REGION_MARKERS = {"@{": True, "\\{": True, "@}": False, "\\}": False}


class RunForm(Enum):
    """How a Doxygen block's comment run was written, as far as its lines ask."""

    BLOCK = "block"
    """A block comment whose ``*`` leaders were stripped, or that has none."""
    MIXED_BLOCK = "mixed_block"
    """A block comment whose ``*`` leaders ``form_runs`` left because not every line
    carries one (``CommentRun.leaderless_block and CommentRun.mixed_leaders``)."""
    LINES = "lines"
    """Line comments."""
    DOCSTRING = "docstring"
    """A Python docstring whose first logical line starts with ``!``."""
    HASH_HASH = "hash_hash"
    """A Python run of line comments whose first comment starts with two ``#``."""


_LINE_BREAKS = dict.fromkeys(map(ord, "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"), " ")
"""The characters ``str.splitlines`` breaks a line at that a logical line can hold,
each to become a space."""

_FIRST_LINE_MARKERS = {RunForm.DOCSTRING: "!", RunForm.HASH_HASH: "#"}
"""What a run's first line loses, by its form."""


# @Doxygen block lines, IMPL_DOXYGEN_LINES_1, impl, [FE_DOXYGEN_NEEDS]
def block_lines(
    run: Sequence[LogicalLine],
    form: RunForm,
    member: bool,
    claimed: Collection[int],
) -> list[LogicalLine]:
    """A Doxygen block's lines, from its run's logical lines, in this order:

    0. a logical line holding a line break (a C or C++ line comment ending in ``\\``,
       which the line splice continues on the next row) is one line per physical row
       (:func:`physical_rows`), so no text of a later row reaches the body unread;
    1. every character ``str.splitlines`` breaks a line at that a line can still hold
       (U+000B, U+000C, U+001C to U+001E, U+0085, U+2028, U+2029) becomes a space:
       docutils, which renders the body, would break the line there (a carriage return
       is a line break before the file is parsed, and a line feed ends the line);
    2. in a block comment whose leaders are mixed, each line whose first non-whitespace
       character is ``*`` loses the whitespace before it, the ``*`` and one following
       space or tab;
    3. when ``member`` (:func:`is_member_comment` of the run's first comment), the first
       line loses its ``<`` and one following space;
    4. a docstring's first line loses its ``!`` and one following space;
    5. a ``##`` run's first line loses its leading ``#`` and one following space;
    6. every line loses trailing whitespace;
    7. a line on a row in ``claimed`` (the multi-line pass's rows) is removed.

    "First line" is the run's first logical line, "one following space" one U+0020 when
    there is one. A line keeps its row, and its column moves past what it lost.

    :param run: The run's logical lines.
    :param form: How the run was written.
    :param member: Whether the run's first comment opens with a member marker.
    :param claimed: The rows the multi-line pass claimed.
    :return: The block's lines.
    """
    lines: list[LogicalLine] = []
    marker = _FIRST_LINE_MARKERS.get(form)
    for index, line in enumerate(physical_rows(run, form)):
        if line.row in claimed:
            continue
        text = line.text.translate(_LINE_BREAKS)
        col = line.col
        if form is RunForm.MIXED_BLOCK:
            after = text.lstrip()
            if after.startswith("*"):
                cut = len(text) - len(after) + 1 + after.startswith((" ", "\t"), 1)
                col += cut
                text = text[cut:]
        if index == 0:
            if member and text.startswith("<"):
                cut = 1 + text.startswith(" ", 1)
                col += cut
                text = text[cut:]
            if marker is not None and text.startswith(marker):
                cut = 1 + text.startswith(" ", 1)
                col += cut
                text = text[cut:]
        lines.append(LogicalLine(line.row, col, text.rstrip()))
    return lines


_LINE_DELIMITERS = ("///", "//!")
"""The delimiters a later row of a continued documentation line comment may repeat."""


def physical_rows(run: Sequence[LogicalLine], form: RunForm) -> list[LogicalLine]:
    """``run``'s logical lines, each one that holds a line break split into one line per
    physical row: the first keeps its row and column; each later one is on its own row
    (the first's row plus its offset) at column 0, and in a run of line comments, when
    it starts, after whitespace, with ``///`` or ``//!``, it loses that whitespace, the
    delimiter and one following space, its column moving past them, as a line comment's
    line does.

    :param run: The run's logical lines.
    :param form: How the run was written.
    """
    if not any("\n" in line.text for line in run):
        return list(run)
    rows: list[LogicalLine] = []
    for line in run:
        first, *later = line.text.split("\n")
        rows.append(LogicalLine(line.row, line.col, first))
        for offset, part in enumerate(later, 1):
            text, col = part, 0
            stripped = part.lstrip()
            if form is RunForm.LINES and stripped.startswith(_LINE_DELIMITERS):
                text = stripped[3:]
                text = text[text.startswith(" ") :]
                col = len(part) - len(text)
            rows.append(LogicalLine(line.row + offset, col, text))
    return rows


def is_member_comment(text: str) -> bool:
    """Whether a comment opens with a member marker, its delimiter directly followed by
    ``<``.

    A space between (the ``<summary>`` of a C# comment) is none: ``form_runs`` strips
    that space, so only the comment's own text can tell the two apart.

    :param text: The comment as written.
    """
    return text.lstrip().startswith(_MEMBER_MARKERS)


def region_marker(text: str) -> bool | None:
    """The region marker a plain comment's stripped text is: Doxygen's open and close
    of a member or module region written as a comment of its own.

    :param text: The comment's text, its prefix stripped.
    :return: ``True`` for an opening marker, ``False`` for a closing one, ``None`` for
        anything else.
    """
    return _REGION_MARKERS.get(text.strip())


# --------------------------------------------------------------------------------------
# A file's runs


@dataclass(frozen=True)
class DoxygenRun:
    """One Doxygen comment run of a file."""

    comments: tuple[SourceComment, ...]
    """Its comments, in source order: the first is the one the run is judged on and
    attached by."""
    lines: tuple[LogicalLine, ...]
    """Its logical lines, each comment's prefix stripped."""
    form: RunForm
    member: bool
    """Whether its first comment opens with a member marker (:func:`is_member_comment`)."""
    alone: bool
    """Whether only whitespace precedes its first comment on its row."""


@dataclass
class FileRuns:
    """What :func:`file_runs` finds in one file."""

    runs: list[DoxygenRun] = field(default_factory=list)
    """The Doxygen runs, in source order."""
    markers: list[tuple[SourceComment, RegionToken]] = field(default_factory=list)
    """The plain comments that are region markers, each with its token, in source
    order."""
    claimed: set[int] = field(default_factory=set)
    """The comments the one-line parser skips, by ``id()``: every comment of a Doxygen
    run, read or not, and every region marker."""


def _text(comment: SourceComment) -> str:
    return comment.text.decode("utf-8", errors="replace")


def _is_docstring(comment: SourceComment) -> bool:
    return getattr(comment.node, "type", None) == CommentCategory.docstring


def _starts_hash_hash(text: str) -> bool:
    """Whether a Python comment's text starts a ``##`` block: two ``#``, not three."""
    return text.startswith("##") and not text.startswith("###")


def _row_count(comment: SourceComment) -> int:
    return comment.text.rstrip(b"\n").count(b"\n") + 1


# @Doxygen runs with their cuts and claims, IMPL_DOXYGEN_RUNS_1, impl, [FE_DOXYGEN_NEEDS]
def file_runs(
    comments: Sequence[SourceComment],
    source_lines: Sequence[str] | None,
    comment_type: CommentType,
) -> FileRuns:
    """The Doxygen runs and region markers of one file's comments, and the comments
    they claim from the one-line parser.

    1. **Runs**: :func:`~sphinx_codelinks.analyse.multiline_parser.form_runs`, as the
       multi-line pass forms them, then cut: in C and C++, C# and VHDL wherever the
       documentation verdict changes from one comment to the next (a ``////`` or
       ``--!!`` line ends a run and a documentation line after it starts one); in
       Python before each comment whose text starts with two ``#`` but not three.
    2. **Selection**: a run is a Doxygen run when its first comment is one of
       ``comment_type``: a documentation comment in C and C++, C# and VHDL; in Python a
       docstring whose first logical line starts with ``!``, or a ``#`` comment whose
       text starts with two ``#`` but not three. Every other language has none.
    3. **Region markers**: a comment of no Doxygen run (a docstring is none) whose
       logical lines, joined and stripped, are exactly a sigil and ``{`` or ``}``.

    :param comments: The file's comments, in any order.
    :param source_lines: The file's rows, for what precedes a comment on its row.
    :param comment_type: The file's comment type.
    """
    found = FileRuns()
    if comment_type not in DOXYGEN_COMMENT_TYPES:
        return found
    for run in form_runs(comments, source_lines):
        for part, lines in _cut(run, comment_type):
            first = part[0]
            form = _selected(first, lines, comment_type)
            if form is None:
                for comment in part:
                    token = _marker_of(comment, lines)
                    if token is not None:
                        found.claimed.add(id(comment))
                        found.markers.append((comment, token))
                continue
            if form is RunForm.BLOCK and run.leaderless_block and run.mixed_leaders:
                form = RunForm.MIXED_BLOCK
            found.claimed.update(id(comment) for comment in part)
            found.runs.append(
                DoxygenRun(
                    tuple(part),
                    tuple(lines),
                    form,
                    is_member_comment(_text(first)),
                    alone_on_row(first, source_lines),
                )
            )
    found.runs = _continued_members(found.runs, source_lines)
    return found


_LINE_MEMBER_MARKERS = ("///<", "//!<")
"""The member markers of a line comment: one whose run the lines below it may continue
(:func:`_continued_members`), and the ones a macro's value may hold
(:func:`macro_value_comments`)."""


# @A member comment continued on the rows below, IMPL_DOXYGEN_MEMBER_CONTINUATION_1, impl, [FE_DOXYGEN_NEEDS]
def _continued_members(
    runs: list[DoxygenRun], source_lines: Sequence[str] | None
) -> list[DoxygenRun]:
    """The runs with each trailing member comment continued: a run that is one line
    comment opening with ``///<`` or ``//!<`` after code on its row takes in the
    comments of the run after it that, from its first on, each stand alone on their
    row, on the row after the one before, and open with the same marker; their lines
    lose that ``<`` and one following space (``int a; ///< First.`` then ``///< More.``
    is one block). The rest of that run, if any, is a run of its own."""
    out: list[DoxygenRun] = []
    index = 0
    while index < len(runs):
        run = runs[index]
        index += 1
        marker = next(
            (
                marker
                for marker in _LINE_MEMBER_MARKERS
                if len(run.comments) == 1
                and run.form is RunForm.LINES
                and run.member
                and not run.alone
                and _text(run.comments[0]).startswith(marker)
            ),
            None,
        )
        if marker is None or index >= len(runs):
            out.append(run)
            continue
        following = runs[index]
        row = run.comments[-1].node.start_point.row
        taken = 0
        for comment in following.comments:
            if (
                comment.node.start_point.row != row + 1
                or not _text(comment).startswith(marker)
                or not alone_on_row(comment, source_lines)
            ):
                break
            row += 1
            taken += 1
        if not taken or len(following.lines) != len(following.comments):
            out.append(run)
            continue
        lines = [_without_member_marker(line) for line in following.lines[:taken]]
        out.append(
            replace(
                run,
                comments=(*run.comments, *following.comments[:taken]),
                lines=(*run.lines, *lines),
            )
        )
        rest = following.comments[taken:]
        if rest:
            first = rest[0]
            runs[index] = DoxygenRun(
                rest,
                following.lines[taken:],
                following.form,
                is_member_comment(_text(first)),
                alone_on_row(first, source_lines),
            )
        else:
            index += 1
    return out


def _without_member_marker(line: LogicalLine) -> LogicalLine:
    """A continued member comment's line without its ``<`` and one following space."""
    text = line.text
    if not text.startswith("<"):
        return line
    cut = 1 + text.startswith(" ", 1)
    return LogicalLine(line.row, line.col + cut, text[cut:])


def _cut(
    run: CommentRun, comment_type: CommentType
) -> list[tuple[list[SourceComment], list[LogicalLine]]]:
    """``run`` cut where ``comment_type`` cuts it, each part as its comments and its
    logical lines. Only a run of line comments has more than one comment, and each line
    comment is one logical line; a run whose lines do not pair with its comments one to
    one is left whole."""
    comments, lines = run.comments, run.lines
    if len(comments) < 2 or len(lines) != len(comments):
        return [(list(comments), list(lines))]
    if comment_type == CommentType.python:
        starts = [_starts_hash_hash(_text(comment)) for comment in comments]
    else:
        verdicts = [
            is_doc_comment(comment.node, comment_type, text=comment.text)
            for comment in comments
        ]
        starts = [False] + [
            verdicts[index] != verdicts[index - 1] for index in range(1, len(comments))
        ]
    parts: list[tuple[list[SourceComment], list[LogicalLine]]] = []
    start = 0
    for index in range(1, len(comments)):
        if starts[index]:
            parts.append((list(comments[start:index]), list(lines[start:index])))
            start = index
    parts.append((list(comments[start:]), list(lines[start:])))
    return parts


def _selected(
    first: SourceComment, lines: Sequence[LogicalLine], comment_type: CommentType
) -> RunForm | None:
    """The form of the run whose first comment is ``first`` and whose logical lines are
    ``lines``, when it is a Doxygen run of ``comment_type``; ``None`` when it is not. A
    block comment's form is returned with its leaders unmixed; the caller knows the
    run."""
    if comment_type == CommentType.python:
        if _is_docstring(first):
            return (
                RunForm.DOCSTRING if lines and lines[0].text.startswith("!") else None
            )
        return RunForm.HASH_HASH if _starts_hash_hash(_text(first)) else None
    if _is_docstring(first) or not is_doc_comment(
        first.node, comment_type, text=first.text
    ):
        return None
    return RunForm.BLOCK if _text(first).startswith("/*") else RunForm.LINES


def _marker_of(
    comment: SourceComment, lines: Sequence[LogicalLine]
) -> RegionToken | None:
    """The region marker the plain ``comment`` is: its own logical lines among
    ``lines`` (its run's, which pair one to one with a line-comment run's comments),
    joined and stripped. A docstring is no comment, so it is none."""
    if _is_docstring(comment):
        return None
    row = comment.node.start_point.row
    last = row + _row_count(comment)
    joined = "\n".join(line.text for line in lines if row <= line.row < last)
    opens = region_marker(joined)
    if opens is None:
        return None
    return RegionToken(opens, row, joined.strip())


# --------------------------------------------------------------------------------------
# A file's regions


@dataclass(frozen=True)
class GroupRole:
    """A group block (``defgroup``, ``addtogroup``, ``weakgroup``) as the regions see it:
    its opening token opens a module region of its group, and without one the block sets
    the pending group."""

    group: str | None
    """The group its first group command names; ``None`` when that command names none,
    which still makes a group block, of no group."""


class RegionRole(Enum):
    """What any other block, or a region marker, is to the regions."""

    MEMBER_GROUP = "member_group"
    """A member-group block (``name``): its opening token opens a member region."""
    RECORD = "record"
    """A block that yields an entity or file record: it clears the pending group."""
    OTHER = "other"
    """Any other block (a grouping block, a candidate that documents nothing, a structural
    block naming an entity elsewhere), or a region marker."""


@dataclass
class Regions:
    """What :func:`regions` finds in one file."""

    region_groups: list[str | None] = field(default_factory=list)
    """For each item (same index), the group of the innermost module region open when it
    is reached, before its own tokens apply."""
    issues: list[Issue] = field(default_factory=list)
    """The ``doxygen_region`` warnings: each closing token that closes no region, as
    reached, then each opening token still open at the file's end, in source order."""


@dataclass(frozen=True)
class _Open:
    """One open region: a module region of a group (the group possibly none), or a
    member region (a member group's, or one that no group was pending for)."""

    module: bool
    group: str | None
    token: RegionToken
    """The opening token."""


# @Doxygen regions and the group each block stands in, IMPL_DOXYGEN_REGIONS_1, impl, [FE_DOXYGEN_NEEDS]
def regions(
    items: Sequence[tuple[GroupRole | RegionRole, Sequence[RegionToken]]],
) -> Regions:
    """The regions of one file, over its blocks and region markers in source order (each
    item its role and its region tokens in order), with a stack of open regions and one
    pending group (possibly of no group), initially none. For each item:

    1. its region group is the group of the innermost module region on the stack, member
       regions passed over, or none (also when that region is of no group: an outer
       module region is not looked through);
    2. its tokens apply in their order. An opening token in a group block opens a module
       region of its group; in a member-group block, a member region; anywhere else, a
       module region of the pending group when one is set, else a member region. A
       closing token closes the innermost region, and with none open it warns
       ``doxygen_region`` at the token and changes nothing;
    3. then the pending group: a group block without an opening token sets it to its
       group; any item that opened a region, and every entity or file block, clears it;
       any other item leaves it.

    A region still open at the file's end warns ``doxygen_region`` at its opening token.
    An item's own tokens never hold it, since step 1 comes first.

    :param items: The file's blocks and region markers, in source order.
    :return: Each item's region group (same index), and the warnings.
    """
    stack: list[_Open] = []
    pending: GroupRole | None = None
    out = Regions()
    for role, tokens in items:
        group = None
        for open_region in reversed(stack):
            if open_region.module:
                group = open_region.group
                break
        out.region_groups.append(group)
        opened = False
        for token in tokens:
            if token.open:
                opened = True
                if isinstance(role, GroupRole):
                    stack.append(_Open(True, role.group, token))
                elif role is not RegionRole.MEMBER_GROUP and pending is not None:
                    stack.append(_Open(True, pending.group, token))
                else:
                    stack.append(_Open(False, None, token))
            elif stack:
                stack.pop()
            else:
                out.issues.append(
                    Issue(
                        IssueCode.REGION,
                        token.row,
                        Messages.region_unmatched(token.spelling),
                    )
                )
        if isinstance(role, GroupRole) and not opened:
            pending = role
        elif role is RegionRole.RECORD or opened:
            pending = None
    out.issues.extend(
        Issue(
            IssueCode.REGION,
            open_region.token.row,
            Messages.region_unclosed(open_region.token.spelling),
        )
        for open_region in stack
    )
    return out


# --------------------------------------------------------------------------------------
# The blocks of a file


@dataclass(frozen=True)
class Placement:
    """Where the attachment places a block's first comment."""

    node: TreeSitterNode | None
    """The entity, if the comment is placed on one."""
    scope: CodeScope | None
    """The entity's ``scope`` object, named as the whole file names it."""
    file: bool = False
    """Whether the comment is placed at file level (a Python module docstring, or a
    comment among the file's header comments that the attachment leaves on the file)."""
    comment: TreeSitterNode | None = None
    """The comment node the placement read, in the tree it read (the file's parse, or
    the recovery copy's, :func:`recovery_copy`); ``None`` for the block's own first
    comment."""
    source: SourceFile | None = None
    """The file whose tree holds :attr:`node` and :attr:`comment`, which their text and
    names are read from (the recovery copy's); ``None`` for the file itself."""
    data: bool = False
    """Whether :attr:`node` is a data entity the Doxygen pass reads alone
    (:func:`data_target`): a macro, typedef, alias or variable, or a struct, union, class
    or enum a ``typedef`` names."""


class _Outcome(Enum):
    """What a block becomes."""

    GROUP = "group"
    FILE = "file"
    ENTITY = "entity"
    NOTHING = "nothing"
    """No record and no warning: a grouping or member-group block, or a candidate that
    documents nothing and holds no trace, group or ID command."""
    UNATTACHED = "unattached"
    """No record: a candidate that documents nothing and holds a trace, group or ID
    command."""
    UNSUPPORTED = "unsupported"
    """No record: a structural block that documents an entity named elsewhere."""
    UNPARSED = "unparsed"
    """No record: a candidate that documents nothing because the code after it could not
    be parsed, whatever commands it holds."""
    MEMBER = "member"
    """No record of its own: a candidate that documents a data member or an enumerator
    (:func:`data_target`), listed in its documented parent's record."""


@dataclass
class _Read:
    """One block as read (a section of a run's block, :func:`~sphinx_codelinks.analyse.
    doxygen_rst.parse_sections`), before the blocks on one entity are merged."""

    run: DoxygenRun
    at: tuple[int, int]
    """Where it stands among the file's blocks and region markers: the row and column
    (in characters) its run's first comment starts at, or, for a section after the
    block's first, its own first line's."""
    lines: list[LogicalLine]
    parsed: ParsedBlock
    outcome: _Outcome
    placement: Placement | None = None
    oneline_rows: list[int] = field(default_factory=list)
    """The rows of its lines that hold a one-line need (:func:`oneline_rows`)."""
    later_arm: bool = False
    """Whether it documents, in a sibling arm of one preprocessor conditional, the
    entity an earlier block of the file documents (:func:`_mark_later_arms`): no
    record and no warning, though it stays an item of the regions."""
    target: DataTarget | None = None
    """For a member block, the member it documents."""
    fallback: _Outcome = field(default_factory=lambda: _Outcome.NOTHING)
    """For a member block, what it becomes when its parent is no entity block of the
    file: what it would be without its member (:func:`_resolve_members`)."""
    members: list[_Read] = field(default_factory=list)
    """For an entity block, the member blocks listed in its record, in source order."""
    member_path: str | None = None
    """For a member block listed through anonymous structs or unions, its path
    (``b.ISR``), which its item names it by (:func:`_parent_of`)."""
    first_arm: _Read | None = None
    """For a later sibling arm's block, the first arm's block (:func:`_mark_later_arms`)."""
    later_reads: list[_Read] = field(default_factory=list)
    """For an entity block, the blocks of later sibling arms that document its entity
    (:func:`_mark_later_arms`), in source order: their trace commands and groups join
    its record."""
    doubts: list[tuple[int, str]] = field(default_factory=list)
    """The ``doxygen_doubtful`` warnings of the block and of those merged into it: each
    one's row and message (:func:`_arbitrate`)."""


@dataclass(frozen=True)
class BlockWarning:
    """A warning of the Doxygen pass."""

    code: IssueCode
    row: int
    """The 0-based row it is reported at."""
    message: str


@dataclass
class FileBlocks:
    """What :func:`extract_blocks` reads from one file."""

    blocks: list[DoxygenBlock] = field(default_factory=list)
    """The records, in source order."""
    warnings: list[BlockWarning] = field(default_factory=list)
    """The warnings: the regions' first (:func:`regions`), then each block's, in block
    order."""
    claimed: set[int] = field(default_factory=set)
    """The comments the one-line parser skips, by ``id()``."""


# @Doxygen blocks classified and attached and recorded, IMPL_DOXYGEN_PASS_1, impl, [FE_DOXYGEN_NEEDS]
def extract_blocks(
    src_file: SourceFile,
    comment_type: CommentType,
    syntax: Syntax,
    multiline_claimed: Mapping[int, Collection[int]],
    place: Callable[[SourceComment, bool], Placement],
    remote_url: Callable[[int], str | None],
    kept: Callable[[SourceComment], bool] | None = None,
    oneline: Callable[[str], bool] | None = None,
    recover: Callable[[SourceComment, bool], Placement | None] | None = None,
) -> FileBlocks:
    """The Doxygen pass over one file: its runs read into blocks, each classified and
    attached, the blocks on one entity merged, the regions run over the blocks and the
    region markers, and the blocks that document an entity, the file or a group recorded,
    with their warnings.

    A block holding several section commands (``file``, a group command, a structural
    command) is one block per section (:func:`~sphinx_codelinks.analyse.doxygen_rst.
    parse_sections`), each read on its own from here on.

    A group or file block (by its commands) is recorded and never placed. A candidate
    is placed by its run's first comment: on an entity by the documentation mechanism
    (a Python ``##`` run by the leading one), with an entity kind and either a qualified
    name or the ID command, it documents that entity; at file level, the file. A member
    comment alone on its row follows no member the attachment can find, so it is
    placed on nothing; a Python docstring that is no body's first statement is placed
    on nothing, and one that is documents its own entity wherever it stands on its row;
    any other block with code before it on its row is placed on the entity after it, as
    Doxygen reads it, never on the code before it. A structural block
    documents its entity only when its command names it. Any other block becomes no
    need, and is warned about when the code after it could not be parsed
    (``doxygen_unparsed``, at its first line, whatever it holds), when it loses a
    trace, group or ID command (``doxygen_unattached``, at its first line) or when it
    names an entity elsewhere (``doxygen_unsupported_block``, at its structural
    command). The warnings of a block's own text are reported only for a block that is
    recorded.

    In a C or C++ file, an entity block documenting, in a sibling arm of one
    preprocessor conditional, the entity an earlier entity block documents yields no
    record and warns nothing (:func:`_mark_later_arms`).

    The regions (:func:`regions`) run after the merge over every block, whatever it
    yields (a merged block is one item), and every region marker, ordered by where the
    item's first comment starts: each record carries the group of the module region it
    stands in (``region_group``), and a region token that closes nothing or stays open
    warns ``doxygen_region``, whatever the block holding it yields.

    Under ``[preprocessor]`` (``kept`` given), a run whose first comment the libclang
    engine did not keep lies in an arm the preprocessor skipped, and is not read: it is
    no block (no record, no warning, nothing to merge with, no region token), and its
    comments are still claimed. The run's other comments are not asked: a run of line
    comments holds only consecutive rows, with no directive line between them, so it lies
    in one arm. A region marker libclang did not keep is no item of the regions either,
    so a region closed only in a skipped arm stays open.

    :param src_file: The file, its comments and its rows.
    :param comment_type: The file's comment type.
    :param syntax: What the file's blocks are read with.
    :param multiline_claimed: The rows the multi-line pass claimed, per comment
        (``id()``): no line of a block.
    :param place: Where the attachment places a comment of the file; with ``True``, by
        the next-entity rule a documentation block with code before it on its row is
        placed by.
    :param remote_url: A record's remote URL from its 1-based first line.
    :param kept: Whether the libclang engine kept a comment of the file (one that starts
        where it does); ``None`` on the tree-sitter engine, which keeps every comment.
    :param oneline: Whether the one-line parser reads a need from a line, while one-line
        needs are on (``None`` while they are off): a line of a block it reads one from,
        whose first text is no named command, warns ``doxygen_oneline_ignored`` at its
        row, whatever the block yields (:func:`oneline_rows`).
    :param recover: For a file with a recovery copy (:func:`recovery_copy`), where the
        copy's parse places a comment (the copy's comment that starts at the same byte),
        or ``None`` when the copy has no such comment. Of the two readings of a block,
        :func:`_arbitrate` takes one: the copy's where they differ and it is sound,
        else the file's clean one, else the better.
    """
    runs = file_runs(src_file.src_comments, src_file.lines, comment_type)
    result = FileBlocks(claimed=runs.claimed)
    reads: list[_Read] = []
    for run in runs.runs:
        if kept is not None and not kept(run.comments[0]):
            continue
        claimed: set[int] = set()
        for comment in run.comments:
            claimed.update(multiline_claimed.get(id(comment), ()))
        lines = block_lines(run.lines, run.form, run.member, claimed)
        for index, section in enumerate(parse_sections(lines, syntax)):
            attached = _attach(section.parsed, run, place, comment_type, src_file)
            if recover is not None and attached is not None:
                copied = _attach(section.parsed, run, recover, comment_type, src_file)
                attached = _arbitrate(attached, copied, section.parsed, src_file)
            if attached is None:
                attached = _Attached(_Outcome.NOTHING)
            reads.append(
                _Read(
                    run,
                    (section.lines[0].row, section.lines[0].col)
                    if index and section.lines
                    else _starts_at(run.comments[0]),
                    section.lines,
                    section.parsed,
                    attached.outcome,
                    attached.placement,
                    []
                    if oneline is None
                    else oneline_rows(section.lines, syntax, oneline),
                    target=attached.target,
                    fallback=attached.fallback,
                    doubts=[]
                    if attached.doubt is None
                    else [
                        (
                            section.lines[0].row
                            if section.lines
                            else _starts_at(run.comments[0])[0],
                            attached.doubt,
                        )
                    ],
                )
            )
    reads = _merge(reads, syntax)
    if comment_type == CommentType.cpp:
        _mark_later_arms(reads, src_file)
        _resolve_members(reads)
    markers = [
        (comment, token)
        for comment, token in runs.markers
        if kept is None or kept(comment)
    ]
    region_groups = _region_groups(result, reads, markers)
    for read, region_group in zip(reads, region_groups, strict=True):
        _record(result, read, region_group, src_file, comment_type, remote_url)
    return result


def oneline_rows(
    lines: Sequence[LogicalLine], syntax: Syntax, oneline: Callable[[str], bool]
) -> list[int]:
    """The rows of a block's ``lines`` that hold a one-line need, which a Doxygen comment
    does not hold while Doxygen needs are on: those the one-line parser reads a need
    from (``oneline``, given the line's text as the block holds it) whose first
    non-whitespace text is not a named command (a Doxygen command, ``need_id`` or a
    configured trace command, as :mod:`~sphinx_codelinks.analyse.doxygen_grammar`
    recognises them), so ``@param a, b`` is none."""
    rows = []
    for line in lines:
        text = line.text
        start = len(text) - len(text.lstrip())
        if start == len(text) or not oneline(text):
            continue
        token = next_token(text, start, syntax)
        if token is not None and token.start == start and token.kind is TokenKind.NAMED:
            continue
        rows.append(line.row)
    return rows


def _starts_at(comment: SourceComment) -> tuple[int, int]:
    """Where ``comment`` starts in its file: its row and column in characters, which
    order a file's blocks and region markers."""
    return comment.node.start_point.row, comment.column


def _region_role(read: _Read) -> GroupRole | RegionRole:
    """What the block ``read`` is to the regions: by its class a group or member-group
    block, else by what it yields."""
    parsed = read.parsed
    if parsed.block_class is BlockClass.GROUP:
        return GroupRole(parsed.group.name if parsed.group is not None else None)
    if parsed.block_class is BlockClass.MEMBER_GROUP:
        return RegionRole.MEMBER_GROUP
    if read.outcome in (_Outcome.ENTITY, _Outcome.FILE):
        return RegionRole.RECORD
    return RegionRole.OTHER


@dataclass(frozen=True)
class _RegionItem:
    """One item of a file's regions: a block or a region marker."""

    at: tuple[int, int]
    """Where its first comment starts (:func:`_starts_at`)."""
    block: int | None
    """The block's index among the file's blocks; ``None`` for a marker."""
    role: GroupRole | RegionRole
    tokens: Sequence[RegionToken]
    """Its region tokens, in order."""


def _region_groups(
    result: FileBlocks,
    reads: Sequence[_Read],
    markers: Sequence[tuple[SourceComment, RegionToken]],
) -> list[str | None]:
    """The regions of the file over its blocks ``reads`` and its region ``markers``, in
    source order (where each one's first comment starts; a block and a marker never start
    at one place): each block's region group (same index as ``reads``), and the
    ``doxygen_region`` warnings into ``result``."""
    items = [
        _RegionItem(read.at, index, _region_role(read), read.parsed.regions)
        for index, read in enumerate(reads)
    ]
    items.extend(
        _RegionItem(_starts_at(comment), None, RegionRole.OTHER, (token,))
        for comment, token in markers
    )
    items.sort(key=lambda item: item.at)
    found = regions([(item.role, item.tokens) for item in items])
    result.warnings.extend(
        BlockWarning(issue.code, issue.row, issue.message) for issue in found.issues
    )
    by_block: list[str | None] = [None] * len(reads)
    for item, group in zip(items, found.region_groups, strict=True):
        if item.block is not None:
            by_block[item.block] = group
    return by_block


@dataclass(frozen=True)
class _Attached:
    """What :func:`_attach` decides about one block."""

    outcome: _Outcome
    placement: Placement | None = None
    target: DataTarget | None = None
    """A member block's member."""
    fallback: _Outcome = _Outcome.NOTHING
    """A member block's outcome when its parent is no entity block of the file."""
    doubt: str | None = None
    """When the file's parse and the recovery copy document different things and
    neither reading is sound, the ``doxygen_doubtful`` message (:func:`_arbitrate`)."""


class _Reading(IntEnum):
    """How well a parse reads a candidate or structural block (:func:`_reading`), worst
    first."""

    NOTHING = 0
    """It documents nothing (whatever it warns)."""
    BROKEN = 1
    """It documents an entity or a member whose node, or the member's parent, holds an
    error."""
    CLEAN = 2
    """It documents the file, or an entity or a member whose node, and the member's
    parent, hold no error."""


TRACE: list[tuple[Any, ...]] | None = None
"""When a list, each arbitration between the file's and the copy's reading is appended
to it (a measuring aid)."""


def _arbitrate(
    own: _Attached,
    copied: _Attached | None,
    parsed: ParsedBlock,
    src_file: SourceFile,
) -> _Attached:
    """Which reading of a block of a file with a recovery copy is taken: the file's own
    (``own``) or the copy's (``copied``).

    The copy's reading is taken when the two document different things
    (:func:`_identity`) and the copy's is sound (:func:`_sound`): its node holds no
    ``ERROR`` node, and the copy's tree nests it as deep in braces as the copy's text
    does. Otherwise a clean reading of the file (:func:`_reading`) stays, and one that
    is not clean gives way to the copy's when that is better, or both document nothing
    (:func:`_reads_better`)."""
    if copied is None:
        return own
    own_reading = _reading(own, parsed)
    differ = _identity(own) != _identity(copied)
    if differ and _sound(copied, src_file):
        taken = copied
    elif own_reading is _Reading.CLEAN:
        taken = own
    else:
        taken = copied if _reads_better(_reading(copied, parsed), own_reading) else own
    if (
        differ
        and own.outcome in _DOCUMENTING
        and copied.outcome in _DOCUMENTING
        and not _sound(own, src_file)
        and not _sound(copied, src_file)
    ):
        other = copied if taken is own else own
        taken = replace(
            taken,
            doubt=Messages.doubtful(_described(taken), _described(other)),
        )
    if TRACE is not None:
        TRACE.append(
            (
                src_file.filepath,
                own,
                copied,
                taken is copied,
                _sound(own, src_file),
                _sound(copied, src_file),
            )
        )
    return taken


_DOCUMENTING = frozenset({_Outcome.ENTITY, _Outcome.MEMBER})
"""The outcomes of a reading that documents an entity or a member."""


def _described(attached: _Attached) -> str:
    """A reading as a ``doxygen_doubtful`` message names it: an entity by its qualified
    name (its kind when it has none), a member by its owner's name, ``::`` and its own
    (its own alone when its owner has no name)."""
    if attached.outcome is _Outcome.MEMBER and attached.target is not None:
        target = attached.target
        name = (
            target.name.text.decode("utf-8", errors="replace")
            if target.name.text
            else ""
        )
        owner = target.owner.child_by_field_name("name") if target.owner else None
        if owner is not None and owner.text:
            return f"{owner.text.decode('utf-8', errors='replace')}::{name}"
        return name
    scope = attached.placement.scope if attached.placement is not None else None
    if scope is None:
        return attached.outcome.value
    return scope["qualified_name"] or str(scope["entity_kind"])


def _identity(attached: _Attached) -> tuple[Any, ...]:
    """What a reading documents: its outcome and, for an entity, its qualified name and
    kind; for a member, where the member and its owner start."""
    outcome = attached.outcome
    if outcome is _Outcome.ENTITY and attached.placement is not None:
        scope = attached.placement.scope
        return (
            outcome,
            None if scope is None else scope["qualified_name"],
            None if scope is None else scope["entity_kind"],
        )
    if outcome is _Outcome.MEMBER and attached.target is not None:
        owner = attached.target.owner
        return (
            outcome,
            attached.target.node.start_byte,
            None if owner is None else owner.start_byte,
        )
    return (outcome,)


def _documented_node(attached: _Attached) -> TreeSitterNode | None:
    """The node a reading documents: an entity's, or a member's."""
    if attached.outcome is _Outcome.ENTITY and attached.placement is not None:
        return attached.placement.node
    if attached.outcome is _Outcome.MEMBER and attached.target is not None:
        return attached.target.node
    return None


def _sound(attached: _Attached, src_file: SourceFile) -> bool:
    """Whether a reading of an entity or a member is sound (:func:`sound`) in the parse
    that read it (the file's, or the copy's, :attr:`Placement.source`)."""
    node = _documented_node(attached)
    placement = attached.placement
    source = placement.source if placement is not None else None
    depth = (source or src_file).brace_depth
    return node is not None and depth is not None and sound(node, depth)


def sound(node: TreeSitterNode, depth: cpp_lexer.BraceDepth) -> bool:
    """Whether a parse reads ``node`` soundly: it holds no ``ERROR`` node (a node the
    parser inserted, as in ``f(T x = {})``, does not count) and its tree nests it as
    deep in braces as its text does (:func:`consistent`)."""
    return not holds_error_node(node) and consistent(node, depth)


def holds_error_node(node: TreeSitterNode) -> bool:
    """Whether ``node`` is or holds an ``ERROR`` node."""
    stack = [node]
    while stack:
        current = stack.pop()
        if current.is_error:
            return True
        stack.extend(child for child in current.children if child.has_error)
    return False


_BRACE_SCOPE_FIRST = "{"


def tree_depth(node: TreeSitterNode) -> int:
    """How many brace scopes of its tree enclose ``node``: its ancestors that are no
    ``ERROR`` node and whose first child is a ``{`` the parser did not insert (a
    namespace's, a linkage specification's, a class's, struct's, union's or enum's body,
    a compound statement, an initializer list)."""
    depth = 0
    ancestor = node.parent
    while ancestor is not None:
        if not ancestor.is_error and ancestor.child_count:
            first = ancestor.children[0]
            if first.type == _BRACE_SCOPE_FIRST and not first.is_missing:
                depth += 1
        ancestor = ancestor.parent
    return depth


def consistent(node: TreeSitterNode, depth: cpp_lexer.BraceDepth) -> bool:
    """Whether a tree nests ``node`` as deep in braces as the text it parsed does: its
    brace scopes (:func:`tree_depth`) are as many as the lexical depth of the text at
    the node's first byte."""
    return tree_depth(node) == depth.at(node.start_byte)


def _reads_better(copied: _Reading, own: _Reading) -> bool:
    """Whether the recovery copy's reading of a block is taken over the file's own one
    that is not clean: when it is better, or when both document nothing (the copy reads
    the code around the comment, so it decides what the block warns)."""
    return copied > own or copied is own is _Reading.NOTHING


def _reading(attached: _Attached, parsed: ParsedBlock) -> _Reading:
    """How well the parse that placed a block reads it, by the documented node alone
    (where that node stands is not judged: a placement inside an ``ERROR`` node, or in a
    conditional the parse split, can be clean). A group, file, grouping or member-group
    block needs no placement, so it is always read cleanly."""
    if parsed.block_class not in (BlockClass.CANDIDATE, BlockClass.STRUCTURAL):
        return _Reading.CLEAN
    outcome = attached.outcome
    if outcome is _Outcome.FILE:
        return _Reading.CLEAN
    if outcome is _Outcome.ENTITY:
        node = attached.placement.node if attached.placement is not None else None
        if node is None:
            return _Reading.NOTHING
        return _Reading.BROKEN if node.has_error else _Reading.CLEAN
    if outcome is _Outcome.MEMBER:
        target = attached.target
        if target is None:
            return _Reading.NOTHING
        broken = target.node.has_error or (
            target.owner is not None and target.owner.has_error
        )
        return _Reading.BROKEN if broken else _Reading.CLEAN
    return _Reading.NOTHING


def _attach(
    parsed: ParsedBlock,
    run: DoxygenRun,
    place: Callable[[SourceComment, bool], Placement | None],
    comment_type: CommentType,
    src_file: SourceFile,
) -> _Attached | None:
    """What the block ``parsed``, read from ``run`` of ``src_file`` (of
    ``comment_type``), becomes: a group or file block's record, never placed; for a
    candidate or structural block, by the place of the run's first comment, else, in C
    and C++, by the data entity or member it documents (:func:`data_target`). ``None``
    when ``place`` has no placement for the comment (the recovery copy holds none
    where it starts)."""
    block_class = parsed.block_class
    if block_class is BlockClass.GROUP:
        return _Attached(_Outcome.GROUP)
    if block_class is BlockClass.FILE:
        return _Attached(_Outcome.FILE)
    if block_class in (BlockClass.GROUPING, BlockClass.MEMBER_GROUP):
        return _Attached(_Outcome.NOTHING)
    structural = block_class is BlockClass.STRUCTURAL
    if structural:
        unread = _Outcome.UNSUPPORTED
    elif parsed.holds_link_commands():
        unread = _Outcome.UNATTACHED
    else:
        unread = _Outcome.NOTHING
    first = run.comments[0]
    # A member comment documents the member before it; alone on its row, it follows
    # no member the attachment could find.
    if run.member and run.alone:
        return _Attached(unread)
    # Only a real docstring (its body's first statement) is documentation; a later
    # string statement is placed on nothing.
    if run.form is RunForm.DOCSTRING and not is_first_statement(first.node):
        return _Attached(unread)
    # Any other block with code before it on its row documents the entity after it,
    # as Doxygen reads it, never the code before it; a docstring documents its own
    # entity wherever it stands on its row, its ``def`` row included.
    placement = place(
        first, not run.member and not run.alone and run.form is not RunForm.DOCSTRING
    )
    if placement is None:
        # the recovery copy has no comment where this one starts
        return None
    scope = placement.scope
    if placement.node is not None and scope is not None:
        # Only the documentation mechanism attaches a block; a ``##`` run, which is no
        # documentation comment to the attachment, by leading its entity.
        accepted = "leading" if run.form is RunForm.HASH_HASH else "doc_comment"
        identified = scope["entity_kind"] is not None and (
            scope["qualified_name"] is not None or parsed.need_id is not None
        )
        if (
            scope["mechanism"] == accepted
            and identified
            and (not structural or _names_the_entity(parsed, scope))
            and not (
                run.member
                and comment_type == CommentType.cpp
                and _member_of_the_entity(placement)
            )
        ):
            return _Attached(_Outcome.ENTITY, placement)
    elif placement.file and not structural:
        return _Attached(_Outcome.FILE)
    comment = placement.comment if placement.comment is not None else first.node
    target = (
        data_target(comment, run.member) if comment_type == CommentType.cpp else None
    )
    # A candidate left without an entity because the code after it could not be
    # parsed says so, whatever it holds; in a misread head's span too, unless the
    # parse reads the member it documents, of another struct, union, class or enum than
    # the head's, without an error (its parent may just be undocumented).
    heads = (placement.source or src_file).misread_heads
    if (
        target is not None
        and target.owner is not None
        and not target.node.has_error
        and not target.owner.has_error
        and all(target.owner.start_byte != head.keyword for head in heads)
    ):
        heads = ()
    fallback = (
        _Outcome.UNPARSED
        if not structural
        and before_unparsed_code(comment, comment_type, member=run.member, heads=heads)
        else unread
    )
    if target is not None and target.owner is None:
        data = _data_placement(target, placement, comment, src_file)
        if not structural or (
            data.scope is not None and _names_the_entity(parsed, data.scope)
        ):
            return _Attached(_Outcome.ENTITY, data)
    elif (
        target is not None
        and not structural
        and not parsed.holds_group_or_id_commands()
    ):
        return _Attached(
            _Outcome.MEMBER,
            Placement(target.node, None, comment=comment, source=placement.source),
            target,
            fallback,
        )
    return _Attached(fallback)


def _member_of_the_entity(placement: Placement) -> bool:
    """Whether a member block the placement puts on an entity documents a member of it
    instead: the member item on the comment's row (:func:`data_target`'s member rule)
    is a member (it has an owner), and the placement's node is its owner or encloses
    it, as the entity whose head is on the row does for ``enum colour { RED, ///<``."""
    comment = placement.comment
    entity = placement.node
    if comment is None or entity is None:
        return False
    target = data_target(comment, True)
    if target is None or target.owner is None:
        return False
    key = _node_key(entity)
    ancestor: TreeSitterNode | None = target.node
    while ancestor is not None:
        if _node_key(ancestor) == key:
            return True
        ancestor = ancestor.parent
    return False


_DECLARING_TYPES = frozenset(
    {
        "declaration",
        "function_definition",
        "field_declaration",
        "class_specifier",
        "struct_specifier",
        "union_specifier",
        "enum_specifier",
        "namespace_definition",
        "template_declaration",
        "friend_declaration",
        "type_definition",
        "alias_declaration",
        "preproc_def",
        "preproc_function_def",
        "enumerator",
    }
)
"""The C and C++ nodes that declare what a comment documents: a function, a class,
struct, union or enum, a namespace, a template or friend of one, and the data entities
and members (:func:`data_target`): a typedef or alias, a macro, an enumerator."""


# @A comment before code that could not be parsed, IMPL_DOXYGEN_UNPARSED_1, impl, [FE_DOXYGEN_NEEDS]
def before_unparsed_code(
    node: TreeSitterNode,
    comment_type: CommentType,
    *,
    member: bool = False,
    heads: Sequence[MisreadHead] = (),
) -> bool:
    """Whether the code the comment ``node`` documents could not be parsed: the first
    named sibling after it that is no comment, or, for a member comment
    (``member``), what it follows on its row (the macro whose line it ends, else the
    named sibling before it, comments passed over, when that ends on the comment's first
    row), is a tree-sitter ``ERROR`` node, or, in C and C++, a node that declares what
    a comment documents (:data:`_DECLARING_TYPES`) holding an error (an ``ERROR`` or a
    missing node), or a call-like decorator (:func:`decorator_statement`); or, in C and
    C++, the comment lies in the span of a misread head (``heads``,
    :func:`misread_heads`: from the code before the head to its body's end); or the
    comment lies inside such a broken declaring node (the nearest ancestor of the
    comment that is no ``ERROR`` node is one: the parser's recovery let a broken
    declaration run on over the comment). An ``ERROR`` around the comment alone does
    not count: a file wrapped whole in one would warn about every comment.

    :param node: A block's first comment.
    :param comment_type: The file's comment type.
    :param member: Whether that comment opens with a member marker.
    :param heads: The misread heads of the text ``node`` was parsed from that still
        count (in a recovery copy, those it does not read as a class).
    """
    cpp = comment_type == CommentType.cpp
    sibling = _member_item(node) if member else _next_item(node, COMMENT_TYPES)
    if sibling is not None and (
        sibling.is_error
        or (
            cpp
            and (_broken_declaring(sibling) or decorator_statement(sibling) is not None)
        )
    ):
        return True
    if not cpp:
        return False
    if any(head.start <= node.start_byte < head.end for head in heads):
        return True
    ancestor = node.parent
    while ancestor is not None and ancestor.is_error:
        ancestor = ancestor.parent
    return ancestor is not None and _broken_declaring(ancestor)


def _broken_declaring(node: TreeSitterNode) -> bool:
    """Whether ``node`` declares what a comment documents (:data:`_DECLARING_TYPES`) and
    holds an error (an ``ERROR`` or a missing node)."""
    return node.type in _DECLARING_TYPES and node.has_error


def _next_item(node: TreeSitterNode, passed: Collection[str]) -> TreeSitterNode | None:
    """The first named sibling after ``node`` whose kind is none of ``passed``."""
    sibling = node.next_named_sibling
    while sibling is not None and sibling.type in passed:
        sibling = sibling.next_named_sibling
    return sibling


def _member_item(comment: TreeSitterNode) -> TreeSitterNode | None:
    """What the member comment ``comment`` follows on its row: the macro definition whose
    line it ends (its parent), else the named sibling before it, comments passed over,
    when that ends on the comment's first row."""
    parent = comment.parent
    if parent is not None and parent.type in _MACRO_TYPES:
        return parent
    item = comment.prev_named_sibling
    while item is not None and item.type in COMMENT_TYPES:
        item = item.prev_named_sibling
    if item is None or item.end_point.row != comment.start_point.row:
        return None
    return item


def _names_the_entity(parsed: ParsedBlock, scope: CodeScope) -> bool:
    """Whether the structural block ``parsed`` names the entity of ``scope``, by the
    name the record carries (in C and C++ the name the whole file gives it)."""
    qualified_name = scope["qualified_name"]
    if qualified_name is None:
        return False
    semantic = scope["semantic"]
    last_part = semantic[-1]["name"] if semantic else qualified_name
    return parsed.names_entity(qualified_name, last_part)


# --------------------------------------------------------------------------------------
# Data entities and members (C and C++)


@dataclass(frozen=True)
class DataTarget:
    """What a C or C++ Doxygen block documents that the marker layer has no entity for
    (:func:`data_target`): a data entity, which makes a need of its own, or a member of a
    struct, union, class or enum, which its documented parent's need lists."""

    node: TreeSitterNode
    """The entity's or member's node (a template's or ``extern "C"``'s inner node)."""
    kind: str
    """A data entity's kind: ``macro``, ``typedef``, ``variable``, or the ``struct``,
    ``union``, ``class`` or ``enum`` a ``typedef`` names; a member's: ``variable`` (a
    data member), ``typedef`` (a type alias) or ``enumerator``."""
    name: TreeSitterNode
    """The node holding its own name."""
    owner: TreeSitterNode | None
    """A member's struct, union, class or enum specifier (the one whose body holds it);
    ``None`` for a data entity."""


_MACRO_TYPES = frozenset({"preproc_def", "preproc_function_def"})
"""A macro definition, object-like or function-like."""

_TRIVIA_TYPES = COMMENT_TYPES | {"attribute_declaration"}
"""What a C or C++ comment's next item is looked for past: comments and attributes."""

_ARM_TYPES = frozenset(
    {"preproc_if", "preproc_ifdef", "preproc_elif", "preproc_elifdef", "preproc_else"}
)
"""The nodes of a preprocessor conditional's arms, which a member may stand in."""

_MEMBER_BODIES = frozenset({"field_declaration_list", "enumerator_list"})
"""The bodies whose items are members of their specifier."""

_SPECIFIER_KINDS: dict[str, EntityKind] = {
    "class_specifier": "class",
    "struct_specifier": "struct",
    "union_specifier": "union",
    "enum_specifier": "enum",
}

_NAME_TYPES = frozenset(
    {"identifier", "field_identifier", "type_identifier", "qualified_identifier"}
)
"""The nodes a declarator chain ends in: the declared name."""


# @What a Doxygen comment documents that the marker layer has no entity for, IMPL_DOXYGEN_DATA_1, impl, [FE_DOXYGEN_NEEDS]
def data_target(comment: TreeSitterNode, member: bool) -> DataTarget | None:
    """The data entity or member a C or C++ Doxygen block whose first comment is
    ``comment`` documents, when the attachment placed it on no entity it accepts.

    Nothing inside a function's body. A member comment (``///<``) documents what it
    follows on its row: the macro whose line it ends (its parent is the definition),
    else the item before it, comments passed over, when that item ends on the comment's
    first row. Any other comment documents the item after it, comments and attributes
    passed over. The item is read through a ``template`` declaration (its last named
    child) and an ``extern "C"`` (its ``body``), and documents nothing when it holds an
    error. Of the items:

    - a macro definition (``#define``, object- or function-like) is a ``macro``,
      wherever it stands;
    - a ``typedef`` is a ``typedef`` named by its first declarator, or, when its type
      is a struct, union, class or enum with a body and its first declarator is a plain
      name, that ``struct``, ``union``, ``class`` or ``enum``; a ``using`` alias is a
      ``typedef``;
    - a declaration or field declaration that declares no function is a ``variable``
      named by its first declarator, except that a field declaration with no declarator
      whose type is a named struct, union, class or enum with a body is that type (one
      nested in a class body): an entity of its kind, never a member;
    - an enumerator is an ``enumerator``.

    An item in the body of a struct, union, class or enum (a field declaration list or
    an enumerator list, through any conditional arms) is that specifier's member, a
    macro excepted; any other is a data entity. A declarator's name is read through
    its init, pointer, reference, array, function, parenthesized and attributed
    declarators; an item without one documents nothing.

    :param comment: The block's first comment, in the tree the placement read.
    :param member: Whether that comment opens with a member marker.
    """
    if in_function_body(comment):
        return None
    item = _member_item(comment) if member else _next_item(comment, _TRIVIA_TYPES)
    if item is None:
        return None
    owner = _member_owner(item)
    for _ in range(4):
        if item.type == "template_declaration":
            named = [c for c in item.named_children if c.type not in COMMENT_TYPES]
            item = named[-1] if named else None
        elif item.type == "linkage_specification":
            item = item.child_by_field_name("body")
        else:
            break
        if item is None:
            return None
    if item.has_error:
        return None
    return _classified(item, owner)


def _member_owner(item: TreeSitterNode) -> TreeSitterNode | None:
    """The struct, union, class or enum specifier whose body holds ``item`` (through any
    conditional arms), ``None`` when no body does."""
    parent = item.parent
    while parent is not None and parent.type in _ARM_TYPES:
        parent = parent.parent
    if parent is None or parent.type not in _MEMBER_BODIES:
        return None
    return parent.parent


def _classified(
    item: TreeSitterNode, owner: TreeSitterNode | None
) -> DataTarget | None:
    """The data entity or member ``item`` is (:func:`data_target`), ``owner`` its
    specifier when a body holds it."""
    kind: str
    if item.type in _MACRO_TYPES:
        name = item.child_by_field_name("name")
        return None if name is None else DataTarget(item, "macro", name, None)
    if item.type == "enumerator":
        name = item.child_by_field_name("name")
        if name is None or owner is None:
            return None
        return DataTarget(item, "enumerator", name, owner)
    if item.type == "type_definition":
        declarator = item.child_by_field_name("declarator")
        name = _declared_name(declarator)
        if name is None or declarator is None:
            return None
        kind = "typedef"
        written = item.child_by_field_name("type")
        if (
            owner is None
            and written is not None
            and written.type in _SPECIFIER_KINDS
            and written.child_by_field_name("body") is not None
            and declarator.type == "type_identifier"
        ):
            kind = _SPECIFIER_KINDS[written.type]
        return DataTarget(item, kind, name, owner)
    if item.type == "alias_declaration":
        name = item.child_by_field_name("name")
        return None if name is None else DataTarget(item, "typedef", name, owner)
    if item.type in ("declaration", "field_declaration"):
        if cpp_declares_function(item):
            return None
        declarator = item.child_by_field_name("declarator")
        written = item.child_by_field_name("type")
        if (
            declarator is None
            and item.type == "field_declaration"
            and written is not None
            and written.type in _SPECIFIER_KINDS
            and written.child_by_field_name("body") is not None
            and (name := written.child_by_field_name("name")) is not None
        ):
            # a type nested in a class body: an entity of its own, which lists its members
            return DataTarget(written, _SPECIFIER_KINDS[written.type], name, None)
        name = _declared_name(declarator)
        return None if name is None else DataTarget(item, "variable", name, owner)
    return None


def _declared_name(declarator: TreeSitterNode | None) -> TreeSitterNode | None:
    """The name a declarator declares: the node its chain ends in, read through the
    declarators that wrap one (their ``declarator`` field, else their first named child
    that is a declarator or a name)."""
    node = declarator
    for _ in range(16):
        if node is None or node.type in _NAME_TYPES:
            return node
        inner = node.child_by_field_name("declarator")
        if inner is None:
            inner = next(
                (
                    child
                    for child in node.named_children
                    if child.type in _NAME_TYPES or child.type.endswith("declarator")
                ),
                None,
            )
        node = inner
    return None


def _data_placement(
    target: DataTarget,
    placement: Placement,
    comment: TreeSitterNode,
    src_file: SourceFile,
) -> Placement:
    """The placement of a block on the data entity ``target``: its ``scope`` named as
    the whole file names its entities (a macro by its name alone), mechanism
    ``doc_comment``, in the tree ``placement`` read."""
    names = (placement.source or src_file).cpp_names
    name = describe_cpp_data(
        target.node,
        cast("EntityKind", target.kind),
        target.name,
        names.source if names is not None else None,
    )
    if names is not None and target.kind != "macro":
        name = names.qualify(name, target.node.start_point.row + 1)
    node = target.node
    end = node.end_point
    # a macro's node holds its line feed: its last line is the one before
    last_row = (
        end.row - 1 if end.column == 0 and end.row > node.start_point.row else end.row
    )
    scope: CodeScope = {
        "kind": node.type,
        "start": node.start_point.row + 1,
        "end": last_row + 1,
        "language": scope_language(CommentType.cpp, src_file.filepath),
        "entity_kind": target.kind,
        "qualified_name": name.qualified_name,
        "semantic": list(name.semantic) if name.semantic is not None else None,
        "mechanism": "doc_comment",
    }
    return Placement(
        target.node, scope, comment=comment, source=placement.source, data=True
    )


def _node_key(node: TreeSitterNode) -> tuple[int, int, str]:
    """What tells a node of one tree from every other: its bytes and its kind."""
    return node.start_byte, node.end_byte, node.type


# @Members listed in their documented parent's need, IMPL_DOXYGEN_MEMBERS_2, impl, [FE_DOXYGEN_NEEDS]
def _resolve_members(reads: Sequence[_Read]) -> None:
    """Give each member block to its parent: the entity block of the file placed on the
    member's specifier, or on the ``typedef`` whose type that specifier is; through an
    anonymous struct or union (a specifier with no ``name``) that is a member itself, its
    outer specifier's parent, the member then listed by its path (:func:`_parent_of`).
    The parent lists it (:attr:`_Read.members`, in source order). A member whose parent
    is a later arm's block (:func:`_mark_later_arms`) yields nothing and warns nothing,
    as its parent, and its trace commands join the first arm's need with its parent's;
    one whose specifier no entity block documents becomes what it would be without its
    member (:attr:`_Read.fallback`)."""
    parents: dict[tuple[int, int, str], _Read] = {}
    for read in reads:
        placement = read.placement
        if read.outcome is _Outcome.ENTITY and placement is not None:
            node = placement.node
            if node is not None:
                parents.setdefault(_node_key(node), read)
    for read in reads:
        target = read.target
        if read.outcome is not _Outcome.MEMBER or target is None:
            continue
        parent, path = _parent_of(target, parents)
        if parent is None:
            read.outcome = read.fallback
        else:
            # a later arm's member yields nothing of its own, as its parent; its trace
            # commands join the first arm's need with its parent's (see ``_record``)
            read.later_arm = parent.later_arm
            read.member_path = path
            parent.members.append(read)


def _documented(
    specifier: TreeSitterNode, parents: Mapping[tuple[int, int, str], _Read]
) -> _Read | None:
    """The entity block placed on ``specifier``, or on the ``typedef`` whose type it is."""
    parent = parents.get(_node_key(specifier))
    outer = specifier.parent
    if (
        parent is None
        and outer is not None
        and outer.type == "type_definition"
        and (written := outer.child_by_field_name("type")) is not None
        and _node_key(written) == _node_key(specifier)
    ):
        parent = parents.get(_node_key(outer))
    return parent


# @Members of anonymous structs and unions listed by their path, IMPL_DOXYGEN_MEMBERS_3, impl, [FE_DOXYGEN_NEEDS]
def _parent_of(
    target: DataTarget, parents: Mapping[tuple[int, int, str], _Read]
) -> tuple[_Read | None, str | None]:
    """The parent of the member ``target``, and its path: the entity block placed on its
    specifier (or that specifier's ``typedef``), with no path; else, while the specifier
    is anonymous (no ``name`` field) and is the type of a ``field_declaration`` of an
    outer specifier's body (through conditional arms), the outer specifier's, the path
    gaining that field's declared name (none for an anonymous member without one). The
    path is the field names outermost first, then the member's own name, joined by
    ``.`` (``b.ISR``); ``None`` when no field name is on it."""
    owner = target.owner
    names: list[str] = []
    while owner is not None:
        parent = _documented(owner, parents)
        if parent is not None:
            if not names:
                return parent, None
            own = target.name.text or b""
            return parent, ".".join(
                [*reversed(names), own.decode("utf-8", errors="replace")]
            )
        field_node = owner.parent
        if (
            owner.child_by_field_name("name") is not None
            or field_node is None
            or field_node.type != "field_declaration"
        ):
            return None, None
        declared = _declared_name(field_node.child_by_field_name("declarator"))
        if declared is not None:
            names.append((declared.text or b"").decode("utf-8", errors="replace"))
        owner = _member_owner(field_node)
    return None, None


def _same_entity(earlier: _Read, later: _Read) -> bool:
    """Whether two blocks are entity blocks attached to the same entity (equal scope
    ``start``, ``end``, ``kind`` and ``qualified_name``), or member blocks documenting
    the same member (the same node)."""
    if earlier.outcome is _Outcome.MEMBER and later.outcome is _Outcome.MEMBER:
        return (
            earlier.target is not None
            and later.target is not None
            and _node_key(earlier.target.node) == _node_key(later.target.node)
        )
    if earlier.outcome is not _Outcome.ENTITY or later.outcome is not _Outcome.ENTITY:
        return False
    a = earlier.placement.scope if earlier.placement is not None else None
    b = later.placement.scope if later.placement is not None else None
    if a is None or b is None:
        return False
    return (
        a["start"] == b["start"]
        and a["end"] == b["end"]
        and a["kind"] == b["kind"]
        and a["qualified_name"] == b["qualified_name"]
    )


Arm = tuple[int, int]
"""A preprocessor conditional a row lies in: the row of its opening directive line and
the arm (0 for what its ``#if``, ``#ifdef`` or ``#ifndef`` guards, 1 after its first
``#elif``, ``#elifdef``, ``#elifndef`` or ``#else``, and so on)."""

_OPENS = frozenset({"if", "ifdef", "ifndef"})
_NEXT_ARM = frozenset({"elif", "elifdef", "elifndef", "else"})


@dataclass(frozen=True)
class _DirectiveLine:
    """A conditional's directive line of a file's text."""

    first: int
    """The row its ``#`` (or ``%:``) is on."""
    last: int
    """The row of the line feed that ends it (a splice, or a block comment spanning
    rows, continues it)."""
    name: str
    """The directive's keyword (``if``, ``else``, ``endif``, …)."""
    operand: str
    """Its operand, as :func:`~sphinx_codelinks.analyse.cpp_lexer.operand` reads it."""
    start: int = 0
    """The offset of its ``#`` in the text."""
    end: int = 0
    """The offset of the line feed that ends it (or the text's end)."""


def _directive_lines(
    lines: Sequence[str], text: bytes | None = None
) -> Iterator[_DirectiveLine]:
    """The conditionals' directive lines of a file (its rows), in order, as the
    comment-aware lexer finds them (:func:`~sphinx_codelinks.analyse.cpp_lexer.
    directives`): a ``#`` inside a comment, a literal or a raw string, or after code on
    its line, opens none; one after blank space and comments does, as does ``%:``.

    :param lines: The file's rows.
    :param text: The file as written (line breaks normalised to line feeds), whose byte
        offsets the lines' ``start`` and ``end`` are then; by default the rows joined
        and encoded, which differs from the file where it is not valid UTF-8.
    """
    if text is None:
        text = "\n".join(lines).encode("utf-8")
    rows = cpp_lexer.Rows(text)
    for directive in cpp_lexer.directives(text):
        name = directive.keyword
        if name in _OPENS or name in _NEXT_ARM or name == "endif":
            yield _DirectiveLine(
                rows.of(directive.hash),
                rows.of(directive.end),
                name,
                directive.operand,
                directive.hash,
                directive.end,
            )


def conditional_arms(lines: Sequence[str]) -> list[tuple[Arm, ...]]:
    """For each row of a file (its lines split at line feeds), the preprocessor
    conditionals it lies in, outermost first (:data:`Arm`). Read from the directive
    lines of the text (:func:`_directive_lines`, comment-aware), not from the tree,
    which tree-sitter may not build for a conditional it cannot digest: ``if``, ``ifdef`` and ``ifndef``
    open a conditional at arm 0, ``elif``, ``elifdef``, ``elifndef`` and ``else`` move
    the innermost open one to its next arm, and ``endif`` closes it; an ``endif`` with
    nothing open is passed over, and a conditional still open at the file's end runs to
    it. A directive line lies in the arm it ends (its continued rows in the arm it
    starts).

    :param lines: The file's rows.
    """
    rows: list[tuple[Arm, ...]] = []
    open_arms: list[Arm] = []
    for directive in _directive_lines(lines):
        rows.extend(tuple(open_arms) for _ in range(len(rows), directive.first + 1))
        name = directive.name
        if name in _OPENS:
            open_arms.append((directive.first, 0))
        elif name in _NEXT_ARM:
            if open_arms:
                opened, arm = open_arms[-1]
                open_arms[-1] = (opened, arm + 1)
        elif open_arms:
            open_arms.pop()
    rows.extend(tuple(open_arms) for _ in range(len(rows), len(lines)))
    return rows


@dataclass(frozen=True)
class ConditionalGroup:
    """One preprocessor conditional of a file, as :func:`conditional_groups` reads it
    from the directive lines of its text: its opening line, the line that starts each
    later arm, and the ``#endif`` that closes it."""

    directives: tuple[tuple[int, int], ...]
    """Each of its directive lines as the first and last row it spans, in order: the
    ``#if``, ``#ifdef`` or ``#ifndef``, one ``#elif``, ``#elifdef``, ``#elifndef`` or
    ``#else`` per later arm, and the ``#endif`` when one closes it."""
    closed: bool
    """Whether an ``#endif`` closes it."""
    end: int
    """Its last row: its ``#endif``'s last row, or, still open, the file's last row."""
    lines: tuple[_DirectiveLine, ...] = ()
    """Its directive lines themselves, as :attr:`directives` lists their rows."""

    @property
    def arms(self) -> int:
        """How many arms it has."""
        return len(self.directives) - self.closed

    def arm_rows(self, arm: int) -> range:
        """The rows of ``arm`` (0-based): from the row after the directive line that
        starts it to the row before the next directive line of the group (or to
        :attr:`end` for the last arm of a group still open)."""
        start = self.directives[arm][1] + 1
        if arm + 1 < len(self.directives):
            return range(start, self.directives[arm + 1][0])
        return range(start, self.end + 1)


def conditional_groups(
    lines: Sequence[str], text: bytes | None = None
) -> list[ConditionalGroup]:
    """The preprocessor conditionals of a file (its rows), outer ones before the ones
    they hold, read from the same directive lines as :func:`conditional_arms` and by
    the same rules: an ``#endif`` with nothing open is passed over, and a conditional
    still open at the file's end runs to it.

    :param lines: The file's rows.
    :param text: The file as written, whose byte offsets the directive lines' are
        (:func:`_directive_lines`).
    """
    found: list[list[_DirectiveLine]] = []
    ends: list[int | None] = []
    opened: list[int] = []
    for directive in _directive_lines(lines, text):
        if directive.name in _OPENS:
            opened.append(len(found))
            found.append([directive])
            ends.append(None)
        elif not opened:
            continue
        elif directive.name in _NEXT_ARM:
            found[opened[-1]].append(directive)
        else:
            index = opened.pop()
            found[index].append(directive)
            ends[index] = directive.last
    last = max(len(lines) - 1, 0)
    return [
        ConditionalGroup(
            tuple((line.first, line.last) for line in group),
            end is not None,
            last if end is None else end,
            tuple(group),
        )
        for group, end in zip(found, ends, strict=True)
    ]


def error_rows(root: TreeSitterNode) -> list[tuple[int, int]]:
    """The rows of a tree the parser could not read, as (first, last) spans in document
    order: every ``ERROR`` node's rows, from its start row to its end row, and every
    missing node's row (its start row; a missing node is empty).

    :param root: The tree's root.
    """
    spans: list[tuple[int, int]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.is_error:
            spans.append((node.start_point.row, node.end_point.row))
            continue
        if node.is_missing:
            spans.append((node.start_point.row, node.start_point.row))
            continue
        stack.extend(
            child
            for child in reversed(node.children)
            if child.has_error or child.is_missing
        )
    return spans


@dataclass(frozen=True)
class RecoveryCopy:
    """A C or C++ file read by one arm per conditional group that breaks its parse, its
    misread declaration heads' decorators left out (:func:`recovery_copy`)."""

    text: bytes
    """The copy: the file with its other arms' rows, its directive lines and the bytes
    of :attr:`decorators` blanked (:func:`recovery_copy`)."""
    blanked: frozenset[int]
    """The rows blanked: every row of an arm not read, and every row a blanked
    directive line spans (from its ``#`` on)."""
    decorators: tuple[tuple[int, int], ...] = ()
    """The byte ranges of the decorators blanked (:func:`decorator_spans`): each byte but
    a line feed a space."""


def _longest_arm(group: ConditionalGroup, arms: Sequence[int]) -> int:
    """Of ``arms`` of ``group``, the one with the most rows, the first of those on a
    tie."""
    return max(arms, key=lambda arm: (len(group.arm_rows(arm)), -arm))


_CONSTANT_NAMES = frozenset({"if", "elif"})
"""The directives whose condition may be a constant."""


def constant_condition(name: str, operand: str) -> str | None:
    """The constant a directive line's condition is: ``"0"`` or ``"1"`` when the line is
    an ``#if`` or ``#elif`` (``name``) whose operand (comments and splices removed,
    blank runs one space, trimmed: :func:`~sphinx_codelinks.analyse.cpp_lexer.operand`)
    is that literal, else ``None``. Only the literal counts: ``(0)``, ``0L``, ``00`` or
    ``false`` is no constant.

    :param name: The directive's keyword.
    :param operand: Its operand.
    """
    if name not in _CONSTANT_NAMES:
        return None
    return operand if operand in ("0", "1") else None


def _arm_read(group: ConditionalGroup, kept: Collection[int] | None) -> int:
    """The arm a group that breaks the parse is read by (:func:`recovery_copy`): under
    ``[preprocessor]`` (``kept`` given) the first arm holding a row a kept comment
    starts on; else the first arm an ``#if 1`` or ``#elif 1`` opens; else the arm with
    the most rows (the first on a tie) of those no ``#if 0`` or ``#elif 0`` opens, or of
    all arms when every arm is opened so."""
    if kept is not None:
        arm = _first_arm_holding(group, kept)
        if arm is not None:
            return arm
    constants = [
        constant_condition(group.lines[arm].name, group.lines[arm].operand)
        for arm in range(group.arms)
    ]
    if "1" in constants:
        return constants.index("1")
    live = [arm for arm in range(group.arms) if constants[arm] != "0"]
    return _longest_arm(group, live or range(group.arms))


def _first_arm_holding(group: ConditionalGroup, rows: Collection[int]) -> int | None:
    """The first arm of ``group`` that holds one of ``rows``, ``None`` when none does."""
    return next(
        (
            arm
            for arm in range(group.arms)
            if any(row in rows for row in group.arm_rows(arm))
        ),
        None,
    )


_CONDITIONAL_NODES = frozenset({"preproc_if", "preproc_ifdef"})
"""The nodes tree-sitter builds for a conditional from its opening line (``#ifndef``
included)."""


def _broken_conditional_rows(root: TreeSitterNode) -> set[int]:
    """The rows on which a conditional node the parse built (:data:`_CONDITIONAL_NODES`)
    holding an error (``has_error``) starts; only the subtrees holding an error are
    walked, since no other holds such a node."""
    rows: set[int] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in _CONDITIONAL_NODES and node.has_error:
            rows.add(node.start_point.row)
        stack.extend(child for child in node.children if child.has_error)
    return rows


# @Conditional code the parser cannot digest read by one arm, IMPL_DOXYGEN_RECOVERY_1, impl, [FE_DOXYGEN_NEEDS]
def recovery_copy(
    source: bytes,
    root: TreeSitterNode,
    lines: Sequence[str],
    kept: Collection[int] | None = None,
    decorators: Sequence[tuple[int, int]] = (),
) -> RecoveryCopy | None:
    """The copy of a C or C++ file that the Doxygen pass reads a comment or a definition
    from when the file's own parse reads it badly (:func:`extract_blocks`): every
    conditional group that breaks the parse read by one arm, and the ``decorators`` of
    the declaration heads the parse misreads (:func:`decorator_spans`) blanked.

    Every function body's contents are blanked too (:func:`function_bodies`), which
    document nothing, so a statement the grammar cannot read there breaks nothing
    around it; a file whose parse holds an error gets a copy for that alone.

    A group (:func:`conditional_groups`) breaks the parse when a row from its opening
    line's first row to its last row is a row of an error (:func:`error_rows`), or when
    a conditional node the parse built (a ``preproc_if`` or ``preproc_ifdef``) that holds
    an error starts on its opening line's first row: a group whose arm opens a brace another group
    closes (``extern "C" {``) reaches past its own rows in the parse. It is read by one
    arm (:func:`_arm_read`): under ``[preprocessor]`` (``kept`` given) the first arm
    holding a row a comment libclang kept starts on, the arm the compiler read; else, and
    when no arm holds one, the first arm an ``#if 1`` or ``#elif 1`` opens
    (:func:`constant_condition`); else the arm with the most rows (the first of them on a
    tie), which holds the most code, an arm an ``#if 0`` or ``#elif 0`` opens never read
    while the group has another.
    Every row of its other arms is blanked whole, and each of its directive lines from
    its ``#`` (or ``%:``) to the line feed that ends it (a splice's rows, a comment on
    it and the rows of a block comment it takes along included; what stands before the
    ``#`` on its row stays): each byte but a line feed becomes a space, so the copy has
    the file's length and every row, byte offset and column of what it keeps stays the
    file's. A
    group that does not break the parse is left as written, and a group inside a
    blanked arm is blanked with it.

    :param source: The file as written, line breaks normalised to line feeds.
    :param root: The root of the file's parse.
    :param lines: The file's rows (``source`` split at its line feeds).
    :param kept: Under ``[preprocessor]``, the rows the comments libclang kept start on.
    :param decorators: The byte ranges of the decorators to blank.
    :return: The copy, or ``None`` when its parse holds no error and there is no
        decorator, or the copy would be the file itself, so the file is read as it is.
    """
    if not root.has_error and not decorators:
        return None
    spans = error_rows(root) if root.has_error else []
    built = _broken_conditional_rows(root)
    arm_rows: set[int] = set()
    directive_rows: set[int] = set()
    directive_bytes: list[tuple[int, int]] = []
    for group in conditional_groups(lines, source) if root.has_error else ():
        first = group.directives[0][0]
        if first not in built and not any(
            start <= group.end and end >= first for start, end in spans
        ):
            continue
        keep = _arm_read(group, kept)
        for line in group.lines:
            directive_rows.update(range(line.first, line.last + 1))
            directive_bytes.append((line.start, line.end))
        for arm in range(group.arms):
            if arm != keep:
                arm_rows.update(group.arm_rows(arm))
    blank = arm_rows | directive_rows
    text = bytearray(source)
    row_starts = [0, *(found.end() for found in re.finditer(b"\n", source))]
    for row in arm_rows - directive_rows:
        start = row_starts[row]
        end = row_starts[row + 1] - 1 if row + 1 < len(row_starts) else len(text)
        text[start:end] = b" " * (end - start)
    for start, end in (*directive_bytes, *decorators):
        for offset in range(start, end):
            if text[offset] != 0x0A:
                text[offset] = 0x20
    for opening, closing in function_bodies(bytes(text)):
        for offset in range(opening + 1, closing):
            if text[offset] != 0x0A:
                text[offset] = 0x20
    if bytes(text) == source:
        return None
    return RecoveryCopy(bytes(text), frozenset(blank), tuple(decorators))


_FUNCTION_QUALIFIERS = frozenset(
    {b")", b"const", b"volatile", b"noexcept", b"override", b"final", b"mutable"}
)
"""The code tokens a function body's ``{`` follows (:func:`function_body_depth`)."""


def function_bodies(text: bytes) -> list[tuple[int, int]]:
    """The function bodies of a C or C++ text that stand in no other, read from its code
    tokens (:func:`~sphinx_codelinks.analyse.cpp_lexer.code_tokens`), in order, each as
    the offsets of its ``{`` and of the ``}`` that matches it (the text's end when none
    does). A ``{`` that directly follows a ``)``, ``const``, ``volatile``, ``noexcept``,
    ``override``, ``final`` or ``mutable`` and opens no class body
    (:func:`_opens_class_body`: ``class Fin final {``) opens a body (a function's, a
    lambda's, a constructor's after its initializer list, a ``catch`` handler's).

    :param text: The text.
    """
    tokens = cpp_lexer.code_tokens(text)
    spans: list[tuple[int, int]] = []
    opened: list[int | None] = []
    for index, token in enumerate(tokens):
        word = text[token.start : token.end]
        if word == b"{":
            before = (
                text[tokens[index - 1].start : tokens[index - 1].end] if index else b""
            )
            outer = any(start is not None for start in opened)
            opened.append(
                token.start
                if before in _FUNCTION_QUALIFIERS
                and not outer
                and not _opens_class_body(tokens, text, index)
                else None
            )
        elif word == b"}" and opened:
            start = opened.pop()
            if start is not None:
                spans.append((start, token.start))
    spans.extend((start, len(text)) for start in opened if start is not None)
    return spans


_CLASS_SPECIFIERS = frozenset(
    {"class_specifier", "struct_specifier", "union_specifier"}
)


_DECLARING_AFTER_A_DECORATOR = frozenset(
    {
        "declaration",
        "function_definition",
        "class_specifier",
        "struct_specifier",
        "union_specifier",
        "enum_specifier",
        "template_declaration",
        "alias_declaration",
        "type_definition",
    }
)
"""What a call-like decorator may stand before (:func:`decorator_statement`)."""


_NOT_A_MACRO = frozenset(
    {
        *[
            "alignas",
            "alignof",
            "and",
            "and_eq",
            "asm",
            "auto",
            "bitand",
            "bitor",
            "bool",
            "break",
            "case",
            "catch",
            "char",
            "char8_t",
            "char16_t",
            "char32_t",
            "class",
            "compl",
            "concept",
            "const",
            "consteval",
            "constexpr",
            "constinit",
            "const_cast",
            "continue",
            "co_await",
            "co_return",
            "co_yield",
            "decltype",
            "default",
            "delete",
            "do",
            "double",
            "dynamic_cast",
            "else",
            "enum",
            "explicit",
            "export",
            "extern",
            "false",
            "float",
            "for",
            "friend",
            "goto",
            "if",
            "inline",
            "int",
            "long",
            "mutable",
            "namespace",
            "new",
            "noexcept",
            "not",
            "not_eq",
            "nullptr",
            "operator",
            "or",
            "or_eq",
            "private",
            "protected",
            "public",
            "register",
            "reinterpret_cast",
            "requires",
            "return",
            "short",
            "signed",
            "sizeof",
            "static",
            "static_assert",
            "static_cast",
            "struct",
            "switch",
            "template",
            "this",
            "thread_local",
            "throw",
            "true",
            "try",
            "typedef",
            "typeid",
            "typename",
            "union",
            "unsigned",
            "using",
            "virtual",
            "void",
            "volatile",
            "wchar_t",
            "while",
            "xor",
            "xor_eq",
            "final",
            "override",
            "_Alignas",
            "_Alignof",
            "_Atomic",
            "_Bool",
            "_Complex",
            "_Generic",
            "_Imaginary",
            "_Noreturn",
            "_Static_assert",
            "_Thread_local",
            "restrict",
            "__attribute__",
            "__declspec",
            "__restrict",
            "__extension__",
            "__inline",
            "__asm__",
        ]
    }
)
"""The words that are never a decorator macro, nor a class's name: the C and C++
keywords, ``final`` and ``override``, and the attribute and qualifier keywords the
grammar reads itself."""

_HEAD_KEYWORDS = frozenset({"class", "struct", "union"})
_ACCESS_LABELS = frozenset({"public", "protected", "private"})


@dataclass(frozen=True)
class MisreadHead:
    """A class, struct or union head with decorator macros in it, which the grammar
    misreads (:func:`misread_heads`)."""

    keyword: int
    """The offset of its ``class``, ``struct`` or ``union``."""
    start: int
    """Where its span starts: the end of the code token before its first token (its
    macro line's macro, else its keyword), ``0`` when there is none."""
    end: int
    """Where its span ends: past the ``}`` that matches the first ``{`` after its
    terminator, the text's end when none does, or past the ``;`` that comes first."""
    decorators: tuple[tuple[int, int], ...]
    """The byte ranges of its decorators, each from its name to its ``)`` when it has
    arguments."""


def _matching(tokens: Sequence[cpp_lexer.Token], text: bytes, at: int) -> int | None:
    """The index of the token closing the bracket at ``tokens[at]`` (``(`` or ``{``),
    counting only that bracket's kind; ``None`` when none does."""
    opening = text[tokens[at].start : tokens[at].end]
    closing = b")" if opening == b"(" else b"}"
    depth = 0
    for index in range(at, len(tokens)):
        word = text[tokens[index].start : tokens[index].end]
        if word == opening:
            depth += 1
        elif word == closing:
            depth -= 1
            if depth == 0:
                return index
    return None


def _decorator_items(
    tokens: Sequence[cpp_lexer.Token], text: bytes, at: int
) -> tuple[list[tuple[int, int, bool]], int]:
    """The run of words from ``tokens[at]``, each a word that is no keyword
    (:data:`_NOT_A_MACRO`) with, right after it, a balanced parenthesised argument list
    or none: each as its first and last token's index and whether it has arguments; and
    the index of the token after the run."""
    items: list[tuple[int, int, bool]] = []
    index = at
    while index < len(tokens):
        token = tokens[index]
        word = text[token.start : token.end].decode("utf-8", errors="replace")
        if token.kind != cpp_lexer.WORD or word in _NOT_A_MACRO:
            break
        last = index
        if (
            index + 1 < len(tokens)
            and text[tokens[index + 1].start : tokens[index + 1].end] == b"("
        ):
            closed = _matching(tokens, text, index + 1)
            if closed is None:
                break
            last = closed
        items.append((index, last, last != index))
        index = last + 1
    return items, index


def _class_body(tokens: Sequence[cpp_lexer.Token], text: bytes, at: int) -> bool:
    """Whether the braces opened at ``tokens[at]`` hold a class body: at their top level
    (no other brace or parenthesis open) a ``;``, an access label (``public``,
    ``protected``, ``private`` and ``:``), or a function body (a ``)`` then a ``{``);
    an initializer list (``struct point p {1, 2};``) holds none."""
    closed = _matching(tokens, text, at)
    stop = closed if closed is not None else len(tokens)
    depth = 0
    for index in range(at + 1, stop):
        word = text[tokens[index].start : tokens[index].end]
        after = (
            text[tokens[index + 1].start : tokens[index + 1].end]
            if index + 1 < len(tokens)
            else b""
        )
        if word in (b"(", b"{"):
            if depth == 0 and word == b"{" and index > at + 1:
                before = text[tokens[index - 1].start : tokens[index - 1].end]
                if before == b")":
                    return True
            depth += 1
        elif word in (b")", b"}"):
            depth -= 1
        elif depth == 0 and (
            word == b";"
            or (
                word.decode("ascii", errors="replace") in _ACCESS_LABELS
                and after == b":"
            )
        ):
            return True
    return False


def _head_end(tokens: Sequence[cpp_lexer.Token], text: bytes, at: int) -> int:
    """Where a head's span ends from its terminator ``tokens[at]``: past the ``}`` that
    matches the first ``{`` from there (outside parentheses), past a ``;`` that comes
    first, or the text's end."""
    depth = 0
    for index in range(at, len(tokens)):
        word = text[tokens[index].start : tokens[index].end]
        if word == b"(":
            depth += 1
        elif word == b")":
            depth -= 1
        elif depth == 0 and word == b";":
            return tokens[index].end
        elif depth == 0 and word == b"{":
            closed = _matching(tokens, text, index)
            return len(text) if closed is None else tokens[closed].end
    return len(text)


# @A declaration head the parser misreads because of decorator macros, IMPL_DOXYGEN_DECORATORS_1, impl, [FE_DOXYGEN_NEEDS]
def misread_heads(text: bytes) -> list[MisreadHead]:
    """The class, struct and union heads of a C or C++ text with decorator macros in
    them, read from its code tokens (:func:`~sphinx_codelinks.analyse.cpp_lexer.
    code_tokens`: never in a comment, a literal or a directive line), in order.

    A word ``class``, ``struct`` or ``union`` that does not follow ``enum`` is such a
    head when either holds:

    - **decorators in the head**: the words after it (:func:`_decorator_items`: each no
      keyword, each with a balanced argument list or none) are two or more, the last has
      no arguments (the name), and the token after them is ``:``, ``final`` or ``{``
      (with ``{``, the braces hold a class body, :func:`_class_body`). Every word but
      the last, with its arguments, is a decorator (``class MYLIB_API Widget {``,
      ``struct API ALIGNED(8) Point {``, ``class API Foo : public Base {``);
    - **a macro line before ``class``** (only ``class``: in C a macro line before
      ``struct`` comes with macros in its body and after it, lwIP's
      ``PACK_STRUCT_BEGIN``): the tokens before the keyword end with a word that is no
      keyword and its balanced argument list or none, the first token of which is the
      first code token of its row and the last of which is on an earlier row than the
      keyword (another lone macro line may stand before it); and after the keyword
      a name that is no keyword and ``:``, ``final`` or ``{``, or decorators in the head
      as above. That macro, with its arguments, is a decorator (comments may stand
      between it and ``class``).

    Token lengths and the grammar's error recovery decide nothing here.

    :param text: The file's text, line breaks normalised to line feeds.
    """
    tokens = cpp_lexer.code_tokens(text)
    rows = cpp_lexer.Rows(text)
    heads: list[MisreadHead] = []

    def word_at(index: int) -> bytes:
        token = tokens[index]
        return text[token.start : token.end]

    for index, token in enumerate(tokens):
        keyword = word_at(index).decode("ascii", errors="replace")
        if token.kind != cpp_lexer.WORD or keyword not in _HEAD_KEYWORDS:
            continue
        if index > 0 and word_at(index - 1) == b"enum":
            continue
        decorators: list[tuple[int, int]] = []
        items, after = _decorator_items(tokens, text, index + 1)
        terminator: int | None = None
        if (
            len(items) >= 2
            and not items[-1][2]
            and after < len(tokens)
            and word_at(after) in (b":", b"final", b"{")
            and (word_at(after) != b"{" or _class_body(tokens, text, after))
        ):
            decorators.extend(
                (tokens[first].start, tokens[last].end) for first, last, _ in items[:-1]
            )
            terminator = after
        first_token = index
        if keyword == "class":
            macro = _macro_line(tokens, text, rows, index)
            named = (
                len(items) >= 1
                and not items[0][2]
                and items[0][0] + 1 < len(tokens)
                and word_at(items[0][0] + 1) in (b":", b"final", b"{")
            )
            if macro is not None and (named or terminator is not None):
                decorators.insert(0, (tokens[macro[0]].start, tokens[macro[1]].end))
                first_token = macro[0]
                if terminator is None:
                    terminator = items[0][0] + 1
        if terminator is None:
            continue
        heads.append(
            MisreadHead(
                token.start,
                tokens[first_token - 1].end if first_token > 0 else 0,
                _head_end(tokens, text, terminator),
                tuple(decorators),
            )
        )
    return heads


def _macro_line(
    tokens: Sequence[cpp_lexer.Token],
    text: bytes,
    rows: cpp_lexer.Rows,
    keyword: int,
) -> tuple[int, int] | None:
    """The macro line right before the ``class`` at ``tokens[keyword]``, as the first and
    last token's index (:func:`misread_heads`), or ``None``."""
    last = keyword - 1
    if last < 0:
        return None
    first = last
    if text[tokens[last].start : tokens[last].end] == b")":
        depth = 0
        while first >= 0:
            word = text[tokens[first].start : tokens[first].end]
            if word == b")":
                depth += 1
            elif word == b"(":
                depth -= 1
                if depth == 0:
                    break
            first -= 1
        first -= 1
        if first < 0:
            return None
    name = text[tokens[first].start : tokens[first].end].decode(
        "utf-8", errors="replace"
    )
    if tokens[first].kind != cpp_lexer.WORD or name in _NOT_A_MACRO:
        return None
    if rows.of(tokens[last].end - 1) >= rows.of(tokens[keyword].start):
        return None
    if first > 0 and rows.of(tokens[first - 1].end - 1) >= rows.of(tokens[first].start):
        return None
    return first, last


def decorator_statement(node: TreeSitterNode) -> TreeSitterNode | None:
    """The call-like decorator macro (``DEPRECATED("x")``, ``MYLIB_DECL(x)``) the C++
    grammar reads as a statement before a declaration, or ``None`` when ``node`` is no
    such statement.

    ``node`` is an ``expression_statement`` whose last child is a missing ``;``, or an
    ``ERROR`` node, whose only named child is a ``call_expression`` whose ``function``
    field is an ``identifier``; it lies inside no function's body, and its next named
    sibling is a declaration, a function definition, a class, struct, union or enum
    specifier, a template declaration, an alias declaration or a typedef. The decorator
    is the ``call_expression``.

    :param node: Any node.
    """
    if node.type == "expression_statement":
        last = node.children[-1] if node.children else None
        if last is None or last.type != ";" or not last.is_missing:
            return None
    elif not node.is_error:
        return None
    named = node.named_children
    if len(named) != 1 or named[0].type != "call_expression":
        return None
    function = named[0].child_by_field_name("function")
    following = node.next_named_sibling
    if (
        function is None
        or function.type != "identifier"
        or following is None
        or following.type not in _DECLARING_AFTER_A_DECORATOR
        or in_function_body(node)
    ):
        return None
    return named[0]


@cache
def _decorator_query() -> Query:
    """The query that finds the nodes :func:`decorator_statement` reads."""
    return Query(
        Language(tree_sitter_cpp.language()),
        "(expression_statement (call_expression function: (identifier))) @node "
        "(ERROR (call_expression function: (identifier))) @node",
    )


# @A call-like macro before a member declaration in a class body, IMPL_DOXYGEN_DECORATORS_2, impl, [FE_DOXYGEN_NEEDS]
def member_decorators(text: bytes) -> list[tuple[int, int]]:
    """The decorator macros of the class bodies of a C or C++ text, read from its code
    tokens (:func:`~sphinx_codelinks.analyse.cpp_lexer.code_tokens`), in order, each as
    its byte range.

    Such a decorator stands directly in a class body (the innermost ``{`` open around
    it, matched by the code tokens, opens a class body, :func:`_opens_class_body`) and
    starts with a word that is no keyword (:data:`_NOT_A_MACRO`), the first code token
    of its row:

    - with a balanced parenthesised argument list right after it whose ``)`` is the
      last code token of its row, followed by a word or ``~``
      (``MBED_DEPRECATED_SINCE("6.0", "use x")`` above ``float read() const;``);
    - alone on its row, followed by a keyword or by such a decorator
      (``JSON_HEDLEY_RETURNS_NON_NULL`` above ``static T* create();``); one followed by
      another word, or with a member comment (``///<``, ``//!<``, ``/**<``, ``/*!<``)
      on its row, is a member written as a macro (FreeRTOS'
      ``listFIRST_LIST_ITEM_INTEGRITY_CHECK_VALUE``), never a decorator;
    - followed by a ``:`` that is the last code token of its row: a macro access label
      (``JSON_PRIVATE_UNLESS_TESTED:``), blanked with its ``:``.

    :param text: The file's text, line breaks normalised to line feeds.
    """
    tokens = cpp_lexer.code_tokens(text)
    rows = cpp_lexer.Rows(text)

    def word(index: int) -> bytes:
        return text[tokens[index].start : tokens[index].end]

    def starts_row(index: int) -> bool:
        return index == 0 or rows.of(tokens[index - 1].end - 1) < rows.of(
            tokens[index].start
        )

    def ends_row(index: int) -> bool:
        return index + 1 == len(tokens) or rows.of(tokens[index + 1].start) > rows.of(
            tokens[index].end - 1
        )

    def macro(index: int) -> bool:
        return (
            index < len(tokens)
            and tokens[index].kind == cpp_lexer.WORD
            and word(index).decode("ascii", errors="replace") not in _NOT_A_MACRO
            and starts_row(index)
        )

    def call_like(index: int) -> int | None:
        """The index of the ``)`` of a call-like decorator at ``index``."""
        if not macro(index) or index + 1 >= len(tokens) or word(index + 1) != b"(":
            return None
        closed = _matching(tokens, text, index + 1)
        if closed is None or not ends_row(closed) or closed + 1 >= len(tokens):
            return None
        following = tokens[closed + 1]
        if following.kind == cpp_lexer.WORD or word(closed + 1) == b"~":
            return closed
        return None

    found: list[tuple[int, int]] = []
    bodies: list[bool] = []
    index = 0
    while index < len(tokens):
        current = word(index)
        if current == b"{":
            bodies.append(_opens_class_body(tokens, text, index))
        elif current == b"}":
            if bodies:
                bodies.pop()
        elif bodies and bodies[-1] and macro(index) and index + 1 < len(tokens):
            closed = call_like(index)
            if closed is not None:
                found.append((tokens[index].start, tokens[closed].end))
                index = closed + 1
                continue
            following = word(index + 1)
            if following == b":" and ends_row(index + 1):
                found.append((tokens[index].start, tokens[index + 1].end))
                index += 2
                continue
            if (
                ends_row(index)
                and not _MEMBER_COMMENT.search(
                    text, tokens[index].end, _row_end(text, tokens[index].end)
                )
                and (
                    (
                        tokens[index + 1].kind == cpp_lexer.WORD
                        and following.decode("ascii", errors="replace") in _NOT_A_MACRO
                    )
                    or call_like(index + 1) is not None
                )
            ):
                found.append((tokens[index].start, tokens[index].end))
        index += 1
    return found


_MEMBER_COMMENT = re.compile(rb"///<|//!<|/\*\*<|/\*!<")
"""A member comment's opening, which makes a lone macro before it a member."""


def _row_end(text: bytes, at: int) -> int:
    """The offset of the line feed that ends the row of ``at``, or the text's end."""
    end = text.find(b"\n", at)
    return len(text) if end < 0 else end


def _opens_class_body(tokens: Sequence[cpp_lexer.Token], text: bytes, at: int) -> bool:
    """Whether the ``{`` at ``tokens[at]`` opens a class body: walking back from it to
    the nearest ``;``, ``{`` or ``}`` (or the text's start), a word ``class``, ``struct``
    or ``union`` that does not follow ``enum`` is found, and no ``=`` or ``)`` lies
    between the last such word and the ``{``."""
    index = at - 1
    while index >= 0:
        word = text[tokens[index].start : tokens[index].end]
        if word in (b";", b"{", b"}"):
            return False
        if word in (b"=", b")"):
            return False
        if (
            tokens[index].kind == cpp_lexer.WORD
            and word.decode("ascii", errors="replace") in _HEAD_KEYWORDS
        ):
            return (
                index == 0
                or text[tokens[index - 1].start : tokens[index - 1].end] != b"enum"
            )
        index -= 1
    return False


def decorator_spans(
    root: TreeSitterNode,
    heads: Sequence[MisreadHead] = (),
    members: Sequence[tuple[int, int]] = (),
) -> list[tuple[int, int]]:
    """The byte ranges of every decorator of a C or C++ file: those of its misread heads
    (:func:`misread_heads`), its class bodies' call-like decorators
    (:func:`member_decorators`) and each call-like decorator its tree reads as a
    statement (:func:`decorator_statement`), in document order, each once.

    :param root: The tree's root.
    :param heads: The file's misread heads.
    :param members: The file's class bodies' decorators.
    """
    found = {span for head in heads for span in head.decorators}
    found.update(members)
    for node in QueryCursor(_decorator_query()).captures(root).get("node", ()):
        decorator = decorator_statement(node)
        if decorator is not None:
            found.add((decorator.start_byte, decorator.end_byte))
    return sorted(found)


def head_recovered(root: TreeSitterNode, head: MisreadHead) -> bool:
    """Whether a tree reads the misread ``head`` as a class, struct or union: a specifier
    node starting at its keyword, with a body, holding no error and inside no ``ERROR``
    node."""
    node: TreeSitterNode | None = root.descendant_for_byte_range(
        head.keyword, head.keyword
    )
    while node is not None and node.start_byte == head.keyword:
        if (
            node.type in _CLASS_SPECIFIERS
            and node.child_by_field_name("body") is not None
            and not node.has_error
        ):
            ancestor = node.parent
            while ancestor is not None and not ancestor.is_error:
                ancestor = ancestor.parent
            return ancestor is None
        node = node.parent
    return False


def separate_arms(a: Sequence[Arm], b: Sequence[Arm]) -> bool:
    """Whether two blocks whose conditionals are ``a`` and ``b``
    (:func:`conditional_arms`) stand in separate arms: each stands in an arm the other
    does not stand in, so no configuration of the compiler compiles both unless two
    conditions hold at once (sibling arms of one conditional, or arms of two different
    conditionals). One block in an arm and the other outside it, or deeper in the same
    arm, are not."""
    first, second = set(a), set(b)
    return bool(first - second) and bool(second - first)


# @The same entity in separate preprocessor arms is one, IMPL_DOXYGEN_ARMS_1, impl, [FE_DOXYGEN_NEEDS]
def _mark_later_arms(reads: Sequence[_Read], src_file: SourceFile) -> None:
    """Mark each entity block of a C or C++ file that documents, in an arm separate from
    an earlier entity block's (:func:`separate_arms`: sibling arms of one conditional,
    or arms of two conditionals), the entity that earlier block documents: the same
    qualified name (as the whole file names it), entity kind and pairing signature (none
    in a C file, where functions have no overloads, and none for a data entity). The
    first block makes the need; a later one yields no record of its own, and its trace
    commands and groups join the first's (:attr:`_Read.later_reads`). Two blocks in one
    arm, one deeper in the same arm, or one in an arm and one outside every
    conditional, are not marked: their needs collide as any two do; and an entity
    without a qualified name (an anonymous enum) is never marked, nor marks another. A
    later block is matched against the first blocks of its key in source order, the
    earliest separate one winning."""
    if src_file.lines is None or not any(
        read.outcome is _Outcome.ENTITY for read in reads
    ):
        return
    rows = conditional_arms(src_file.lines)
    c_file = scope_language(CommentType.cpp, src_file.filepath) == "c"
    kept: dict[
        tuple[str | None, str | None, str | None], list[tuple[frozenset[Arm], _Read]]
    ] = defaultdict(list)
    for read in reads:
        placement = read.placement
        if read.outcome is not _Outcome.ENTITY or placement is None:
            continue
        node, scope = placement.node, placement.scope
        if node is None or scope is None or scope["qualified_name"] is None:
            # a nameless entity (an anonymous enum) is never one entity with another
            continue
        row = node.start_point.row
        arms = rows[row] if row < len(rows) else ()
        if not arms:
            continue
        names = (placement.source or src_file).cpp_names
        source = names.source if names is not None else None
        key = (
            scope["qualified_name"],
            scope["entity_kind"],
            # a data entity has no pairing signature (a function pointer's included)
            None if c_file or placement.data else cpp_signature(node, source),
        )
        mine = frozenset(arms)
        firsts = kept[key]
        first = next(
            (other for theirs, other in firsts if mine - theirs and theirs - mine),
            None,
        )
        if first is None:
            firsts.append((mine, read))
        else:
            read.later_arm = True
            read.first_arm = first
            first.later_reads.append(read)


def _merge(reads: list[_Read], syntax: Syntax) -> list[_Read]:
    """The blocks with consecutive entity blocks attached to the same entity (no other
    block between) merged into one: the earlier's lines, one empty line (on the
    earlier's last row), the later's, read again. The merged block keeps the earlier's
    run and entity, so its position."""
    merged: list[_Read] = []
    joined = False
    for read in reads:
        if merged and _same_entity(merged[-1], read):
            last = merged[-1]
            row = last.lines[-1].row if last.lines else 0
            last.lines.append(LogicalLine(row, 0, ""))
            last.lines.extend(read.lines)
            last.oneline_rows.extend(read.oneline_rows)
            last.doubts.extend(read.doubts)
            joined = True
            continue
        if joined:
            merged[-1].parsed = parse(merged[-1].lines, syntax)
            joined = False
        merged.append(read)
    if joined:
        merged[-1].parsed = parse(merged[-1].lines, syntax)
    return merged


def _record(
    result: FileBlocks,
    read: _Read,
    region_group: str | None,
    src_file: SourceFile,
    comment_type: CommentType,
    remote_url: Callable[[int], str | None],
) -> None:
    """The record and the warnings of one block into ``result``: a record for an entity,
    file or group block (``region_group`` the group of the module region it stands in),
    with the warnings its own text raises; for a block that becomes no need, only why,
    or nothing."""
    parsed = read.parsed
    if read.later_arm:
        # its trace commands and groups are the first arm's (see below); an ID of its
        # own that the need does not take is said
        first = read.first_arm
        command = parsed.need_id_command
        if (
            first is not None
            and command is not None
            and parsed.need_id is not None
            and parsed.need_id != first.parsed.need_id
        ):
            spelling, row = command
            result.warnings.append(
                BlockWarning(
                    IssueCode.NEED_ID, row, Messages.need_id_later_arm(spelling)
                )
            )
        return
    lines = read.lines
    first_row = lines[0].row if lines else 0
    outcome = read.outcome
    result.warnings.extend(
        BlockWarning(IssueCode.DOUBTFUL, row, message) for row, message in read.doubts
    )
    result.warnings.extend(
        BlockWarning(IssueCode.ONELINE_IGNORED, row, Messages.ONELINE_IGNORED)
        for row in read.oneline_rows
    )
    if outcome is _Outcome.NOTHING:
        return
    if outcome is _Outcome.UNATTACHED:
        result.warnings.append(
            BlockWarning(IssueCode.UNATTACHED, first_row, Messages.UNATTACHED)
        )
        return
    if outcome is _Outcome.UNPARSED:
        result.warnings.append(
            BlockWarning(IssueCode.UNPARSED, first_row, Messages.UNPARSED)
        )
        return
    if outcome is _Outcome.UNSUPPORTED:
        structural = parsed.structural
        if structural is not None:
            result.warnings.append(
                BlockWarning(
                    IssueCode.UNSUPPORTED_BLOCK,
                    structural.row,
                    Messages.unsupported_block(structural.spelling),
                )
            )
        return
    result.warnings.extend(
        BlockWarning(issue.code, issue.row, issue.message) for issue in parsed.issues
    )
    if outcome is _Outcome.MEMBER:
        # its parent's record lists it
        return
    placement = read.placement
    node = placement.node if placement is not None else None
    scope = placement.scope if placement is not None else None
    # the text and names of the entity are its tree's: the recovery copy's when the
    # placement read that
    text_file = (
        placement.source
        if placement is not None and placement.source is not None
        else src_file
    )
    group = parsed.group
    if outcome is _Outcome.ENTITY:
        name = (
            (scope["qualified_name"] if scope is not None else None)
            or parsed.need_id
            or ""
        )
    elif outcome is _Outcome.FILE:
        name = src_file.filepath.name
    else:
        name = (group.name if group is not None else None) or ""
    title = parsed.title_or(name)
    source_map = _source_map(lines)
    cpp = comment_type == CommentType.cpp
    source = text_file.cpp_names.source if text_file.cpp_names is not None else None
    data = placement is not None and placement.data
    if node is None:
        declaration = None
    elif data:
        declaration = _data_declaration(node, text_file)
    else:
        declaration = _declaration(node, text_file, comment_type)
    result.blocks.append(
        DoxygenBlock(
            src_file.filepath,
            remote_url(source_map["start"]["row"] + 1),
            source_map,
            read.run.comments[0],
            node,
            block=outcome.value,
            title=title.text,
            title_from=title.rule.value,
            body=_with_members(
                parsed.body,
                read.members,
                src_file,
                enum=scope is not None and scope["entity_kind"] == "enum",
            ),
            declaration=declaration,
            signature=None
            if node is None or data
            else _block_signature(node, comment_type, source),
            definition=node is not None and is_definition(node),
            linkage=_linkage(node, text_file) if node is not None and cpp else None,
            need_id=parsed.need_id,
            traces=[
                DoxygenTrace(command=trace.command, ids=list(trace.ids), row=trace.row)
                for trace in (
                    *parsed.traces,
                    *(
                        trace
                        for member in read.members
                        for trace in member.parsed.traces
                    ),
                    *(
                        trace
                        for later in read.later_reads
                        for block in (later, *later.members)
                        for trace in block.parsed.traces
                    ),
                )
            ],
            ingroup=[
                *parsed.ingroup,
                *(name for later in read.later_reads for name in later.parsed.ingroup),
            ],
            group=None
            if group is None
            else DoxygenGroup(
                command=group.kind.value, name=group.name, title=group.title
            ),
            region_group=region_group,
            scope=scope,
        )
    )


def _source_map(lines: Sequence[LogicalLine]) -> SourceMap:
    """A block's span: its first line's row and column, to one past the last character
    of its last line that holds one (the lines have lost their trailing whitespace).
    0-based rows and columns, the columns in characters."""
    start_row, start_col = (lines[0].row, lines[0].col) if lines else (0, 0)
    end_row, end_col = start_row, start_col
    for line in reversed(lines):
        if line.text:
            end_row, end_col = line.row, line.col + len(line.text)
            break
    return {
        "start": {"row": start_row, "column": start_col},
        "end": {"row": end_row, "column": end_col},
    }


def _declaration_start(node: TreeSitterNode) -> TreeSitterNode:
    """Where an entity's declaration starts: at the ``template_declaration`` it is the
    last named child of, else at the entity."""
    parent = node.parent
    if parent is not None and parent.type == "template_declaration":
        named = parent.named_children
        if named and named[-1].id == node.id:
            return parent
    return node


def _declaration(
    node: TreeSitterNode, src_file: SourceFile, comment_type: CommentType
) -> str | None:
    """The declaration of the entity ``node``: its text from its first byte (or, as the
    last named child of a ``template_declaration``, the template's) to the first byte
    of its ``body`` field or of a ``field_initializer_list`` child, whichever comes
    first, or to its end (a VHDL entity's: to its first ``is``), its comments left out
    (:func:`~sphinx_codelinks.analyse.doxygen_rst.without_comments`), as one line
    (:func:`~sphinx_codelinks.analyse.doxygen_rst.declaration_text`)."""
    end = node.end_byte
    if comment_type == CommentType.vhdl:
        keyword = next(
            (
                child
                for child in _descendants(node)
                if not child.is_named and child.type == "is"
            ),
            None,
        )
        if keyword is not None:
            end = min(end, keyword.start_byte)
    body = node.child_by_field_name("body")
    if body is not None:
        end = min(end, body.start_byte)
    for child in node.children:
        if child.type == "field_initializer_list":
            end = min(end, child.start_byte)
            break
    return _declaration_text(_declaration_start(node), end, src_file)


_ELIDED_BODIES = frozenset(
    {
        "field_declaration_list",
        "enumerator_list",
        "initializer_list",
        "compound_statement",
    }
)
"""The braced bodies a data entity's or member's declaration writes as ``{ ... }``: a
struct's, union's or class's members, an enum's enumerators, an initializer list, a
lambda's body."""

ELIDED_BODY = "{ ... }"
"""What a braced body of a data entity's or member's declaration is written as."""


def _data_declaration(node: TreeSitterNode, src_file: SourceFile) -> str | None:
    """The declaration of the data entity ``node`` (:func:`data_target`): an object-like
    macro's whole definition (its value included, up to a ``//`` comment in it outside
    literals, :func:`line_comment_start`), a function-like macro's up to the
    end of its parameter list (its replacement text is its body), each line splice (a
    backslash directly before a line feed) left out; a type nested in a class body's as
    any struct's (:func:`_declaration`, up to its body); any other's whole text from its
    first byte (or its template's) to its last, every outermost braced body in it
    (:data:`_ELIDED_BODIES`) written ``{ ... }``. Comments are left out and the text is
    one line, as a function's declaration (:func:`_declaration`)."""
    if node.type in _MACRO_TYPES:
        parameters = node.child_by_field_name("parameters")
        end = parameters.end_byte if parameters is not None else node.end_byte
        value = node.child_by_field_name("value")
        if parameters is None and value is not None:
            # a ``//`` comment in the value is the value's to the grammar, not the
            # declaration's
            cut = line_comment_start(src_file.node_text(value))
            if cut is not None:
                end = min(end, value.start_byte + cut)
        return _declaration_text(node, end, src_file, splices=True)
    if node.type in _SPECIFIER_KINDS:
        # a type nested in a class body is declared as any struct, union, class or enum
        return _declaration(node, src_file, CommentType.cpp)
    return _declaration_text(
        _declaration_start(node), node.end_byte, src_file, elided=_ELIDED_BODIES
    )


def line_comment_start(value: bytes) -> int | None:
    """Where the first ``//`` comment of a macro's value starts, outside every string
    and character literal (read as the comment-aware lexer reads one,
    :func:`~sphinx_codelinks.analyse.cpp_lexer.quoted`), as a byte offset in ``value``;
    ``None`` when there is none.

    :param value: The bytes of a macro definition's ``value`` (its ``preproc_arg``).
    """
    index = 0
    while index < len(value):
        byte = value[index]
        if byte in (0x22, 0x27):
            index = cpp_lexer.quoted(value, index)
        elif value.startswith(b"//", index):
            return index
        else:
            index += 1
    return None


@cache
def _macro_value_query() -> Query:
    """The query that finds the values of macro definitions."""
    return Query(
        Language(tree_sitter_cpp.language()),
        "(preproc_def value: (preproc_arg) @value) "
        "(preproc_function_def value: (preproc_arg) @value)",
    )


# @A member comment after a macro's value warns, IMPL_DOXYGEN_MACRO_COMMENT_1, impl, [FE_DOXYGEN_NEEDS]
def macro_value_comments(root: TreeSitterNode) -> list[tuple[int, str]]:
    """The member comments the C++ grammar reads as part of a macro's value: for each
    macro definition whose ``value`` (``preproc_arg``) holds a ``//`` comment outside
    literals (:func:`line_comment_start`) that opens with ``///<`` or ``//!<``, that
    comment's 0-based row and its marker, in document order. Such a comment is no
    comment node, so it documents nothing; the pass warns about it
    (``doxygen_unattached``).

    :param root: The tree's root.
    """
    found: list[tuple[int, str]] = []
    for value in QueryCursor(_macro_value_query()).captures(root).get("value", ()):
        text = value.text or b""
        start = line_comment_start(text)
        if start is None:
            continue
        marker = text[start : start + 4].decode("utf-8", errors="replace")
        if marker in _LINE_MEMBER_MARKERS:
            found.append((value.start_point.row + text.count(b"\n", 0, start), marker))
    return sorted(found)


def _member_head(target: DataTarget, src_file: SourceFile) -> str:
    """How a member's item names it: its declaration as a data entity's
    (:func:`_data_declaration`) without one trailing ``;``, or its name when that is
    longer than the declaration's limit."""
    declaration = _declaration_text(
        _declaration_start(target.node),
        target.node.end_byte,
        src_file,
        elided=_ELIDED_BODIES,
    )
    if declaration is None:
        return src_file.node_text(target.name).decode("utf-8", errors="replace")
    return declaration.removesuffix(";").rstrip(" ")


def _with_members(
    body: str, members: Sequence[_Read], src_file: SourceFile, *, enum: bool
) -> str:
    """An entity block's body, then, when it has member blocks, their listing
    (:func:`~sphinx_codelinks.analyse.doxygen_rst.members_rubric`) after one blank line:
    under ``Enumerators`` when the parent itself is an enum (``enum``: its entity kind
    is ``enum``), else ``Members``, whatever specifier a member stands in (an anonymous
    enum's enumerators in a struct are ``Members``)."""
    items = []
    for member in members:
        target, placement = member.target, member.placement
        if target is None or placement is None:
            continue
        title = member.parsed.title
        items.append(
            MemberItem(
                member.member_path
                or _member_head(target, placement.source or src_file),
                title.text if title is not None else None,
                member.parsed.body,
            )
        )
    if not items:
        return body
    rubric = members_rubric("Enumerators" if enum else "Members", items)
    return f"{body}\n\n{rubric}" if body else rubric


def _declaration_text(
    start: TreeSitterNode,
    end: int,
    src_file: SourceFile,
    *,
    elided: Collection[str] = (),
    splices: bool = False,
) -> str | None:
    """The text of ``src_file`` from ``start``'s first byte to ``end`` as a declaration:
    every comment in it left out with the whitespace before it
    (:func:`~sphinx_codelinks.analyse.doxygen_rst.without_comments`), every outermost
    node of the ``elided`` kinds written ``{ ... }``, with ``splices`` every backslash
    directly before a line feed outside a comment left out, then on one line
    (:func:`~sphinx_codelinks.analyse.doxygen_rst.declaration_text`)."""
    base = start.start_byte
    written = src_file.node_text(start)[: end - base]
    text = ""
    comments: list[tuple[int, int]] = []
    position = base

    def code(until: int) -> str:
        piece = written[position - base : until - base].decode("utf-8", "replace")
        return piece.replace("\\\n", "\n") if splices else piece

    for span_start, span_end, comment in _cut_spans(start, base, end, elided):
        text += code(span_start)
        if comment:
            piece = written[span_start - base : span_end - base]
            spelled = piece.decode("utf-8", "replace")
            comments.append((len(text), len(text) + len(spelled)))
            text += spelled
        else:
            text += ELIDED_BODY
        position = span_end
    text += code(end)
    return declaration_text(without_comments(text, comments))


def _descendants(node: TreeSitterNode) -> Iterator[TreeSitterNode]:
    """The nodes under ``node`` (itself excluded), in document order; walked with an
    explicit stack, so a deeply nested tree costs no recursion."""
    stack = list(reversed(node.children))
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def _cut_spans(
    node: TreeSitterNode, start: int, end: int, elided: Collection[str]
) -> Iterator[tuple[int, int, bool]]:
    """The comments under ``node`` that lie within the bytes ``start`` to ``end``, and
    the outermost nodes of the ``elided`` kinds that do, in document order, each as its
    first byte, its end and whether it is a comment; only the children that reach into
    that range are visited, and none inside a comment or an elided node. Walked with an
    explicit stack, so a deeply nested tree costs no recursion."""
    stack = list(reversed(node.children))
    while stack:
        child = stack.pop()
        if child.end_byte <= start or child.start_byte >= end:
            continue
        inside = start <= child.start_byte and child.end_byte <= end
        if child.type in COMMENT_TYPES:
            if inside:
                yield child.start_byte, child.end_byte, True
        elif inside and child.type in elided:
            yield child.start_byte, child.end_byte, False
        else:
            stack.extend(reversed(child.children))


def _block_signature(
    node: TreeSitterNode, comment_type: CommentType, source: bytes | None
) -> str | None:
    """The signature of a block's entity ``node``: a C or C++ function's
    (:func:`~sphinx_codelinks.analyse.entity.cpp_signature`), a C# member's with a
    parameter list (:func:`csharp_signature`); ``None`` in every other language and for
    any other entity."""
    if comment_type == CommentType.cpp:
        return cpp_signature(node, source)
    if comment_type == CommentType.cs:
        return csharp_signature(node)
    return None


def _collapsed(node: TreeSitterNode) -> str:
    """A node's text with every run of whitespace one space."""
    return " ".join((node.text or b"").decode("utf-8", errors="replace").split())


# @A C# member's signature from its parameter types, IMPL_DOXYGEN_CSHARP_SIGNATURE_1, impl, [FE_DOXYGEN_NEEDS]
def csharp_signature(node: TreeSitterNode) -> str | None:
    """The signature of the C# member ``node`` that has a parameter list (its
    ``parameters`` field: a method, constructor, operator, delegate, local function or
    indexer): for each parameter, its modifiers (``ref``, ``out``, ``in``, ``params``,
    ``this``, …) each followed by a space, then its type, every run of whitespace in them
    one space; joined by ``, `` in parentheses (``(ref Frame, int)``, ``()``). A
    ``params`` array, which the grammar writes as the list's own ``params`` keyword and
    ``type`` field, is ``params`` and its type. Names, attributes and default values are
    left out, so documented overloads part by their parameter types; ``None`` for a
    member without a parameter list.

    :param node: The C# entity's node.
    """
    parameters = node.child_by_field_name("parameters")
    if parameters is None:
        return None
    types = []
    for child in parameters.children:
        if child.type == "parameter" and child.is_named:
            parts = [
                _collapsed(part) for part in child.children if part.type == "modifier"
            ]
            written = child.child_by_field_name("type")
            if written is not None:
                parts.append(_collapsed(written))
            types.append(" ".join(parts))
        elif child.type == "params" and not child.is_named:
            written = parameters.child_by_field_name("type")
            if written is not None:
                types.append(f"params {_collapsed(written)}")
    return f"({', '.join(types)})"


def is_definition(node: TreeSitterNode) -> bool:
    """Whether the entity ``node`` is a definition: it has a ``body`` field, or it is a C
    or C++ ``function_definition`` outside any class body that is defaulted or deleted
    (``X::~X() = default;``), which defines the function as a body would. In a class body
    a defaulted or deleted function stays the class's declaration.

    :param node: The entity's node.
    """
    if node.child_by_field_name("body") is not None:
        return True
    if node.type != "function_definition" or not any(
        child.type in ("default_method_clause", "delete_method_clause")
        for child in node.children
    ):
        return False
    ancestor = node.parent
    while ancestor is not None:
        if ancestor.type == "field_declaration_list":
            return False
        ancestor = ancestor.parent
    return True


def _linkage(node: TreeSitterNode, src_file: SourceFile) -> str:
    """The linkage of the C or C++ entity ``node``: internal when, outside any class
    body, it has a ``static`` storage class, or when it lies in an unnamed namespace;
    else external."""
    in_class_body = False
    in_unnamed_namespace = False
    ancestor = node.parent
    while ancestor is not None:
        if ancestor.type == "field_declaration_list":
            in_class_body = True
        elif (
            ancestor.type == "namespace_definition"
            and ancestor.child_by_field_name("name") is None
        ):
            in_unnamed_namespace = True
        ancestor = ancestor.parent
    is_static = not in_class_body and any(
        child.type == "storage_class_specifier"
        and src_file.node_text(child) == b"static"
        for child in node.children
    )
    return "internal" if is_static or in_unnamed_namespace else "external"


DEFINITION_KINDS = frozenset(
    {"function", "method", "constructor", "destructor", "operator"}
)
"""The entity kinds of a function: a definition of one of them is recorded, and a
declaration of one of them pairs with definitions."""


@cache
def _definitions_query() -> Query:
    """The query that finds the function definitions of a C or C++ tree, each kept when
    it is a definition (:func:`is_definition`: a body, or defaulted or deleted out of
    class)."""
    return Query(
        Language(tree_sitter_cpp.language()),
        "(function_definition) @definition",
    )


def _char_column(source: bytes, byte_offset: int) -> int:
    """The column, in characters, of ``byte_offset`` in the UTF-8 ``source``."""
    line_start = source.rfind(b"\n", 0, byte_offset) + 1
    return len(source[line_start:byte_offset].decode("utf-8", errors="replace"))


# @C and C++ function definitions for implementation needs, IMPL_DOXYGEN_DEFINITIONS_1, impl, [FE_DOXYGEN_NEEDS]
def extract_definitions(
    tree: Tree,
    src_file: SourceFile,
    source: bytes,
    remote_url: Callable[[int], str | None],
) -> list[CodeDefinition]:
    """The function definitions of a C or C++ file, in source order, each a record.

    Every ``function_definition`` node that is a definition (:func:`is_definition`: a
    ``body``, or defaulted or deleted outside any class body), found by a query over the
    whole tree (so every arm of every ``#if``, whatever the marker engine), that the entity
    layer names as a function, method, constructor, destructor or operator with a
    qualified name, named as the whole file names its entities (``src_file.cpp_names``,
    as a marker's scope is), with its declaration, signature and linkage as a block's
    (:func:`_declaration`, :func:`~sphinx_codelinks.analyse.entity.cpp_signature`,
    :func:`_linkage`). A file without comments is read all the same.

    :param tree: The file's tree-sitter parse, with the C++ grammar.
    :param src_file: The file: its path, and the names its whole text decides.
    :param source: The file as written, LF-normalised: the columns are counted in it.
    :param remote_url: A record's remote URL from its 1-based first line.
    """
    captures = QueryCursor(_definitions_query()).captures(tree.root_node)
    nodes = sorted(
        (node for node in captures.get("definition", ()) if is_definition(node)),
        key=lambda node: node.start_byte,
    )
    language = scope_language(CommentType.cpp, src_file.filepath)
    names = src_file.cpp_names
    definitions = []
    for node in nodes:
        scope = code_scope(
            Association(node, "definition"), CommentType.cpp, language, names
        )
        if (
            scope["entity_kind"] not in DEFINITION_KINDS
            or scope["qualified_name"] is None
        ):
            continue
        start_row = node.start_point.row
        definitions.append(
            CodeDefinition(
                src_file.filepath,
                remote_url(start_row + 1),
                {
                    "start": {
                        "row": start_row,
                        "column": _char_column(source, node.start_byte),
                    },
                    "end": {
                        "row": node.end_point.row,
                        "column": _char_column(source, node.end_byte),
                    },
                },
                node,
                signature=cpp_signature(node, names.source if names else None),
                linkage=_linkage(node, src_file),
                declaration=_declaration(node, src_file, CommentType.cpp),
                scope=scope,
            )
        )
    return definitions
