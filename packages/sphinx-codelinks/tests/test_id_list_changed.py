# @Test suite for the warning where a reference's ids read differently than before, TEST_ID_LIST_CHANGED_1, test, [IMPL_ID_LIST_1]
"""The ``id_list_changed`` warning: a reference marker whose ids the ID-list grammar
reads differently than the split on commas and whitespace that came before it.

It is a migration aid, to be removed in a later release. ubCode's port
(``codelinks.id_list_changed``) is to be held to the same tables, and both tools write
the same message: the shared ``need_refs.yaml`` cases snapshot it.
"""

from pathlib import Path

import pytest

from sphinx_codelinks.analyse import id_list
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.config import NeedIdRefsConfig, SourceAnalyseConfig
from sphinx_needs_testkit import build_warnings

from .test_need_id_refs import (
    _SHOWS_WARNING_TYPES,
    FIXTURE,
    _build,
    _MakeApp,
    _project,
)

SATISFIES = "\\satisfies"
VERIFIES = "\\verifies"
IMPLEMENTS = "@implements"
NEED_IDS = "@need-ids:"
DOCS = "see how the ids are read in the codelinks documentation"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(" REQ_1, REQ_2", ["REQ_1", "REQ_2"], id="commas"),
        pytest.param(" [REQ_1, REQ_2]", ["[REQ_1", "REQ_2]"], id="brackets"),
        pytest.param(" REQ_1 (stops it)", ["REQ_1", "(stops", "it)"], id="description"),
        pytest.param("{REQ_1,REQ_2} REQ_3", ["{REQ_1", "REQ_2}", "REQ_3"], id="alias"),
        pytest.param(" A\tB\u3000C", ["A", "B", "C"], id="whitespace"),
        pytest.param("", [], id="empty"),
    ],
)
def test_the_ids_read_before_the_grammar(text: str, expected: list[str]) -> None:
    """The reading before the grammar: the text split on commas and whitespace alone,
    empty pieces dropped (the trimming it did first changes no piece)."""
    assert id_list.before(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # the six marks that can make the two readings differ, each alone
        pytest.param(" [REQ_1, REQ_2]", ["[REQ_1", "REQ_2]"], id="brackets"),
        pytest.param(" REQ_1 (stops it)", ["REQ_1", "(stops", "it)"], id="parentheses"),
        pytest.param(" REQ_1 {see REQ_2}", ["REQ_1", "{see", "REQ_2}"], id="braces"),
        pytest.param(" (REQ_1, REQ_2)", ["(REQ_1", "REQ_2)"], id="nothing_now"),
        pytest.param("{REQ(1)}", ["{REQ(1)}"], id="alias_keeps_parentheses"),
        # no mark: the readings agree, and the text is not read again
        pytest.param(" REQ_1, REQ_2", None, id="no_mark"),
        pytest.param(" ns::REQ_1, REQ_2.p1", None, id="namespaces_and_parts"),
        pytest.param("", None, id="empty"),
        # a mark the two readings agree on
        pytest.param(" REQ_1}", None, id="stray_brace"),
        pytest.param(" REQ_1) REQ_2", None, id="stray_parenthesis"),
    ],
)
def test_the_reading_before_where_it_differs(
    text: str, expected: list[str] | None
) -> None:
    """``changed`` gives the old reading only where it differs from the new one; text
    without any of ``()[]{}`` reads alike by both, and gives ``None``."""
    assert id_list.changed(text, id_list.split(text)) == expected


def test_text_without_a_mark_is_not_read_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The fast path: text with none of ``()[]{}`` never computes the old reading."""

    def refuse(_text: str) -> list[str]:
        raise AssertionError("the old reading was computed")

    monkeypatch.setattr(id_list, "before", refuse)
    assert id_list.changed(" REQ_1, REQ_2 REQ_3", ["REQ_1", "REQ_2", "REQ_3"]) is None


@pytest.mark.parametrize(
    ("ids", "before", "expected"),
    [
        pytest.param(
            ["REQ_1"],
            ["REQ_1", "(stops", "REQ_2"],
            f"reference ids now read as REQ_1 (before: REQ_1, (stops, REQ_2; {DOCS})",
            id="fewer",
        ),
        pytest.param(
            [],
            ["(REQ_1", "REQ_2)"],
            f"reference ids now read as none (before: (REQ_1, REQ_2); {DOCS})",
            id="none",
        ),
    ],
)
def test_the_message(ids: list[str], before: list[str], expected: str) -> None:
    """The ids now read, the ids read before, and where the docs say why: the same
    words ubCode writes, as the shared cases snapshot them."""
    assert id_list.changed_message(ids, before) == expected


def _warned(
    tmp_path: Path, markers: list[str], source: str
) -> list[tuple[int, str, str]]:
    """``(line, type, message)`` of each ``id_list_changed`` warning of one C++ file."""
    path = tmp_path / "refs.cpp"
    path.write_text(source, encoding="utf-8")
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[path],
            src_dir=tmp_path,
            need_id_refs_config=NeedIdRefsConfig(markers=markers),
        )
    )
    analyse.run(log_summary=False)
    return [
        (warning.lineno, warning.type, warning.msg)
        for warning in analyse.warnings
        if warning.sub_type == "id_list_changed"
    ]


def _message(now: str, before: str) -> str:
    return f"reference ids now read as {now} (before: {before}; {DOCS})"


@pytest.mark.parametrize(
    ("markers", "line", "expected"),
    [
        # the inputs the shared cases read differently, one row per line shape
        pytest.param(
            [SATISFIES],
            "/// \\satisfies [REQ_1, REQ_2]",
            [_message("REQ_1, REQ_2", "[REQ_1, REQ_2]")],
            id="brackets",
        ),
        pytest.param(
            [SATISFIES, VERIFIES],
            "/// \\satisfies [REQ_1, REQ_2] \\verifies [REQ_3]",
            [
                _message("REQ_1, REQ_2", "[REQ_1, REQ_2]"),
                _message("REQ_3", "[REQ_3]"),
            ],
            id="brackets_two_markers",
        ),
        pytest.param(
            [SATISFIES],
            "/// \\satisfies REQ_1 (stops the motor), REQ_2 (logs it)",
            [
                _message(
                    "REQ_1, REQ_2", "REQ_1, (stops, the, motor), REQ_2, (logs, it)"
                )
            ],
            id="description_parens",
        ),
        pytest.param(
            [SATISFIES],
            "/// \\satisfies REQ_1 (stops REQ_2",
            [_message("REQ_1", "REQ_1, (stops, REQ_2")],
            id="unclosed_paren",
        ),
        pytest.param(
            [IMPLEMENTS],
            "/// @implements{REQ_1,REQ_2} REQ_3",
            [_message("REQ_1, REQ_2", "{REQ_1, REQ_2}, REQ_3")],
            id="brace_alias",
        ),
        pytest.param(
            [IMPLEMENTS],
            "/// @implements {REQ_1} REQ_2",
            [_message("REQ_2", "{REQ_1}, REQ_2")],
            id="brace_after_space_is_text",
        ),
        pytest.param(
            [SATISFIES],
            "/* \\satisfies{REQ_1, REQ_2 */",
            [_message("REQ_1, REQ_2", "{REQ_1, REQ_2")],
            id="block_closer_after_ids",
        ),
        pytest.param(
            [VERIFIES],
            "// \\verifies REQ_2 [[A title, IMPL_1]]",
            [_message("REQ_2, A, title, IMPL_1", "REQ_2, [[A, title, IMPL_1]]")],
            id="one_line_need_after_the_ids",
        ),
        pytest.param(
            [NEED_IDS],
            "// @need-ids: REQ_1 [[A title, IMPL_1]]",
            [_message("REQ_1, A, title, IMPL_1", "REQ_1, [[A, title, IMPL_1]]")],
            id="one_line_need_after_need_ids",
        ),
        pytest.param(
            ["ref[["],
            "// ref[[IMPL_T, Tie]]",
            [_message("IMPL_T, Tie", "IMPL_T, Tie]]")],
            id="marker_ending_in_brackets",
        ),
        pytest.param(
            [IMPLEMENTS],
            "/// @implements{REQ(1)}",
            [_message("REQ(1)", "{REQ(1)}")],
            id="brace_alias_keeps_parentheses",
        ),
        pytest.param(
            [IMPLEMENTS],
            "/// @implements{REQ_{1}}",
            [_message("REQ_{1", "{REQ_{1}}")],
            id="brace_alias_first_close_ends",
        ),
        # a reference that is gone: it warns too
        pytest.param(
            [SATISFIES],
            "/// \\satisfies (REQ_1, REQ_2)",
            [_message("none", "(REQ_1, REQ_2)")],
            id="nothing_now",
        ),
        # no warning: no mark, or the two readings agree
        pytest.param([SATISFIES], "/// \\satisfies REQ_1, REQ_2", [], id="no_mark"),
        pytest.param([SATISFIES], "/* \\satisfies REQ_1 */", [], id="block_closer"),
        pytest.param([SATISFIES], "/// \\satisfies REQ_1}", [], id="stray_brace"),
        pytest.param(
            [SATISFIES], "/// \\satisfies REQ_1) REQ_2", [], id="stray_parenthesis"
        ),
        pytest.param([SATISFIES], "/// \\satisfies", [], id="no_text"),
    ],
)
def test_a_reference_read_differently_warns_once_at_its_line(
    tmp_path: Path, markers: list[str], line: str, expected: list[str]
) -> None:
    """One ``need-id-refs`` warning per marker match whose two readings differ, at the
    marker's line (here the second: a function follows each comment, so the comment
    is attached; the first line is blank)."""
    warned = _warned(tmp_path, markers, f"\n{line}\nvoid f() {{}}\n")
    assert warned == [(2, "need-id-refs", message) for message in expected]


def test_each_line_of_a_comment_warns_at_its_own_line(tmp_path: Path) -> None:
    """A block comment's later line is reported at that line, not the comment's
    first."""
    source = "/*\n * \\satisfies REQ_1\n * \\satisfies [REQ_2]\n */\nvoid f() {}\n"
    assert _warned(tmp_path, [SATISFIES], source) == [
        (3, "need-id-refs", _message("REQ_2", "[REQ_2]"))
    ]


#: a file of the fixture project whose reference reads differently
_BRACKETS = {"src/brackets.cpp": "// @need-ids: [REQ_002, REQ_003]\nvoid f() {}\n"}
#: ``src-trace`` of the fixture's ``index``, which the configuration-only build drops
_DIRECTIVE = ".. src-trace::\n   :project: src\n"


def _changed_warning(location: str, message: str) -> str:
    suffix = " [codelinks.id_list_changed]" if _SHOWS_WARNING_TYPES else ""
    return f"{location}: WARNING: id_list_changed: {message}{suffix}"


CHANGED = _changed_warning(
    "src/brackets.cpp:1", _message("REQ_002, REQ_003", "[REQ_002, REQ_003]")
)


def _index_without_directive() -> dict[str, str]:
    index = (FIXTURE / "docs" / "index.rst").read_text(encoding="utf-8")
    assert _DIRECTIVE in index
    return {"docs/index.rst": index.replace(_DIRECTIVE, "")}


@pytest.mark.parametrize("directive", [True, False], ids=["directive", "config_only"])
def test_the_build_warns_at_the_source_line(
    tmp_path: Path, make_app: _MakeApp, directive: bool
) -> None:
    """The build reports it at the source line, as ``codelinks.id_list_changed``,
    whether a ``src-trace`` directive traces the project or the configuration alone
    does; the references are attached by the new reading."""
    files = dict(_BRACKETS)
    if not directive:
        files.update(_index_without_directive())
    _project(tmp_path, files=files)
    app = _build(tmp_path, make_app)
    assert CHANGED in build_warnings(app)


def test_suppress_warnings_silences_it(tmp_path: Path, make_app: _MakeApp) -> None:
    """``suppress_warnings = ["codelinks.id_list_changed"]`` silences it, and only it."""
    _project(tmp_path, files=_BRACKETS)
    app = _build(
        tmp_path,
        make_app,
        confoverrides={"suppress_warnings": ["codelinks.id_list_changed"]},
    )
    warnings = build_warnings(app)
    assert not [w for w in warnings if "id_list_changed" in w]
    assert [w for w in warnings if "NOSUCH_ID" in w]
