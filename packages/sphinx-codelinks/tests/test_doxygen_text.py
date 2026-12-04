# @Test suite for the Doxygen text layer, TEST_DOXYGEN_TEXT_1, test, [IMPL_DOXYGEN_GRAMMAR_1, IMPL_DOXYGEN_READ_1, IMPL_DOXYGEN_TITLE_1, IMPL_DOXYGEN_RST_1, IMPL_DOXYGEN_DECLARATION_1, IMPL_DOXYGEN_LINES_1, IMPL_DOXYGEN_SECTIONS_1]
"""The Doxygen text layer against the contract it shares with ubCode.

Every case table is ubCode's (the unit tests of ``doxygen::{tests, grammar, read, rst,
lines, declaration}``), case for case and under the same names, the inputs and the
expected values carried over unchanged: two implementations of one contract have to
agree on every byte of a title, a body, an ID, a group and a warning. The only change is
the unit of an offset, which counts characters here and UTF-8 bytes there.

A block's input is its lines as a reader sees them in the comment (one string per line,
the comment's prefix already gone), read through ``block_lines`` as line comments, so
trailing whitespace (a CRLF file's carriage return among it) is gone as it is in the
engine. The trace commands are ``satisfies`` (its link ``satisfies``) and ``verifies``
(its link ``tests``).

The bodies are proven against docutils, which renders them: every body these tables
pin parses with no system message, and prose that would be markup reads back as text.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from types import SimpleNamespace

import pytest
from docutils import nodes
from docutils.frontend import get_default_settings
from docutils.parsers.rst import Parser, directives
from docutils.parsers.rst.directives.admonitions import BaseAdmonition
from docutils.utils import new_document
from pygments.lexers import get_lexer_by_name
from sphinx.util.docutils import docutils_namespace

from sphinx_codelinks.analyse.doxygen import (
    RunForm,
    block_lines,
    is_member_comment,
    region_marker,
)
from sphinx_codelinks.analyse.doxygen_grammar import (
    CommandKind,
    Syntax,
    TokenKind,
    argument_end,
    command,
    next_token,
    only_regions,
    trim_word,
)
from sphinx_codelinks.analyse.doxygen_rst import (
    _CODE_LANGUAGES,
    MAX_DECLARATION_CHARS,
    BlockClass,
    GroupCommand,
    GroupKind,
    IssueCode,
    MemberItem,
    Messages,
    ParsedBlock,
    RegionToken,
    StructuralCommand,
    Title,
    TitleFrom,
    _closes_fence,
    _fence_opener,
    _fence_word,
    _label_end,
    _line_start_escape,
    _list_marker,
    code_language,
    declaration_text,
    edit_distance,
    members_rubric,
    parse,
    parse_sections,
    resembled_trace,
    without_comments,
    without_xml,
)
from sphinx_codelinks.analyse.models import SourceComment
from sphinx_codelinks.analyse.multiline_parser import LogicalLine, form_runs
from sphinx_codelinks.analyse.oneline_parser import DOXYGEN_COMMANDS
from sphinx_codelinks.config import (
    DOXYGEN_BLOCK_COMMANDS,
    DOXYGEN_END_COMMANDS,
    DOXYGEN_INLINE_COMMANDS,
    DOXYGEN_REMOVED_COMMANDS,
    DOXYGEN_STRUCTURAL_COMMANDS,
    CommentCategory,
    DoxygenTraceCommand,
    is_reserved_command,
)
from sphinx_codelinks.source_discover.config import CommentType

TRACE_COMMANDS = (
    DoxygenTraceCommand("satisfies", "satisfies"),
    DoxygenTraceCommand("verifies", "tests"),
)
"""The trace commands every block is read with."""

SYNTAX = Syntax(trace_commands=TRACE_COMMANDS)

ParseRst = Callable[[str], tuple[nodes.document, list[nodes.system_message]]]
"""Parse reStructuredText: the document and every system message its parse raised."""


def read_in(
    lines: Sequence[str],
    language: CommentType = CommentType.cpp,
    markers: Sequence[str] = (),
) -> ParsedBlock:
    """A block of ``lines`` (rows from 0) read in ``language`` with ``markers`` as the
    reference markers, through ``block_lines`` as line comments."""
    logical = [LogicalLine(row, 0, text) for row, text in enumerate(lines)]
    block = block_lines(logical, RunForm.LINES, False, ())
    return parse(
        block,
        Syntax(
            trace_commands=TRACE_COMMANDS,
            reference_markers=tuple(markers),
            language=language,
            scope_language="cpp",
        ),
    )


def read(lines: Sequence[str]) -> ParsedBlock:
    """A C++ block of ``lines``."""
    return read_in(lines)


def body(lines: Sequence[str]) -> str:
    """The body of a C++ block whose title comes from a brief before ``lines`` (so the
    title rules leave the body alone)."""
    block = read(["@brief T", "", *lines])
    assert block.title is not None
    assert block.title.text == "T"
    return block.body


def title(lines: Sequence[str]) -> tuple[str, str] | None:
    """The title of a block, as text and rule (``None`` leaves the name rule)."""
    found = read(lines).title
    return None if found is None else (found.text, found.rule.value)


def issues(block: ParsedBlock) -> list[tuple[str, int, str]]:
    """The warnings of a block, as code, row and message."""
    return [(issue.code.value, issue.row, issue.message) for issue in block.issues]


def traces(block: ParsedBlock) -> list[tuple[str, list[str], int]]:
    """The traces of a block, as command, IDs and row."""
    return [(trace.command, list(trace.ids), trace.row) for trace in block.traces]


UNCLOSED = Messages.unclosed_list("@satisfies")
"""The warning of an ``@satisfies`` list whose ``]`` is missing."""


# --------------------------------------------------------------------------------------
# The warnings


def test_the_warning_codes_and_messages() -> None:
    """The twelve warning codes, in their order (ubCode's ``WarningKind`` appends them in
    this order), and their texts, byte for byte the contract's table (the engine raises
    the unattached, unsupported-block, region, unparsed, one-line and doubtful ones, the
    parse the others)."""
    assert [code.value for code in IssueCode] == [
        "doxygen_unattached",
        "doxygen_unsupported_block",
        "doxygen_empty_trace",
        "doxygen_need_id",
        "doxygen_group_name",
        "doxygen_region",
        "doxygen_unterminated",
        "doxygen_unparsed",
        "doxygen_unclosed_list",
        "doxygen_unknown_command",
        "doxygen_oneline_ignored",
        "doxygen_doubtful",
    ]
    assert Messages.UNATTACHED == (
        "Doxygen comment documents no entity, file or group that becomes a need; "
        "its trace, group and ID commands are not read"
    )
    assert Messages.UNPARSED == (
        "the code after this comment could not be parsed, so the comment makes no need"
    )
    assert Messages.doubtful("pbuf_rom", "pbuf::pbuf_rom") == (
        "the code around this comment reads as `pbuf_rom` or as `pbuf::pbuf_rom`, and "
        "neither reading is certain: it is read as `pbuf_rom`"
    )
    assert Messages.unsupported_block("\\fn") == (
        "'\\fn' documents an entity named elsewhere, which is not read; "
        "write the comment above the entity"
    )
    assert Messages.empty_trace("\\satisfies") == "'\\satisfies' names no need ID"
    assert Messages.need_id_missing("\\need_id") == "'\\need_id' names no ID"
    assert Messages.need_id_extra("\\need_id") == (
        "'\\need_id' takes one ID; the text after it is not read"
    )
    assert Messages.need_id_repeated("\\need_id") == (
        "'\\need_id' is given more than once; the first one is read"
    )
    assert Messages.group_name("\\ingroup") == "'\\ingroup' names no group"
    assert Messages.region_unmatched("\\}") == "'\\}' closes no open region"
    assert Messages.region_unclosed("\\{") == (
        "'\\{' is not closed before the end of the file"
    )
    assert Messages.unterminated("\\code") == (
        "'\\code' has no end in its comment; "
        "the rest of the comment is read as its content"
    )
    assert Messages.unclosed_list("\\satisfies") == (
        "'\\satisfies' opens an ID list with '[' that no ']' closes; the list ends "
        "before the next blank line, command or reference marker, or at the end of "
        "the comment"
    )
    assert Messages.unknown_command("\\satisfy", "satisfies") == (
        "'\\satisfy' is no known command, so it is read as text; did you mean the "
        "trace command '\\satisfies'?"
    )
    assert Messages.ONELINE_IGNORED == (
        "this line would be a one-line need, but a Doxygen comment holds none while "
        "get_doxygen_needs is on, so it is read as Doxygen text; move the marker to a "
        "comment that is no Doxygen comment"
    )


# --------------------------------------------------------------------------------------
# The worked example of the design


def test_the_worked_example() -> None:
    """The design's worked example: the DD need's title, body (the declaration comes
    later, from the engine) and trace, and the group block's title, body, group,
    membership, trace and region."""
    function = read(
        [
            "@brief De-energise both coil channels within 10 ms of the open command.",
            "",
            "Both channels are written in the same call, so the measured reaction",
            "is the call itself.",
            "",
            "@param[in] now_ms Current time in milliseconds.",
            "@return Time at which the coils were released, in ms.",
            "@satisfies SWREQ_CONTACTOR_DEENERGISE",
        ]
    )
    assert function.block_class is BlockClass.CANDIDATE
    assert function.title == Title(
        "De-energise both coil channels within 10 ms of the open command",
        TitleFrom.BRIEF,
    )
    assert function.body == (
        "Both channels are written in the same call, so the measured reaction\n"
        "is the call itself.\n"
        "\n"
        ".. rubric:: Parameters\n"
        "\n"
        "- ``now_ms`` (in): Current time in milliseconds.\n"
        "\n"
        ".. rubric:: Returns\n"
        "\n"
        "Time at which the coils were released, in ms."
    )
    assert traces(function) == [("satisfies", ["SWREQ_CONTACTOR_DEENERGISE"], 7)]
    assert function.issues == ()

    group = read(
        [
            "@defgroup bms_contactor High-Voltage Contactor Actuator",
            "@ingroup bms_cell_protection",
            "@satisfies ARCH_CONTACTOR_ACTUATOR",
            "Drives the two coil channels of the main contactor.",
            "@{",
        ]
    )
    assert group.block_class is BlockClass.GROUP
    assert group.title_or("bms_contactor") == Title(
        "High-Voltage Contactor Actuator", TitleFrom.GROUP
    )
    assert group.body == "Drives the two coil channels of the main contactor."
    assert group.group == GroupCommand(
        GroupKind.DEFGROUP, "bms_contactor", "High-Voltage Contactor Actuator"
    )
    assert group.ingroup == ("bms_cell_protection",)
    assert traces(group) == [("satisfies", ["ARCH_CONTACTOR_ACTUATOR"], 2)]
    assert group.regions == (RegionToken(True, 4, "@{"),)

    cell = read(["@defgroup bms_cell_protection Cell Protection"])
    assert cell.body == ""
    assert cell.title is not None
    assert cell.title.text == "Cell Protection"


# --------------------------------------------------------------------------------------
# Classification


@pytest.mark.parametrize(
    ("lines", "language", "expected"),
    [
        pytest.param(
            ["@defgroup g G", "@name N", "@class C", "@file"],
            CommentType.cpp,
            BlockClass.GROUP,
            id="group",
        ),
        pytest.param(
            ["@addtogroup g"], CommentType.cpp, BlockClass.GROUP, id="addtogroup"
        ),
        pytest.param(
            ["\\weakgroup g"], CommentType.cpp, BlockClass.GROUP, id="weakgroup"
        ),
        pytest.param(
            ["@defgroup"], CommentType.cpp, BlockClass.GROUP, id="group_without_name"
        ),
        pytest.param(
            ["@name Accessors", "@{"],
            CommentType.cpp,
            BlockClass.MEMBER_GROUP,
            id="member_group",
        ),
        pytest.param(
            ["@{", "", "  @}  "], CommentType.cpp, BlockClass.GROUPING, id="grouping"
        ),
        pytest.param(
            ["\\{"], CommentType.cpp, BlockClass.GROUPING, id="grouping_backslash"
        ),
        pytest.param([], CommentType.cpp, BlockClass.GROUPING, id="empty"),
        pytest.param(["", "   "], CommentType.cpp, BlockClass.GROUPING, id="blank"),
        pytest.param(
            ["@{ @ingroup g"],
            CommentType.cpp,
            BlockClass.CANDIDATE,
            id="region_and_ingroup",
        ),
        pytest.param(
            ["@class Foo", "@file"],
            CommentType.cpp,
            BlockClass.STRUCTURAL,
            id="structural",
        ),
        pytest.param(
            ["@page intro Introduction"],
            CommentType.cpp,
            BlockClass.STRUCTURAL,
            id="structural_page",
        ),
        pytest.param(
            ["@file bms.h", "Battery management."],
            CommentType.cpp,
            BlockClass.FILE,
            id="file",
        ),
        pytest.param(
            ["@package bms"], CommentType.python, BlockClass.FILE, id="package_python"
        ),
        pytest.param(
            ["@package bms"], CommentType.cpp, BlockClass.CANDIDATE, id="package_cpp"
        ),
        pytest.param(["Text."], CommentType.cpp, BlockClass.CANDIDATE, id="candidate"),
        pytest.param(
            ["@ingroup g", "@satisfies A"],
            CommentType.cpp,
            BlockClass.CANDIDATE,
            id="only_commands",
        ),
        pytest.param(
            ["`@class Foo`"],
            CommentType.cpp,
            BlockClass.CANDIDATE,
            id="structural_in_code_span",
        ),
    ],
)
def test_the_class_of_a_block(
    lines: list[str], language: CommentType, expected: BlockClass
) -> None:
    """Each row of the classification table, first match wins: a group command beats
    everything, the member-group command beats regions, a block of region tokens and
    blank lines (or nothing at all) is a grouping block, a structural command beats the
    file command, and the package command makes a file block only in Python."""
    assert read_in(lines, language).block_class is expected


@pytest.mark.parametrize(
    ("lines", "qualified", "last", "expected"),
    [
        pytest.param(
            ["@class Foo", "The foo."], "ns::Foo", "Foo", True, id="class_last_part"
        ),
        pytest.param(["\\class ns::Foo"], "ns::Foo", "Foo", True, id="class_qualified"),
        pytest.param(["@struct S"], "S", "S", True, id="struct_"),
        pytest.param(["@union U"], "U", "U", True, id="union_"),
        pytest.param(["@enum E"], "E", "E", True, id="enum_"),
        pytest.param(["@namespace ns"], "ns", "ns", True, id="namespace"),
        pytest.param(["@interface I"], "I", "I", True, id="interface"),
        pytest.param(["@class Bar"], "Foo", "Foo", False, id="other_name"),
        pytest.param(["@class"], "Foo", "Foo", False, id="no_word"),
        pytest.param(["@fn f"], "f", "f", False, id="fn_never"),
        pytest.param(["@page f"], "f", "f", False, id="page_never"),
        pytest.param(["Text."], "f", "f", False, id="no_structural"),
    ],
)
def test_a_structural_block_names_its_entity(
    lines: list[str], qualified: str, last: str, expected: bool
) -> None:
    """A structural block documents the entity it is placed on when its command is one
    of the six that name an entity and its word is the qualified name or its last part;
    its command and word leave the body either way."""
    assert read(lines).names_entity(qualified, last) is expected


def test_a_structural_command_leaves_the_body() -> None:
    """The redundant class comment above its class: the command and its word leave the
    body, so the title comes from what follows; a second structural command is written
    as an other command."""
    block = read(["@class Foo", "The foo class. It holds.", "@struct Bar"])
    assert block.structural == StructuralCommand("class", "@class", "Foo", 0)
    assert block.title is not None
    assert block.title.text == "The foo class"
    assert block.body == "It holds.\n``@struct`` Bar"


# --------------------------------------------------------------------------------------
# Trace commands


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["@satisfies REQ_1"], [("satisfies", ["REQ_1"], 0)], id="at"),
        pytest.param(
            ["\\satisfies REQ_1, REQ_2"],
            [("satisfies", ["REQ_1", "REQ_2"], 0)],
            id="backslash",
        ),
        pytest.param(
            ["@satisfies [A, B]"], [("satisfies", ["A", "B"], 0)], id="brackets"
        ),
        pytest.param(
            ["@satisfies{A,B} rest"], [("satisfies", ["A", "B"], 0)], id="alias"
        ),
        pytest.param(
            ["@satisfies A (the first), B"],
            [("satisfies", ["A", "B"], 0)],
            id="description",
        ),
        pytest.param(
            ["@satisfies A @brief T"],
            [("satisfies", ["A"], 0)],
            id="stops_at_a_command",
        ),
        pytest.param(
            ["@satisfies A @c x"],
            [("satisfies", ["A"], 0)],
            id="stops_at_an_inline_command",
        ),
        pytest.param(
            ["@satisfies A @{"], [("satisfies", ["A"], 0)], id="stops_at_a_region"
        ),
        pytest.param(
            ["@satisfies A `@brief` B"],
            [("satisfies", ["A", "`@brief`", "B"], 0)],
            id="code_span_does_not_stop",
        ),
        pytest.param(
            ["@satisfies A @verifies B"],
            [("satisfies", ["A"], 0), ("verifies", ["B"], 0)],
            id="two_commands",
        ),
        pytest.param(["Text @satisfies A"], [("satisfies", ["A"], 0)], id="mid_line"),
        pytest.param(
            ["@satisfies ns::REQ_1 REQ_2.p1"],
            [("satisfies", ["ns::REQ_1", "REQ_2.p1"], 0)],
            id="namespaced_and_parts",
        ),
        pytest.param(
            ["@satisfies [A,", "  B,", "  C]"],
            [("satisfies", ["A", "B", "C"], 0)],
            id="continues",
        ),
        pytest.param(
            ["@satisfies [A,", "", "B]"],
            [("satisfies", ["A"], 0)],
            id="a_blank_line_ends_the_list",
        ),
        pytest.param(
            ["@satisfies [A,", "B"],
            [("satisfies", ["A", "B"], 0)],
            id="continues_to_the_end",
        ),
        pytest.param(
            ["@satisfies [A,", "{T} B]"],
            [("satisfies", ["A", "B"], 0)],
            id="continuation_brace_is_a_span",
        ),
        pytest.param(
            ["@satisfies [A,", "@brief B]"],
            [("satisfies", ["A"], 0)],
            id="a_command_line_ends_the_list",
        ),
        pytest.param(
            ["@satisfies [A,", "B @brief C]"],
            [("satisfies", ["A", "B"], 0)],
            id="w10_a_command_word_ends_a_continued_list",
        ),
        pytest.param(
            ["@satisfies A @satisfy B"],
            [("satisfies", ["A"], 0)],
            id="w10_a_mistyped_command_ends_the_list",
        ),
        pytest.param(
            ["@satisfies [A \\b B]"],
            [("satisfies", ["A"], 0)],
            id="w10_a_backslash_word_ends_a_bracketed_list",
        ),
        pytest.param(
            ["@satisfies{A, @x B}"],
            [("satisfies", ["A", "@x", "B"], 0)],
            id="w10_the_alias_form_keeps_its_words",
        ),
        pytest.param(
            ["@satisfies A, user@host"],
            [("satisfies", ["A", "user@host"], 0)],
            id="w10_a_sigil_inside_a_word_is_kept",
        ),
        pytest.param(
            ["@satisfies [A, @verifies [B", "C"],
            [("satisfies", ["A"], 0), ("verifies", ["B", "C"], 0)],
            id="no_continuation_after_a_command",
        ),
        pytest.param(
            ["@satisfies{[A,", "B]"],
            [("satisfies", ["A"], 0)],
            id="alias_never_continues",
        ),
        pytest.param(["Text.", "", "@verifies X"], [("verifies", ["X"], 2)], id="row"),
        pytest.param(["@verifiesall X"], [], id="maximal_name"),
        pytest.param(["a@satisfies X"], [], id="in_a_word"),
        pytest.param(["`@satisfies X`"], [], id="in_a_code_span"),
        pytest.param(["@code", "@satisfies X", "@endcode"], [], id="in_a_code_block"),
        pytest.param(["@cond", "@satisfies X", "@endcond"], [], id="in_a_cond"),
        pytest.param(["@internal", "@satisfies X"], [], id="in_internal"),
    ],
)
def test_the_traces_of_a_block(
    lines: list[str], expected: list[tuple[str, list[str], int]]
) -> None:
    """Each rule of the trace commands, with the ID-list grammar: both sigils, the
    list's forms, where it stops (the next named command or region token, not a command
    inside a code span), continuation over lines while a bracket is open and the list
    ran to its line's end, and an alias's braces."""
    assert traces(read(lines)) == [
        (command, list(ids), row) for command, ids, row in expected
    ]


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["A", "@satisfies X", "B"], "A\nB", id="whole_line"),
        pytest.param(["Text @satisfies X"], "Text", id="mid_line"),
        pytest.param(
            ["@satisfies X @note N"], ".. note::\n\n   N", id="before_a_command"
        ),
        pytest.param(
            ["@satisfies [X,", "Y] rest of it"], "rest of it", id="after_the_bracket"
        ),
        pytest.param(
            ["A", "@satisfies [X,", "Y]", "B"], "A\nB", id="continuation_lines"
        ),
    ],
)
def test_a_trace_leaves_the_body(lines: list[str], expected: str) -> None:
    """A trace command and its list leave the body; the text after a continuation's
    closing bracket stays, and the line it leaves empty is dropped, not read as a blank
    line (the paragraph around it goes on)."""
    assert body(lines) == expected


@pytest.mark.parametrize(
    ("lines", "row", "message"),
    [
        pytest.param(["@satisfies"], 0, "'@satisfies' names no need ID", id="bare"),
        pytest.param(
            ["", "\\verifies"], 1, "'\\verifies' names no need ID", id="backslash"
        ),
        pytest.param(
            ["@satisfies []"], 0, "'@satisfies' names no need ID", id="empty_brackets"
        ),
        pytest.param(
            ["@satisfies (none)"],
            0,
            "'@satisfies' names no need ID",
            id="description_only",
        ),
        pytest.param(
            ["@satisfies [", "]"],
            0,
            "'@satisfies' names no need ID",
            id="closed_empty_below",
        ),
        pytest.param(
            ["@satisfies @brief T"],
            0,
            "'@satisfies' names no need ID",
            id="before_a_command",
        ),
    ],
)
def test_an_empty_trace(lines: list[str], row: int, message: str) -> None:
    """A trace command naming no ID warns at its row, as written, and is not recorded,
    whether the list was empty on its line or closed empty below."""
    block = read(lines)
    assert block.traces == ()
    assert issues(block) == [("doxygen_empty_trace", row, message)]


@pytest.mark.parametrize(
    ("markers", "lines", "expected_body", "expected_traces"),
    [
        pytest.param(["@need-ids"], ["See it @need-ids: A, B"], "See it", [], id="cut"),
        pytest.param(
            ["@need-ids:"], ["A", "@need-ids: X", "B"], "A\nB", [], id="whole_line"
        ),
        pytest.param(
            ["@need-ids:"],
            ["Use `@need-ids: X` here"],
            "Use \\`",
            [],
            id="in_a_code_span",
        ),
        pytest.param(
            ["@satisfies"],
            ["@satisfies X, Y"],
            "",
            [("satisfies", ["X", "Y"], 0)],
            id="both",
        ),
        pytest.param(
            ["@satisfies"],
            ["@satisfies X @satisfies Y"],
            "",
            [("satisfies", ["X"], 0), ("satisfies", ["Y"], 0)],
            id="both_two",
        ),
        pytest.param(
            ["@satisfies"],
            ["Text @satisfies X"],
            "Text",
            [("satisfies", ["X"], 0)],
            id="both_after_text",
        ),
        pytest.param(
            ["@satisfies"],
            ["@satisfies [X,", "Y] after"],
            "after",
            [("satisfies", ["X", "Y"], 0)],
            id="both_continues",
        ),
        pytest.param(
            ["REFS:"],
            ["@satisfies X REFS: Y"],
            "",
            [("satisfies", ["X"], 0)],
            id="trace_then_marker",
        ),
        pytest.param(
            ["\\satisfies"], ["a\\satisfies X"], "a", [], id="marker_in_a_word"
        ),
        pytest.param(
            ["REFS:"],
            ["@satisfies [A, REFS: B", "Body text."],
            "Body text.",
            [("satisfies", ["A"], 0)],
            id="cut_list_does_not_continue",
        ),
        pytest.param(
            ["@satisfies"],
            ["@code @satisfies X", "int x;", "@endcode"],
            ".. code-block:: cpp\n\n   int x;",
            [],
            id="marker_trace_in_an_open_region",
        ),
    ],
)
def test_a_reference_marker_leaves_the_body(
    markers: list[str],
    lines: list[str],
    expected_body: str,
    expected_traces: list[tuple[str, list[str], int]],
) -> None:
    """A reference marker's text leaves the body: the line is cut at its first marker
    match (a reference reads to the next marker or the line's end), and a line that
    leaves empty is dropped. A marker that is also a trace command's spelling is read
    as both: the trace with its own rules, on the whole line, unless the line's part
    before the cut leaves a verbatim or removed region open. A trace command's list on a
    line a marker cut does not run to the line's end, so it does not continue on the
    lines below (they stay prose)."""
    block = read_in(["@brief T", "", *lines], CommentType.cpp, markers)
    assert block.body == expected_body
    assert traces(block) == [
        (command, list(ids), row + 2) for command, ids, row in expected_traces
    ]


@pytest.mark.parametrize(
    ("markers", "lines", "expected_body", "expected_traces", "expected_issues"),
    [
        pytest.param(
            ["@need-ids:"],
            ["@satisfies [A,", "B @need-ids: X ]", "Body text."],
            "Body text.",
            [("satisfies", ["A", "B"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            id="ends_at_the_cut",
        ),
        pytest.param(
            ["@need-ids:"],
            ["@satisfies [A,", "B,", "C @need-ids: X", "Body text."],
            "Body text.",
            [("satisfies", ["A", "B", "C"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            id="after_an_uncut_continuation",
        ),
        pytest.param(
            ["@need-ids:"],
            ["@satisfies [A,", "B] tail @need-ids: X"],
            "tail",
            [("satisfies", ["A", "B"], 0)],
            [],
            id="closed_before_the_cut",
        ),
        pytest.param(
            ["@need-ids:"],
            ["@satisfies [A,", "@need-ids: X", "B]"],
            "B]",
            [("satisfies", ["A"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            id="nothing_before_the_cut",
        ),
        pytest.param(
            ["@need-ids:"],
            ["@satisfies [", "@need-ids: X", "Body."],
            "Body.",
            [],
            [
                ("doxygen_unclosed_list", 0, UNCLOSED),
                ("doxygen_empty_trace", 0, "'@satisfies' names no need ID"),
            ],
            id="empty_at_the_cut",
        ),
        pytest.param(
            ["@satisfies"],
            ["@satisfies [X,", "Y @satisfies Z]"],
            "",
            [("satisfies", ["X", "Y"], 0), ("satisfies", ["Z"], 1)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            id="cut_by_the_trace_command",
        ),
    ],
)
def test_a_cut_continuation_line_ends_the_list(
    markers: list[str],
    lines: list[str],
    expected_body: str,
    expected_traces: list[tuple[str, list[str], int]],
    expected_issues: list[tuple[str, int, str]],
) -> None:
    """A line that continues a trace command's open list and that a reference marker
    cuts ends the list at the cut, as a cut on the command's own line does: the IDs
    before the cut are the list's last (or the ``]`` before the cut closes it, as on any
    continuation line), the references read the rest, and the lines below are prose.
    A list the cut ends misses its ``]``, which warns ``doxygen_unclosed_list`` at the
    command's row (decision Y2), and a list empty at the cut warns that too. The list
    having ended, a marker that is also a trace command is read as one on the cut
    line."""
    block = read_in(["@brief T", "", *lines], CommentType.cpp, markers)
    assert block.body == expected_body
    assert traces(block) == [
        (command, list(ids), row + 2) for command, ids, row in expected_traces
    ]
    assert issues(block) == [
        (code, row + 2, message) for code, row, message in expected_issues
    ]


# --------------------------------------------------------------------------------------
# The ID a block gives its need


@pytest.mark.parametrize(
    ("lines", "expected", "expected_issues"),
    [
        pytest.param(["@need_id DD_X"], "DD_X", [], id="word"),
        pytest.param(["\\need_id DD_X"], "DD_X", [], id="backslash"),
        pytest.param(["@need_id{DD_X}"], "DD_X", [], id="braces"),
        pytest.param(["@need_id{ DD_X }"], "DD_X", [], id="braces_spaced"),
        pytest.param(["@need_id {DD_X}"], "{DD_X}", [], id="space_before_brace"),
        pytest.param(["@need_id DD_X @brief T"], "DD_X", [], id="stops_at_a_command"),
        pytest.param(["@need_id dd-x::p"], "dd-x::p", [], id="as_written"),
        pytest.param(
            ["@need_id"],
            None,
            [("doxygen_need_id", 0, "'@need_id' names no ID")],
            id="missing",
        ),
        pytest.param(
            ["@need_id{}"],
            None,
            [("doxygen_need_id", 0, "'@need_id' names no ID")],
            id="missing_braces",
        ),
        pytest.param(
            ["@need_id A B"],
            "A",
            [
                (
                    "doxygen_need_id",
                    0,
                    "'@need_id' takes one ID; the text after it is not read",
                )
            ],
            id="more_words",
        ),
        pytest.param(
            ["@need_id{A B}"],
            "A",
            [
                (
                    "doxygen_need_id",
                    0,
                    "'@need_id' takes one ID; the text after it is not read",
                )
            ],
            id="more_in_braces",
        ),
        pytest.param(
            ["@need_id{A} B"],
            "A",
            [
                (
                    "doxygen_need_id",
                    0,
                    "'@need_id' takes one ID; the text after it is not read",
                )
            ],
            id="after_braces",
        ),
        pytest.param(
            ["@need_id A", "\\need_id B"],
            "A",
            [
                (
                    "doxygen_need_id",
                    1,
                    "'\\need_id' is given more than once; the first one is read",
                )
            ],
            id="twice",
        ),
        pytest.param(
            ["@need_id", "@need_id B"],
            None,
            [
                ("doxygen_need_id", 0, "'@need_id' names no ID"),
                (
                    "doxygen_need_id",
                    1,
                    "'@need_id' is given more than once; the first one is read",
                ),
            ],
            id="first_empty",
        ),
    ],
)
def test_need_id(
    lines: list[str],
    expected: str | None,
    expected_issues: list[tuple[str, int, str]],
) -> None:
    """Each rule of the ID command: the first word, the brace form (no space before the
    brace), what warns (no ID, more words, text after the braces, a second one), and
    that the first one stands, even when it names nothing."""
    block = read(lines)
    assert block.need_id == expected
    assert issues(block) == expected_issues


# --------------------------------------------------------------------------------------
# Groups, membership and regions, as data


@pytest.mark.parametrize(
    ("lines", "kind", "name", "group_title", "expected_issues"),
    [
        pytest.param(
            ["@defgroup grp Group Title"],
            GroupKind.DEFGROUP,
            "grp",
            "Group Title",
            [],
            id="defgroup",
        ),
        pytest.param(
            ["@addtogroup grp"],
            GroupKind.ADDTOGROUP,
            "grp",
            None,
            [],
            id="addtogroup_untitled",
        ),
        pytest.param(
            ["\\weakgroup grp Weak."],
            GroupKind.WEAKGROUP,
            "grp",
            "Weak",
            [],
            id="weakgroup",
        ),
        pytest.param(
            ["@defgroup g The `x` @@  group"],
            GroupKind.DEFGROUP,
            "g",
            "The x @ group",
            [],
            id="title_plain",
        ),
        pytest.param(
            ["@defgroup g Title @{"],
            GroupKind.DEFGROUP,
            "g",
            "Title",
            [],
            id="title_stops_at_region",
        ),
        pytest.param(
            ["@defgroup g The @c foo module"],
            GroupKind.DEFGROUP,
            "g",
            "The",
            [],
            id="title_stops_at_command",
        ),
        pytest.param(
            ["@defgroup g G", "@addtogroup h H"],
            GroupKind.DEFGROUP,
            "g",
            "G",
            [],
            id="first_counts",
        ),
        pytest.param(
            ["@defgroup"],
            GroupKind.DEFGROUP,
            None,
            None,
            [("doxygen_group_name", 0, "'@defgroup' names no group")],
            id="no_name",
        ),
        pytest.param(
            ["\\addtogroup @{"],
            GroupKind.ADDTOGROUP,
            None,
            None,
            [("doxygen_group_name", 0, "'\\addtogroup' names no group")],
            id="no_name_before_region",
        ),
    ],
)
def test_group_commands(
    lines: list[str],
    kind: GroupKind,
    name: str | None,
    group_title: str | None,
    expected_issues: list[tuple[str, int, str]],
) -> None:
    """Each rule of the group commands: the name word and the title (the rest of the
    argument, plain-rendered, stopping at a command or region token); only the first
    group command counts; no name warns."""
    block = read(lines)
    assert block.group == GroupCommand(kind, name, group_title)
    assert issues(block) == expected_issues


@pytest.mark.parametrize(
    ("lines", "expected", "expected_issues"),
    [
        pytest.param(["@ingroup a"], ["a"], [], id="one"),
        pytest.param(["@ingroup a b,c ,, d"], ["a", "b", "c", "d"], [], id="several"),
        pytest.param(
            ["@ingroup a", "Text. \\ingroup b"], ["a", "b"], [], id="two_commands"
        ),
        pytest.param(["@ingroup a @brief T"], ["a"], [], id="stops_at_a_command"),
        pytest.param(
            ["@ingroup"],
            [],
            [("doxygen_group_name", 0, "'@ingroup' names no group")],
            id="none",
        ),
        pytest.param(
            ["@ingroup ,"],
            [],
            [("doxygen_group_name", 0, "'@ingroup' names no group")],
            id="only_commas",
        ),
    ],
)
def test_ingroup(
    lines: list[str],
    expected: list[str],
    expected_issues: list[tuple[str, int, str]],
) -> None:
    """The membership command's names: the rest of the argument split on whitespace and
    commas, every such command of the block in order; none warns."""
    block = read(lines)
    assert list(block.ingroup) == expected
    assert issues(block) == expected_issues


def test_region_tokens() -> None:
    """The region tokens a block holds, in order, with row and spelling; they leave the
    body wherever they stand, but not inside a code span or a verbatim region."""
    block = read(
        [
            "@brief T",
            "",
            "Text @{ more",
            "\\} @}",
            "`@{`",
            "@code",
            "@{",
            "@endcode",
            "\\{",
        ]
    )
    assert [(token.open, token.row, token.spelling) for token in block.regions] == [
        (True, 2, "@{"),
        (False, 3, "\\}"),
        (False, 3, "@}"),
        (True, 8, "\\{"),
    ]
    assert block.body == "Text  more\n``@{``\n\n.. code-block:: cpp\n\n   @{"


# --------------------------------------------------------------------------------------
# The title


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(
            ["@defgroup g Group title.", "@brief Brief."],
            ("Group title", "group"),
            id="group",
        ),
        pytest.param(
            ["@defgroup g", "@brief Brief."],
            ("Brief", "brief"),
            id="group_untitled_brief",
        ),
        pytest.param(
            ["@addtogroup g", "Some text. More."],
            ("Some text", "sentence"),
            id="group_untitled_sentence",
        ),
        pytest.param(
            ["@brief Short title.", "", "Body."], ("Short title", "brief"), id="brief"
        ),
        pytest.param(["\\short Short title"], ("Short title", "brief"), id="short"),
        pytest.param(
            ["@brief Line one", "line two.", "", "Body."],
            ("Line one line two", "brief"),
            id="brief_two_lines",
        ),
        pytest.param(
            ["@brief Short @param x X."],
            ("Short", "brief"),
            id="brief_ends_at_a_command",
        ),
        pytest.param(
            ["@brief Short", "- item"],
            ("Short", "brief"),
            id="brief_ends_at_a_list_item",
        ),
        pytest.param(
            ["First. Para.", "", "@brief The brief."],
            ("The brief", "brief"),
            id="brief_after_a_paragraph",
        ),
        pytest.param(
            ["@brief", "", "Body text. More."],
            ("Body text", "sentence"),
            id="empty_brief_then_sentence",
        ),
        pytest.param(["@brief"], None, id="empty_brief_alone"),
        pytest.param(
            ["Sets the value. Then more."],
            ("Sets the value", "sentence"),
            id="sentence",
        ),
        pytest.param(
            ["Sets the", "value. More"],
            ("Sets the value", "sentence"),
            id="sentence_over_lines",
        ),
        pytest.param(
            ["Sets the value.", "More."],
            ("Sets the value", "sentence"),
            id="sentence_at_line_end",
        ),
        pytest.param(
            ["Only one sentence."],
            ("Only one sentence", "sentence"),
            id="sentence_at_comment_end",
        ),
        pytest.param(
            ["Returns the value"],
            ("Returns the value", "sentence"),
            id="no_sentence_end",
        ),
        pytest.param(["Use e.g. this."], ("Use e.g", "sentence"), id="abbreviation"),
        pytest.param(
            ["Use e.g.\\ this. More."],
            ("Use e.g. this", "sentence"),
            id="escaped_space",
        ),
        pytest.param(
            ["Version 1\\.2 is out. More."],
            ("Version 1.2 is out", "sentence"),
            id="escaped_period",
        ),
        pytest.param(
            ["Calls `a. b` first. More."],
            ("Calls a. b first", "sentence"),
            id="period_in_a_code_span",
        ),
        pytest.param(
            ["Calls @c a.b first. More."],
            ("Calls a.b first", "sentence"),
            id="period_in_a_word_argument",
        ),
        pytest.param(
            ["Calls @c x. More."],
            ("Calls x", "sentence"),
            id="period_after_a_word_argument",
        ),
        pytest.param(
            ["Ends.@f$x@f$ here. More."],
            ("Ends.x here", "sentence"),
            id="period_before_a_construct",
        ),
        pytest.param(
            ["Is it ready? Yes."], ("Is it ready?", "sentence"), id="question"
        ),
        pytest.param(["Stop! Now."], ("Stop!", "sentence"), id="exclamation"),
        pytest.param(["Wait.. more"], ("Wait..", "sentence"), id="ellipsis"),
        pytest.param(
            ["Uses v1.2.3 always. More."],
            ("Uses v1.2.3 always", "sentence"),
            id="period_inside_a_word",
        ),
        pytest.param(
            ["@details Detailed text. Rest."],
            ("Detailed text", "sentence"),
            id="details",
        ),
        pytest.param(
            ["@details", "Detailed text."],
            ("Detailed text", "sentence"),
            id="details_after_empty",
        ),
        pytest.param(["@param x The x.", "", "Text."], None, id="first_element_param"),
        pytest.param(["@note A note."], None, id="first_element_note"),
        pytest.param(["- item. More."], None, id="first_element_list"),
        pytest.param(
            ['@brief Uses @c foo and @a bar, @ref Baz "the baz" and @ref Qux.'],
            ("Uses foo and bar, the baz and Qux", "brief"),
            id="inline_commands",
        ),
        pytest.param(
            ["@brief See @image x."], ("See @image x", "brief"), id="other_command"
        ),
        pytest.param(
            ["@brief A @& B @-- C @::"], ("A & B -- C ::", "brief"), id="escapes"
        ),
        pytest.param(["@brief  A   b\tc  "], ("A b c", "brief"), id="whitespace"),
        pytest.param(
            ["@brief The @f$ x^2 @f$ term"], ("The x^2 term", "brief"), id="math"
        ),
        pytest.param(
            ["@brief See @link Foo the foo @endlink now"],
            ("See the foo now", "brief"),
            id="link",
        ),
        pytest.param(
            ["Größe ändern. Mehr."], ("Größe ändern", "sentence"), id="non_ascii"
        ),
        pytest.param(["@brief @c x."], ("x", "brief"), id="only_markup_period"),
        pytest.param(["@brief ."], None, id="only_a_period"),
    ],
)
def test_the_title(lines: list[str], expected: tuple[str, str] | None) -> None:
    """Each title rule in order, and the inputs that stress the sentence rule:
    abbreviations, escaped spaces and periods, code spans, exclamation and question
    marks, a sentence ending at the end of a line or of the comment, a paragraph with no
    sentence end, a first element that is no paragraph, and the plain rendering (inline
    commands, escapes, whitespace, one trailing period)."""
    assert title(lines) == expected


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["@brief Title.", "", "Body."], "Body.", id="brief"),
        pytest.param(["@brief First.", "@brief Second."], "Second.", id="later_brief"),
        pytest.param(["@brief", "", "Body text. More."], "More.", id="empty_brief"),
        pytest.param(["@defgroup g G", "@brief Short."], "Short.", id="group_brief"),
        pytest.param(
            ["Sets the value. Then", "more."], "Then\nmore.", id="sentence_rest_of_line"
        ),
        pytest.param(["Sets the value.", "More."], "More.", id="sentence_line_end"),
        pytest.param(["Only this."], "", id="sentence_whole"),
        pytest.param(
            ["Sets the", "value. More", "text.", "", "Next."],
            "More\ntext.\n\nNext.",
            id="sentence_over_lines",
        ),
        pytest.param(["First. @c x rest"], "``x`` rest", id="sentence_then_markup"),
        pytest.param(["Returns the value", "", "Next."], "Next.", id="no_sentence_end"),
        pytest.param(
            ["@param x The x."],
            ".. rubric:: Parameters\n\n- ``x``: The x.",
            id="param_first",
        ),
    ],
)
def test_what_the_title_leaves(lines: list[str], expected: str) -> None:
    """What the title rules leave in the body: the first brief leaves it (also an empty
    one), a later brief and a group block's brief are paragraphs, and a sentence leaves
    its paragraph with the rest of its last line starting what remains."""
    assert read(lines).body == expected


def test_the_name_rule() -> None:
    """The name rule is the caller's: the name, as given, when no rule gave a title."""
    assert read(["@param x The x."]).title_or("ns::f") == Title("ns::f", TitleFrom.NAME)
    assert read(["@brief T"]).title_or("ns::f").rule is TitleFrom.BRIEF


# --------------------------------------------------------------------------------------
# The body: one case per row of the conversion table


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["Line one", "  line two"], "Line one\nline two", id="prose"),
        pytest.param(["One.", "", "Two."], "One.\n\nTwo.", id="two_paragraphs"),
        pytest.param(
            ["One.", "", "", "Two."], "One.\n\nTwo.", id="blank_lines_collapse"
        ),
        pytest.param(["Before.", "@details After."], "Before.\n\nAfter.", id="details"),
        pytest.param(["@brief Again."], "Again.", id="later_brief"),
        pytest.param(
            ["@param x The x."], ".. rubric:: Parameters\n\n- ``x``: The x.", id="param"
        ),
        pytest.param(
            ["@param[in] x The x."],
            ".. rubric:: Parameters\n\n- ``x`` (in): The x.",
            id="param_in",
        ),
        pytest.param(
            ["@param[in,out] x The x."],
            ".. rubric:: Parameters\n\n- ``x`` (in, out): The x.",
            id="param_in_out",
        ),
        pytest.param(
            ["\\param[ in , out ] x The x."],
            ".. rubric:: Parameters\n\n- ``x`` (in, out): The x.",
            id="param_direction_spaced",
        ),
        pytest.param(
            ["@param[] x The x."],
            ".. rubric:: Parameters\n\n- ``x``: The x.",
            id="param_empty_direction",
        ),
        pytest.param(
            ["@param [in] x The x."],
            ".. rubric:: Parameters\n\n- ``[in]``: x The x.",
            id="param_direction_after_space",
        ),
        pytest.param(
            ["@param[in x The x."],
            ".. rubric:: Parameters\n\n- ``[in``: x The x.",
            id="param_unclosed_direction",
        ),
        pytest.param(
            ["@param a,b The pair."],
            ".. rubric:: Parameters\n\n- ``a``, ``b``: The pair.",
            id="param_names",
        ),
        pytest.param(
            ["@param a,,b, Pair."],
            ".. rubric:: Parameters\n\n- ``a``, ``b``: Pair.",
            id="param_names_empty_pieces",
        ),
        pytest.param(
            ["@param x"], ".. rubric:: Parameters\n\n- ``x``", id="param_no_text"
        ),
        pytest.param(
            ["@param[in]"], ".. rubric:: Parameters\n\n- \\(in)", id="param_no_name"
        ),
        pytest.param(["@param", "", "Text."], "Text.", id="param_nothing"),
        pytest.param(
            ["@param x", "   The x."],
            ".. rubric:: Parameters\n\n- ``x``: The x.",
            id="param_text_below",
        ),
        pytest.param(
            ["@param x The x,", "  in mm."],
            ".. rubric:: Parameters\n\n- ``x``: The x,\n  in mm.",
            id="param_continuation",
        ),
        pytest.param(
            ["@param a First.", "@param b Second."],
            ".. rubric:: Parameters\n\n- ``a``: First.\n- ``b``: Second.",
            id="params_run",
        ),
        pytest.param(
            ["@param a First.", "", "@param b Second."],
            ".. rubric:: Parameters\n\n- ``a``: First.\n- ``b``: Second.",
            id="params_run_across_blank",
        ),
        pytest.param(
            ["@param a First.", "Text.", "", "@param b Second."],
            ".. rubric:: Parameters\n\n- ``a``: First.\n  Text.\n- ``b``: Second.",
            id="params_continuation_then_run",
        ),
        pytest.param(
            ["@param a First.", "", "Text.", "", "@param b Second."],
            ".. rubric:: Parameters\n\n- ``a``: First.\n\nText.\n\n.. rubric:: Parameters\n\n- ``b``: Second.",
            id="params_runs_split",
        ),
        pytest.param(
            ["@param a A."],
            ".. rubric:: Parameters\n\n- ``a``: A\\.",
            id="item_text_enumerator",
        ),
        pytest.param(
            ["@param a`b Odd."],
            ".. rubric:: Parameters\n\n- a\\`b: Odd.",
            id="param_name_with_backtick",
        ),
        pytest.param(
            ["@tparam T The type."],
            ".. rubric:: Template parameters\n\n- ``T``: The type.",
            id="tparam",
        ),
        pytest.param(
            ["@tparam T,U Types."],
            ".. rubric:: Template parameters\n\n- ``T``, ``U``: Types.",
            id="tparam_names",
        ),
        pytest.param(
            ["@retval 0 Success.", "@retval -1 Failure."],
            ".. rubric:: Return values\n\n- ``0``: Success.\n- ``-1``: Failure.",
            id="retval",
        ),
        pytest.param(
            ["@throw std::bad_alloc When out of memory."],
            ".. rubric:: Exceptions\n\n- ``std::bad_alloc``: When out of memory.",
            id="throw",
        ),
        pytest.param(
            ["@throws E Always."],
            ".. rubric:: Exceptions\n\n- ``E``: Always.",
            id="throws",
        ),
        pytest.param(
            ["@exception E Always."],
            ".. rubric:: Exceptions\n\n- ``E``: Always.",
            id="exception",
        ),
        pytest.param(
            ["@param a First.", "@retval 0 Zero."],
            ".. rubric:: Parameters\n\n- ``a``: First.\n\n.. rubric:: Return values\n\n- ``0``: Zero.",
            id="item_kinds_apart",
        ),
        pytest.param(
            ["@return The value."], ".. rubric:: Returns\n\nThe value.", id="return_"
        ),
        pytest.param(
            ["@returns The value,", "always."],
            ".. rubric:: Returns\n\nThe value,\nalways.",
            id="returns",
        ),
        pytest.param(
            ["@result The value."], ".. rubric:: Returns\n\nThe value.", id="result"
        ),
        pytest.param(["@return"], ".. rubric:: Returns", id="return_empty"),
        pytest.param(["@see other()"], ".. seealso::\n\n   other()", id="see"),
        pytest.param(["@sa a, b"], ".. seealso::\n\n   a, b", id="sa"),
        pytest.param(
            ["@note Mind it.", "Really."],
            ".. note::\n\n   Mind it.\n   Really.",
            id="note",
        ),
        pytest.param(["@warning Hot."], ".. warning::\n\n   Hot.", id="warning"),
        pytest.param(
            ["@attention Look."], ".. attention::\n\n   Look.", id="attention"
        ),
        pytest.param(["@important Key."], ".. important::\n\n   Key.", id="important"),
        pytest.param(
            ["@remark Mind."], ".. admonition:: Remark\n\n   Mind.", id="remark"
        ),
        pytest.param(
            ["@remarks Mind."], ".. admonition:: Remark\n\n   Mind.", id="remarks"
        ),
        pytest.param(
            ["@pre Ready."], ".. admonition:: Precondition\n\n   Ready.", id="pre"
        ),
        pytest.param(
            ["@post Done."], ".. admonition:: Postcondition\n\n   Done.", id="post"
        ),
        pytest.param(
            ["@invariant Held."],
            ".. admonition:: Invariant\n\n   Held.",
            id="invariant",
        ),
        pytest.param(
            ["@remark R."],
            ".. admonition:: Remark\n\n   R\\.",
            id="directive_enumerator",
        ),
        pytest.param(["@since 1.2"], ".. admonition:: Since\n\n   1.2", id="since"),
        pytest.param(
            ["@deprecated Use g."],
            ".. admonition:: Deprecated\n\n   Use g.",
            id="deprecated",
        ),
        pytest.param(
            ["@todo Finish."], ".. admonition:: To do\n\n   Finish.", id="todo"
        ),
        pytest.param(["@bug Crashes."], ".. admonition:: Bug\n\n   Crashes.", id="bug"),
        pytest.param(
            ["@test Covered."], ".. admonition:: Test\n\n   Covered.", id="test_command"
        ),
        pytest.param(["@note"], ".. rubric:: Note", id="note_empty"),
        pytest.param(["@warning"], ".. rubric:: Warning", id="warning_empty"),
        pytest.param(["@attention"], ".. rubric:: Attention", id="attention_empty"),
        pytest.param(["@important"], ".. rubric:: Important", id="important_empty"),
        pytest.param(["@see"], ".. rubric:: See also", id="see_empty"),
        pytest.param(["@todo"], ".. rubric:: To do", id="admonition_empty"),
        pytest.param(
            ["@par Usage", "Call it twice."],
            ".. rubric:: Usage\n\nCall it twice.",
            id="par",
        ),
        pytest.param(["@par", "Call it twice."], "Call it twice.", id="par_untitled"),
        pytest.param(["@par Usage"], ".. rubric:: Usage", id="par_title_only"),
        pytest.param(["@par", "", "Text."], "Text.", id="par_empty"),
        pytest.param(["@author Ada"], ":Author: Ada", id="author"),
        pytest.param(["@authors Ada,", "Bob"], ":Author: Ada,\n   Bob", id="authors"),
        pytest.param(["@version 1.2"], ":Version: 1.2", id="version"),
        pytest.param(["@date 2026-11-28"], ":Date: 2026-11-28", id="date"),
        pytest.param(["@copyright ACME"], ":Copyright: ACME", id="copyright"),
        pytest.param(["@author"], "", id="field_empty"),
        pytest.param(["@author", "Ada"], ":Author: Ada", id="field_text_below"),
        pytest.param(
            ["@author Ada", "@version 1"],
            ":Author: Ada\n\n:Version: 1",
            id="fields_apart",
        ),
        pytest.param(["- one", "- two"], "- one\n- two", id="dash_items"),
        pytest.param(["* one", "+ two"], "- one\n- two", id="star_and_plus"),
        pytest.param(["-# one", "-# two"], "#. one\n#. two", id="hash_items"),
        pytest.param(["1. one", "2. two"], "#. one\n#. two", id="digit_items"),
        pytest.param(["@li one", "\\arg two"], "- one\n- two", id="li"),
        pytest.param(["Steps:", "- one"], "Steps:\n\n- one", id="list_after_text"),
        pytest.param(
            ["- one,", "  continued", "-# two", "   continued"],
            "- one,\n  continued\n\n#. two\n   continued",
            id="list_continuation",
        ),
        pytest.param(
            ["- one", "  - inner", "- two"],
            "- one\n- inner\n- two",
            id="nested_flattened",
        ),
        pytest.param(
            ["- a", "1. b", "- c"], "- a\n\n#. b\n\n- c", id="list_kinds_alternate"
        ),
        pytest.param(["- a", "", "- b"], "- a\n- b", id="list_across_blank"),
        pytest.param(["- @ingroup g"], "", id="list_item_empty"),
        pytest.param(
            ["-1 is returned"], "\\-1 is returned", id="list_marker_needs_space"
        ),
        pytest.param(["- - x"], "- \\- x", id="list_inner_marker_escaped"),
        pytest.param(
            ["@param x Values:", "- a"],
            ".. rubric:: Parameters\n\n- ``x``: Values:\n\n  - a",
            id="list_nests_in_param",
        ),
        pytest.param(
            ["@code", "int x;", "@endcode"],
            ".. code-block:: cpp\n\n   int x;",
            id="code",
        ),
        pytest.param(
            ["@code{.py}", "x = 1", "@endcode"],
            ".. code-block:: python\n\n   x = 1",
            id="code_extension",
        ),
        pytest.param(
            ["@code{c}", "x;", "@endcode"],
            ".. code-block:: c\n\n   x;",
            id="code_language_name",
        ),
        pytest.param(
            ["@code{.unparsed}", "x", "@endcode"],
            ".. code-block:: text\n\n   x",
            id="code_unknown",
        ),
        pytest.param(
            ["@code{}", "x", "@endcode"],
            ".. code-block:: cpp\n\n   x",
            id="code_empty_braces",
        ),
        pytest.param(
            ["@code{.py", "x", "@endcode"],
            ".. code-block:: cpp\n\n   {.py\n   x",
            id="code_unclosed_brace",
        ),
        pytest.param(
            ["@code x = 1; @endcode"],
            ".. code-block:: cpp\n\n   x = 1;",
            id="code_same_line",
        ),
        pytest.param(
            ["@code int a;", "int b; \\endcode"],
            ".. code-block:: cpp\n\n    int a;\n   int b;",
            id="code_first_and_last_lines",
        ),
        pytest.param(
            ["@code", "    if (x) {", "        y();", "    }", "@endcode"],
            ".. code-block:: cpp\n\n   if (x) {\n       y();\n   }",
            id="code_dedent",
        ),
        pytest.param(
            ["@code", "", "a;", "", "b;", "", "@endcode"],
            ".. code-block:: cpp\n\n   a;\n\n   b;",
            id="code_inner_blank_kept",
        ),
        pytest.param(
            ["@code", "\tif (x)", "\t\ty();", "@endcode"],
            ".. code-block:: cpp\n\n   if (x)\n           y();",
            id="code_tabs",
        ),
        pytest.param(
            ["@code", "ab\tc", "abcdefgh\tc", "@endcode"],
            ".. code-block:: cpp\n\n   ab      c\n   abcdefgh        c",
            id="code_tabs_stop_every_8_columns",
        ),
        pytest.param(
            [
                "@verbatim",
                "\tx",
                "@endverbatim",
                "@verbatim embed:rst",
                "\t- y",
                "@endverbatim",
            ],
            "::\n\n   x\n\n- y",
            id="literal_and_raw_tabs",
        ),
        pytest.param(["@code", "", "@endcode"], "", id="code_empty"),
        pytest.param(
            ["@code", "*p = a_b | `c`; // @brief", "@endcode"],
            ".. code-block:: cpp\n\n   *p = a_b | `c`; // @brief",
            id="code_keeps_markup",
        ),
        pytest.param(
            ["See @code x @endcode and more."],
            "See\n\n.. code-block:: cpp\n\n   x\n\nand more.",
            id="code_text_before_and_after",
        ),
        pytest.param(
            ["```", "int x;", "```"], ".. code-block:: cpp\n\n   int x;", id="fence"
        ),
        pytest.param(
            ["```py", "x = 1", "```"],
            ".. code-block:: python\n\n   x = 1",
            id="fence_language",
        ),
        pytest.param(
            ["~~~{.cs}", "x;", "~~~"],
            ".. code-block:: csharp\n\n   x;",
            id="fence_braces",
        ),
        pytest.param(
            ["```java", "x;", "```"],
            ".. code-block:: text\n\n   x;",
            id="fence_unknown",
        ),
        pytest.param(
            ["```", "x;", "`````"],
            ".. code-block:: cpp\n\n   x;",
            id="fence_longer_close",
        ),
        pytest.param(
            ["````", "```", "````"],
            ".. code-block:: cpp\n\n   ```",
            id="fence_shorter_is_content",
        ),
        pytest.param(
            ["Example:", "```", "x;", "```"],
            "Example:\n\n.. code-block:: cpp\n\n   x;",
            id="fence_ends_paragraph",
        ),
        pytest.param(
            ["@verbatim", "  a *b*", "@endverbatim"], "::\n\n   a *b*", id="verbatim"
        ),
        pytest.param(
            ["@verbatim embed:rst", "  .. note::", "", "     Raw.", "@endverbatim"],
            ".. note::\n\n   Raw.",
            id="embed_rst",
        ),
        pytest.param(
            ["@verbatim embed:rst:leading-asterisk", "*x*", "@endverbatim"],
            "*x*",
            id="embed_rst_asterisk",
        ),
        pytest.param(
            ["\\verbatim embed:rst:leading-slashes", "*x*", "\\endverbatim"],
            "*x*",
            id="embed_rst_slashes",
        ),
        pytest.param(
            ["@verbatim embed:rst:other", "*x*", "@endverbatim"],
            "::\n\n    embed:rst:other\n   *x*",
            id="embed_rst_other_suffix",
        ),
        pytest.param(["@f[", "  x^2", "@f]"], ".. math::\n\n   x^2", id="math"),
        pytest.param(["@f[ a + b @f]"], ".. math::\n\n   a + b", id="math_same_line"),
        pytest.param(
            ["@f{eqnarray*}{", "a &= b", "@f}"],
            ".. math::\n\n   a &= b",
            id="math_environment",
        ),
        pytest.param(
            ["\\f{eqnarray*", "a", "\\f}"],
            ".. math::\n\n   eqnarray*\n   a",
            id="math_environment_unclosed",
        ),
        pytest.param(
            ["@dot", "digraph { a -> b }", "@enddot"],
            "::\n\n   digraph { a -> b }",
            id="dot",
        ),
        pytest.param(["@msc", "a=>b;", "@endmsc"], "::\n\n   a=>b;", id="msc"),
        pytest.param(
            ["@startuml", "A -> B", "@enduml"], "::\n\n   A -> B", id="startuml"
        ),
        pytest.param(
            ["@mermaid", "graph TD", "@endmermaid"], "::\n\n   graph TD", id="mermaid"
        ),
        pytest.param(
            ["Before.", "@htmlonly <b>x</b> @endhtmlonly", "After."],
            "Before.\n\nAfter.",
            id="htmlonly",
        ),
        pytest.param(["@latexonly", "\\x", "@endlatexonly"], "", id="latexonly"),
        pytest.param(["@xmlonly x @endxmlonly"], "", id="xmlonly"),
        pytest.param(["@rtfonly x @endrtfonly"], "", id="rtfonly"),
        pytest.param(["@manonly x @endmanonly"], "", id="manonly"),
        pytest.param(["@docbookonly x @enddocbookonly"], "", id="docbookonly"),
        pytest.param(
            ["Before.", "@internal", "Secret.", "@endinternal", "After."],
            "Before.\n\nAfter.",
            id="internal",
        ),
        pytest.param(
            ["Before.", "@internal", "Secret."], "Before.", id="internal_to_the_end"
        ),
        pytest.param(["A @cond X hidden @endcond B"], "A  B", id="cond"),
        pytest.param(
            ["A", "@cond", "hidden", "", "@endcond", "B"], "A\nB", id="cond_lines"
        ),
        pytest.param(
            ["A @cond @cond x @endcond y @endcond B"], "A  B", id="cond_nested"
        ),
        pytest.param(["A", "@cond", "hidden"], "A", id="cond_to_the_end"),
        pytest.param(["A @endcond B"], "A  B", id="endcond_alone"),
        pytest.param(
            [
                "@if A",
                "a",
                "@elseif (B && (C || D))",
                "b",
                "@else",
                "c",
                "@endif",
                "@ifnot E e",
            ],
            "a\nb\nc\ne",
            id="conditionals",
        ),
        pytest.param(
            ["See @image html x.png now"], "See ``@image`` html x.png now", id="other"
        ),
        pytest.param(
            ["\\copydoc foo"], ".. seealso::\n\n   ``foo``", id="copydoc_backslash"
        ),
        pytest.param(
            ["See \\image html x.png now"],
            "See ``\\image`` html x.png now",
            id="other_backslash",
        ),
        pytest.param(
            ["@implements X"], "``@implements`` X", id="unconfigured_doxygen_name"
        ),
        pytest.param(["@endcode"], "``@endcode``", id="stray_end"),
        pytest.param(["x @f] y"], "x ``@f]`` y", id="stray_math_end"),
        pytest.param(["@frobnicate x"], "@frobnicate x", id="unknown_name"),
        pytest.param(["@file bms.h Battery."], "Battery.", id="file_word"),
        pytest.param(
            ["@file @brief Again.", "", "Text."],
            "Again.\n\nText.",
            id="file_no_word_before_command",
        ),
        pytest.param(["@name Accessors", "Text."], "Text.", id="name_line"),
        pytest.param(["A", "@need_id X", "B"], "A\nB", id="need_id_line"),
        pytest.param(
            ["@code", "int a;\x1dint b;\u2028int c;", "@endcode"],
            ".. code-block:: cpp\n\n   int a; int b; int c;",
            id="line_break_characters_in_code",
        ),
        pytest.param(
            ["x\x0c====", "y\x0b-1"],
            "x ====\ny -1",
            id="line_break_characters_in_prose",
        ),
    ],
)
def test_conversion(lines: list[str], expected: str) -> None:
    """Each row of the conversion table."""
    assert body(lines) == expected


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param([], "", id="empty"),
        pytest.param(
            ["@ingroup g", "@satisfies A", "@need_id X", "@{"], "", id="commands_only"
        ),
        pytest.param(["@brief T", "", "Text.", ""], "Text.", id="no_trailing_newline"),
        pytest.param(
            ["@brief T", "", "@details", "@param", "", "Text."],
            "Text.",
            id="empty_elements_vanish",
        ),
        pytest.param(
            ["@brief T", "", "A", "@ingroup g", "B"],
            "A\nB",
            id="line_left_empty_is_dropped",
        ),
        pytest.param(
            ["@brief T", "", "A", "@{", "B"], "A\nB", id="line_of_regions_is_dropped"
        ),
    ],
)
def test_layout(lines: list[str], expected: str) -> None:
    """The layout's edges: an empty block and a block of commands only have an empty
    body; there is no trailing newline; elements that write nothing leave no blank line
    behind."""
    assert read(lines).body == expected


@pytest.mark.parametrize(
    ("lines", "expected", "expected_issues"),
    [
        pytest.param(
            ["@code{.py}", "x = 1"],
            ".. code-block:: python\n\n   x = 1",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'@code' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="code",
        ),
        pytest.param(
            ["```", "x"],
            ".. code-block:: cpp\n\n   x",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'```' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="fence",
        ),
        pytest.param(
            ["\\verbatim", "x"],
            "::\n\n   x",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'\\verbatim' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="verbatim",
        ),
        pytest.param(
            ["@f[ x"],
            ".. math::\n\n   x",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'@f[' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="math",
        ),
        pytest.param(
            ["@f{align}{ x"],
            ".. math::\n\n   x",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'@f{' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="math_environment",
        ),
        pytest.param(
            ["@startuml", "A -> B"],
            "::\n\n   A -> B",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'@startuml' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="diagram",
        ),
        pytest.param(
            ["@htmlonly", "x"],
            "",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'@htmlonly' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="only",
        ),
        pytest.param(["@internal", "x"], "", [], id="internal"),
        pytest.param(["@cond", "x"], "", [], id="cond"),
        pytest.param(
            ["@code", "x", "@endverbatim"],
            ".. code-block:: cpp\n\n   x\n   @endverbatim",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'@code' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="other_end_does_not_close",
        ),
        pytest.param(
            ["@code", "x@endcode"],
            ".. code-block:: cpp\n\n   x@endcode",
            [
                (
                    "doxygen_unterminated",
                    2,
                    "'@code' has no end in its comment; the rest of the comment is read as its content",
                )
            ],
            id="end_inside_a_word_does_not_close",
        ),
    ],
)
def test_an_unterminated_region(
    lines: list[str], expected: str, expected_issues: list[tuple[str, int, str]]
) -> None:
    """A verbatim region without its end runs to the block's end and warns at its
    opener, as written; the internal and conditional sections (whose end is optional,
    or which are removed) do not warn."""
    block = read(["@brief T", "", *lines])
    assert block.body == expected
    assert issues(block) == expected_issues


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["Call @c f now."], "Call ``f`` now.", id="c"),
        pytest.param(["Pass \\p x here."], "Pass ``x`` here.", id="p"),
        pytest.param(["Call `f()` now."], "Call ``f()`` now.", id="code_span"),
        pytest.param(
            ["Call ``a`b`` now."], "Call \\`\\`a\\`b\\`\\` now.", id="double_code_span"
        ),
        pytest.param(["Call ` f ` now."], "Call \\` f \\` now.", id="code_span_spaced"),
        pytest.param(
            ["Path `C:\\` now."], "Path \\`C:\\\\\\` now.", id="code_span_backslash_end"
        ),
        pytest.param(["A `b c"], "A \\`b c", id="code_span_unclosed"),
        pytest.param(["Use @c a`b now."], "Use a\\`b now.", id="c_with_backtick"),
        pytest.param(
            ["Call @c f, then @c g."], "Call ``f``, then ``g``.", id="c_punctuation"
        ),
        pytest.param(["(see @c f)"], "\\(see ``f``)", id="c_parenthesis"),
        pytest.param(["Call @c f(x)."], "Call ``f(x)``.", id="c_balanced"),
        pytest.param(
            ["Call @c @brief now."], "Call ``@brief`` now.", id="c_command_inside"
        ),
        pytest.param(["A @c ... b"], "A  ... b", id="c_only_punctuation"),
        pytest.param(["An @a arg here."], "An *arg* here.", id="a"),
        pytest.param(["An @e arg here."], "An *arg* here.", id="e"),
        pytest.param(["An @em arg here."], "An *arg* here.", id="em"),
        pytest.param(["A @b bold one."], "A **bold** one.", id="b"),
        pytest.param(["A @a *p_ here."], "A *\\*p\\_* here.", id="emphasis_escaped"),
        pytest.param(["See @ref Foo."], "See ``Foo``.", id="ref_name"),
        pytest.param(
            ['See @ref Foo "the *foo*" now.'], "See the \\*foo\\* now.", id="ref_text"
        ),
        pytest.param(
            ['See @ref Foo " " now.'], 'See ``Foo`` " " now.', id="ref_blank_text"
        ),
        pytest.param(
            ['See @ref Foo, "x"'], 'See ``Foo``, "x"', id="ref_text_after_punctuation"
        ),
        pytest.param(
            ["See @link Foo the foo @endlink now."], "See  the foo  now.", id="link"
        ),
        pytest.param(["See @link Foo the foo"], "See  the foo", id="link_without_end"),
        pytest.param(["A @endlink b"], "A  b", id="endlink_alone"),
        pytest.param(["A@n b"], "A@n b", id="n"),
        pytest.param(["A @n b"], "A  b", id="n_spaced"),
        pytest.param(["The @f$ x^2 @f$ term."], "The :math:`x^2` term.", id="math"),
        pytest.param(["a@f$x@f$b"], "a\\ :math:`x`\\ b", id="math_glued"),
        pytest.param(
            ["The @f$ a`b @f$ term."], "The @f$ a\\`b @f$ term.", id="math_backtick"
        ),
        pytest.param(
            ["The @f$ a\\ @f$ x"], "The @f$ a\\\\ @f$ x", id="math_backslash_end"
        ),
        pytest.param(["The @f$ x"], "The @f$ x", id="math_unclosed"),
        pytest.param(["The @f$ @f$ x"], "The  x", id="math_empty"),
        pytest.param(
            ['@@ @\\ @& @$ @# @< @> @% @" @. @:: @| @-- @---'],
            '\\@ \\\\ \\& \\$ \\# \\< \\> \\% \\" \\. \\:\\: \\| \\-\\- \\-\\-\\-',
            id="escapes",
        ),
        pytest.param(["e.g.\\ this"], "e.g. this", id="escaped_space"),
        pytest.param(["Ends with @c"], "Ends with", id="no_word"),
        pytest.param(["@c", "x"], "x", id="no_word_then_line"),
    ],
)
def test_inline(lines: list[str], expected: str) -> None:
    """Each row of the inline table, and the word rule (trailing punctuation, an
    unbalanced closing parenthesis, nothing recognised inside the word)."""
    assert body(lines) == expected


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["a@f$x@f$b"], "a\\ :math:`x`\\ b", id="glued_both"),
        pytest.param(["(`x`)"], "\\(``x``)", id="after_opener"),
        pytest.param(["'`x`'"], "'``x``'", id="after_quote"),
        pytest.param(["a-`x`-b"], "a-``x``-b", id="after_dash"),
        pytest.param(["a/`x`/b"], "a/``x``/b", id="after_slash"),
        pytest.param(["a:`x`:b"], "a:``x``:b", id="after_colon"),
        pytest.param(["`x`."], "``x``.", id="before_period"),
        pytest.param(["`x`@@"], "``x``\\@", id="before_escape"),
        pytest.param(["`x`_y"], "``x``\\_y", id="before_escaped_text"),
        pytest.param(["`x`s"], "``x``\\ s", id="before_letter"),
        pytest.param(["a`x`"], "a\\ ``x``", id="after_letter"),
        pytest.param(["@@`x`"], "\\@\\ ``x``", id="after_escape"),
        pytest.param(["`a``b`"], "\\`a\\`\\`b\\`", id="adjacent"),
        pytest.param(["`a` @a b"], "``a`` *b*", id="adjacent_markup"),
        pytest.param(["`a`@f$x@f$"], "``a``\\ :math:`x`", id="literal_then_math"),
        pytest.param(["`a`"], "``a``", id="at_line_ends"),
        pytest.param(["`x`é"], "``x``\\ é", id="before_non_ascii_letter"),
        pytest.param(["a @f$x@f$:y: b"], "a :math:`x`\\ :y: b", id="math_then_colon"),
        pytest.param(["a `x`:y: b"], "a ``x``:y: b", id="literal_then_colon"),
    ],
)
def test_inline_spacing(lines: list[str], expected: str) -> None:
    """The spacing rule: inline markup is set off by an escaped space where the
    character written beside it would not end it, and not where it would (whitespace,
    the opening and closing punctuation, the line's ends); a colon after inline math
    gets one, since ``:math:`x`:y:`` would read as a second role."""
    assert body(lines) == expected


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["*ptr is null"], "\\*ptr is null", id="pointer"),
        pytest.param(
            ["buffer_size_ grows"], "buffer\\_size\\_ grows", id="trailing_underscore"
        ),
        pytest.param(["|x| is the norm"], "\\|x\\| is the norm", id="bars"),
        pytest.param(["a ` b"], "a \\` b", id="backtick_alone"),
        pytest.param(["C:\\path\\x"], "C:\\\\path\\\\x", id="backslash"),
        pytest.param(
            ["see target_ and [1]_ and `t`_"],
            "see target\\_ and [1]\\_ and ``t``\\_",
            id="reference_like",
        ),
        pytest.param(["@details - not a list"], "\\- not a list", id="dash"),
        pytest.param(["-1 on error"], "\\-1 on error", id="dash_word"),
        pytest.param(["+1 for x"], "\\+1 for x", id="plus"),
        pytest.param(["# not a heading"], "\\# not a heading", id="hash"),
        pytest.param(["#. not a list"], "\\#. not a list", id="hash_enumerator"),
        pytest.param([">>> code"], "\\>>> code", id="greater"),
        pytest.param([":field: value"], "\\:field: value", id="colon"),
        pytest.param(["(a) first"], "\\(a) first", id="parenthesis"),
        pytest.param(["/V  option"], "\\/V  option", id="slash"),
        pytest.param(["== ==", "x"], "\\== ==\nx", id="equals"),
        pytest.param(["• item"], "\\• item", id="bullet"),
        pytest.param([".. note:: x"], "\\.. note:: x", id="two_periods"),
        pytest.param(["__ anonymous"], "\\_\\_ anonymous", id="double_underscore"),
        pytest.param(["Title", "====="], "Title\n\\=====", id="underline"),
        pytest.param(["Title", "~~"], "Title\n\\~~", id="tildes"),
        pytest.param(["^^^^"], "\\^^^^", id="carets"),
        pytest.param(["Title", "****"], "Title\n\\*\\*\\*\\*", id="stars_underline"),
        pytest.param(["@details 3. Three"], "3\\. Three", id="digit_enumerator"),
        pytest.param(["2.5 is it"], "2.5 is it", id="decimal"),
        pytest.param(["a) first"], "a\\) first", id="letter_enumerator"),
        pytest.param(["iv. fourth"], "iv\\. fourth", id="roman_enumerator"),
        pytest.param(["A."], "A\\.", id="enumerator_alone"),
        pytest.param(["ab. c"], "ab. c", id="not_an_enumerator"),
        pytest.param(["Example::"], "Example:\\:", id="trailing_double_colon"),
        pytest.param(["Example ::"], "Example :\\:", id="trailing_double_colon_spaced"),
        pytest.param(["::"], "\\:\\:", id="only_double_colon"),
        pytest.param(["ns::f is it"], "ns::f is it", id="inner_double_colon"),
        pytest.param(["@a word starts"], "*word* starts", id="markup_at_start"),
        pytest.param(["@# not a heading"], "\\# not a heading", id="escape_at_start"),
        pytest.param(['@ref x "- dash"'], "\\- dash", id="ref_text_at_start"),
        pytest.param(["\\ - x"], "\\- x", id="space_escape_at_start"),
        pytest.param(["Größe_x ändern"], "Größe\\_x ändern", id="non_ascii"),
        pytest.param(["a\tb"], "a\tb", id="tab_inside"),
        pytest.param(["\tindented"], "indented", id="leading_tab"),
        pytest.param(["Text", "\\"], "Text\n\\ \\\\", id="backslash_line"),
        pytest.param(["\\\\\\\\"], "\\ \\\\\\\\", id="backslash_escapes_line"),
        pytest.param(["@\\@\\\\"], "\\ \\\\\\\\\\\\", id="mixed_backslash_line"),
        pytest.param(["x \\"], "x \\\\", id="backslash_after_text"),
    ],
)
def test_escaping(lines: list[str], expected: str) -> None:
    """Prose is escaped so C and Doxygen text cannot become markup: the five characters
    everywhere, the line starts that would read as block markup, the enumerators, a
    trailing double colon, and a line of backslashes alone (an adornment or a transition
    otherwise), which a removed backslash-space opens."""
    assert body(lines) == expected


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(
            ["@param x - y"], ".. rubric:: Parameters\n\n- ``x``: \\- y", id="item_text"
        ),
        pytest.param(
            ["@param x X", "====="],
            ".. rubric:: Parameters\n\n- ``x``: X\n  \\=====",
            id="item_continuation",
        ),
        pytest.param(["@author - x"], ":Author: \\- x", id="field"),
        pytest.param(["- 1. x"], "- 1\\. x", id="list_item"),
        pytest.param(
            ["@note .. x", "*y*"], ".. note::\n\n   \\.. x\n   \\*y\\*", id="directive"
        ),
        pytest.param(
            ["@par *Usage*", "x"], ".. rubric:: \\*Usage\\*\n\nx", id="par_title"
        ),
        pytest.param(
            ["@param[*] x X"],
            ".. rubric:: Parameters\n\n- ``x`` (\\*): X",
            id="direction",
        ),
        pytest.param(
            ["@note \\\\\\\\"],
            ".. note::\n\n   \\ \\\\\\\\",
            id="backslashes_in_a_directive",
        ),
        pytest.param(
            ["@param x X", "\\"],
            ".. rubric:: Parameters\n\n- ``x``: X\n  \\ \\\\",
            id="backslash_item_continuation",
        ),
    ],
)
def test_escaping_everywhere(lines: list[str], expected: str) -> None:
    """Every line of prose is escaped wherever it is written: an item's text, a
    field's, a list item's, a directive's content and a rubric title too."""
    assert body(lines) == expected


@pytest.mark.parametrize(
    ("lines", "language", "expected_title", "expected_body"),
    [
        pytest.param(
            ["<summary>Gets the value.</summary>"],
            CommentType.cs,
            "Gets the value",
            "",
            id="summary",
        ),
        pytest.param(
            [
                "<summary>",
                "Gets the value.",
                "</summary>",
                '<param name="x">The x.</param>',
            ],
            CommentType.cs,
            "Gets the value",
            ".. rubric:: Parameters\n\n- ``x``: The x.",
            id="summary_lines",
        ),
        pytest.param(
            ["<summary>Compares a &lt; b &amp;&amp; c.</summary>"],
            CommentType.cs,
            "Compares a < b && c",
            "",
            id="entities",
        ),
        pytest.param(
            ["<remarks>@satisfies X</remarks>", "Text."],
            CommentType.cs,
            "Text",
            "",
            id="tag_before_command",
        ),
        pytest.param(
            ["Use <b>bold</b> &lt;"],
            CommentType.cpp,
            "Use <b>bold</b> &lt;",
            "",
            id="cpp_keeps_tags",
        ),
    ],
)
def test_csharp(
    lines: list[str],
    language: CommentType,
    expected_title: str | None,
    expected_body: str,
) -> None:
    """C# blocks lose their XML tags before anything else; a line left blank by them
    ends the element. In other languages tags and entities are text."""
    block = read_in(lines, language)
    assert (None if block.title is None else block.title.text) == expected_title
    assert block.body == expected_body


def test_csharp_trace_inside_a_tag() -> None:
    """A C# trace inside an XML tag is read once the tag is gone."""
    block = read_in(["<remarks>@satisfies X</remarks>"], CommentType.cs)
    assert traces(block) == [("satisfies", ["X"], 0)]


def test_crlf_tabs_and_non_ascii() -> None:
    """A CRLF file's lines reach the parse with their carriage return gone (the block's
    lines lose trailing whitespace), so the body and the trace are those of the LF file;
    tabs and non-ASCII text survive as text."""
    crlf = read(["@brief Größe.\r", "\r", "Zeile\teins\r", "@satisfies REQ_ü\r"])
    lf = read(["@brief Größe.", "", "Zeile\teins", "@satisfies REQ_ü"])
    assert crlf == lf
    assert crlf.body == "Zeile\teins"
    assert traces(crlf) == [("satisfies", ["REQ_ü"], 3)]


# --------------------------------------------------------------------------------------
# Recognition


def _debug(text: str) -> str:
    """``text`` as Rust's ``{:?}`` writes it, for the token descriptions."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _tokens(line: str) -> Iterator[tuple[str, str]]:
    """The tokens of a line, each as its kind and its text."""
    at = 0
    while (token := next_token(line, at, SYNTAX)) is not None:
        kind = token.kind
        if kind is TokenKind.NAMED:
            described = f"named {token.name}"
        elif kind is TokenKind.REGION:
            described = f"region {str(token.flag).lower()}"
        elif kind is TokenKind.INLINE_MATH:
            described = "inline math"
        elif kind is TokenKind.MATH_OPEN:
            described = f"math open {str(token.flag).lower()}"
        elif kind is TokenKind.MATH_CLOSE:
            described = "math close"
        elif kind is TokenKind.ESCAPE:
            described = f"escape {token.text}"
        elif kind is TokenKind.SPACE:
            described = "space"
        else:
            start, end = token.content
            described = f"code {_debug(line[start:end])}"
        yield described, line[token.start : token.end]
        at = token.end


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("@brief x", [("named brief", "@brief")], id="at_line_start"),
        pytest.param("\\brief x", [("named brief", "\\brief")], id="backslash"),
        pytest.param("a @param x", [("named param", "@param")], id="after_space"),
        pytest.param("a\t@param x", [("named param", "@param")], id="after_tab"),
        pytest.param("(@c x)", [("named c", "@c")], id="after_parenthesis"),
        pytest.param(
            "[@c {@c <@c ,@c ;@c \"@c '@c",
            [
                ("named c", "@c"),
                ("named c", "@c"),
                ("named c", "@c"),
                ("named c", "@c"),
                ("named c", "@c"),
                ("named c", "@c"),
                ("named c", "@c"),
            ],
            id="after_each_preceder",
        ),
        pytest.param("user@example.com", [], id="inside_a_word"),
        pytest.param("C:\\file and C:\\fn", [], id="after_a_colon"),
        pytest.param("a/@brief", [], id="after_a_slash"),
        pytest.param(
            "@verifiesall @verifies",
            [("named verifies", "@verifies")],
            id="maximal_name",
        ),
        pytest.param("@frobnicate", [], id="unknown_name"),
        pytest.param(
            "@param[in] x", [("named param", "@param")], id="name_then_bracket"
        ),
        pytest.param(
            "@satisfies{A}", [("named satisfies", "@satisfies")], id="name_then_brace"
        ),
        pytest.param("@need_id X", [("named need_id", "@need_id")], id="need_id"),
        pytest.param("@b2", [], id="digits_in_a_name"),
        pytest.param(
            "@briefé", [("named brief", "@brief")], id="non_ascii_after_a_name"
        ),
        pytest.param(
            "@{ x @} \\{ \\}",
            [
                ("region true", "@{"),
                ("region false", "@}"),
                ("region true", "\\{"),
                ("region false", "\\}"),
            ],
            id="regions",
        ),
        pytest.param("x@{y", [("region true", "@{")], id="region_inside_a_word"),
        pytest.param(
            "@f$ @f[ @f] @f{ @f}",
            [
                ("inline math", "@f$"),
                ("math open false", "@f["),
                ("math close", "@f]"),
                ("math open true", "@f{"),
                ("math close", "@f}"),
            ],
            id="math",
        ),
        pytest.param("@fn f", [("named fn", "@fn")], id="fn_is_not_math"),
        pytest.param(
            '@@ @\\ @& @$ @# @< @> @% @" @. @:: @| @-- @---',
            [
                ("escape @", "@@"),
                ("escape \\", "@\\"),
                ("escape &", "@&"),
                ("escape $", "@$"),
                ("escape #", "@#"),
                ("escape <", "@<"),
                ("escape >", "@>"),
                ("escape %", "@%"),
                ('escape "', '@"'),
                ("escape .", "@."),
                ("escape ::", "@::"),
                ("escape |", "@|"),
                ("escape --", "@--"),
                ("escape ---", "@---"),
            ],
            id="escapes",
        ),
        pytest.param(
            "\\\\ \\. \\--",
            [("escape \\", "\\\\"), ("escape .", "\\."), ("escape --", "\\--")],
            id="backslash_escapes",
        ),
        pytest.param("user@@example", [("escape @", "@@")], id="escape_inside_a_word"),
        pytest.param("@: x", [], id="single_colon_is_text"),
        pytest.param("e.g.\\ this", [("space", "\\ ")], id="backslash_space"),
        pytest.param("@ x", [], id="at_space_is_text"),
        pytest.param("a `@brief` b", [('code "@brief"', "`@brief`")], id="code_span"),
        pytest.param(
            "``a ` b``", [('code "a ` b"', "``a ` b``")], id="double_code_span"
        ),
        pytest.param("`a @c b", [("named c", "@c")], id="unclosed_run_is_text"),
        pytest.param("``a` @c", [("named c", "@c")], id="run_lengths_must_match"),
        pytest.param(
            "`` `x`", [('code "x"', "`x`")], id="second_span_after_an_unclosed_run"
        ),
        pytest.param("é @c ü", [("named c", "@c")], id="non_ascii_text"),
    ],
)
def test_what_a_line_holds(line: str, expected: list[tuple[str, str]]) -> None:
    """Each recognition rule, and the inputs that stress it: where a named command may
    start (not inside a word, an e-mail address or after a colon), the maximal name,
    both sigils, every symbol command anywhere, code spans of any run length, and
    unclosed runs as text."""
    assert list(_tokens(line)) == [tuple(pair) for pair in expected]


def test_the_command_table_is_the_configured_vocabulary() -> None:
    """The behaviour table and the five command sets of the configuration (which the
    trace-command check refuses) list the same names: a name added to one is a red test
    until the other knows it."""
    sets = {
        "removed": DOXYGEN_REMOVED_COMMANDS,
        "block": DOXYGEN_BLOCK_COMMANDS,
        "end": DOXYGEN_END_COMMANDS,
        "inline": DOXYGEN_INLINE_COMMANDS,
        "structural": DOXYGEN_STRUCTURAL_COMMANDS,
    }
    removed = {
        CommandKind.NEED_ID,
        CommandKind.GROUP,
        CommandKind.INGROUP,
        CommandKind.NAME,
        CommandKind.FILE,
        CommandKind.COND,
        CommandKind.END_COND,
        CommandKind.LABEL,
        CommandKind.BARE,
    }
    no_traces = Syntax()

    def set_of(name: str) -> str:
        found = command(name, no_traces)
        assert found is not None, name
        if found.kind in removed:
            return "removed"
        return found.kind.value

    for set_name, names in sets.items():
        for name in names:
            if name == "need_id":
                continue
            assert name in DOXYGEN_COMMANDS, f"{name} is no Doxygen command"
            assert set_of(name) == set_name, name
    for name in DOXYGEN_COMMANDS:
        assert (set_of(name) != "other") is is_reserved_command(name), name


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        pytest.param("verifies", CommandKind.TRACE, id="configured_doxygen_name"),
        pytest.param("satisfies", CommandKind.TRACE, id="configured_custom_name"),
        pytest.param("implements", CommandKind.OTHER, id="unconfigured_doxygen_name"),
        pytest.param("frobnicate", None, id="unknown"),
        pytest.param("need_id", CommandKind.NEED_ID, id="need_id"),
    ],
)
def test_what_a_name_is(name: str, expected: CommandKind | None) -> None:
    """A configured trace command is a command even when Doxygen knows no such name,
    and wins over the name's Doxygen meaning."""
    found = command(name, SYNTAX)
    assert (None if found is None else found.kind) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(" A, B", 5, id="line_end"),
        pytest.param(" A @brief T", 3, id="named_command"),
        pytest.param(" A @c x", 3, id="inline_command"),
        pytest.param(" A @{", 3, id="region"),
        pytest.param(" A `@brief` B", 13, id="code_span_skipped"),
        pytest.param(" A @@ B", 7, id="escape_skipped"),
        pytest.param(" a@brief", 8, id="sigil_in_a_word"),
    ],
)
def test_where_an_argument_ends(text: str, expected: int) -> None:
    """Where an argument that runs to the line's end stops: the next named command or
    region token; a code span, an escape or a sigil inside a word does not stop it."""
    assert argument_end(text, 0, SYNTAX) == expected


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        pytest.param("x", "x", id="plain"),
        pytest.param("x.", "x", id="period"),
        pytest.param("x.,;:!?", "x", id="several"),
        pytest.param("x)", "x", id="unbalanced_parenthesis"),
        pytest.param("x).", "x", id="unbalanced_then_period"),
        pytest.param("f(x)", "f(x)", id="balanced"),
        pytest.param("f(x).", "f(x)", id="balanced_then_period"),
        pytest.param("f(x))", "f(x)", id="one_too_many"),
        pytest.param("...", "", id="only_punctuation"),
        pytest.param("a.b", "a.b", id="inner_period_kept"),
    ],
)
def test_what_a_word_loses(word: str, expected: str) -> None:
    """The trailing punctuation an inline command's word loses, and the closing
    parenthesis it loses only while unbalanced."""
    assert trim_word(word) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("@{", True, id="open"),
        pytest.param("  \\}  ", True, id="close_spaced"),
        pytest.param("@{ @}", True, id="both"),
        pytest.param("", True, id="empty"),
        pytest.param("@{ x", False, id="text"),
        pytest.param("@ingroup g", False, id="command"),
        pytest.param("`@{`", False, id="code_span"),
        pytest.param("@{@}", True, id="glued"),
        pytest.param("@", False, id="lone_sigil"),
        pytest.param("@@", False, id="escape"),
    ],
)
def test_a_line_of_regions_only(line: str, expected: bool) -> None:
    """A line of a grouping block holds region tokens and whitespace only."""
    assert only_regions(line) is expected


# --------------------------------------------------------------------------------------
# What a line starts with, and regions


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("- x", (False, 1), id="dash"),
        pytest.param("* x", (False, 1), id="star"),
        pytest.param("+ x", (False, 1), id="plus"),
        pytest.param("-# x", (True, 2), id="hash"),
        pytest.param("12. x", (True, 3), id="digits"),
        pytest.param("   - x", (False, 4), id="indented"),
        pytest.param("-\tx", (False, 1), id="tab"),
        pytest.param("-x", None, id="no_space"),
        pytest.param("-", None, id="alone"),
        pytest.param("12 x", None, id="digits_without_period"),
        pytest.param("1) x", None, id="digits_parenthesis"),
        pytest.param("1.5 x", None, id="decimal"),
        pytest.param("-- x", None, id="double_dash"),
        pytest.param("# x", None, id="hash_alone"),
    ],
)
def test_a_list_item_line(line: str, expected: tuple[bool, int] | None) -> None:
    """The list-item lines: each marker needs a space or a tab after it, the hash form
    is checked before the dash, and digits need their period."""
    assert _list_marker(line) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("```", ("`", 3, ""), id="backticks"),
        pytest.param("~~~~ cpp", ("~", 4, "cpp"), id="tildes"),
        pytest.param("  ```py", ("`", 3, "py"), id="indented"),
        pytest.param("``", None, id="two"),
        pytest.param("```a```", None, id="code_span"),
        pytest.param("~~~ a`b", ("~", 3, "a`b"), id="tilde_info_backtick"),
    ],
)
def test_a_fence(line: str, expected: tuple[str, int, str] | None) -> None:
    """Fences: three or more backticks or tildes; a backtick fence's rest holds no
    backtick (a one-line code span is no fence)."""
    assert _fence_opener(line) == expected


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        pytest.param("cpp", "cpp", id="plain"),
        pytest.param(".py", "py", id="extension"),
        pytest.param("{.cpp}", "cpp", id="braces"),
        pytest.param("cpp title", "cpp", id="two_words"),
        pytest.param("", "", id="empty"),
    ],
)
def test_the_word_of_a_fence(info: str, expected: str) -> None:
    """The word a fence names its language by, read through braces and a period."""
    assert _fence_word(info) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("```", True, id="same"),
        pytest.param("  `````  ", True, id="longer"),
        pytest.param("``", False, id="shorter"),
        pytest.param("~~~", False, id="other_character"),
        pytest.param("``` x", False, id="text_after"),
    ],
)
def test_a_closing_fence(line: str, expected: bool) -> None:
    """A closing fence is the same character, at least as long, alone."""
    assert _closes_fence(line, "`", 3) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(" A rest", 2, id="word"),
        pytest.param(" (A && B) rest", 9, id="parenthesised"),
        pytest.param(" (A && (B || C)) rest", 16, id="nested"),
        pytest.param(" (A rest", 8, id="unclosed"),
        pytest.param("", 0, id="none"),
    ],
)
def test_the_end_of_a_label(text: str, expected: int) -> None:
    """A conditional's label: one word, or a balanced parenthesised label."""
    assert _label_end(text, 0) == expected


# --------------------------------------------------------------------------------------
# Writing


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        pytest.param("c", "c"),
        pytest.param("h", "c"),
        pytest.param("cpp", "cpp"),
        pytest.param("cc", "cpp"),
        pytest.param("cxx", "cpp"),
        pytest.param("hpp", "cpp"),
        pytest.param("hh", "cpp"),
        pytest.param("hxx", "cpp"),
        pytest.param("py", "python"),
        pytest.param("python", "python"),
        pytest.param("cs", "csharp"),
        pytest.param("csharp", "csharp"),
        pytest.param("vhd", "vhdl"),
        pytest.param("vhdl", "vhdl"),
        pytest.param("js", "javascript"),
        pytest.param("javascript", "javascript"),
        pytest.param("ts", "typescript"),
        pytest.param("typescript", "typescript"),
        pytest.param("rs", "rust"),
        pytest.param("rust", "rust"),
        pytest.param("sh", "bash"),
        pytest.param("bash", "bash"),
        pytest.param("json", "json"),
        pytest.param("xml", "xml"),
        pytest.param("yaml", "yaml"),
        pytest.param("yml", "yaml"),
        pytest.param("unparsed", "text"),
        pytest.param("CPP", "text"),
        pytest.param("java", "text"),
    ],
)
def test_a_code_language(word: str, expected: str) -> None:
    """The code-block languages, one case per row: every extension, every language name
    accepted as itself, and anything else (another case included) as text."""
    assert code_language(word) == expected


def test_every_code_language_is_a_lexer() -> None:
    """Every language a code block can name is one Sphinx highlights: a Pygments lexer
    by that name, the scope languages of the Doxygen comment types included."""
    names = {code_language(word) for word in (*_CODE_LANGUAGES, "unknown")}
    names |= {"c", "cpp", "csharp", "python", "vhdl"}
    for name in sorted(names):
        assert get_lexer_by_name(name) is not None, name


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(
            "<summary>Gets the value.</summary>", "Gets the value.", id="summary"
        ),
        pytest.param("<summary>", "", id="alone"),
        pytest.param("  </summary>  ", "", id="spaced_alone"),
        pytest.param('See <see cref="Foo"/> here', "See `Foo` here", id="self_closing"),
        pytest.param('<param name="x">The x.</param>', "@param x The x.", id="param"),
        pytest.param("<c>a</c> <c>b</c> ", "`a` `b`", id="trailing_space_left"),
        pytest.param("<b>bold</b> ", "bold", id="other_tag_removed"),
        pytest.param("a < b", "a < b", id="less_than"),
        pytest.param("a <3 b>", "a <3 b>", id="digit_after"),
        pytest.param("a <b", "a <b", id="unclosed"),
        pytest.param(
            "&lt;T&gt; &amp; &quot;q&quot; &apos;", '<T> & "q" \'', id="entities"
        ),
        pytest.param("&amp;lt;", "&lt;", id="entity_once"),
        pytest.param("&nbsp; &", "&nbsp; &", id="unknown_entity"),
        pytest.param("&lt;b&gt;", "<b>", id="tag_from_entity_kept"),
    ],
)
def test_a_csharp_line(line: str, expected: str) -> None:
    """C# lines have their XML documentation tags written as Doxygen commands (the
    others removed) and decode the five entities, once. A less-than sign that starts no
    tag (a space, a digit, no greater-than sign on the line) is text; a line left
    whitespace-only is blank."""
    assert without_xml(line) == expected


@pytest.mark.parametrize(
    ("leading", "whole", "expected"),
    [
        pytest.param("- x", True, 0, id="dash"),
        pytest.param(".. x", True, 0, id="two_periods"),
        pytest.param(". x", True, None, id="one_period"),
        pytest.param("====", True, 0, id="repeated"),
        pytest.param("====", False, 0, id="repeated_not_whole"),
        pytest.param("~~", True, 0, id="repeated_tildes"),
        pytest.param("~~", False, None, id="repeated_tildes_not_whole"),
        pytest.param("____", True, None, id="repeated_escaped"),
        pytest.param("~^", True, None, id="mixed_punctuation"),
        pytest.param("12. x", True, 2, id="digit_enumerator"),
        pytest.param("a) x", True, 1, id="letter_enumerator"),
        pytest.param("iv. x", True, 2, id="roman_enumerator"),
        pytest.param("1.", False, 1, id="enumerator_at_end"),
        pytest.param("1.5", True, None, id="no_space_after"),
        pytest.param("mid point", True, None, id="word"),
        pytest.param("mid. point", True, 3, id="roman_word"),
        pytest.param("ab. x", True, None, id="two_letters"),
        pytest.param("• x", True, 0, id="bullet"),
    ],
)
def test_a_guarded_line_start(leading: str, whole: bool, expected: int | None) -> None:
    """Where a guard goes: before a block-markup start character, before a line of one
    repeated punctuation character, before an enumerator's period or parenthesis; never
    twice before a character prose escapes already."""
    assert _line_start_escape(leading, whole) == expected


# --------------------------------------------------------------------------------------
# The lines of a block


def test_a_continued_line_comment_is_one_line_per_row() -> None:
    """A C or C++ line comment that ends in a backslash continues on the next row, so its
    logical line holds a line break; each physical row is a line of its own, at its own
    row (column 0, or past a ``///`` or ``//!`` it starts with), so a later row's text
    is read, escaped, as any line is, never written into the body unindented and
    unread (X6)."""
    run = [
        LogicalLine(3, 4, "@code"),
        LogicalLine(4, 4, "#define HANDLER(name) \\\n///     void name(void)"),
        LogicalLine(6, 4, "@endcode"),
        LogicalLine(7, 4, "@note Note text \\\n.. raw:: html"),
    ]
    lines = block_lines(run, RunForm.LINES, False, ())
    assert [(line.row, line.col, line.text) for line in lines] == [
        (3, 4, "@code"),
        (4, 4, "#define HANDLER(name) \\"),
        (5, 4, "    void name(void)"),
        (6, 4, "@endcode"),
        (7, 4, "@note Note text \\"),
        (8, 0, ".. raw:: html"),
    ]
    block = parse(lines, SYNTAX)
    assert block.body == (
        ".. code-block:: cpp\n\n   #define HANDLER(name) \\\n       void name(void)"
        "\n\n.. note::\n\n   Note text \\\\\n   \\.. raw:: html"
    )


def _comment(text: str, row: int, docstring: bool) -> SourceComment:
    node = SimpleNamespace(
        text=text.encode("utf-8"),
        type=CommentCategory.docstring if docstring else "comment",
        start_point=SimpleNamespace(row=row, column=0),
    )
    return SourceComment(node)  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    ("comments", "docstring", "form", "claimed", "expected"),
    [
        pytest.param(
            ["/**\n * @brief X\n *\n * Body.\n */"],
            False,
            None,
            [],
            ["@brief X", "", "Body."],
            id="javadoc",
        ),
        pytest.param(
            ["/**\n * @brief X\n   Body.\n * *ptr\n */"],
            False,
            None,
            [],
            ["@brief X", "   Body.", "*ptr"],
            id="mixed_leaders",
        ),
        pytest.param(
            ["/**\n * a\n b\n *c\n */"],
            False,
            None,
            [],
            ["a", " b", "c"],
            id="mixed_star_without_space",
        ),
        pytest.param(
            ["/**\n *ptr is\n not\n */"],
            False,
            None,
            [],
            [" *ptr is", " not"],
            id="unmixed_star_kept",
        ),
        pytest.param(
            ["/**< The count. */"], False, None, [], ["The count."], id="member_block"
        ),
        pytest.param(
            ["///< The count."],
            False,
            RunForm.LINES,
            [],
            ["The count."],
            id="member_line",
        ),
        pytest.param(
            ["///<The count."],
            False,
            RunForm.LINES,
            [],
            ["The count."],
            id="member_no_space",
        ),
        pytest.param(
            ["/// a", "///< b"],
            False,
            RunForm.LINES,
            [],
            ["a", "< b"],
            id="member_only_first",
        ),
        pytest.param(
            ["/// <summary>", "/// Text.", "/// </summary>"],
            False,
            RunForm.LINES,
            [],
            ["<summary>", "Text.", "</summary>"],
            id="csharp_tag_kept",
        ),
        pytest.param(
            ["--!< The port."],
            False,
            RunForm.LINES,
            [],
            ["The port."],
            id="member_vhdl",
        ),
        pytest.param(
            ['"""! Brief.\n\nBody.\n"""'],
            True,
            RunForm.DOCSTRING,
            [],
            ["Brief.", "", "Body.", ""],
            id="docstring",
        ),
        pytest.param(
            ['"""!\nBrief.\n"""'],
            True,
            RunForm.DOCSTRING,
            [],
            ["", "Brief.", ""],
            id="docstring_bang_alone",
        ),
        pytest.param(
            ["## Brief.", "# Body."],
            False,
            RunForm.HASH_HASH,
            [],
            ["Brief.", "Body."],
            id="hash_hash",
        ),
        pytest.param(
            ["/// a  \t", "/// b\r"],
            False,
            RunForm.LINES,
            [],
            ["a", "b"],
            id="trailing_whitespace",
        ),
        pytest.param(
            ["/// a", "/// @need x", "/// b"],
            False,
            RunForm.LINES,
            [1],
            ["a", "b"],
            id="claimed",
        ),
        pytest.param(
            ["/// a\x0bb\x0cc\x1cd\x1de\x1ef\x85g\u2028h\u2029i\x1fj\u00a0k"],
            False,
            RunForm.LINES,
            [],
            ["a b c d e f g h i\x1fj\u00a0k"],
            id="line_break_characters",
        ),
        pytest.param(
            ['"""!\x0cBrief.\n"""'],
            True,
            RunForm.DOCSTRING,
            [],
            ["Brief.", ""],
            id="line_break_character_after_the_bang",
        ),
    ],
)
def test_the_lines_of_a_block(
    comments: list[str],
    docstring: bool,
    form: RunForm | None,
    claimed: list[int],
    expected: list[str],
) -> None:
    """Each rule of a block's lines, on the comment forms it is for: the leaders of a
    mixed block, the member marker (block and line forms), a docstring's bang, a hash
    run's second hash, trailing whitespace (a CRLF file's carriage return among it),
    claimed rows, the characters docutils would break a line at (each a space, first,
    so a form feed after a docstring's bang is its one following space; U+001F and
    other whitespace stay); and a block whose leaders were stripped already is left
    alone."""
    member = bool(comments) and is_member_comment(comments[0])
    (run,) = form_runs(
        [_comment(text, row, docstring) for row, text in enumerate(comments)]
    )
    if form is None:
        mixed = run.leaderless_block and run.mixed_leaders
        form = RunForm.MIXED_BLOCK if mixed else RunForm.BLOCK
    lines = block_lines(run.lines, form, member, set(claimed))
    assert [line.text for line in lines] == expected


def test_a_line_keeps_its_position() -> None:
    """A line keeps its row, and its column moves past what it lost, so a trace's or a
    warning's position stays the source's."""
    (line,) = block_lines([LogicalLine(4, 3, "< x")], RunForm.LINES, True, ())
    assert (line.row, line.col, line.text) == (4, 5, "x")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("///< x", True, id="triple_slash"),
        pytest.param("//!< x", True, id="bang"),
        pytest.param("/**< x */", True, id="javadoc"),
        pytest.param("/*!< x */", True, id="qt"),
        pytest.param("  --!< x", True, id="vhdl"),
        pytest.param("/// <summary>", False, id="spaced"),
        pytest.param("// < x", False, id="plain"),
        pytest.param("/** < x */", False, id="block_spaced"),
    ],
)
def test_a_member_comment(text: str, expected: bool) -> None:
    """The member markers: the delimiter directly followed by a less-than sign, in every
    form that has one; a space between, or a plain comment, is none."""
    assert is_member_comment(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("@{", True, id="open"),
        pytest.param(" \\{ ", True, id="open_backslash"),
        pytest.param("@}", False, id="close"),
        pytest.param("\\}", False, id="close_backslash"),
        pytest.param("@{ x", None, id="with_text"),
        pytest.param("@{@}", None, id="two"),
        pytest.param("", None, id="empty"),
    ],
)
def test_a_region_marker(text: str, expected: bool | None) -> None:
    """The four region markers, alone in a plain comment's text (whitespace around them
    allowed), and the near misses that are not."""
    assert region_marker(text) is expected


# --------------------------------------------------------------------------------------
# The declaration


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "uint32_t bms_contactor_open(uint32_t now_ms);",
            "uint32_t bms_contactor_open(uint32_t now_ms);",
            id="prototype",
        ),
        pytest.param(
            "uint32_t bms_contactor_open(uint32_t now_ms)\n",
            "uint32_t bms_contactor_open(uint32_t now_ms)",
            id="definition_head",
        ),
        pytest.param(
            "int\nf(int a,\n\t  int b)", "int f(int a, int b)", id="multi_line"
        ),
        pytest.param("int\r\nf()", "int f()", id="crlf"),
        pytest.param("int\u000b\ff()", "int f()", id="vertical_tab_and_form_feed"),
        pytest.param(
            "void f(int a /* x\u2028y */,\x1dint b)",
            "void f(int a /* x y */, int b)",
            id="line_break_characters",
        ),
        pytest.param(
            "int\x85 \u2029\x1c\x1ef()", "int f()", id="line_break_characters_collapse"
        ),
        pytest.param(
            "\u2028int f()\x85", "int f()", id="line_break_characters_at_the_ends"
        ),
        pytest.param("int\x1ff()", "int\x1ff()", id="unit_separator_kept"),
        pytest.param("int\u00a0f()", "int\u00a0f()", id="non_ascii_space_kept"),
        pytest.param(
            "def f(x: int) -> int:", "def f(x: int) -> int", id="python_colon"
        ),
        pytest.param(
            "class Foo : public Bar {", "class Foo : public Bar", id="trailing_brace"
        ),
        pytest.param("a ::", "a :", id="one_trailing_mark_only"),
        pytest.param(
            "template <typename T>\nT max(T a, T b)",
            "template <typename T> T max(T a, T b)",
            id="template",
        ),
        pytest.param("", None, id="empty"),
        pytest.param(" \n\t", None, id="whitespace"),
        pytest.param(" { ", None, id="only_a_brace"),
    ],
)
def test_the_declaration(text: str, expected: str | None) -> None:
    """Each step of the declaration rule: the line-break characters that are not ASCII
    whitespace become spaces first (U+001F, which breaks no line, stays); whitespace runs
    (every ASCII whitespace character, the vertical tab included, but not a non-ASCII
    space) become one space, the ends are trimmed, one trailing brace or colon goes
    (Python's function head, a class head cut before its body), and an empty or
    over-long result is none."""
    assert declaration_text(text) == expected


@pytest.mark.parametrize("character", list("\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"))
def test_a_declaration_is_one_line(character: str) -> None:
    """No character ``str.splitlines`` breaks a line at survives into a declaration, so
    the code block the need shows it in holds one line: docutils would end the block at
    such a character, with ``Explicit markup ends without a blank line``."""
    declaration = declaration_text(f"void f(int a,{character}int b)")
    assert declaration is not None
    assert declaration.splitlines() == ["void f(int a, int b)"]


@pytest.mark.parametrize(
    ("length", "kept"),
    [
        pytest.param(500, True, id="at_the_limit"),
        pytest.param(501, False, id="over_the_limit"),
    ],
)
def test_the_declaration_length_limit(length: int, kept: bool) -> None:
    """The length limit counts characters, not bytes: 500 of them is a declaration, 501
    is none."""
    assert MAX_DECLARATION_CHARS == 500
    assert (declaration_text("é" * length) is not None) is kept


@pytest.mark.parametrize(
    ("text", "comments", "expected"),
    [
        pytest.param(
            "int configure(int mode, // operating mode\n              int flags); ",
            ["// operating mode"],
            "int configure(int mode, int flags);",
            id="line_comments",
        ),
        pytest.param(
            "int f(int a /* x */)",
            ["/* x */"],
            "int f(int a)",
            id="block_comment_before_paren",
        ),
        pytest.param("int/*c*/a(void)", ["/*c*/"], "int a(void)", id="between_words"),
        pytest.param(
            "void f(int a, /* first */ int b /* second */);",
            ["/* first */", "/* second */"],
            "void f(int a, int b);",
            id="two",
        ),
        pytest.param("void f(void);", [], "void f(void);", id="none"),
    ],
)
def test_comments_leave_the_declaration(
    text: str, comments: list[str], expected: str | None
) -> None:
    """A comment inside a declaration leaves with the whitespace before it, before the
    whitespace is collapsed, so a parameter's ``// mode`` comment no longer reads as if
    it commented out the rest; two words a comment alone parted keep a space between
    them (X5)."""
    spans = []
    for comment in comments:
        start = text.index(comment)
        spans.append((start, start + len(comment)))
    assert declaration_text(without_comments(text, spans)) == expected


# --------------------------------------------------------------------------------------
# Sections


def _sections(
    lines: Sequence[str], language: CommentType = CommentType.cpp
) -> list[tuple[str, list[tuple[int, int, str]]]]:
    """The sections of a block of ``lines`` (rows from 0, at column 3), each as its class
    and its lines' rows, columns and texts."""
    logical = [LogicalLine(row, 3, text) for row, text in enumerate(lines)]
    syntax = Syntax(trace_commands=TRACE_COMMANDS, language=language)
    return [
        (
            section.parsed.block_class.value,
            [(line.row, line.col, line.text) for line in section.lines],
        )
        for section in parse_sections(logical, syntax)
    ]


@pytest.mark.parametrize(
    ("lines", "language", "expected"),
    [
        pytest.param(
            ["@file", "Common code", "", "@defgroup ip IP", "@ingroup api"],
            CommentType.cpp,
            [
                ("file", [(0, 3, "@file"), (1, 3, "Common code"), (2, 3, "")]),
                ("group", [(3, 3, "@defgroup ip IP"), (4, 3, "@ingroup api")]),
            ],
            id="file_then_group",
        ),
        pytest.param(
            ["The entry points. @file", "More. @defgroup drv Drivers"],
            CommentType.cpp,
            [
                ("file", [(0, 3, "The entry points. @file"), (1, 3, "More.")]),
                ("group", [(1, 9, "@defgroup drv Drivers")]),
            ],
            id="text_before_stays_with_the_section_before",
        ),
        pytest.param(
            ["@file a.h @defgroup g G @weakgroup w W"],
            CommentType.cpp,
            [
                ("file", [(0, 3, "@file a.h")]),
                ("group", [(0, 13, "@defgroup g G")]),
                ("group", [(0, 27, "@weakgroup w W")]),
            ],
            id="three_on_one_line",
        ),
        pytest.param(
            ["@file aaaaaaaaaaaaaaaaaaaaaaaa @defgroup g @weakgroup w"],
            CommentType.cpp,
            [
                ("file", [(0, 3, "@file aaaaaaaaaaaaaaaaaaaaaaaa")]),
                ("group", [(0, 34, "@defgroup g")]),
                ("group", [(0, 46, "@weakgroup w")]),
            ],
            id="a_long_part_before_the_second_split",
        ),
        pytest.param(
            ["@defgroup g G", "   @file"],
            CommentType.cpp,
            [("group", [(0, 3, "@defgroup g G")]), ("file", [(1, 6, "@file")])],
            id="a_blank_part_is_no_line",
        ),
        pytest.param(
            [
                "@defgroup api The API",
                "Write `@file` first:",
                "@code",
                "@defgroup x",
                "@endcode",
            ],
            CommentType.cpp,
            [
                (
                    "group",
                    [
                        (0, 3, "@defgroup api The API"),
                        (1, 3, "Write `@file` first:"),
                        (2, 3, "@code"),
                        (3, 3, "@defgroup x"),
                        (4, 3, "@endcode"),
                    ],
                )
            ],
            id="no_section_in_code",
        ),
        pytest.param(
            ["@defgroup g G", "@class C"],
            CommentType.cpp,
            [
                ("group", [(0, 3, "@defgroup g G")]),
                ("structural", [(1, 3, "@class C")]),
            ],
            id="a_structural_command_is_a_section_command",
        ),
        pytest.param(
            ["@brief One.", "@copydoc f()"],
            CommentType.cpp,
            [("candidate", [(0, 3, "@brief One."), (1, 3, "@copydoc f()")])],
            id="a_copy_command_is_none",
        ),
        pytest.param(
            ["@file", "<para>Text</para> @defgroup g G"],
            CommentType.cs,
            [
                ("file", [(0, 3, "@file")]),
                ("group", [(1, 3, "<para>Text</para> @defgroup g G")]),
            ],
            id="a_line_the_csharp_step_changed_moves_whole",
        ),
        pytest.param(
            ["@package p", "@defgroup g G"],
            CommentType.cpp,
            [("group", [(0, 3, "@package p"), (1, 3, "@defgroup g G")])],
            id="package_outside_python_is_none",
        ),
    ],
)
def test_a_block_split_at_its_section_commands(
    lines: list[str],
    language: CommentType,
    expected: list[tuple[str, list[tuple[int, int, str]]]],
) -> None:
    """A block holding two or more section commands (a group command, ``file``, Python's
    ``package``, a structural command, each where a command is recognised) is one block
    per section (X1): split before each but the first, at the command's offset in the
    line as read, whatever an earlier split on the line took; the part of the line
    before it, trailing whitespace dropped, stays with the section before unless blank,
    and the new section's column moves past what it lost. Text before the first belongs
    to the first; a command in code or a code span splits nothing, nor does a copy
    command; a C# line the XML step changed goes to the new section whole."""
    assert _sections(lines, language) == expected


# --------------------------------------------------------------------------------------
# Round two: unclosed lists, copy commands, near-miss commands, nested lists, C# XML


@pytest.mark.parametrize(
    ("lines", "expected_traces", "expected_issues", "expected_body"),
    [
        pytest.param(
            ["@satisfies [A,", "", "Body."],
            [("satisfies", ["A"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            "Body.",
            id="blank_line",
        ),
        pytest.param(
            ["@satisfies [A,", "@param x The x."],
            [("satisfies", ["A"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            ".. rubric:: Parameters\n\n- ``x``: The x.",
            id="command_line",
        ),
        pytest.param(
            ["@satisfies [A,", "  @verifies B"],
            [("satisfies", ["A"], 0), ("verifies", ["B"], 1)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            "",
            id="indented_trace_command_line",
        ),
        pytest.param(
            ["@satisfies [A,", "@{"],
            [("satisfies", ["A"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            "",
            id="region_token_line",
        ),
        pytest.param(
            ["@satisfies [A,", "B"],
            [("satisfies", ["A", "B"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            "",
            id="end_of_the_comment",
        ),
        pytest.param(
            ["@satisfies [", ""],
            [],
            [
                ("doxygen_unclosed_list", 0, UNCLOSED),
                ("doxygen_empty_trace", 0, "'@satisfies' names no need ID"),
            ],
            "",
            id="unclosed_and_empty",
        ),
        pytest.param(
            ["@satisfies [A,", "  B] and more."],
            [("satisfies", ["A", "B"], 0)],
            [],
            "and more.",
            id="closed_no_warning",
        ),
        pytest.param(
            ["@satisfies [A,", "B @brief C]"],
            [("satisfies", ["A", "B"], 0)],
            [("doxygen_unclosed_list", 0, UNCLOSED)],
            "C]",
            id="w10_command_inside_a_continuation_line",
        ),
        pytest.param(
            ["@satisfies [A, @verifies B"],
            [("satisfies", ["A"], 0), ("verifies", ["B"], 0)],
            [],
            "",
            id="no_continuation_no_warning",
        ),
        pytest.param(
            ["@satisfies [A,", "`@brief` B]"],
            [("satisfies", ["A", "`@brief`", "B"], 0)],
            [],
            "",
            id="code_span_starts_no_command",
        ),
    ],
)
def test_an_unclosed_list_ends_at_a_blank_line_or_a_command(
    lines: list[str],
    expected_traces: list[tuple[str, list[str], int]],
    expected_issues: list[tuple[str, int, str]],
    expected_body: str,
) -> None:
    """A list left open with ``[`` continues on the following lines only up to its
    ``]``, a blank line, or a line whose first text is a named command or a region token
    (decision Y2; review T-5, where a missing ``]`` swallowed the rest of the comment as
    IDs); the line that ends it is read as any other, and a list that ends other than
    at its ``]`` warns ``doxygen_unclosed_list`` at the command's row. A word that
    starts with ``@`` or ``\\`` inside a continuation line ends it as well (W10), and a
    list that never continued does not warn."""
    block = read(["@brief T", "", *lines])
    assert traces(block) == [
        (command, list(ids), row + 2) for command, ids, row in expected_traces
    ]
    assert issues(block) == [
        (code, row + 2, message) for code, row, message in expected_issues
    ]
    assert block.body == expected_body


@pytest.mark.parametrize(
    ("lines", "expected_title", "expected_body"),
    [
        pytest.param(
            ["@brief Stop at once, from any context. @copydoc motor_stop()"],
            ("Stop at once, from any context", "brief"),
            ".. seealso::\n\n   ``motor_stop()``",
            id="ends_the_brief",
        ),
        pytest.param(
            ["@copybrief foo", "More text."],
            None,
            ".. seealso::\n\n   ``foo``\n\nMore text.",
            id="first_element_gives_no_sentence",
        ),
        pytest.param(
            ["@brief T", "", "Text \\copydetails ns::Foo::bar(int). Rest"],
            ("T", "brief"),
            "Text\n\n.. seealso::\n\n   ``ns::Foo::bar(int)``\n\nRest",
            id="mid_line_trimmed_word",
        ),
        pytest.param(["@brief T", "@copydoc"], ("T", "brief"), "", id="no_word"),
    ],
)
def test_a_copy_command_is_a_see_also(
    lines: list[str], expected_title: tuple[str, str] | None, expected_body: str
) -> None:
    """``copydoc``, ``copybrief`` and ``copydetails`` never reach the title (trial B4,
    where ``@copydoc`` leaked into a brief): each is a block command that ends the
    element and writes a see-also of the next word (trimmed as an inline command's
    word); the text after it on its line starts a new paragraph, and nothing is copied.
    Without a word it writes nothing."""
    block = read(lines)
    found = block.title
    assert (None if found is None else (found.text, found.rule.value)) == (
        expected_title
    )
    assert block.body == expected_body


def test_the_copy_commands_are_reserved() -> None:
    """Read for their own meaning now, the copy commands cannot be trace commands."""
    assert all(
        is_reserved_command(name) for name in ("copydoc", "copybrief", "copydetails")
    )


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(
            ["@satisfy REQ_A"], [(0, "@satisfy", "satisfies")], id="trial_m2_prefix"
        ),
        pytest.param(
            ["@satisfie REQ_A"], [(0, "@satisfie", "satisfies")], id="one_edit"
        ),
        pytest.param(
            ["\\Satisfies X"], [(0, "\\Satisfies", "satisfies")], id="case_backslash"
        ),
        pytest.param(["@verify X"], [(0, "@verify", "verifies")], id="other_command"),
        pytest.param(
            ["@param x The x. @satisfy REQ_A"],
            [(0, "@satisfy", "satisfies")],
            id="in_an_item_text",
        ),
        pytest.param(
            ["@satisfaction"], [(0, "@satisfaction", "satisfies")], id="shared_prefix"
        ),
        pytest.param(["@sat X"], [], id="too_short"),
        pytest.param(["@frobnicate X"], [], id="unrelated"),
        pytest.param(["user@satisfy.com"], [], id="inside_a_word"),
        pytest.param(["`@satisfy X`"], [], id="code_span"),
        pytest.param(["@code", "@satisfy", "@endcode"], [], id="code_block"),
        pytest.param(
            ["@satisfies [A,", "@satisfy B]"],
            [(1, "@satisfy", "satisfies")],
            id="w10_ends_a_list_continuation",
        ),
        pytest.param(
            ["@satisfies @satisfy"],
            [(0, "@satisfy", "satisfies")],
            id="w10_trace_argument",
        ),
        pytest.param(["@satisfies{@satisfy}"], [], id="alias_argument"),
    ],
)
def test_an_unknown_command_resembling_a_trace_command_is_warned(
    lines: list[str], expected: list[tuple[int, str, str]]
) -> None:
    """A misspelt trace command is text, as any unknown name is, but no longer silent
    (decision Y5; trial B5, ``@satisfy`` swallowed into a parameter's text): an unknown
    command of at least four characters in prose that is at most two edits from a
    trace command, or shares its first five characters, warns
    ``doxygen_unknown_command`` at its row, naming the command with the same sigil.
    Code spans, code blocks and an alias's braces are no prose; an unbracketed or
    bracketed ID list ends before such a word (W10), so it is warned there too. Only
    that code is compared: a list it ends may warn of its own."""
    block = read(["@brief T", "", *lines])
    assert [
        issue for issue in issues(block) if issue[0] == "doxygen_unknown_command"
    ] == [
        (
            "doxygen_unknown_command",
            row + 2,
            Messages.unknown_command(written, trace),
        )
        for row, written, trace in expected
    ]


@pytest.mark.parametrize(
    ("a", "b", "distance"),
    [
        pytest.param("", "", 0, id="empty"),
        pytest.param("abc", "", 3, id="to_empty"),
        pytest.param("satisfy", "satisfies", 3, id="satisfy"),
        pytest.param("satisfie", "satisfies", 1, id="insertion"),
        pytest.param("satisfeis", "satisfies", 1, id="u6_a_transposition_is_one"),
        pytest.param("verifies", "verified", 1, id="substitution"),
        pytest.param("ca", "abc", 3, id="u6_no_substring_edited_twice"),
        pytest.param("pyhton", "python", 1, id="u6_a_swap_in_a_word"),
        pytest.param("éa", "aé", 1, id="u6_by_characters"),
    ],
)
def test_the_edit_distance(a: str, b: str, distance: int) -> None:
    """U6: the optimal string alignment distance of ubCode's
    ``ubc_common::levenshtein_distance``,
    both ways, by characters: a transposition of two adjacent characters is one edit,
    and no substring is edited twice."""
    assert edit_distance(a, b) == distance
    assert edit_distance(b, a) == distance


def test_of_two_resembled_commands_the_nearest_wins() -> None:
    """With several trace commands in reach, the one the fewest edits away is named;
    on a tie, the first configured."""
    syntax = Syntax(
        trace_commands=(
            DoxygenTraceCommand("implements", "implements"),
            DoxygenTraceCommand("implement", "implements"),
        )
    )
    assert resembled_trace("implemen", syntax) == "implement"
    assert resembled_trace("implementz", syntax) == "implements"


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(
            [
                "@param layer header size",
                "@param type how the pbuf",
                "should be allocated as follows:",
                "",
                "- PBUF_RAM: buffer memory for pbuf is allocated as one large",
                "            chunk.",
                "- PBUF_ROM: no buffer memory is allocated",
                "",
                "@return the allocated pbuf.",
            ],
            ".. rubric:: Parameters\n\n- ``layer``: header size\n- ``type``: how the "
            "pbuf\n  should be allocated as follows:\n\n  - PBUF\\_RAM: buffer memory for "
            "pbuf is allocated as one large\n    chunk.\n  - PBUF\\_ROM: no buffer memory "
            "is allocated\n\n.. rubric:: Returns\n\nthe allocated pbuf.",
            id="lwip_pbuf_alloc",
        ),
        pytest.param(
            ["@param a The a:", "- x", "- y", "@param b The b."],
            ".. rubric:: Parameters\n\n- ``a``: The a:\n\n  - x\n  - y\n\n- ``b``: The b.",
            id="next_item_after_a_blank_line",
        ),
        pytest.param(
            ["@retval 0 Done, one of:", "-# all sent", "-# none sent", "- or both"],
            ".. rubric:: Return values\n\n- ``0``: Done, one of:\n\n  #. all sent\n"
            "  #. none sent\n\n  - or both",
            id="two_kinds_of_list",
        ),
        pytest.param(
            ["@throws E", "@li when x"],
            ".. rubric:: Exceptions\n\n- ``E``\n\n  - when x",
            id="item_without_text",
        ),
        pytest.param(
            ["@param a The a.", "", "Prose.", "- x"],
            ".. rubric:: Parameters\n\n- ``a``: The a.\n\nProse.\n\n- x",
            id="not_after_prose",
        ),
        pytest.param(
            ["@note Note:", "- x"],
            ".. note::\n\n   Note:\n\n- x",
            id="not_after_a_directive",
        ),
    ],
)
def test_a_list_after_an_item_stays_in_it(lines: list[str], expected: str) -> None:
    """A run of list items that directly follows a parameter, template parameter,
    return value or exception item (blank lines between them do not count) is that
    item's list, written one level deeper inside it (decision Y14; trial, lwIP's
    ``pbuf_alloc``, whose list read as more parameters); the next item of the rubric
    follows after a blank line. A list after any other element is a list of its own."""
    assert body(lines) == expected


@pytest.mark.parametrize(
    ("lines", "expected_title", "expected_body"),
    [
        pytest.param(
            [
                "<summary>",
                "Creates a gateway on the given channel.",
                "</summary>",
                '<param name="channel">CAN channel index, 0 or 1.</param>',
                '<exception cref="ArgumentOutOfRangeException">If <paramref '
                'name="channel"/> is not 0 or 1.</exception>',
            ],
            "Creates a gateway on the given channel",
            ".. rubric:: Parameters\n\n- ``channel``: CAN channel index, 0 or 1.\n\n"
            ".. rubric:: Exceptions\n\n- ``ArgumentOutOfRangeException``: If "
            "``channel`` is not 0 or 1.",
            id="trial_constructor",
        ),
        pytest.param(
            [
                "<summary>Sends one frame.</summary>",
                '<typeparam name="T">The payload.</typeparam>',
                "<returns><c>true</c> if the frame was queued.</returns>",
            ],
            "Sends one frame",
            ".. rubric:: Template parameters\n\n- ``T``: The payload.\n\n"
            ".. rubric:: Returns\n\n``true`` if the frame was queued.",
            id="typeparam_returns_c",
        ),
        pytest.param(
            [
                "<summary>Forwards frames.</summary>",
                "<remarks>",
                'The gateway buffers at most <see cref="MaxQueue"/> frames;',
                '<see langword="null"/> is refused.',
                "</remarks>",
            ],
            "Forwards frames",
            "The gateway buffers at most ``MaxQueue`` frames;\n``null`` is refused.",
            id="remarks_see_langword",
        ),
        pytest.param(
            [
                "<summary>Flushes.</summary>",
                "<example>",
                "Call it last:",
                "<code>",
                "gateway.Flush();",
                "</code>",
                "</example>",
                "<seealso cref='Send'/>",
            ],
            "Flushes",
            "Call it last:\n\n.. code-block:: cpp\n\n   gateway.Flush();\n\n``Send``",
            id="example_code_seealso",
        ),
        pytest.param(
            [
                '<summary>Gets <typeparamref name="T"/>, <para>not</para> more.'
                "</summary>"
            ],
            "Gets T, not more",
            "",
            id="typeparamref_and_other_tags",
        ),
        pytest.param(
            ['<param name="a b">Two words.</param>', "<see/>"],
            ("Two words"),
            "",
            id="no_word_no_reference",
        ),
    ],
)
def test_csharp_xml_documentation(
    lines: list[str], expected_title: str | None, expected_body: str
) -> None:
    """C# XML documentation reads as the Doxygen commands that mean the same (decision
    Y10; trial B7, where ``<see cref>`` and ``<paramref>`` left holes in sentences and
    ``<param>`` lost its structure): parameters, template parameters, returns and
    exceptions are items, remarks and examples paragraphs, ``<code>`` a code block,
    ``<c>`` and the references inline literals; the summary stays the paragraph whose
    first sentence is the title. A parameter name of two words, or a reference with no
    value, gives none."""
    block = read_in(lines, CommentType.cs)
    assert (None if block.title is None else block.title.text) == expected_title
    assert block.body == expected_body


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(" *\tBody", "Body", id="star_tab"),
        pytest.param(" * Body", "Body", id="star_space"),
        pytest.param(" *", "", id="star_alone"),
        pytest.param(" *\t\tint x;", "\tint x;", id="one_tab_only"),
    ],
)
def test_a_mixed_block_s_leader_takes_a_space_or_a_tab(
    line: str, expected: str
) -> None:
    """In a block comment whose leaders are mixed, a ``*`` leader loses one following
    space or tab (decision Y1; review T-3, where ``*`` and a tab stayed in the body and
    turned it into a bullet list)."""
    lines = block_lines([LogicalLine(0, 0, line)], RunForm.MIXED_BLOCK, False, ())
    assert [line.text for line in lines] == [expected]


# --------------------------------------------------------------------------------------
# A documented parent's members (package Z)


@pytest.mark.parametrize(
    ("title", "members", "expected"),
    [
        pytest.param(
            "Members",
            [
                MemberItem("uint16_t max_rpm", "Maximum speed in rpm", ""),
                MemberItem(
                    "uint8_t poles", "Number of pole pairs", "Read from the plate."
                ),
                MemberItem("unsigned flag : 1", None, ""),
            ],
            ".. rubric:: Members\n\n"
            "- ``uint16_t max_rpm``: Maximum speed in rpm\n"
            "- ``uint8_t poles``: Number of pole pairs\n\n"
            "  Read from the plate.\n\n"
            "- ``unsigned flag : 1``",
            id="items_and_a_body",
        ),
        pytest.param(
            "Enumerators",
            [MemberItem("A", "First *one*", ".. note::\n\n   Careful.\n\nMore.")],
            ".. rubric:: Enumerators\n\n- ``A``: First \\*one\\*\n\n"
            "  .. note::\n\n     Careful.\n\n  More.",
            id="a_body_indented_whole",
        ),
        pytest.param(
            "Members",
            [MemberItem("char q = '`'", "- odd", "")],
            ".. rubric:: Members\n\n- char q = '\\`': \\- odd",
            id="a_head_that_cannot_be_a_literal",
        ),
    ],
)
def test_members_rubric(title: str, members: list[MemberItem], expected: str) -> None:
    """A documented parent's members under one rubric: ``- ``, the head as an inline
    literal (as prose when it holds a backtick), ``: `` and the title written as one
    prose line (escaped and guarded), then a blank line and the body indented two spaces;
    no blank line between items but after a body."""
    assert members_rubric(title, members) == expected


# --------------------------------------------------------------------------------------
# The bodies, proven against docutils


class _SeeAlso(BaseAdmonition):
    """A stand-in for Sphinx's ``seealso``, which docutils lacks."""

    node_class = nodes.note


@pytest.fixture(name="parse_rst")
def _parse_rst() -> Iterator[ParseRst]:
    """Parse reStructuredText with docutils, ``seealso`` registered: the document and
    every system message its parse raised, of any level."""
    with docutils_namespace():
        directives.register_directive("seealso", _SeeAlso)

        def parse_rst(rst: str) -> tuple[nodes.document, list[nodes.system_message]]:
            settings = get_default_settings(Parser)
            settings.report_level = 5
            settings.halt_level = 5
            document = new_document("<body>", settings)
            messages: list[nodes.system_message] = []
            document.reporter.attach_observer(messages.append)
            Parser().parse(rst, document)
            return document, messages

        yield parse_rst


def _pinned_bodies() -> list[object]:
    """Every body the tables of this module pin, by its case."""
    bodies: list[object] = []
    for test, position in [
        (test_conversion, 1),
        (test_layout, 1),
        (test_inline, 1),
        (test_inline_spacing, 1),
        (test_escaping, 1),
        (test_escaping_everywhere, 1),
        (test_what_the_title_leaves, 1),
        (test_a_trace_leaves_the_body, 1),
        (test_a_reference_marker_leaves_the_body, 2),
        (test_an_unterminated_region, 1),
        (test_csharp, 3),
        (test_an_unclosed_list_ends_at_a_blank_line_or_a_command, 3),
        (test_a_copy_command_is_a_see_also, 2),
        (test_a_list_after_an_item_stays_in_it, 1),
        (test_csharp_xml_documentation, 2),
        (test_members_rubric, 2),
    ]:
        (mark,) = test.pytestmark  # ty: ignore[unresolved-attribute]
        bodies.extend(
            pytest.param(case.values[position], id=f"{test.__name__}-{case.id}")
            for case in mark.args[1]
        )
    return bodies


@pytest.mark.parametrize("rst", _pinned_bodies())
def test_every_pinned_body_is_clean_rst(parse_rst: ParseRst, rst: str) -> None:
    """Every body the tables pin parses with docutils without a single system message:
    the converter's markup is well-formed wherever it stands, beside any prose."""
    _, messages = parse_rst(rst)
    assert messages == [], rst


@pytest.mark.parametrize(
    ("prose", "expected"),
    [
        pytest.param("*ptr = *other;", None, id="pointer"),
        pytest.param("**not strong**", None, id="strong"),
        pytest.param(
            "buffer_size_ and _private and __dunder__", None, id="underscores"
        ),
        pytest.param("see target_ and anon__ and phrase`_", None, id="reference"),
        pytest.param("cite [1]_ and [#]_ and [CIT2002]_", None, id="footnote"),
        pytest.param("|x| and |y|_", None, id="substitution"),
        pytest.param("a ` b and :role:` c", None, id="lone_backtick"),
        pytest.param("C:\\path\\to end\\", None, id="backslashes"),
        pytest.param("a \\\\ b @@ c\\ d", "a \\ b @ c d", id="doxygen_escapes"),
        pytest.param("_`target", None, id="inline_target"),
        pytest.param("- not a list", None, id="bullet"),
        pytest.param("* not a list", None, id="star_bullet"),
        pytest.param("+ not a list", None, id="plus_bullet"),
        pytest.param("• not a list", None, id="unicode_bullet"),
        pytest.param("1. not a list", None, id="enumerated"),
        pytest.param("a) not a list", None, id="letter_enumerated"),
        pytest.param("iv. not a list", None, id="roman_enumerated"),
        pytest.param("#. not a list", None, id="auto_enumerated"),
        pytest.param("(i) not a list", None, id="parenthesised_enumerated"),
        pytest.param("-v  not an option", None, id="option"),
        pytest.param("--verbose  not an option", None, id="long_option"),
        pytest.param("/V  not an option", None, id="dos_option"),
        pytest.param(":field: not a field", None, id="field"),
        pytest.param(".. not a comment", None, id="comment"),
        pytest.param(".. note:: not a directive", None, id="directive"),
        pytest.param("__ anonymous", None, id="anonymous_target"),
        pytest.param(">>> not_doctest()", None, id="doctest"),
        pytest.param("| not a line block", None, id="line_block"),
        pytest.param("+---+---+", None, id="grid_table"),
        pytest.param("=== ===", None, id="simple_table"),
        pytest.param("==========", None, id="transition"),
        pytest.param("Example::", None, id="literal_marker"),
        pytest.param("::", None, id="lone_literal_marker"),
        pytest.param("<b>x</b> &amp; &lt;", None, id="html_and_entities"),
        pytest.param("\"quoted\" and 'single'", None, id="smart_quotes"),
        pytest.param("Größe — 参 ✓", None, id="non_ascii"),
    ],
)
def test_prose_reads_back_as_text(
    parse_rst: ParseRst, prose: str, expected: str | None
) -> None:
    """A paragraph of Doxygen prose that would be markup or block markup in
    reStructuredText reads back as one paragraph holding exactly the text Doxygen reads
    (``expected``, the source when ``None``): one text node, no emphasis, literal,
    reference, substitution, target, list, table, section, field, option, comment,
    doctest or literal block. Each case is the first line of a details paragraph, where
    a line's start matters most."""
    rst = body([f"@details {prose}"])
    document, messages = parse_rst(rst)
    assert messages == [], rst
    assert [type(child) for child in document.children] == [nodes.paragraph], rst
    (paragraph,) = document.children
    assert [type(child) for child in paragraph.children] == [nodes.Text], rst
    assert paragraph.astext() == (prose if expected is None else expected)


def test_a_uri_is_linked(parse_rst: ParseRst) -> None:
    """A standalone URI or e-mail address in prose becomes a link, as the parser
    recognises it in any text: the one construct escaping leaves to the reader, and a
    harmless one."""
    document, messages = parse_rst(body(["See https://example.com/a_b now."]))
    assert messages == []
    assert list(document.findall(nodes.reference))


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("Title", "=====", id="equals"),
        pytest.param("Title", "-----", id="dashes"),
        pytest.param("Title", "~~", id="tildes"),
        pytest.param("Title", "^^^^^", id="carets"),
        pytest.param("Title", "*****", id="stars"),
        pytest.param("Title", "::::", id="double_colons"),
    ],
)
def test_an_underline_reads_back_as_text(
    parse_rst: ParseRst, first: str, second: str
) -> None:
    """Two lines of prose, the second one that would underline the first as a section
    title, read back as one paragraph of both lines."""
    rst = body([first, second])
    document, messages = parse_rst(rst)
    assert messages == [], rst
    assert [type(child) for child in document.children] == [nodes.paragraph], rst
    assert document.children[0].astext() == f"{first}\n{second}"


EVERY_ELEMENT_RST = """\
Uses ``ptr_``, *arg\\_\\**, **bold\\|** and :math:`x_1` inline.
Glued: a\\ :math:`x`\\ b, ``c``\\ s, (``d``) and ``e``.

.. rubric:: Parameters

- ``*p_`` (in, out): The \\*p\\* buffer\\_,
  continued.
- ``n_``: Size.

.. rubric:: Template parameters

- ``T_``: Type.

.. rubric:: Return values

- ``-1``: Error\\|

.. rubric:: Exceptions

- ``std::bad_alloc_``: Out of memory.

.. rubric:: Returns

The \\*result\\*\\_.

.. seealso::

   other\\_()

.. note::

   A note:\\:

.. admonition:: Remark

   \\- not a list

.. rubric:: \\*Usage\\*

Call ``f()``.

:Author: Ada\\_

- item \\*one\\*
  continued
- item \\| two

#. first
#. second

.. code-block:: c

   *p = a_b;

::

   a *b*

.. math::

   x^2

.. rubric:: To do"""
"""ubCode's snapshot of the body every element kind writes (``every_element_rst``)."""


def test_every_element_parses_cleanly(parse_rst: ParseRst) -> None:
    """The markup the converter emits parses as that markup, beside prose that would
    otherwise run into it, without a system message: every element kind in one body,
    which is ubCode's byte for byte."""
    rst = body(
        [
            "Uses @c ptr_, @a arg_*, @b bold| and @f$x_1@f$ inline.",
            "Glued: a@f$x@f$b, `c`s, (`d`) and `e`.",
            "",
            "@param[in,out] *p_ The *p* buffer_,",
            "  continued.",
            "@param n_ Size.",
            "@tparam T_ Type.",
            "@retval -1 Error|",
            "@throw std::bad_alloc_ Out of memory.",
            "@return The *result*_.",
            "@see other_()",
            "@note A note::",
            "@remark - not a list",
            "@par *Usage*",
            "Call `f()`.",
            "@author Ada_",
            "- item *one*",
            "  continued",
            "- item | two",
            "-# first",
            "-# second",
            "@code{.c}",
            "*p = a_b;",
            "@endcode",
            "@verbatim",
            "a *b*",
            "@endverbatim",
            "@f[",
            "x^2",
            "@f]",
            "@todo",
        ]
    )
    assert rst == EVERY_ELEMENT_RST
    document, messages = parse_rst(rst)
    assert messages == []
    for forbidden in (
        nodes.reference,
        nodes.target,
        nodes.substitution_reference,
        nodes.problematic,
        nodes.footnote_reference,
        nodes.citation_reference,
    ):
        assert not list(document.findall(forbidden)), forbidden
    for expected_node in (
        nodes.literal,
        nodes.emphasis,
        nodes.strong,
        nodes.math,
        nodes.rubric,
        nodes.bullet_list,
        nodes.enumerated_list,
        nodes.note,
        nodes.admonition,
        nodes.field_list,
        nodes.literal_block,
        nodes.math_block,
    ):
        assert list(document.findall(expected_node)), expected_node
