# @Test suite for the need-ID list grammar, TEST_ID_LIST_1, test, [IMPL_ID_LIST_1, IMPL_ID_LIST_2, IMPL_LNK_1]
"""The need-ID list grammar of ``analyse/id_list.py``, rule by rule, and its use by
``SourceAnalyse.extract_marker``.

The tables are ubCode's (``markers::id_list`` and ``markers::need_refs`` unit tests),
case for case, so the two grammars read every list alike. The text is what follows the
marker or the command, so a leading space is the space after it and decides between an
alias's arguments (rule 1) and the other rules.
"""

import dataclasses
import pickle
from pathlib import Path

import pytest
from sphinx.util.console import strip_colors

from sphinx_codelinks.analyse import id_list
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.config import NeedIdRefsConfig, SourceAnalyseConfig
from sphinx_codelinks.sphinx_extension.need_id_refs import need_id_refs_store
from sphinx_needs_testkit import build_warnings

from .test_need_id_refs import _build, _json, _MakeApp, _project, _url

SATISFIES = "\\satisfies"
VERIFIES = "\\verifies"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # rule 3: the separators
        pytest.param(" REQ_1, REQ_2", ["REQ_1", "REQ_2"], id="commas"),
        pytest.param(" A B\tC", ["A", "B", "C"], id="whitespace"),
        pytest.param(" A　B", ["A", "B"], id="non_ascii_whitespace"),
        pytest.param(" [ID_1, ID_2]", ["ID_1", "ID_2"], id="brackets"),
        pytest.param(" [A,B]", ["A", "B"], id="brackets_without_spaces"),
        pytest.param(" [[A], [B]]", ["A", "B"], id="nested_brackets"),
        pytest.param(" [A, B", ["A", "B"], id="unclosed_bracket"),
        pytest.param(" A, B]]", ["A", "B"], id="unopened_bracket"),
        pytest.param(" []", [], id="empty_brackets"),
        pytest.param("", [], id="empty_text"),
        pytest.param(" , [ ] ,", [], id="only_separators"),
        pytest.param(" A, B,", ["A", "B"], id="trailing_comma"),
        pytest.param(" A,,B", ["A", "B"], id="doubled_comma"),
        pytest.param(" ns::ID, other::X", ["ns::ID", "other::X"], id="namespaces"),
        pytest.param(" ID.part, [X.y]", ["ID.part", "X.y"], id="parts"),
        pytest.param(" A) B}", ["A)", "B}"], id="closing_marks_without_a_span"),
        # rule 2: removed spans
        pytest.param(" REQ_2 (stops it)", ["REQ_2"], id="description"),
        pytest.param(
            " A (first), B (second)", ["A", "B"], id="description_between_ids"
        ),
        pytest.param(
            " A (see (x) here) B",
            ["A", "here)", "B"],
            id="description_does_not_nest",
        ),
        pytest.param(" A (stops it", ["A"], id="unclosed_description"),
        pytest.param(" A(x)B", ["A", "B"], id="removed_span_separates"),
        pytest.param(" {Type} A", ["A"], id="type_after_a_space"),
        pytest.param(" {A, B}", [], id="brace_after_a_space"),
        pytest.param(" A {B} C", ["A", "C"], id="brace_inside"),
        pytest.param(" A {B, C", ["A"], id="unclosed_brace_inside"),
        pytest.param(" [A (x), B]", ["A", "B"], id="brackets_and_description"),
        # rule 1: an alias's arguments
        pytest.param("{A,B}", ["A", "B"], id="alias"),
        pytest.param("{ A, B }", ["A", "B"], id="alias_with_spaces"),
        pytest.param("{A, B} C", ["A", "B"], id="alias_nothing_after"),
        pytest.param("{A, B", ["A", "B"], id="alias_unclosed"),
        pytest.param("{}", [], id="alias_empty"),
        pytest.param("{[A],B}", ["A", "B"], id="alias_brackets"),
        pytest.param("{A (x)}", ["A", "(x)"], id="alias_keeps_parentheses"),
        pytest.param("{A}B}", ["A"], id="alias_first_close_ends"),
        pytest.param("{ns::A.p1}", ["ns::A.p1"], id="alias_namespaces_and_parts"),
    ],
)
def test_the_ids_of_a_list(text: str, expected: list[str]) -> None:
    """Every rule of the grammar, and the inputs that stress it, as the ids read."""
    assert id_list.split(text) == expected


@pytest.mark.parametrize(
    ("text", "expected", "utf8"),
    [
        pytest.param(" A, [BB]", [(1, 2), (5, 7)], [(1, 2), (5, 7)], id="plain"),
        pytest.param("{A, BB}", [(1, 2), (4, 6)], [(1, 2), (4, 6)], id="alias"),
        pytest.param(" É (x) Ü", [(1, 2), (7, 8)], [(1, 3), (8, 10)], id="multibyte"),
    ],
)
def test_the_spans_of_a_list(
    text: str, expected: list[tuple[int, int]], utf8: list[tuple[int, int]]
) -> None:
    """Each id's span is its place in the text: the spans slice out exactly the ids
    ``split`` reads, and an alias's spans count its ``{``. They count code points;
    ubCode's spans of the same text count UTF-8 bytes (``utf8``, its expected values),
    which these convert to."""
    spans = id_list.spans(text)
    assert spans == expected
    assert [text[start:end] for start, end in spans] == id_list.split(text)

    def byte_offset(offset: int) -> int:
        return len(text[:offset].encode("utf-8"))

    assert [(byte_offset(start), byte_offset(end)) for start, end in spans] == utf8


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(" [A, B", True, id="open"),
        pytest.param(" [", True, id="open_empty"),
        pytest.param(" [A, B]", False, id="closed"),
        pytest.param(" A, B", False, id="no_brackets"),
        pytest.param(" [A] [B", True, id="reopened"),
        pytest.param(" [[A]", False, id="nested_closes_at_first"),
        pytest.param(" A]", False, id="unopened_close"),
        pytest.param(" A (see [x", False, id="inside_a_description"),
        pytest.param(" A (x) [B", True, id="after_a_description"),
        pytest.param(" {T [} A", False, id="inside_a_type"),
        pytest.param("", False, id="empty"),
        pytest.param("{[A, B", False, id="alias_unclosed"),
        pytest.param("{A} [B", False, id="alias_closed"),
    ],
)
def test_a_list_leaves_a_bracket_open(text: str, expected: bool) -> None:
    """Whether a trace command's list continues on the next line: a ``[`` left open in
    the text rule 3 reads. A ``[`` inside a removed span, a closed one, and any ``[`` of
    an alias's arguments do not count; brackets do not nest, so the last one decides."""
    assert id_list.leaves_bracket_open(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(" [A, B] trailing text", 7, id="u7_text_after_the_bracket"),
        pytest.param("[A]", 3, id="u7_no_space"),
        pytest.param(" \u3000[A] t", 5, id="u7_past_any_whitespace"),
        pytest.param(" [A (see ]) B] tail", 14, id="u7_not_inside_a_description"),
        pytest.param(" [[A], [B]]", 5, id="u7_nested_closes_at_first"),
        pytest.param(" [A, B", None, id="u7_unclosed"),
        pytest.param(" A, B", None, id="u7_unbracketed"),
        pytest.param(" x [A] y", None, id="u7_not_opened_first"),
        pytest.param("{[A]} x", None, id="u7_alias"),
        pytest.param("", None, id="u7_empty"),
    ],
)
def test_a_bracket_list_ends_at_its_bracket(text: str, expected: int | None) -> None:
    """U7: a trace command's list that opens with ``[`` (past its blanks) ends just past
    the first ``]`` outside a removed span, as on a continuation line (brackets do not
    nest), and the rest of the row is text; an unclosed, unbracketed or alias list has
    no such end."""
    assert id_list.bracket_list_end(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(" A @satisfy B", 3, id="at_sigil"),
        pytest.param(" [A, \\verifies B]", 5, id="backslash_inside_brackets"),
        pytest.param(" A, B", None, id="none"),
        pytest.param(" A, user@host", None, id="sigil_inside_a_word"),
        pytest.param(" A (see @x) B", None, id="inside_a_description"),
        pytest.param("{A, @x B}", None, id="alias_form"),
        pytest.param(" @x", 1, id="first_word"),
        pytest.param(" A @ B", 3, id="a_lone_sigil"),
        pytest.param("", None, id="empty"),
    ],
)
def test_where_a_command_word_ends_a_list(text: str, expected: int | None) -> None:
    """W10: a trace command's list ends before its first word (a piece of rule 3, rule
    2's spans removed) that starts with ``@`` or ``\\``, even inside brackets: such a
    word is a command, never an ID. The alias form keeps its words, and a sigil inside
    a word or a description is no word start."""
    assert id_list.command_word(text) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(" B, C] rest", 6, id="closes"),
        pytest.param("] rest", 1, id="closes_at_start"),
        pytest.param(" B, C", None, id="no_close"),
        pytest.param(" B (see ]) C] rest", 13, id="hidden_in_a_description"),
        pytest.param(" B (see ] C", None, id="unclosed_description_hides"),
        pytest.param(" {]} C]", 7, id="hidden_in_braces"),
        pytest.param(" x) B]", 6, id="no_carry_over"),
        pytest.param(" É] Ü", 3, id="multibyte"),
    ],
)
def test_where_a_continuation_ends(line: str, expected: int | None) -> None:
    """Where a continuation line's part of the list ends: just past the first ``]``
    outside a removed span; a span opened on this line hides its ``]``, and none opened
    on an earlier line carries over (the ``)`` here closes nothing). No ``]``: the whole
    line belongs to the list. The offsets count code points (ubCode's, UTF-8 bytes, are
    converted: ``multibyte`` is its 4)."""
    assert id_list.continuation_end(line) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(" B, C]", ["B", "C"], id="plain"),
        pytest.param("{T} B]", ["B"], id="brace_at_start_is_a_span"),
        pytest.param(" B (x), C]", ["B", "C"], id="description"),
        pytest.param("]", [], id="empty"),
    ],
)
def test_the_ids_of_a_continuation(text: str, expected: list[str]) -> None:
    """A continuation line is read by rules 2 and 3 only: a ``{`` at its start opens a
    removed span, where after a command it would hold an alias's arguments."""
    assert id_list.split_continuation(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # U+001C to U+001F are whitespace to str.split, not to Rust's
        # char::is_whitespace: the documented non-goal of need_refs.yaml
        pytest.param(" A\x1cB", ["A", "B"], id="file_separator"),
        pytest.param(" A\x1fB", ["A", "B"], id="unit_separator"),
        pytest.param(" A\x85B", ["A", "B"], id="next_line"),
        pytest.param(" A\xa0B", ["A", "B"], id="no_break_space"),
        pytest.param(" A​B", ["A​B"], id="zero_width_space_is_no_space"),
    ],
)
def test_the_whitespace_is_str_splits(text: str, expected: list[str]) -> None:
    """The ids are separated by the whitespace ``str.split`` splits on (the grammar
    names that whitespace in a regular expression: ``\\s`` matches the same characters),
    as a reference's ids were before the grammar."""
    assert id_list.split(text) == expected
    assert id_list.split(text) == text.split()


def _extract(tmp_path: Path, markers: list[str], line: str) -> list[tuple]:
    """``extract_marker``'s ``(marker, ids, start, end)`` per match of one line."""
    source = tmp_path / "empty.cpp"
    source.write_text("", encoding="utf-8")
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[source],
            src_dir=tmp_path,
            need_id_refs_config=NeedIdRefsConfig(markers=markers),
        )
    )
    return [
        (marker, ids, start, end)
        for marker, ids, _row, start, end in analyse.extract_marker(line)
    ]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(
            "/// \\satisfies [ID_1, ID_2]",
            [(SATISFIES, ["ID_1", "ID_2"], 15, 27)],
            id="brackets",
        ),
        pytest.param(
            "/// \\satisfies REQ_2 (stops it)",
            [(SATISFIES, ["REQ_2"], 15, 31)],
            id="description",
        ),
        pytest.param(
            "/// \\satisfies{A,B} C",
            [(SATISFIES, ["A", "B"], 14, 21)],
            id="alias",
        ),
        pytest.param("/// \\satisfies {A,B}", [], id="alias_after_a_space"),
        pytest.param(
            "/* \\satisfies{A, B} */",
            [(SATISFIES, ["A", "B"], 13, 19)],
            id="alias_before_a_block_end",
        ),
        pytest.param(
            "/* \\satisfies{A, B */",
            [(SATISFIES, ["A", "B"], 13, 18)],
            id="unclosed_alias_before_a_block_end",
        ),
        pytest.param(
            "/// \\satisfies [A] \\verifies [B, C]",
            [(SATISFIES, ["A"], 15, 18), (VERIFIES, ["B", "C"], 29, 35)],
            id="two_markers_with_brackets",
        ),
        pytest.param(
            "/// \\satisfies ns::A, B.p1",
            [(SATISFIES, ["ns::A", "B.p1"], 15, 26)],
            id="namespaces_and_parts",
        ),
    ],
)
def test_a_references_ids_are_read_by_the_list_grammar(
    tmp_path: Path, line: str, expected: list[tuple]
) -> None:
    """A reference's ids are read by the shared list grammar: brackets separate, a
    description in parentheses is no id, and braces right after the marker hold an
    alias's arguments, where braces after a space are dropped like a description. The
    span still covers the whole trimmed text after the marker, whatever the ids in it.
    ubCode's ``ids_are_read_by_the_list_grammar``, one record per marker match here
    where ubCode has one per id, with the same columns."""
    assert _extract(tmp_path, [SATISFIES, VERIFIES], line) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(
            "/* \\satisfies A */ ", [(SATISFIES, ["A"], 14, 15)], id="closer_then_space"
        ),
        pytest.param("/* \\satisfies */", [], id="closer_alone"),
        pytest.param(
            "/* \\satisfies A*/", [(SATISFIES, ["A"], 14, 15)], id="closer_glued"
        ),
        pytest.param(
            "// \\satisfies {A*/", [], id="closer_ends_a_description_left_open"
        ),
    ],
)
def test_the_block_closer_leaves_before_the_list_is_read(
    tmp_path: Path, line: str, expected: list[tuple]
) -> None:
    """The closing ``*/`` of the last match's text, trailing whitespace allowed after it,
    leaves the text before its ids are read: it is no id, and no part of an alias or a
    description left open."""
    assert _extract(tmp_path, [SATISFIES], line) == expected


#: what an environment at ``env_version`` 11 held for ``[REQ_002, REQ_003]``
_OLD_RULE_IDS = {"REQ_002": "[REQ_002", "REQ_003": "REQ_003]"}


def test_an_environment_pickled_at_env_version_11_is_read_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """An environment of ``env_version`` 11 holds references extracted before the
    ID-list grammar -- ``\\satisfies [REQ_002, REQ_003]`` gave the ids ``[REQ_002``
    and ``REQ_003]``, two unknown needs -- and an analyse configuration without the
    Doxygen-needs keys. Nothing in the sources or the configuration changed:
    ``env_version`` 12 is what has the build discard it and read every document
    again, rather than keep those records (or compare the old configuration with the
    new)."""
    markers = (
        '\n[codelinks.projects.src.analyse.need_id_refs]\nmarkers = ["\\\\satisfies"]\n'
    )
    source = "/// \\satisfies [REQ_002, REQ_003]\nvoid both() {}\n"
    commit = _project(tmp_path, toml_extra=markers, files={"src/refs.cpp": source})
    app = _build(tmp_path, make_app)
    assert build_warnings(app) == []
    assert _json(app)["needs"]["REQ_002"]["code_url"] == [_url(commit, 1)]
    assert _json(app)["needs"]["REQ_003"]["code_url"] == [_url(commit, 1)]

    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    env.version["sphinx_codelinks"] = 11
    # what an environment at 11 pickled: no Doxygen-needs keys, and the old rule's ids
    analyse_config = env.config.src_trace_projects["src"]["analyse_config"]
    del analyse_config.__dict__["get_doxygen_needs"]
    del analyse_config.__dict__["doxygen_needs_config"]
    store = need_id_refs_store(env)
    store["index"] = [
        dataclasses.replace(record, need_id=_OLD_RULE_IDS[record.need_id])
        for record in store["index"]
    ]
    pickled.write_bytes(pickle.dumps(env, pickle.HIGHEST_PROTOCOL))

    app = _build(tmp_path, make_app, freshenv=False)
    status = strip_colors(app._status.getvalue())
    assert (
        "loading pickled environment... failed: build environment version not current"
        in status
    )
    # a second application in one process re-registers Sphinx's nodes, which warns
    assert not [w for w in build_warnings(app) if "unknown need" in w]
    assert _json(app)["needs"]["REQ_002"]["code_url"] == [_url(commit, 1)]
    assert _json(app)["needs"]["REQ_003"]["code_url"] == [_url(commit, 1)]
