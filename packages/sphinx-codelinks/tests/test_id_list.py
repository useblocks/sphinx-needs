# @Test suite for the need-ID list grammar, TEST_ID_LIST_1, test, [IMPL_ID_LIST_1, IMPL_LNK_1]
"""The need-ID list grammar of ``analyse/id_list.py``, rule by rule, and its use by
``SourceAnalyse.extract_marker``.

ubCode's port of the grammar (``markers::id_list`` and ``markers::need_refs``) is to be
held to the same tables, case for case, so that the two read every list alike. The text is what
follows the marker, so a leading space is the space after it and decides between an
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

from .test_id_list_changed import _changed_warning, _message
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
        pytest.param(
            " A;B|C\"D'E<F>G@H\\I",
            ["A;B|C\"D'E<F>G@H\\I"],
            id="other_characters_belong_to_the_id",
        ),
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
    ubCode's port is to count UTF-8 bytes (``utf8``, the values it is to expect), which
    these convert to."""
    spans = id_list.spans(text)
    assert spans == expected
    assert [text[start:end] for start, end in spans] == id_list.split(text)

    def byte_offset(offset: int) -> int:
        return len(text[:offset].encode("utf-8"))

    assert [(byte_offset(start), byte_offset(end)) for start, end in spans] == utf8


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
    The table ubCode's port is to hold (``ids_are_read_by_the_list_grammar``), with
    one record per marker match here where ubCode makes one per id, at the same
    columns."""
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


#: what an environment at ``env_version`` 20 held for ``[REQ_002, REQ_003]``
_OLD_RULE_IDS = {"REQ_002": "[REQ_002", "REQ_003": "REQ_003]"}


def test_an_environment_pickled_at_env_version_20_is_read_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """An environment of ``env_version`` 20 holds references extracted before the
    ID-list grammar -- ``\\satisfies [REQ_002, REQ_003]`` gave the ids ``[REQ_002``
    and ``REQ_003]``, two unknown needs. Nothing in the sources or the configuration
    changed: ``env_version`` 21 is what has the build discard it and read every
    document again, rather than keep those records -- and so what reports the
    ``id_list_changed`` warning on the first build after an upgrade, the analysis'
    warnings being reported when a document is read."""
    markers = (
        '\n[codelinks.projects.src.analyse.need_id_refs]\nmarkers = ["\\\\satisfies"]\n'
    )
    source = "/// \\satisfies [REQ_002, REQ_003]\nvoid both() {}\n"
    commit = _project(tmp_path, toml_extra=markers, files={"src/refs.cpp": source})
    changed = _changed_warning(
        "src/refs.cpp:1", _message("REQ_002, REQ_003", "[REQ_002, REQ_003]")
    )
    app = _build(tmp_path, make_app)
    assert build_warnings(app) == [changed]
    assert _json(app)["needs"]["REQ_002"]["code_url"] == [_url(commit, 1)]
    assert _json(app)["needs"]["REQ_003"]["code_url"] == [_url(commit, 1)]

    pickled = Path(app.doctreedir, "environment.pickle")
    env = pickle.loads(pickled.read_bytes())
    env.version["sphinx_codelinks"] = 20
    # what an environment at 20 pickled: the old rule's ids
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
    assert [w for w in build_warnings(app) if "id_list_changed" in w] == [changed]
    assert _json(app)["needs"]["REQ_002"]["code_url"] == [_url(commit, 1)]
    assert _json(app)["needs"]["REQ_003"]["code_url"] == [_url(commit, 1)]
