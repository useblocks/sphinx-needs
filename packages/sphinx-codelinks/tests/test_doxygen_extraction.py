# @Test suite for the Doxygen pass, TEST_DOXYGEN_EXTRACT_1, test, [IMPL_DOXYGEN_RUNS_1, IMPL_DOXYGEN_PASS_1, IMPL_DOXYGEN_EXTRACT_1, IMPL_DOXYGEN_LINES_1, IMPL_DOXYGEN_PREPROC_1, IMPL_DOXYGEN_REGIONS_1, IMPL_DOXYGEN_UNPARSED_1, IMPL_DOXYGEN_ARMS_1, IMPL_DOXYGEN_CSHARP_SIGNATURE_1, IMPL_DOXYGEN_DATA_1, IMPL_DOXYGEN_MEMBERS_2, IMPL_DOXYGEN_RECOVERY_1]
"""The Doxygen pass on both engines against the contract it shares with ubCode.

The case tables are ubCode's (the unit tests of ``doxygen::block``, ``doxygen::regions``
and ``parse::common::doxygen_pass``), case for case and under the same names: which
comments form a Doxygen run, what a block becomes once attached, how blocks on one entity
merge, which group region each block stands in and which region tokens warn, which
warnings a block raises, the declaration and linkage of an entity, the rows the one-line
parser skips, and that a comment is placed once whichever pass asks; under
``[preprocessor]``, which runs the libclang engine lets the pass read, and how the claims
cross between libclang's comments and the tree-sitter parse. The shared corpus
(``tests/data/extraction/doxygen_needs.yaml``) pins the records themselves.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sphinx_codelinks.analyse import analyse as analyse_module
from sphinx_codelinks.analyse import cpp_lexer, doxygen, utils
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.doxygen import GroupRole, RegionRole, RunForm, file_runs
from sphinx_codelinks.analyse.doxygen_grammar import Syntax
from sphinx_codelinks.analyse.doxygen_rst import IssueCode, RegionToken
from sphinx_codelinks.analyse.models import MarkedContentType, WarningSubTypeEnum
from sphinx_codelinks.config import (
    PreprocessorConfig,
    SourceAnalyseConfig,
    convert_doxygen_needs_config,
    generate_project_configs,
)
from sphinx_codelinks.source_discover.config import CommentType
from sphinx_needs_testkit import build_warnings

from .test_need_id_refs import _SHOWS_WARNING_TYPES, _build, _json, _MakeApp, _project

EXTENSIONS = {
    CommentType.cpp: "h",
    CommentType.cs: "cs",
    CommentType.python: "py",
    CommentType.vhdl: "vhd",
    CommentType.rust: "rs",
}


def _analyse(
    tmp_path: Path,
    source: str,
    comment_type: CommentType = CommentType.cpp,
    *,
    name: str | None = None,
    doxygen_on: bool = True,
    oneline: bool = True,
    refs: bool = True,
    multiline: bool = False,
    preprocessor: PreprocessorConfig | None = None,
) -> SourceAnalyse:
    """``source`` analysed as ``name`` (``case.<ext>`` by default), the trace command
    ``satisfies`` configured, references on with the default marker."""
    path = tmp_path / (name or f"case.{EXTENSIONS[comment_type]}")
    path.write_bytes(source.encode("utf-8"))
    config = SourceAnalyseConfig(
        src_files=[path],
        src_dir=tmp_path,
        comment_type=comment_type,
        get_oneline_needs=oneline,
        get_need_id_refs=refs,
        get_multiline_needs=multiline,
        get_doxygen_needs=doxygen_on,
        doxygen_needs_config=convert_doxygen_needs_config(
            {"type": "dd", "trace_commands": ["satisfies"]}
        ),
        preprocessor=preprocessor,
    )
    analyse = SourceAnalyse(config)
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run(log_summary=False)
    return analyse


def _records(analyse: SourceAnalyse) -> list[str]:
    """Each Doxygen record as ``entity <qualified name>``, ``file <title>`` or
    ``group <title>``."""
    found = []
    for block in analyse.doxygen_blocks:
        if block.block == "entity":
            assert block.scope is not None
            found.append(f"entity {block.scope['qualified_name'] or ''}")
        else:
            found.append(f"{block.block} {block.title}")
    return found


def _warned(analyse: SourceAnalyse) -> list[str]:
    """Each warning as ``<sub type> <line>``, in the order reported."""
    return [f"{warning.sub_type} {warning.lineno}" for warning in analyse.warnings]


# --------------------------------------------------------------------------------------
# Runs


def _source(comments: list[str], comment_type: CommentType) -> str:
    """The comments of a file, one per row, then an entity each language parses."""
    tail = {
        CommentType.cpp: "void f(void);\n",
        CommentType.cs: "class A {}\n",
        CommentType.python: "def f():\n    pass\n",
        CommentType.vhdl: "entity e is\nend entity e;\n",
        CommentType.rust: "fn f() {}\n",
    }[comment_type]
    return "".join(f"{comment}\n" for comment in comments) + tail


def _runs(
    tmp_path: Path, comments: list[str], comment_type: CommentType
) -> doxygen.FileRuns:
    analyse = _analyse(tmp_path, _source(comments, comment_type), comment_type)
    (src_file,) = analyse.src_files
    return file_runs(src_file.src_comments, src_file.lines, comment_type)


@pytest.mark.parametrize(
    ("comment_type", "comments", "expected"),
    [
        pytest.param(
            CommentType.cpp,
            ["/// a", "//// b", "/// c"],
            [([0], ["a"]), ([2], ["c"])],
            id="four_slashes_cut",
        ),
        pytest.param(
            CommentType.cpp,
            ["/// a", "//! b"],
            [([0], ["a"]), ([1], ["b"])],
            id="bang_and_slashes_apart",
        ),
        pytest.param(CommentType.cpp, ["// a", "// b"], [], id="plain_run"),
        pytest.param(
            CommentType.cpp, ["/** a\n * b */"], [([0], ["a", "b"])], id="javadoc"
        ),
        pytest.param(CommentType.cpp, ["/*! a */"], [([0], ["a"])], id="qt"),
        pytest.param(CommentType.cpp, ["/*** a */"], [], id="three_stars_plain"),
        pytest.param(
            CommentType.cs, ["/// a", "/// b"], [([0, 1], ["a", "b"])], id="csharp"
        ),
        pytest.param(CommentType.cs, ["//! a"], [], id="csharp_bang_plain"),
        pytest.param(CommentType.cs, ["/*! a */"], [], id="csharp_qt_plain"),
        pytest.param(
            CommentType.vhdl,
            ["--! a", "--!! b", "--! c"],
            [([0], ["a"]), ([2], ["c"])],
            id="vhdl",
        ),
        pytest.param(CommentType.vhdl, ["-- a"], [], id="vhdl_plain"),
        pytest.param(
            CommentType.python,
            ["## a", "# b"],
            [([0, 1], ["# a", "b"])],
            id="hash_hash",
        ),
        pytest.param(
            CommentType.python,
            ["# a", "## b", "# c"],
            [([1, 2], ["# b", "c"])],
            id="hash_hash_below_plain",
        ),
        pytest.param(
            CommentType.python,
            ["## a", "## b"],
            [([0], ["# a"]), ([1], ["# b"])],
            id="hash_hash_again",
        ),
        pytest.param(CommentType.python, ["### a", "# b"], [], id="three_hashes"),
        pytest.param(CommentType.rust, ["/// a"], [], id="rust_has_none"),
    ],
)
def test_the_runs_of_a_file(
    tmp_path: Path,
    comment_type: CommentType,
    comments: list[str],
    expected: list[tuple[list[int], list[str]]],
) -> None:
    """The cuts and the selection, per language: a ``////`` or ``--!!`` line is no
    documentation and ends a run, and a documentation line after it starts one; ``///``
    and ``//!`` are different runs; a plain ``//`` run and a C# ``//!`` run are no
    Doxygen runs; a Python ``##`` line starts a run below a plain ``#`` comment, a ``#``
    line continues it and ``###`` does not start one; Rust has none."""
    found = _runs(tmp_path, comments, comment_type)
    rows = [
        (
            [comment.node.start_point.row for comment in run.comments],
            [line.text.strip() for line in run.lines],
        )
        for run in found.runs
    ]
    assert rows == expected


@pytest.mark.parametrize(
    ("docstring", "read"),
    [
        pytest.param('"""! Brief.\n\n    Body.\n    """', True, id="bang"),
        pytest.param('"""!\n    Brief.\n    """', True, id="bang_alone"),
        pytest.param('"""Brief."""', False, id="plain"),
        pytest.param('"""\n    ! Brief.\n    """', False, id="bang_later"),
    ],
)
def test_a_bang_docstring(tmp_path: Path, docstring: str, read: bool) -> None:
    """A Python docstring is a Doxygen run only when its first logical line starts with
    ``!``; a plain docstring, and one whose ``!`` is on a later line, is none and claims
    nothing."""
    source = f"def f():\n    {docstring}\n    return 0\n"
    analyse = _analyse(tmp_path, source, CommentType.python)
    (src_file,) = analyse.src_files
    found = file_runs(src_file.src_comments, src_file.lines, CommentType.python)
    assert len(found.runs) == int(read)
    if read:
        assert found.runs[0].form is RunForm.DOCSTRING
    assert bool(found.claimed) == read


@pytest.mark.parametrize(
    ("source", "form", "member"),
    [
        pytest.param("/** a\n * b\n */\n", RunForm.BLOCK, False, id="block"),
        pytest.param("/** a\n * b\n c\n */\n", RunForm.MIXED_BLOCK, False, id="mixed"),
        pytest.param("int x; /**< a */\n", RunForm.BLOCK, True, id="member_block"),
        pytest.param("/// a\n", RunForm.LINES, False, id="lines"),
        pytest.param("int x; ///< a\n", RunForm.LINES, True, id="member_line"),
    ],
)
def test_the_form_of_a_run(
    tmp_path: Path, source: str, form: RunForm, member: bool
) -> None:
    """The form and the member flag of each kind of run: a block comment's leaders,
    mixed only when ``form_runs`` left them because some lines carry one; a member marker
    on the first comment."""
    analyse = _analyse(tmp_path, source + "void f(void);\n")
    (src_file,) = analyse.src_files
    (run,) = file_runs(src_file.src_comments, src_file.lines, CommentType.cpp).runs
    assert (run.form, run.member) == (form, member)


def test_the_comments_the_one_line_parser_skips(tmp_path: Path) -> None:
    """Every comment of a Doxygen run is claimed (a block comment whole), and every
    region marker; a plain comment, the ``////`` line that cuts a run among them, claims
    nothing."""
    source = "/// a\n//// b\n// c\n/** d\n * e\n */\n//@{\n/* @} */\nvoid f(void);\n"
    analyse = _analyse(tmp_path, source)
    (src_file,) = analyse.src_files
    found = file_runs(src_file.src_comments, src_file.lines, CommentType.cpp)
    claimed_rows = sorted(
        comment.node.start_point.row
        for comment in src_file.src_comments
        if id(comment) in found.claimed
    )
    assert claimed_rows == [0, 3, 6, 7]
    assert [(token.open, token.row, token.spelling) for _, token in found.markers] == [
        (True, 6, "@{"),
        (False, 7, "@}"),
    ]


@pytest.mark.parametrize(
    ("comment_type", "text", "expected"),
    [
        pytest.param(CommentType.cpp, "//@{", (True, "@{"), id="line_open"),
        pytest.param(CommentType.cpp, "// @} ", (False, "@}"), id="spaced_close"),
        pytest.param(CommentType.cpp, "/*\\{*/", (True, "\\{"), id="block_open"),
        pytest.param(CommentType.cpp, "/* \\} */", (False, "\\}"), id="block_close"),
        pytest.param(CommentType.python, "# @{", (True, "@{"), id="python"),
        pytest.param(CommentType.cpp, "// @{ x", None, id="with_text"),
        pytest.param(CommentType.cpp, "/// @{", None, id="doxygen"),
    ],
)
def test_a_region_marker(
    tmp_path: Path,
    comment_type: CommentType,
    text: str,
    expected: tuple[bool, str] | None,
) -> None:
    """A plain comment holding only a region token (whitespace around allowed, in a line
    or a block comment) is a region marker; one with text beside the token, and a
    Doxygen comment (whose tokens its block reads), are none."""
    found = _runs(tmp_path, [text], comment_type)
    markers = [(token.open, token.spelling) for _, token in found.markers]
    assert markers == ([] if expected is None else [expected])


def test_a_docstring_is_no_region_marker(tmp_path: Path) -> None:
    """A docstring is no comment, so a region token alone in one is no region marker."""
    analyse = _analyse(tmp_path, 'def f():\n    """@{"""\n', CommentType.python)
    (src_file,) = analyse.src_files
    found = file_runs(src_file.src_comments, src_file.lines, CommentType.python)
    assert found.markers == []
    assert found.runs == []


# --------------------------------------------------------------------------------------
# Attachment, merging and warnings


@pytest.mark.parametrize(
    ("source", "records", "warnings"),
    [
        pytest.param("/** F. */\nvoid f();\n", ["entity f"], [], id="function"),
        pytest.param(
            "class A {\n  /** M. */\n  void m();\n};\n",
            ["entity A::m"],
            [],
            id="method",
        ),
        pytest.param("/** A class. */\nclass A {};\n", ["entity A"], [], id="class"),
        pytest.param("void f(); ///< F.\n", ["entity f"], [], id="trailing_member"),
        pytest.param(
            "void f();\n///< F. @satisfies R\nvoid g();\n",
            [],
            ["doxygen_unattached 2"],
            id="member_alone",
        ),
        pytest.param(
            "/** The count. */\nint count;\n", ["entity count"], [], id="variable"
        ),
        pytest.param(
            "/** The count. @satisfies R */\nint count;\n",
            ["entity count"],
            [],
            id="variable_traced",
        ),
        pytest.param(
            "/// @satisfies R\n#define X 1\n", ["entity X"], [], id="macro_traced"
        ),
        pytest.param(
            "/// @ingroup g\ntypedef int T;\n", ["entity T"], [], id="typedef_ingroup"
        ),
        pytest.param(
            "/// @need_id X\nint v;\n", ["entity v"], [], id="need_id_variable"
        ),
        pytest.param(
            "struct S { int a; };\n/// @satisfies R\nenum { A, B } e;\n",
            ["entity e"],
            [],
            id="variable_of_an_anonymous_enum",
        ),
        pytest.param(
            "/** S. */\nstruct S {\n  int a; ///< A. @satisfies R\n};\n",
            ["entity S"],
            [],
            id="member_of_a_documented_struct",
        ),
        pytest.param(
            "struct S {\n  int a; ///< A. @satisfies R\n};\n",
            [],
            ["doxygen_unattached 2"],
            id="member_of_an_undocumented_struct",
        ),
        pytest.param(
            "/** S. */\nstruct S {\n  int a; ///< A. @need_id X\n};\n",
            ["entity S"],
            ["doxygen_unattached 3"],
            id="member_with_an_id_lists_nothing",
        ),
        pytest.param(
            "/** C. */\nclass C {\n  /** E. */\n  enum E { A };\n};\n",
            ["entity C", "entity C::E"],
            [],
            id="nested_type",
        ),
        pytest.param(
            "void f() {\n  /// @satisfies R\n  #define L 1\n}\n",
            [],
            ["doxygen_unattached 2"],
            id="macro_inside_body",
        ),
        pytest.param(
            "M N int v; ///< V.\nint after;\n",
            [],
            ["doxygen_unparsed 1"],
            id="member_after_unparsed_code",
        ),
        pytest.param(
            "void f() {\n  /// @satisfies R\n  int x = 1;\n}\n",
            [],
            ["doxygen_unattached 2"],
            id="inside_body",
        ),
        pytest.param(
            "/// @satisfies R\n#if A\nvoid f();\n#endif\n",
            [],
            ["doxygen_unattached 1"],
            id="above_conditional",
        ),
        pytest.param(
            "/** @class A The A. */\nclass A {};\n",
            ["entity A"],
            [],
            id="structural_match",
        ),
        pytest.param(
            "/** @fn void g() The g. */\nvoid f();\n",
            [],
            ["doxygen_unsupported_block 1"],
            id="structural_other",
        ),
        pytest.param(
            "/** @file\n * The file. */\nvoid f();\n",
            ["file The file"],
            [],
            id="file_block",
        ),
        pytest.param("/** @{ */\nvoid f();\n/** @} */\n", [], [], id="grouping"),
        pytest.param(
            "void a(void); /** B. */\nvoid b(void);\n",
            ["entity b"],
            [],
            id="after_code_documents_the_next_entity",
        ),
        pytest.param(
            "namespace n { /** H. */\nvoid h(int);\n}\n",
            ["entity n::h"],
            [],
            id="after_a_brace_documents_the_first_entity_inside",
        ),
        pytest.param(
            "void a(void); /** @satisfies R */\n#if X\nvoid b(void);\n#endif\n",
            [],
            ["doxygen_unattached 1"],
            id="after_code_above_a_conditional",
        ),
        pytest.param(
            "struct A {\n  /** S. */\n  friend void swap(A &a, A &b);\n};\n",
            ["entity swap"],
            [],
            id="friend_function",
        ),
        pytest.param(
            "struct A {\n  /** @satisfies R */\n  friend class B;\n};\n",
            [],
            ["doxygen_unattached 2"],
            id="friend_class",
        ),
        pytest.param(
            "/** K and R. */\nint add(a, b)\n  int a;\n{\n  return a;\n}\n",
            [],
            ["doxygen_unparsed 1"],
            id="before_unparsed_code",
        ),
        pytest.param(
            "/** Fine. */\nvoid fine(void)\n{\n  x = = 1;\n}\n",
            ["entity fine"],
            [],
            id="an_error_deep_inside_attaches",
        ),
    ],
)
def test_attachment(
    tmp_path: Path, source: str, records: list[str], warnings: list[str]
) -> None:
    """One case per outcome: an entity block on a function, a method and a class; a
    trailing member comment on the function before it; a member comment alone on its
    row, which follows no member the attachment finds; a block above a variable, a macro
    and a typedef, each an entity of its own kind; a member of a documented struct, which
    its parent's record lists, one of an undocumented struct, warned when it holds a
    trace command, one holding ``@need_id``, which lists nothing; a type nested in a class,
    an entity; one inside a body (a macro there too); a member comment after code the
    parser could not read, which warns ``doxygen_unparsed`` about that code (not about the
    item after it); one rule 7 places above a conditional; a matching
    structural block, and one that names another entity; a file block; a grouping
    block. A block with code before it on its row documents the entity after it (or,
    after a namespace's ``{``, the first entity inside; above a conditional, nothing);
    a block before a ``friend`` documents the function it declares, named in its
    namespace, and one before a friend class nothing; a block before code the parser
    could not read warns ``doxygen_unparsed``, while an error deep inside a documented
    entity changes nothing."""
    analyse = _analyse(tmp_path, source, oneline=False, refs=False)
    assert _records(analyse) == records
    assert _warned(analyse) == warnings
    assert all(
        warning.type == MarkedContentType.doxygen_block for warning in analyse.warnings
    )


def test_blocks_on_one_entity_merge(tmp_path: Path) -> None:
    """A ``///`` run, a ``/** */`` block and a trailing member comment on one function are
    one record, the earlier's position and lines first, one empty line between (so a
    second ID command warns, and the first is read); a block with another between does
    not merge."""
    analyse = _analyse(
        tmp_path,
        "/// Brief.\n/** Details. @need_id A */\nvoid f(); ///< More. @need_id B\n",
        oneline=False,
        refs=False,
    )
    (block,) = analyse.doxygen_blocks
    assert (block.title, block.body, block.need_id) == (
        "Brief",
        "Details.\n\nMore.",
        "A",
    )
    assert block.source_map["start"]["row"] == 0
    assert _warned(analyse) == ["doxygen_need_id 3"]

    # Both runs lead ``f`` (the attachment passes over comments), but the grouping
    # block between them keeps them apart: two records.
    apart = _analyse(
        tmp_path, "/// A.\n/** @{ */\n/// B.\nvoid f();\n", oneline=False, refs=False
    )
    assert [block.title for block in apart.doxygen_blocks] == ["A", "B"]


def test_only_a_record_s_text_is_warned_about(tmp_path: Path) -> None:
    """The warnings of a block's own text are reported for a block that becomes a need,
    never for one that becomes none: an unattached block's empty trace and unterminated
    code are not warned about, only its loss."""
    read = _analyse(tmp_path, "/** @satisfies\n * @code x */\nvoid f();\n")
    assert [warning.sub_type for warning in read.warnings] == [
        "doxygen_empty_trace",
        "doxygen_unterminated",
    ]
    unread = _analyse(
        tmp_path, "void f() {\n/** @satisfies\n * @code x */\nint v;\n}\n"
    )
    assert [warning.sub_type for warning in unread.warnings] == ["doxygen_unattached"]


@pytest.mark.parametrize(
    ("source", "declaration", "definition", "linkage"),
    [
        pytest.param(
            "/** D. */\nint f(int a) { return a; }\n",
            "int f(int a)",
            True,
            "external",
            id="definition",
        ),
        pytest.param(
            "struct A { A(); int a; };\n/** C. */\nA::A() : a(1) {}\n",
            "A::A()",
            True,
            "external",
            id="constructor",
        ),
        pytest.param(
            "/** T. */\ntemplate <typename T>\nT max(T a, T b);\n",
            "template <typename T> T max(T a, T b);",
            False,
            "external",
            id="template",
        ),
        pytest.param(
            "/** S. */\nstatic void s(void);\n",
            "static void s(void);",
            False,
            "internal",
            id="static_function",
        ),
        pytest.param(
            "namespace {\n/** U. */\nvoid u();\n}\n",
            "void u();",
            False,
            "internal",
            id="unnamed_namespace",
        ),
        pytest.param(
            "struct A {\n  /** M. */\n  static void m();\n};\n",
            "static void m();",
            False,
            "external",
            id="static_member",
        ),
        pytest.param(
            "struct A { ~A(); };\n/** Gone. */\nA::~A() = default;\n",
            "A::~A() = default;",
            True,
            "external",
            id="defaulted_out_of_class",
        ),
        pytest.param(
            "struct A {\n  /** No copy. */\n  A(const A &) = delete;\n};\n",
            "A(const A &) = delete;",
            False,
            "external",
            id="deleted_in_class",
        ),
        pytest.param(
            "/** C. */\nint configure(int mode, // the mode\n              int flags);\n",
            "int configure(int mode, int flags);",
            False,
            "external",
            id="comments_leave",
        ),
    ],
)
def test_declaration_and_linkage(
    tmp_path: Path, source: str, declaration: str, definition: bool, linkage: str
) -> None:
    """The declaration rule on the shapes it names: a definition's head before its body,
    a constructor's before its initializer list, a template's from the ``template``
    keyword, a comment inside it left out; a static function and one in an unnamed
    namespace are internal, a static member function external. A defaulted or deleted
    function is a definition outside any class body, and a declaration in one."""
    analyse = _analyse(tmp_path, source, name="a.cpp", oneline=False, refs=False)
    block = analyse.doxygen_blocks[-1]
    assert (block.declaration, block.definition, block.linkage) == (
        declaration,
        definition,
        linkage,
    )


def test_python_blocks(tmp_path: Path) -> None:
    """Python: a ``!`` docstring documents its definition, a ``##`` run leads the
    definition after it, a ``!`` module docstring is a file block; a plain docstring is
    not read, and its one-line markers still are."""
    source = (
        '"""! The module."""\n\n## A function.\n# @satisfies R1\ndef f():\n    pass\n\n'
        'def g():\n    """! G does it."""\n\n'
        'def h():\n    """@Plain, IMPL_H, impl"""\n'
    )
    analyse = _analyse(tmp_path, source, CommentType.python, name="m.py")
    found = [
        (block.block, block.title, (block.scope or {}).get("mechanism"))
        for block in analyse.doxygen_blocks
    ]
    assert found == [
        ("file", "The module", None),
        ("entity", "A function", "leading"),
        ("entity", "G does it", "doc_comment"),
    ]
    assert analyse.doxygen_blocks[1].traces[0]["ids"] == ["R1"]
    assert analyse.doxygen_blocks[1].declaration == "def f()"
    assert analyse.doxygen_blocks[1].linkage is None
    assert [need.need["id"] for need in analyse.oneline_needs] == ["IMPL_H"]


@pytest.mark.parametrize(
    ("member", "signature"),
    [
        pytest.param("void M() { }", "()", id="no_parameters"),
        pytest.param("void M(Frame frame, int n = 3) { }", "(Frame, int)", id="types"),
        pytest.param(
            "void M(ref Frame frame, out int n, in long m) { }",
            "(ref Frame, out int, in long)",
            id="modifiers",
        ),
        pytest.param(
            "void M([NotNull] Dictionary<string,   int> d) { }",
            "(Dictionary<string, int>)",
            id="attribute_and_whitespace",
        ),
        pytest.param(
            "void M(int a, params  object[] rest) { }",
            "(int, params object[])",
            id="params_array",
        ),
        pytest.param("int this[int i] { get { return i; } }", "(int)", id="indexer"),
        pytest.param("int Count { get; set; }", None, id="property"),
    ],
)
def test_csharp_signature(tmp_path: Path, member: str, signature: str | None) -> None:
    """A C# member with a parameter list carries its parameters' modifiers and types as
    its signature, names, attributes and default values left out (a ``params`` array as
    ``params`` and its type), so documented overloads part by them (X4); a member
    without a parameter list has none."""
    analyse = _analyse(
        tmp_path,
        f"class A {{\n  /// <summary>M.</summary>\n  {member}\n}}\n",
        CommentType.cs,
    )
    (block,) = analyse.doxygen_blocks
    assert block.signature == signature


def test_only_a_real_docstring_is_read(tmp_path: Path) -> None:
    """Only a docstring, a module's, class's or function's first statement, is a block
    (X8): a later ``\"\"\"!`` string statement of a body is placed on nothing, and warns
    when it holds a trace command."""
    source = (
        'def f():\n    """! F."""\n    x = 1\n    """! Stray. @satisfies R"""\n'
        "    return x\n"
    )
    analyse = _analyse(tmp_path, source, CommentType.python, name="m.py")
    assert [(block.title, block.body) for block in analyse.doxygen_blocks] == [
        ("F", "")
    ]
    assert _warned(analyse) == ["doxygen_unattached 4"]


def test_csharp_and_vhdl_blocks(tmp_path: Path) -> None:
    """C# reads ``///`` and ``/** */``, its XML tags dropped; VHDL reads ``--!`` runs,
    and its ``doxygen_tag`` warning no longer fires on them."""
    cs = _analyse(
        tmp_path,
        "class A {\n  /// <summary>Gets the value.</summary>\n  int Get() { return 1; }\n}\n",
        CommentType.cs,
    )
    assert [block.title for block in cs.doxygen_blocks] == ["Gets the value"]
    vhdl = _analyse(
        tmp_path,
        "--! @brief The counter.\n--! @param clk the clock\nentity counter is\nend entity;\n",
        CommentType.vhdl,
    )
    assert [block.title for block in vhdl.doxygen_blocks] == ["The counter"]
    assert vhdl.warnings == []


# --------------------------------------------------------------------------------------
# Regions

RegionItems = list[tuple[GroupRole | RegionRole, list[str]]]
"""Items as a regions test writes them: each its role and its tokens, ``{`` or ``}``
(the ``@`` spelling) or a backslash and a brace."""

RECORD = RegionRole.RECORD
OTHER = RegionRole.OTHER
MEMBER = RegionRole.MEMBER_GROUP


def group(name: str) -> GroupRole:
    """A group block of the group ``name``."""
    return GroupRole(name)


_SPELLINGS = {"{": "@{", "}": "@}", "\\{": "\\{", "\\}": "\\}"}


def _regions(items: RegionItems) -> tuple[list[str | None], list[tuple[int, str]]]:
    """The region groups and the warnings (row and message) of ``items``, each on its own
    row (its index)."""
    found = doxygen.regions(
        [
            (
                role,
                [
                    RegionToken(token.endswith("{"), row, _SPELLINGS[token])
                    for token in written
                ],
            )
            for row, (role, written) in enumerate(items)
        ]
    )
    assert all(issue.code is IssueCode.REGION for issue in found.issues)
    return found.region_groups, [(issue.row, issue.message) for issue in found.issues]


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        pytest.param(
            [(group("g"), ["{"]), (RECORD, []), (OTHER, ["}"]), (RECORD, [])],
            [None, "g", "g", None],
            id="group_block_opens",
        ),
        pytest.param(
            [
                (group("g"), []),
                (OTHER, ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
                (RECORD, []),
            ],
            [None, None, "g", "g", None],
            id="bare_open_after_pending",
        ),
        pytest.param(
            [
                (group("g"), []),
                (OTHER, ["{"]),
                (OTHER, ["}"]),
                (OTHER, ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
            ],
            [None, None, "g", None, None, None],
            id="opener_clears_pending",
        ),
        pytest.param(
            [(OTHER, ["{"]), (RECORD, []), (OTHER, ["}"])],
            [None, None, None],
            id="bare_open_without_pending",
        ),
        pytest.param(
            [
                (group("g"), ["{"]),
                (MEMBER, ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
                (RECORD, []),
                (OTHER, ["}"]),
            ],
            [None, "g", "g", "g", "g", "g"],
            id="member_region_inside_module",
        ),
        pytest.param(
            [(group("g"), []), (MEMBER, ["{"]), (RECORD, []), (OTHER, ["}"])],
            [None, None, None, None],
            id="member_group_ignores_pending",
        ),
        pytest.param(
            [
                (group("outer"), ["{"]),
                (group("inner"), ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
                (RECORD, []),
                (OTHER, ["}"]),
            ],
            [None, "outer", "inner", "inner", "outer", "outer"],
            id="nested",
        ),
        pytest.param(
            [
                (group("g"), []),
                (RECORD, ["{"]),
                (RECORD, []),
                (RECORD, ["}"]),
                (RECORD, []),
            ],
            [None, None, "g", "g", None],
            id="own_region_does_not_hold_the_block",
        ),
        pytest.param(
            [
                (group("g"), []),
                (RECORD, []),
                (OTHER, ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
            ],
            [None, None, None, None, None],
            id="record_clears_pending",
        ),
        pytest.param(
            [
                (group("g"), []),
                (OTHER, []),
                (OTHER, ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
            ],
            [None, None, None, "g", "g"],
            id="other_keeps_pending",
        ),
        pytest.param(
            [
                (group("a"), []),
                (group("b"), []),
                (OTHER, ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
            ],
            [None, None, None, "b", "b"],
            id="later_group_replaces_pending",
        ),
        pytest.param(
            [(group("g"), ["{", "}"]), (RECORD, [])],
            [None, None],
            id="open_and_close_in_one_block",
        ),
        pytest.param(
            [
                (group("outer"), ["{"]),
                (GroupRole(None), ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
                (RECORD, []),
                (OTHER, ["}"]),
            ],
            [None, "outer", None, None, "outer", "outer"],
            id="nameless_group_shadows",
        ),
        pytest.param(
            [
                (group("outer"), ["{"]),
                (GroupRole(None), []),
                (OTHER, ["{"]),
                (RECORD, []),
                (OTHER, ["}"]),
                (OTHER, ["}"]),
            ],
            [None, "outer", "outer", None, None, "outer"],
            id="nameless_group_pending",
        ),
        pytest.param(
            [(group("g"), ["\\{"]), (RECORD, []), (OTHER, ["\\}"])],
            [None, "g", "g"],
            id="backslash_spelling",
        ),
    ],
)
def test_the_region_group_of_each_item(
    items: RegionItems, expected: list[str | None]
) -> None:
    """Each rule of the regions, one case per rule: a group block's own opening token; a
    bare one after a pending group (the group block without one sets it, the region's
    opener clears it); a bare one with nothing pending, which opens a member region; a
    member-group block's member region inside a module region (passed over, so its
    members keep the module's group); nesting; a block's own region does not hold it; an
    entity or file block clears the pending group, any other block does not; the group
    block of a nested group stands in the outer one; a group command naming no group
    shadows the region around it, pending or opened."""
    groups, issues = _regions(items)
    assert groups == expected
    assert issues == []


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        pytest.param(
            [(RECORD, ["}"])], [(0, "'@}' closes no open region")], id="unmatched"
        ),
        pytest.param(
            [(OTHER, ["\\}"])],
            [(0, "'\\}' closes no open region")],
            id="unmatched_backslash",
        ),
        pytest.param(
            [(group("g"), ["{"]), (RECORD, [])],
            [(0, "'@{' is not closed before the end of the file")],
            id="unclosed",
        ),
        pytest.param(
            [(OTHER, ["{"]), (OTHER, ["\\{"])],
            [
                (0, "'@{' is not closed before the end of the file"),
                (1, "'\\{' is not closed before the end of the file"),
            ],
            id="two_unclosed",
        ),
        pytest.param(
            [(OTHER, ["{"]), (OTHER, ["}", "}"]), (OTHER, ["{"])],
            [
                (1, "'@}' closes no open region"),
                (2, "'@{' is not closed before the end of the file"),
            ],
            id="unmatched_then_unclosed",
        ),
    ],
)
def test_region_warnings(items: RegionItems, expected: list[tuple[int, str]]) -> None:
    """The ``doxygen_region`` warnings, at the token and byte for byte: a closing token
    with no region open (it closes nothing, so the regions around it are not disturbed),
    and each opening token still open at the file's end, in source order, after the
    unmatched ones; each in the spelling it was written."""
    _, issues = _regions(items)
    assert issues == expected


def test_an_unmatched_close_disturbs_nothing() -> None:
    """An unmatched closing token leaves the open regions alone: the members after it are
    still in the region a later closing token closes."""
    groups, issues = _regions(
        [
            (RECORD, ["}"]),
            (group("g"), ["{"]),
            (RECORD, []),
            (OTHER, ["}"]),
            (RECORD, []),
        ]
    )
    assert groups == [None, None, "g", "g", None]
    assert len(issues) == 1


def test_no_items() -> None:
    """No items, no regions: an empty file."""
    assert doxygen.regions([]) == doxygen.Regions()


REGIONS_SOURCE = (
    "/** @defgroup g G */\n//@{\n/** In g. */\nvoid f();\n/** A declaration. @} */\n"
    "struct v;\n/** After. */\nvoid h();\n/** @} */\n"
)
"""A group block, a region marker opening its region, a block in it, a block above a
forward declaration (which documents nothing) closing it, a block after it and an
unmatched closing token in a grouping block."""


def test_regions_over_blocks_and_markers(tmp_path: Path) -> None:
    """The regions run over every block and region marker of the file in source order,
    whatever each yields: a plain-comment marker opens the pending group's region; a
    token in a block that yields no record (a forward declaration's) still counts,
    closing it; an
    unmatched token in a grouping block warns at its line; the claims cover the
    markers."""
    analyse = _analyse(tmp_path, REGIONS_SOURCE)
    assert [(block.title, block.region_group) for block in analyse.doxygen_blocks] == [
        ("G", None),
        ("In g", "g"),
        ("After", None),
    ]
    assert [
        (warning.sub_type, warning.lineno, warning.msg) for warning in analyse.warnings
    ] == [("doxygen_region", 9, "'@}' closes no open region")]
    assert analyse.oneline_needs == [], "the marker is claimed"


def test_the_regions_count_only_what_libclang_kept(tmp_path: Path) -> None:
    """Under ``[preprocessor]`` the regions run over the blocks read and the region
    markers kept only (asked here of the pass directly, so no libclang is needed): with
    the marker on row 1 not kept, nothing opens the pending group's region, so no block
    stands in it and the block's closing token on row 4 closes nothing; with the block
    on row 4 not kept as well, its token is no item either, and only the grouping
    block's on row 8 warns."""
    analyse = _analyse(tmp_path, REGIONS_SOURCE, oneline=False, refs=False)
    (src_file,) = analyse.src_files
    syntax = Syntax(
        trace_commands=(),
        reference_markers=(),
        language=CommentType.cpp,
        scope_language="cpp",
    )

    def extract(dropped: set[int]) -> doxygen.FileBlocks:
        return doxygen.extract_blocks(
            src_file,
            CommentType.cpp,
            syntax,
            {},
            lambda comment, following: analyse._doxygen_placement(
                comment, src_file.filepath, following
            ),
            lambda _: None,
            lambda comment: comment.node.start_point.row not in dropped,
        )

    without_marker = extract({1})
    assert [(block.title, block.region_group) for block in without_marker.blocks] == [
        ("G", None),
        ("In g", None),
        ("After", None),
    ]
    assert [(w.row, w.message) for w in without_marker.warnings] == [
        (4, "'@}' closes no open region"),
        (8, "'@}' closes no open region"),
    ]
    without_both = extract({1, 4})
    assert [block.title for block in without_both.blocks] == ["G", "In g", "After"]
    assert [(w.row, w.message) for w in without_both.warnings] == [
        (8, "'@}' closes no open region")
    ]


# --------------------------------------------------------------------------------------
# The one-line parser and the switch

PHANTOM = "/** @param a First operand, the augend */\nint add(int a, int b);\n"
"""A Doxygen comment whose ``@param`` line the one-line parser would read as a need."""


def test_without_the_switch_nothing_changes(tmp_path: Path) -> None:
    """Off, the one-line parser reads a Doxygen comment as it always did (its phantom
    need included), and no Doxygen record is made: the switch is the claim's only
    source."""
    off = _analyse(tmp_path, PHANTOM, doxygen_on=False)
    assert len(off.oneline_needs) == 1
    assert off.doxygen_blocks == []
    on = _analyse(tmp_path, PHANTOM)
    assert on.oneline_needs == []
    assert len(on.doxygen_blocks) == 1


@pytest.mark.parametrize(
    ("section", "oneline"),
    [
        pytest.param({}, ["IMPL_P"], id="unset_reads_one_line_needs"),
        pytest.param({"get_oneline_needs": False}, [], id="false_reads_none"),
    ],
)
def test_the_one_line_switch_beside_doxygen_comments(
    tmp_path: Path, section: dict[str, Any], oneline: list[str]
) -> None:
    """A configuration file that does not set ``get_oneline_needs`` reads one-line
    needs (``generate_project_configs``); with ``get_doxygen_needs`` on, the claim keeps
    a Doxygen comment from the one-line parser all the same, while a plain comment keeps
    its one-line need. One that sets it to ``false`` reads none (#1889): the switch is
    honoured, in a build as in ``codelinks analyse``. References and Doxygen blocks are
    read in both."""
    projects: dict[str, Any] = {
        "p": {
            "source_discover": {"src_dir": str(tmp_path), "comment_type": "cpp"},
            "analyse": {
                **section,
                "get_need_id_refs": True,
                "get_doxygen_needs": True,
                "doxygen_needs": {"type": "dd", "trace_commands": ["satisfies"]},
            },
        }
    }
    generate_project_configs(projects)
    config = projects["p"]["analyse_config"]
    assert config.get_oneline_needs is bool(oneline)
    path = tmp_path / "a.h"
    path.write_text(
        PHANTOM + "/// @need-ids: REQ_9\nvoid g();\n// @Plain need, IMPL_P, impl\n",
        encoding="utf-8",
    )
    config.src_files = [path]
    config.src_dir = tmp_path
    analyse = SourceAnalyse(config)
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run(log_summary=False)
    assert [need.need["id"] for need in analyse.oneline_needs] == oneline
    assert [ref.need_ids for ref in analyse.need_id_refs] == [["REQ_9"]]
    assert len(analyse.doxygen_blocks) == 2


def test_the_multi_line_rows_are_no_block_lines(tmp_path: Path) -> None:
    """A multi-line need inside a Doxygen comment is a multi-line need, and its lines
    are not the block's; a reference in the comment is still read, and leaves the
    body."""
    source = (
        "/**\n * @param a First operand, the augend\n * @need-ids: REQ_9\n"
        " * @need req: Inside, MID\n * @endneed\n * Text.\n */\nint add(int a, int b);\n"
        "// @Plain need, IMPL_P, impl\nvoid g();\n"
    )
    analyse = _analyse(tmp_path, source, multiline=True)
    assert [need.need["id"] for need in analyse.oneline_needs] == ["IMPL_P"]
    assert [ref.need_ids for ref in analyse.need_id_refs] == [["REQ_9"]]
    assert len(analyse.multiline_needs) == 1
    (block,) = analyse.doxygen_blocks
    assert "endneed" not in block.body
    assert "REQ_9" not in block.body
    assert "Text." in block.body


# --------------------------------------------------------------------------------------
# Under ``[preprocessor]``: the libclang engine


def test_the_libclang_engine_reads_doxygen_blocks(tmp_path: Path) -> None:
    """Under ``[preprocessor]`` the Doxygen pass reads the file's tree-sitter parse: the
    block is read and attached, with its entity's scope, and the one-line parser, which
    reads libclang's comments, makes no phantom need from it."""
    pytest.importorskip("clang.cindex")
    analyse = _analyse(
        tmp_path, PHANTOM, name="a.cpp", preprocessor=PreprocessorConfig()
    )
    (block,) = analyse.doxygen_blocks
    assert block.scope is not None
    assert (block.scope["qualified_name"], block.scope["mechanism"]) == (
        "add",
        "doc_comment",
    )
    assert analyse.oneline_needs == []


ARMS = (
    "#ifdef VARIANT_A\n/** Variant A. @satisfies REQ_A */\nvoid a(void);\n"
    "#else\n/** Variant B. @satisfies REQ_B */\nvoid b(void);\n"
    "/** @satisfies REQ_V */\nstruct v;\n#endif\n"
    "/** Both. @satisfies REQ_BOTH */\nvoid both(void);\n"
)
"""A documented function in each arm of a conditional, a traced block above a forward
declaration (which documents nothing) in the ``#else`` arm, and a documented function
after it."""


@pytest.mark.parametrize(
    ("defines", "records", "warnings"),
    [
        pytest.param(["VARIANT_A=1"], ["entity a", "entity both"], [], id="first_arm"),
        pytest.param(
            [],
            ["entity b", "entity both"],
            ["doxygen_unattached 7"],
            id="else_arm",
        ),
    ],
)
def test_a_run_is_read_when_libclang_kept_its_first_comment(
    tmp_path: Path, defines: list[str], records: list[str], warnings: list[str]
) -> None:
    """A run is read only when libclang kept its first comment: a block in an arm the
    preprocessor skips is not read, and warns nothing (the traced block above the forward
    declaration warns only in the arm that is compiled); a block outside the conditional
    is always read."""
    pytest.importorskip("clang.cindex")
    analyse = _analyse(
        tmp_path,
        ARMS,
        oneline=False,
        refs=False,
        preprocessor=PreprocessorConfig(defines=defines),
    )
    assert _records(analyse) == records
    assert _warned(analyse) == warnings


SAME_ON_BOTH = (
    "/**\n * @param a First operand, the augend\n * @need-ids: REQ_9\n"
    " * @need req: Inside, MID\n * @endneed\n * Text.\n */\nint add(int a, int b);\n"
    "struct S {\n  void m(void); /* @Beside, IMPL_B, impl */ ///< The m.\n"
    "  int n; ///< @satisfies REQ_N\n};\n"
    "/// @brief Grouped. @{\nvoid g(void);\n/// @}\n"
    "//// @Four slashes, IMPL_F, impl\n// @Plain need, IMPL_P, impl\nvoid p(void);\n"
)
"""Comments of every kind the claims and the gate touch, and no conditional."""


def _extracted(analyse: SourceAnalyse) -> dict[str, Any]:
    """What an analysis extracted, as the engines must agree on it: the Doxygen
    records whole, and the other records but their scope (libclang's markers carry
    none)."""
    return {
        "blocks": [
            {key: value for key, value in block.to_dict().items() if key != "filepath"}
            for block in analyse.doxygen_blocks
        ],
        "oneline": [(need.need, need.source_map) for need in analyse.oneline_needs],
        "refs": [(ref.need_ids, ref.source_map) for ref in analyse.need_id_refs],
        "multiline": [need.source_map for need in analyse.multiline_needs],
        "warnings": _warned(analyse),
    }


def test_without_a_conditional_both_engines_extract_alike(tmp_path: Path) -> None:
    """With no arm to leave out, the libclang engine extracts what the tree-sitter engine
    does, its markers' scope aside: the same blocks, attached alike; the multi-line rows
    claimed in libclang's comments leave the same block lines; the one-line parser skips
    the same comments (a claim is a comment's, so the plain comment beside a member
    comment keeps its need); the same references are read."""
    pytest.importorskip("clang.cindex")
    (tmp_path / "ts").mkdir()
    (tmp_path / "lc").mkdir()
    on_tree_sitter = _analyse(tmp_path / "ts", SAME_ON_BOTH, multiline=True)
    on_libclang = _analyse(
        tmp_path / "lc",
        SAME_ON_BOTH,
        multiline=True,
        preprocessor=PreprocessorConfig(),
    )
    assert _extracted(on_libclang) == _extracted(on_tree_sitter)
    assert [need.need["id"] for need in on_libclang.oneline_needs] == [
        "IMPL_B",
        "IMPL_F",
        "IMPL_P",
    ]
    assert len(on_libclang.doxygen_blocks) == 3


@pytest.mark.parametrize(
    "line_break",
    [
        pytest.param(b"\r\n", id="crlf"),
        pytest.param(b"\r", id="cr"),
        pytest.param(b"\n\r", id="lf_cr"),
    ],
)
def test_both_engines_start_a_comment_alike(tmp_path: Path, line_break: bytes) -> None:
    """A comment starts at the same row and column in both engines' units: rows of the
    file with every CRLF, lone CR and LF counted as one line break (an LF then a CR is
    two, to clang as to the normalisation), columns in characters, a tab one of them,
    a byte order mark one character of the first row."""
    pytest.importorskip("clang.cindex")
    source = (
        "\ufeff/// A.\nvoid a(void);\n\t/// B.\nvoid b(void);\n"
        'void c(const char *s = "éé"); ///< C.\n'
    )
    path = tmp_path / "case.h"
    path.write_bytes(source.encode("utf-8").replace(b"\n", line_break))
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=[path],
            src_dir=tmp_path,
            comment_type=CommentType.cpp,
            get_oneline_needs=False,
            get_need_id_refs=False,
            get_doxygen_needs=True,
            doxygen_needs_config=convert_doxygen_needs_config({"type": "dd"}),
            preprocessor=PreprocessorConfig(),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run(log_summary=False)
    (source_file,) = analyse._doxygen_sources
    parsed = {
        (comment.node.start_point.row, comment.column)
        for comment in source_file.parsed.src_comments
    }
    assert set(source_file.kept) == parsed
    assert [block.title for block in analyse.doxygen_blocks] == ["A", "B", "C"]


def test_a_file_libclang_kept_no_comment_of_is_still_parsed(tmp_path: Path) -> None:
    """Every file the libclang engine reads is parsed for the Doxygen pass, one whose
    every comment is in a skipped arm too: none of its runs is read, and its definitions
    can be."""
    pytest.importorskip("clang.cindex")
    analyse = _analyse(
        tmp_path,
        "#if 0\n/** @satisfies REQ_X */\nvoid off(void);\n#endif\nvoid on(void);\n",
        preprocessor=PreprocessorConfig(),
    )
    assert analyse.src_files == []
    (source,) = analyse._doxygen_sources
    assert source.kept == {}
    assert len(source.parsed.src_comments) == 1
    assert source.tree.root_node.type == "translation_unit"
    assert analyse.doxygen_blocks == []
    assert analyse.warnings == []


def test_a_source_the_engine_skips_is_still_parsed(tmp_path: Path) -> None:
    """A compiled source the compilation database has no entry for, which no entry
    includes, is skipped by the libclang engine and keeps no comment; it is parsed for
    the Doxygen pass all the same, and none of its runs is read."""
    pytest.importorskip("clang.cindex")
    database = tmp_path / "compile_commands.json"
    entry = {"directory": str(tmp_path), "file": "other.c", "arguments": ["cc", "-c"]}
    database.write_text(json.dumps([entry]), encoding="utf-8")
    analyse = _analyse(
        tmp_path,
        "/** @brief Skipped. @satisfies REQ_X */\nvoid skipped(void);\n",
        name="case.c",
        preprocessor=PreprocessorConfig(compile_commands=database),
    )
    assert analyse.src_files == []
    (source,) = analyse._doxygen_sources
    assert (source.kept, len(source.parsed.src_comments)) == ({}, 1)
    assert analyse.doxygen_blocks == []


def test_the_switch_off_adds_nothing_under_libclang(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Off, the libclang engine parses no file with tree-sitter and places no comment, as
    before the pass existed; on, it parses each file once more, and places only the first
    comment of each candidate block (the pass's own placements)."""
    pytest.importorskip("clang.cindex")
    counts = {"parse": 0, "place": 0}
    parse_source, associate = utils.parse_source, utils.associate

    def counting_parse(*args: Any, **kwargs: Any) -> Any:
        counts["parse"] += 1
        return parse_source(*args, **kwargs)

    def counting_place(*args: Any, **kwargs: Any) -> Any:
        counts["place"] += 1
        return associate(*args, **kwargs)

    monkeypatch.setattr(utils, "parse_source", counting_parse)
    monkeypatch.setattr(utils, "associate", counting_place)
    source = _documented_header(20, guard=True)
    off = _analyse(
        tmp_path, source, doxygen_on=False, preprocessor=PreprocessorConfig()
    )
    assert counts == {"parse": 0, "place": 0}
    assert off._doxygen_sources == []
    assert len(off.oneline_needs) == 2
    on = _analyse(tmp_path, source, preprocessor=PreprocessorConfig())
    assert counts == {"parse": 1, "place": 20}
    assert len(on.doxygen_blocks) == 20
    assert len(on.oneline_needs) == 2


def test_the_warning_sub_types_are_the_issue_codes() -> None:
    """The twelve warning sub-types are ``WarningSubTypeEnum`` members whose values are
    the shared codes, after every earlier member, in ubCode's ``WarningKind`` order
    (``doxygen_unparsed`` its 30, the last three of round two after it, then package
    T's ``doxygen_doubtful``)."""
    members = [member.value for member in WarningSubTypeEnum]
    assert members[-12:] == [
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
    assert {code.value for code in doxygen.IssueCode} == set(members[-12:])


# --------------------------------------------------------------------------------------
# Preprocessor arms


def test_the_arms_are_read_from_the_directive_lines() -> None:
    """The arms are read from the directive lines of the text (so a conditional
    tree-sitter does not build still has its arms): ``#if``, ``#ifdef``, ``#ifndef``
    open one at arm 0, each ``#elif`` or ``#else`` (spaces after ``#`` allowed) moves to
    the next arm, ``#endif`` closes it, an unmatched ``#endif`` is passed over, and a
    directive line lies in the arm it ends; a ``#`` that does not start its line, or
    ``#include``, is no arm (X3; ubCode's case)."""
    source = (
        "a\n#if A\nb\n#  if B\nc\n#  endif\n# elif C\nd /* #if X */\n#else\ne\n"
        "#endif\n#endif\n#include <f.h>\nx = 1; #if\n"
    )
    assert doxygen.conditional_arms(source.split("\n")) == [
        (),
        (),
        ((1, 0),),
        ((1, 0),),
        ((1, 0), (3, 0)),
        ((1, 0), (3, 0)),
        ((1, 0),),
        ((1, 1),),
        ((1, 1),),
        ((1, 2),),
        ((1, 2),),
        (),
        (),
        (),
        (),
    ]


@pytest.mark.parametrize(
    ("a", "b", "separate"),
    [
        pytest.param([(1, 0)], [(1, 1)], True, id="two_arms"),
        pytest.param([(1, 0), (3, 0)], [(1, 1)], True, id="nested_in_one_arm"),
        pytest.param([(1, 0), (3, 0)], [(1, 0)], False, id="inner_and_outside_it"),
        pytest.param([(1, 0)], [(5, 0)], True, id="t3_two_conditionals"),
        pytest.param(
            [(1, 0), (3, 0)],
            [(1, 0), (7, 1)],
            True,
            id="t3_two_conditionals_in_one_arm",
        ),
        pytest.param([(1, 0)], [(1, 0)], False, id="one_arm"),
        pytest.param([], [(1, 0)], False, id="outside"),
        pytest.param([], [], False, id="both_outside"),
    ],
)
def test_separate_arms(
    a: list[tuple[int, int]], b: list[tuple[int, int]], separate: bool
) -> None:
    """T3: two blocks stand in separate arms when each stands in an arm the other does
    not: sibling arms of one conditional, or arms of two conditionals; never one in an
    arm and one outside it, or deeper in the same arm."""
    assert doxygen.separate_arms(a, b) is separate
    assert doxygen.separate_arms(b, a) is separate


def test_the_same_entity_in_sibling_arms_is_one(tmp_path: Path) -> None:
    """The same entity documented in sibling arms of one conditional is one (X3): the
    first block makes its record, the later one makes none and warns nothing (its empty
    trace included), but its region token still counts, closing the region the first
    opened; in a C file the signature is not compared."""
    source = (
        "/** @defgroup g G */\n#if A\n/** One. @{ */\nvoid *f(unsigned n);\n#else\n"
        "/** Two. @satisfies @} */\nvoid *f(unsigned long n);\n#endif\n"
    )
    analyse = _analyse(tmp_path, source, name="m.c", oneline=False, refs=False)
    assert [(block.title, block.region_group) for block in analyse.doxygen_blocks] == [
        ("G", None),
        ("One", None),
    ]
    assert _warned(analyse) == []
    # the same two blocks in one arm are two entities, which the plan reports
    one_arm = _analyse(
        tmp_path, source.replace("#else\n", ""), name="m.c", oneline=False, refs=False
    )
    assert [block.title for block in one_arm.doxygen_blocks] == ["G", "One", "Two"]


# --------------------------------------------------------------------------------------
# Cost


def _documented_header(functions: int, *, guard: bool) -> str:
    """A header of ``functions`` documented functions, each a ``///`` run of three lines
    above its prototype, and a plain marker comment above every tenth; inside an include
    guard, or at the top level."""
    parts = ["#ifndef GUARD_H\n#define GUARD_H\n"] if guard else []
    for index in range(functions):
        if index % 10 == 0:
            parts.append(f"// @Marker {index}, IMPL_{index}, impl\n")
        parts.append(
            f"/// @brief Function {index}.\n/// @param a The a.\n"
            f"/// @satisfies REQ_{index}\nint function_{index}(int a);\n\n"
        )
    if guard:
        parts.append("#endif\n")
    return "".join(parts)


@pytest.mark.parametrize("guard", [True, False], ids=["guard", "top"])
def test_each_comment_is_placed_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, guard: bool
) -> None:
    """One analysis places each comment at most once, the Doxygen pass included: the
    pass places only the first comment of a candidate block, and the other passes
    reuse that place, so turning it on places no comment more than turning it off.
    Counted, not timed."""
    calls = {"count": 0}
    associate = utils.associate

    def counting(*args: Any, **kwargs: Any) -> Any:
        calls["count"] += 1
        return associate(*args, **kwargs)

    monkeypatch.setattr(utils, "associate", counting)
    source = _documented_header(200, guard=guard)
    comments = sum(1 for line in source.splitlines() if line.startswith("//"))
    on = _analyse(tmp_path, source)
    places_on = calls["count"]
    calls["count"] = 0
    off = _analyse(tmp_path, source, doxygen_on=False)
    places_off = calls["count"]
    assert len(on.doxygen_blocks) == 200
    assert len(on.oneline_needs) == len(off.oneline_needs) == 20
    assert places_on == places_off <= comments


def _seconds(tmp_path: Path, functions: int) -> float:
    source = _documented_header(functions, guard=False)
    best = float("inf")
    for _ in range(3):
        start = time.perf_counter()
        _analyse(tmp_path, source)
        best = min(best, time.perf_counter() - start)
    return best


def test_placement_stays_linear_at_the_top_level(tmp_path: Path) -> None:
    """Eight times the documented functions at a file's top level (no include guard,
    so every comment's parent is the file, and rule 5 reads its header) cost about
    eight times as much, not sixty-four: the attachment reads the file's children only
    up to its first item. The bound leaves room for a noisy machine."""
    small = _seconds(tmp_path, 40)
    large = _seconds(tmp_path, 320)
    assert large < 24 * small, f"{small:.3f} s for 40, {large:.3f} s for 320"


# --------------------------------------------------------------------------------------
# The build

DOXYGEN_PROJECT = """
[codelinks.projects.src.analyse]
get_doxygen_needs = true

[codelinks.projects.src.analyse.doxygen_needs]
type = "impl"
trace_commands = [{ command = "satisfies", link = "links" }]
"""

UNATTACHED = (
    "Doxygen comment documents no entity, file or group that becomes a need; "
    "its trace, group and ID commands are not read"
)


def test_the_build_reports_doxygen_warnings_under_their_codes(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    """A Sphinx build, which forces one-line needs on, makes no phantom need from a
    Doxygen comment once ``get_doxygen_needs`` is on, and reports a Doxygen warning at
    its line, its code leading the message, typed ``codelinks.<code>``."""
    _project(
        tmp_path,
        toml_extra=DOXYGEN_PROJECT,
        files={
            "src/refs.cpp": "// @need-ids: REQ_001\nvoid implements_a() {}\n",
            "src/x.cpp": PHANTOM + "/// @satisfies REQ_001\nstruct v;\n",
        },
    )
    app = _build(tmp_path, make_app)

    suffix = " [codelinks.doxygen_unattached]" if _SHOWS_WARNING_TYPES else ""
    assert build_warnings(app) == [
        f"src/x.cpp:3: WARNING: doxygen_unattached: {UNATTACHED}{suffix}"
    ]
    # the phantom need ``param a First operand`` / ``the augend`` is not made
    assert not [
        need_id
        for need_id, need in _json(app)["needs"].items()
        if "augend" in need_id or need["title"].startswith("param")
    ]


@pytest.mark.parametrize(
    ("source", "oneline", "refs", "expected"),
    [
        pytest.param(
            "/// @Do it, IMPL_1, impl\n/// @brief B.\nvoid f(void);\n",
            True,
            True,
            [1],
            id="a_marker_line_warns",
        ),
        pytest.param(
            "/// @Do it, IMPL_1, impl\n/// @brief B.\nvoid f(void);\n",
            False,
            True,
            [],
            id="one_line_needs_off",
        ),
        pytest.param(
            "/// @brief B.\n/// @param a First, the augend\nvoid f(int a);\n",
            True,
            True,
            [],
            id="a_command_line_is_none",
        ),
        pytest.param(
            "/// @brief B.\n/// @need-ids: REQ_1, REQ_2\nvoid f(void);\n",
            True,
            True,
            [],
            id="a_reference_line_is_none",
        ),
        pytest.param(
            "/// @brief B.\n/// Text with a comma, but no start sequence\nvoid f(void);\n",
            True,
            True,
            [],
            id="prose_is_none",
        ),
        pytest.param(
            "/// @Lost, IMPL_2, impl\nstruct lost;\n",
            True,
            True,
            [1],
            id="a_block_that_makes_no_need_warns_too",
        ),
    ],
)
def test_a_one_line_need_in_a_doxygen_comment_is_warned(
    tmp_path: Path, source: str, oneline: bool, refs: bool, expected: list[int]
) -> None:
    """With one-line needs on, a line of a Doxygen comment the one-line grammar reads as
    a need, and whose first text is no command, warns ``doxygen_oneline_ignored`` at its
    line, whatever the block yields (decision Y6; review T-2, where switching Doxygen
    needs on dropped such needs silently); a reference line, a command line, prose and
    one-line needs off warn nothing."""
    read = _analyse(tmp_path, source, oneline=oneline, refs=refs)
    assert [
        warning.lineno
        for warning in read.warnings
        if warning.sub_type == "doxygen_oneline_ignored"
    ] == expected


# --------------------------------------------------------------------------------------
# Package Z: conditional groups and the recovery copy


@pytest.mark.parametrize(
    ("text", "groups"),
    [
        pytest.param("int a;\n", [], id="none"),
        pytest.param(
            "#if A\nint a;\n#elif B\nint b;\n#else\nint c;\n#endif\n",
            [(((0, 0), (2, 2), (4, 4), (6, 6)), True, 6)],
            id="three_arms",
        ),
        pytest.param(
            "#ifdef A\n#ifndef B\nint b;\n#endif\n#endif\n",
            [(((0, 0), (4, 4)), True, 4), (((1, 1), (3, 3)), True, 3)],
            id="nested_outer_first",
        ),
        pytest.param(
            "#endif\n# if A\nint a;\n", [(((1, 1),), False, 3)], id="unmatched_and_open"
        ),
        pytest.param(
            "#if defined(A) && \\\n    defined(B)\nint a;\n#endif\n",
            [(((0, 1), (3, 3)), True, 3)],
            id="continued_directive",
        ),
        pytest.param(
            "#define S(x) \\\n  #x\n#if A\n#endif\n",
            [(((2, 2), (3, 3)), True, 3)],
            id="continuation_row_is_no_directive",
        ),
    ],
)
def test_conditional_groups(text: str, groups: list[Any]) -> None:
    """A file's conditional groups, read from the same directive lines as the arms: each
    directive line as the rows it spans (a row ending in a backslash continues it, and a
    continued row is no directive of its own), whether an ``#endif`` closes the group,
    and its last row; outer groups first; an ``#endif`` with nothing open passed over, a
    group left open running to the file's end."""
    found = doxygen.conditional_groups(text.split("\n"))
    assert [(group.directives, group.closed, group.end) for group in found] == groups


def test_a_groups_arms_are_its_rows_between_directives() -> None:
    """An arm spans the rows after the directive line that starts it up to the next
    directive line of its group; the last arm of an open group runs to its end."""
    (group,) = doxygen.conditional_groups(
        ["#if A \\", "  && B", "int a;", "#else", "int b;", "int c;"]
    )
    assert group.arms == 2
    assert [list(group.arm_rows(arm)) for arm in range(group.arms)] == [[2], [4, 5]]


def test_conditional_arms_keep_a_continued_rows_in_its_arm() -> None:
    """The arms of a row are unchanged by the continuation rule but for a directive's
    continued rows, which stand in the arm the directive starts."""
    rows = doxygen.conditional_arms(
        ["#if A \\", "  && B", "int a;", "#endif", "int z;"]
    )
    assert rows == [(), ((0, 0),), ((0, 0),), ((0, 0),), ()]


def _parse(text: str) -> Any:
    parser, _ = utils.init_tree_sitter(CommentType.cpp)
    return parser.parse(text.encode())


SPLIT = (
    "#if UDP\n"
    "void a(int p)\n{\n#if V6\n  if (p) {\n#endif\n    p = 1;\n#if V6\n  }\n#endif\n}\n"
    "void b(int p)\n{\n#if V6\n  if (p) {\n#endif\n    p = 2;\n#if V6\n  }\n#endif\n}\n"
    "#endif\n"
)
"""Two functions whose braces conditional groups split, in a file-wide conditional:
tree-sitter loses both."""


def test_the_recovery_copy_reads_each_breaking_group_by_one_arm() -> None:
    """A group whose rows hold an error row breaks the parse: its directive lines are
    blanked, byte for byte (the copy keeps the file's length and every row), and the
    copy parses with no error."""
    source = SPLIT.encode()
    tree = _parse(SPLIT)
    assert tree.root_node.has_error
    copy = doxygen.recovery_copy(source, tree.root_node, SPLIT.split("\n"))
    assert copy is not None
    assert len(copy.text) == len(source)
    assert copy.text.count(b"\n") == source.count(b"\n")
    assert copy.blanked == {0, 3, 5, 7, 9, 13, 15, 17, 19, 21}
    assert not _parse(copy.text.decode()).root_node.has_error


def test_the_copy_blanks_the_files_own_bytes() -> None:
    """U3: the copy blanks each directive line at its byte offsets in the file as
    written, also after bytes that are no UTF-8 (a Latin-1 ``°`` and ``é`` in a
    comment), which the rows read as replacement characters of another length."""
    source = b"/* Temp in \xb0C, caf\xe9 */\n" + SPLIT.encode()
    tree = _parse_bytes(source)
    lines = source.decode("utf-8", errors="replace").split("\n")
    copy = doxygen.recovery_copy(source, tree.root_node, lines)
    assert copy is not None
    assert len(copy.text) == len(source)
    assert copy.text.startswith(
        b"/* Temp in \xb0C, caf\xe9 */\n       \nvoid a(int p)\n"
    )
    assert copy.blanked == {1, 4, 6, 8, 10, 14, 16, 18, 20, 22}
    assert not _parse_bytes(copy.text).root_node.has_error


def _parse_bytes(source: bytes) -> Any:
    parser, _ = utils.init_tree_sitter(CommentType.cpp)
    return parser.parse(source)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("#if A\nint a;\n#endif\n", id="no_error"),
        pytest.param("int add(a, b)\n  int a;\n{\n  return a;\n}\n", id="no_group"),
        pytest.param(
            "#if A\nint a;\n#endif\nint add(a, b)\n  int a;\n{\n  return a;\n}\n",
            id="a_group_away_from_the_error",
        ),
    ],
)
def test_no_copy_without_a_breaking_group(text: str) -> None:
    """A parse without an error, or whose errors no conditional group touches, gives no
    copy: the file is read as it is, so no result of such a file changes."""
    tree = _parse(text)
    assert (
        doxygen.recovery_copy(text.encode(), tree.root_node, text.split("\n")) is None
    )


def test_a_group_whose_conditional_node_holds_an_error_breaks_the_parse() -> None:
    """``#ifdef __cplusplus`` / ``extern "C" {`` / ``#endif`` holds no error row, but the
    conditional node the parse built on its opening line reaches past it and holds the
    error the closing group's ``}`` causes: both groups are read by their arm, and the
    copy parses."""
    text = (
        '#ifdef __cplusplus\nextern "C" {\n#endif\nvoid f(void);\n'
        "#ifdef __cplusplus\n}\n#endif\n"
    )
    tree = _parse(text)
    copy = doxygen.recovery_copy(text.encode(), tree.root_node, text.split("\n"))
    assert copy is not None
    assert copy.blanked == {0, 2, 4, 6}
    assert not _parse(copy.text.decode()).root_node.has_error


def test_the_longest_arm_is_read() -> None:
    """A breaking group is read by its arm with the most rows, the first on a tie; its
    other arms are blanked with its directive lines, a group inside them too."""
    text = (
        '#if ROM\n#include "rom.h"\n#else\n'
        "void a(int p)\n{\n#if V6\n  if (p) {\n#endif\n    p = 1;\n#if V6\n  }\n#endif\n}\n"
        "#endif\n"
    )
    tree = _parse(text)
    copy = doxygen.recovery_copy(text.encode(), tree.root_node, text.split("\n"))
    assert copy is not None
    assert 1 in copy.blanked, "the #include arm is not read"
    assert 3 not in copy.blanked, "the #else arm is"
    tie = "#if A\nint a;\n#else\nint b;\n#endif\nint add(a)\n{\n"
    (group,) = doxygen.conditional_groups(tie.split("\n"))
    assert doxygen._longest_arm(group, range(group.arms)) == 0


def test_under_the_preprocessor_the_kept_arm_is_read() -> None:
    """Under ``[preprocessor]`` the first arm holding a row a kept comment starts on is
    read, before the longest; with no such row, the longest."""
    text = (
        "#if UDP\n#ifdef A\nvoid a(int p)\n{\n#if V6\n  if (p) {\n#endif\n    p = 1;\n"
        "#if V6\n  }\n#endif\n}\n#else\n/** B. */\nvoid b(void);\n#endif\n#endif\n"
    )
    tree = _parse(text)
    lines = text.split("\n")
    kept = doxygen.recovery_copy(text.encode(), tree.root_node, lines, {13})
    assert kept is not None
    assert 13 not in kept.blanked and 2 in kept.blanked
    longest = doxygen.recovery_copy(text.encode(), tree.root_node, lines, set())
    assert longest is not None
    assert 2 not in longest.blanked and 13 in longest.blanked


def test_error_rows() -> None:
    """The rows of each ``ERROR`` node, from its start row to its end row, and a missing
    node's row; a parse with no error has none."""
    tree = _parse("int add(a, b)\n  int a;\n{\n  return a;\n}\n")
    spans = doxygen.error_rows(tree.root_node)
    assert spans
    assert all(start <= end for start, end in spans)
    assert doxygen.error_rows(_parse("int a;\n").root_node) == []


def _without_recovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """No file gets a recovery copy: the file's own parse reads everything."""
    monkeypatch.setattr(doxygen, "recovery_copy", lambda *_args, **_kwargs: None)


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            '#if UDP\n/** F. */\nvoid f(void)\n{\n  ERR("x", p, return;);\n}\n#endif\n',
            id="an_error_no_arm_removes",
        ),
        pytest.param(
            "struct pbuf {\n  LWIP_PBUF_CUSTOM_DATA\n};\n"
            "/** Helper struct for const-correctness only.\n */\n"
            "struct pbuf_rom {\n};\n#if LWIP_SUPPORT_CUSTOM_PBUF\n"
            "     ooseq queued pbufs now */ \\\n  pbuf_free_ooseq(); }}while(0)\n"
            "#else /* LWIP_TCP */\n",
            id="lwip_pbuf",
        ),
    ],
)
def test_a_copy_never_changes_a_clean_placement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    """W2: the copy is read per comment, only for a block the file's own parse reads
    badly and the copy reads well. A file whose copy reads nothing better (an error a
    macro makes, which no arm removes) has the records it has without the copy, and so
    does a file whose clean placements the copy would change (lwIP's ``pbuf.h``, where
    the copy nests ``pbuf_rom`` in ``pbuf``)."""
    (tmp_path / "on").mkdir()
    (tmp_path / "off").mkdir()
    with_copy = _records(_analyse(tmp_path / "on", source, name="a.c"))
    _without_recovery(monkeypatch)
    without = _records(_analyse(tmp_path / "off", source, name="a.c"))
    assert with_copy == without
    assert "entity pbuf::pbuf_rom" not in with_copy


def test_a_block_the_file_reads_badly_is_read_through_the_copy(tmp_path: Path) -> None:
    """W2: a block whose entity the file's parse loses (both functions of ``SPLIT``) is
    placed through the copy, where it reads well."""
    source = SPLIT.replace("void a(", "/** A. */\nvoid a(")
    assert _records(_analyse(tmp_path, source, name="a.c")) == ["entity a"]


@pytest.mark.parametrize(
    ("copied", "own", "taken"),
    [
        pytest.param("BROKEN", "NOTHING", True, id="an_entity_beats_nothing"),
        pytest.param("CLEAN", "NOTHING", True, id="a_clean_entity_beats_nothing"),
        pytest.param("CLEAN", "BROKEN", True, id="clean_beats_broken"),
        pytest.param(
            "NOTHING", "NOTHING", True, id="nothing_and_nothing_the_copy_warns"
        ),
        pytest.param("NOTHING", "BROKEN", False, id="nothing_never_beats_an_entity"),
        pytest.param("BROKEN", "BROKEN", False, id="a_tie_keeps_the_file"),
    ],
)
def test_when_the_copy_reading_is_taken(copied: str, own: str, taken: bool) -> None:
    """W2: a block the file's parse does not read cleanly is read through the copy when
    the copy reads it better (an entity or member beats nothing, one holding no error
    beats one holding an error), or when both read it as nothing (the copy decides what
    it warns); a tie between two entities keeps the file's reading, so no need the file
    makes is renamed."""
    reading = doxygen._Reading
    assert doxygen._reads_better(reading[copied], reading[own]) is taken


def _definition(row: int, column: int, *, error: bool, name: str = "f") -> Any:
    """A stand-in for a definition: where it starts, whether its node holds an error,
    and the function it names."""
    return SimpleNamespace(
        source_map={"start": {"row": row, "column": column}},
        tagged_scope=SimpleNamespace(has_error=error),
        scope={"qualified_name": name, "entity_kind": "function"},
        signature="()",
        name=f"{row}:{column}:{'error' if error else 'clean'}",
    )


def test_the_definitions_of_a_file_with_a_copy() -> None:
    """W2.5 as amended by T2: one definition per place one starts, ordered by it; where
    only one parse has one, that one; where both name the same function, the file's
    unless it holds an error. (Two that name different functions are judged by the
    copy's soundness, which a real parse decides: the next test.)"""
    own = [
        _definition(0, 0, error=False),
        _definition(5, 0, error=True),
        _definition(9, 0, error=True),
    ]
    copied = [
        _definition(0, 0, error=False),
        _definition(5, 0, error=False),
        _definition(7, 2, error=False),
    ]
    merged = analyse_module._merged_definitions(own, copied)
    assert [definition.name for definition in merged] == [
        "0:0:clean",
        "5:0:clean",
        "7:2:clean",
        "9:0:error",
    ]
    assert merged[0] is own[0]
    assert merged[1] is copied[1]
    assert analyse_module._merged_definitions(own, []) == own
    # without the copy's text to judge it by, a copy's definition that names another
    # function never replaces a clean one of the file
    renamed = [_definition(0, 0, error=False, name="ns::f")]
    assert analyse_module._merged_definitions(own[:1], renamed) == own[:1]


I2C_MIN = (
    '#include "i2c.h"\n\n#if DEVICE_I2C\n\nnamespace mbed {\n\n'
    "I2C::I2C(int sda, int scl) :\n#if DEVICE_I2C_ASYNCH\n    _irq(this),\n#endif\n"
    "    _hz(100000)\n{\n}\n\n"
    "void I2C::frequency(int hz)\n{\n    _hz = hz;\n}\n\n}\n\n#endif\n"
)
"""The acceptance test's ``i2c_min``: a ``.cpp`` file in an outer ``#if`` whose
constructor holds an ``#if`` in its initializer list."""


@pytest.mark.parametrize(
    ("source", "names"),
    [
        pytest.param(
            I2C_MIN, ["mbed::I2C::I2C", "mbed::I2C::frequency"], id="t1_i2c_min"
        ),
        pytest.param(
            "namespace n {\n#if A\nvoid f() {\n#else\nvoid f(int) {\n#endif\n}\n"
            "void g() {}\n}\n",
            # the #else arm's head is no arm the copy reads: the file's reading of it
            # stays, as every definition the copy has none for does
            ["n::f", "f", "n::g"],
            id="t2_split_function_braces",
        ),
    ],
)
def test_a_copy_names_the_definitions_the_file_misnames(
    tmp_path: Path, source: str, names: list[str]
) -> None:
    """T1/T2: where the file's own parse reads a definition cleanly but in the wrong
    scope (the outer ``#if`` cost it its namespace), the copy's sound reading of the
    same definition replaces it, so it pairs with its declaration."""
    path = tmp_path / "d.cpp"
    path.write_text(source)
    config = SourceAnalyseConfig(
        src_files=[path],
        src_dir=tmp_path,
        get_doxygen_needs=True,
        get_need_id_refs=False,
        get_oneline_needs=False,
        doxygen_needs_config=convert_doxygen_needs_config(
            {
                "type": "dd",
                "implementation": {"type": "u", "link": "l", "files": ["*.cpp"]},
            }
        ),
    )
    analyse = SourceAnalyse(config)
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run(log_summary=False)
    assert [d.scope["qualified_name"] for d in analyse.definitions] == names


@pytest.mark.parametrize(
    ("text", "decorators"),
    [
        pytest.param(
            "class MYLIB_API Widget {\n  public:\n    void draw();\n};\n",
            ["MYLIB_API"],
            id="class_head",
        ),
        pytest.param("struct API Point { int x; };\n", ["API"], id="struct_head"),
        pytest.param("union API U { int i; };\n", ["API"], id="union_head"),
        pytest.param(
            "class API Foo : public Base {\n  void f();\n};\n",
            ["API"],
            id="u4_base_clause",
        ),
        pytest.param(
            "class API Fooo : public Base {\n  void f();\n};\n",
            ["API"],
            id="u4_lengths_decide_nothing",
        ),
        pytest.param(
            "class API Fin final {\n  void f();\n};\n", ["API"], id="u4_final"
        ),
        pytest.param(
            "struct API ALIGNED(8) Point { int x; };\n",
            ["API", "ALIGNED(8)"],
            id="u4_two_decorators",
        ),
        pytest.param(
            "MYLIB_DECL\nclass Holder {\n  public:\n    int get();\n};\n",
            ["MYLIB_DECL"],
            id="macro_line",
        ),
        pytest.param(
            "EXPORT\n/** Held. */\nclass Holder {\n  void hold();\n};\n",
            ["EXPORT"],
            id="u4_comment_between_macro_line_and_class",
        ),
        pytest.param(
            "DECL(1)\nclass API H : public ns::B<T> {\n  int a;\n};\n",
            ["DECL(1)", "API"],
            id="u4_macro_line_and_a_decorator",
        ),
        pytest.param(
            "template <class T> class API Box {\n  T get();\n};\n",
            ["API"],
            id="u4_after_a_template_header",
        ),
        pytest.param(
            'DEPRECATED("x") void f(void);\n', ['DEPRECATED("x")'], id="call_like"
        ),
        pytest.param(
            "ALIGN(16) struct S { int a; };\n", ["ALIGN(16)"], id="call_before_a_struct"
        ),
        pytest.param(
            "class Plain {\n  public:\n    void run();\n};\n", [], id="plain_class"
        ),
        pytest.param(
            "class Foo final : public Base {\n  void f();\n};\n",
            [],
            id="u4_final_is_no_name",
        ),
        pytest.param(
            "enum class Colour : int { RED };\nenum struct Mode { A };\n",
            [],
            id="u4_enum_class",
        ),
        pytest.param(
            "struct point p = { 1, 2 };\nstruct point q { 1, 2 };\nstruct point r {};\n",
            [],
            id="u4_initialisers",
        ),
        pytest.param(
            "PACK_BEGIN\nstruct S {\n  FIELD(int a);\n} PACKED;\n",
            [],
            id="macro_line_before_a_struct",
        ),
        pytest.param(
            "struct s\n#if X\n{\n  int a;\n}\n#endif\n;\n",
            [],
            id="directive_between_name_and_body",
        ),
        pytest.param(
            '/* class API Foo { int a; }; */\nconst char *s = "class API Foo {";\n'
            "#define DECLARE class API Foo { int a; };\n",
            [],
            id="u4_never_in_comments_literals_or_directives",
        ),
        pytest.param(
            "int a; API\nclass Foo {\n  int b;\n};\nAPI class Bar {\n  int c;\n};\n",
            [],
            id="u4_a_macro_not_alone_on_its_line",
        ),
        pytest.param(
            "NAMESPACE_BEGIN\n/** Doc. */\nTPL_DECLARATION\nclass json // lint\n"
            "    : public base<T>\n{\n  int a;\n};\n",
            ["TPL_DECLARATION"],
            id="u4_after_another_macro_line",
        ),
        pytest.param(
            "REGISTER(x);\nvoid f(void);\n", [], id="statement_with_its_semicolon"
        ),
        pytest.param(
            "void f(void)\n{\n  INIT(1)\n  int a;\n}\n", [], id="inside_a_body"
        ),
        pytest.param("class A B {};\n", [], id="valid_variable"),
        pytest.param("friend class API;\nclass Fwd;\n", [], id="u4_declarations"),
        pytest.param("int add(a, b)\n  int a;\n{\n  return a;\n}\n", [], id="k_and_r"),
        pytest.param("", [], id="empty"),
    ],
)
def test_the_decorators_of_misread_heads(text: str, decorators: list[str]) -> None:
    """W1, U4: the decorators the copy blanks. A class, struct or union head is judged
    on its code tokens (never in a comment, a literal or a directive line), whatever
    their lengths: two or more words (each with a balanced argument list or none, the
    last without) before ``:``, ``final`` or ``{`` (with ``{``, a class body), every
    word but the name a decorator; or a macro alone on its line before ``class``, after
    the end of a statement, comments allowed between. A call-like macro the tree reads
    as a statement missing its ``;`` before a declaration is one too. No other shape
    gives one, so no other file gets a copy for it."""
    source = text.encode()
    heads = doxygen.misread_heads(source)
    spans = doxygen.decorator_spans(_parse(text).root_node, heads)
    assert [source[start:end].decode() for start, end in spans] == decorators


def test_a_copy_blanks_the_decorators_alone() -> None:
    """W1: a file whose parse misreads a head but holds no conditional group gets a copy
    with each decorator's bytes, but line feeds, made spaces: the file's length, rows
    and columns stay, and the copy parses the class."""
    text = 'class MYLIB_API Widget {\n  public:\n    int a;\n};\nDEPRECATED(\n  "x") void f(void);\n'
    source = text.encode()
    tree = _parse(text)
    spans = doxygen.decorator_spans(tree.root_node, doxygen.misread_heads(source))
    copy = doxygen.recovery_copy(source, tree.root_node, text.split("\n"), None, spans)
    assert copy is not None
    assert copy.blanked == frozenset()
    assert len(copy.text) == len(source)
    assert copy.text.count(b"\n") == source.count(b"\n")
    assert copy.text.startswith(b"class           Widget {")
    copied = _parse(copy.text.decode())
    assert not copied.root_node.has_error
    assert copied.root_node.children[0].type == "class_specifier"


@pytest.mark.parametrize(
    ("value", "start"),
    [
        pytest.param(b"10 // ten", 3, id="after_a_value"),
        pytest.param(b'"http://x//y" ///< doc', 14, id="not_in_a_string"),
        pytest.param(b"'/' //!< doc", 4, id="not_in_a_character"),
        pytest.param(b'"a\\"//" // c', 8, id="escaped_quote"),
        pytest.param(b"10 /* c */", None, id="block_comment"),
        pytest.param(b'"unterminated // c', None, id="unterminated_string"),
        pytest.param(b"a / b", None, id="division"),
        pytest.param(b"", None, id="empty"),
    ],
)
def test_where_a_line_comment_starts_in_a_macro_value(
    value: bytes, start: int | None
) -> None:
    """W9: the first ``//`` of a macro's value outside every string and character
    literal, a backslash escaping the byte after it in a literal."""
    assert doxygen.line_comment_start(value) == start


def test_the_member_comments_in_macro_values() -> None:
    """W9: each macro value's first line comment outside literals that opens with
    ``///<`` or ``//!<``, as its row and marker; a plain ``//`` or ``/**<`` is none, and
    only the first line comment of a value counts."""
    text = (
        "#define A 1 ///< A.\n"
        "#define B 2 // b ///< not first\n"
        "#define C(x) (x) //!< C.\n"
        "#define D 4 /**< D. */\n"
        '#define E "//" ///< E.\n'
    )
    assert doxygen.macro_value_comments(_parse(text).root_node) == [
        (0, "///<"),
        (2, "//!<"),
        (4, "///<"),
    ]


@pytest.mark.parametrize("depth", [1000, 5000])
def test_a_deep_tree_builds(tmp_path: Path, depth: int) -> None:
    """W4: no walk of the pass recurses on the tree's depth: a variable whose initializer
    nests ``depth`` braces deep is documented, its declaration cut, without a
    ``RecursionError``."""
    source = (
        "/// @brief Deep. @satisfies REQ_DEEP\n"
        f"int deep[] = {'{' * depth}1{'}' * depth};\n"
        "/// @brief After.\nvoid after(void);\n"
    )
    analyse = _analyse(tmp_path, source)
    assert _records(analyse) == ["entity deep", "entity after"]


def test_a_recovered_file_places_its_blocks_in_the_copy(
    tmp_path: Path,
) -> None:
    """The blocks of a file with a copy are placed in the copy's tree (its definitions
    are read there too, which the corpus cases ``z2_…`` pin); the claims and the one-line
    needs stay the file's own."""
    source = SPLIT.replace("void a(", "/** A. */\nvoid a(").replace(
        "void b(", "// @B need, IMPL_B, impl\nvoid b("
    )
    analyse = _analyse(tmp_path, source, name="c.c")
    assert _records(analyse) == ["entity a"]
    assert [need.need["id"] for need in analyse.oneline_needs] == ["IMPL_B"]


def test_data_entities_in_sibling_arms_have_no_signature(tmp_path: Path) -> None:
    """Same-named data entities in sibling arms of one conditional are one entity, even a
    function-pointer typedef whose declarator has a parameter list: a data entity has no
    pairing signature (section 4.3, "Arms")."""
    analyse = _analyse(
        tmp_path,
        "#if A\n/// One.\ntypedef void (*cb_t)(int);\n#else\n/// Two.\n"
        "typedef void (*cb_t)(long);\n#endif\n",
        oneline=False,
        refs=False,
    )
    assert [block.title for block in analyse.doxygen_blocks] == ["One"]


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["#if 0"], "0", id="zero"),
        pytest.param(["  #  if   1  "], "1", id="one_spaced"),
        pytest.param(["#elif 0"], "0", id="elif_zero"),
        pytest.param(["#if 0 // old code"], "0", id="line_comment"),
        pytest.param(["#if /* off */ 1 /* on */"], "1", id="block_comments"),
        pytest.param(["#if \\", "  0"], "0", id="continued"),
        pytest.param(["#if 0 /* the comment runs on"], "0", id="unterminated_comment"),
        pytest.param(["#if (0)"], None, id="parentheses_do_not_count"),
        pytest.param(["#if 0L"], None, id="suffix_does_not_count"),
        pytest.param(["#if 00"], None, id="leading_zero_does_not_count"),
        pytest.param(["#if false"], None, id="word_does_not_count"),
        pytest.param(["#ifdef 0"], None, id="ifdef_has_no_condition"),
        pytest.param(["#else"], None, id="else"),
        pytest.param(["#if 0 || 1"], None, id="expression"),
    ],
)
def test_constant_condition(lines: list[str], expected: str | None) -> None:
    """A directive line's condition is a constant only as the literal ``0`` or ``1`` of
    an ``#if`` or ``#elif``: its operand, read by the comment-aware lexer after the
    keyword over its continued rows, comments and splices removed and blank runs one
    space; parentheses, suffixes and expressions keep it no constant."""
    (line,) = doxygen._directive_lines(lines)
    assert doxygen.constant_condition(line.name, line.operand) == expected


BROKEN_ARM = "void f{n}(int p)\n{{\n#if V6\n  if (p) {{\n#endif\n    p = {n};\n#if V6\n  }}\n#endif\n}}\n"
"""A function whose braces two conditional groups split: an error the copy repairs."""


@pytest.mark.parametrize(
    ("text", "read"),
    [
        pytest.param(
            "#if 0\n"
            + BROKEN_ARM.format(n=1)
            + BROKEN_ARM.format(n=2)
            + "#else\n"
            + BROKEN_ARM.format(n=3)
            + "#endif\n",
            "f3",
            id="if_0_never_read_beside_a_shorter_arm",
        ),
        pytest.param(
            "#if 1\n"
            + BROKEN_ARM.format(n=1)
            + "#else\n"
            + BROKEN_ARM.format(n=2)
            + BROKEN_ARM.format(n=3)
            + "#endif\n",
            "f1",
            id="if_1_always_read_beside_a_longer_arm",
        ),
        pytest.param(
            "#if A\n"
            + BROKEN_ARM.format(n=1)
            + "#elif 1\n"
            + BROKEN_ARM.format(n=2)
            + "#else\n"
            + BROKEN_ARM.format(n=3)
            + BROKEN_ARM.format(n=4)
            + "#endif\n",
            "f2",
            id="elif_1_read",
        ),
        pytest.param(
            "#if 0\n" + BROKEN_ARM.format(n=1) + "#endif\n",
            "f1",
            id="a_lone_if_0_is_read",
        ),
    ],
)
def test_constant_conditions_decide_the_arm(text: str, read: str) -> None:
    """An arm an ``#if 0`` or ``#elif 0`` opens is never read while its group has another
    arm, even a shorter one; the first arm an ``#if 1`` or ``#elif 1`` opens is always
    read, even beside a longer one; a group that is only ``#if 0`` is read by that arm,
    the longest."""
    tree = _parse(text)
    lines = text.split("\n")
    copy = doxygen.recovery_copy(text.encode(), tree.root_node, lines)
    assert copy is not None
    kept = {
        line.split("(")[0].removeprefix("void ")
        for index, line in enumerate(lines)
        if line.startswith("void ") and index not in copy.blanked
    }
    assert kept == {read}


def test_under_the_preprocessor_the_kept_arm_beats_if_1() -> None:
    """Under ``[preprocessor]`` the arm holding a kept comment is read even when another
    arm is ``#if 1``."""
    text = (
        "#if 1\n"
        + BROKEN_ARM.format(n=1)
        + "#else\n/** K. */\n"
        + BROKEN_ARM.format(n=2)
        + "#endif\n"
    )
    tree = _parse(text)
    lines = text.split("\n")
    kept_row = lines.index("/** K. */")
    copy = doxygen.recovery_copy(text.encode(), tree.root_node, lines, {kept_row})
    assert copy is not None
    assert kept_row not in copy.blanked and 1 in copy.blanked


# --------------------------------------------------------------------------------------
# Package T: the brace depth arbitrates, decorators in class bodies, function bodies


def _node_at(source: bytes, marker: bytes) -> Any:
    """The outermost named node of a C++ parse of ``source`` that starts at ``marker``."""
    tree = _parse(source.decode())
    at = source.index(marker)
    node = tree.root_node.descendant_for_byte_range(at, at)
    while node.parent is not None and node.parent.start_byte == node.start_byte:
        node = node.parent
    return node


@pytest.mark.parametrize(
    ("source", "marker", "depth"),
    [
        pytest.param(
            b"namespace n {\nclass A {\n  void f();\n};\n}\n",
            b"void",
            2,
            id="t2_two_scopes",
        ),
        pytest.param(
            b'extern "C" {\nint g(void);\n}\n', b"int", 1, id="t2_a_linkage_body"
        ),
        pytest.param(b"void f() {\n  int x;\n}\n", b"int", 1, id="t2_a_function_body"),
        pytest.param(b"int x;\n", b"int", 0, id="t2_none"),
    ],
)
def test_the_tree_depth_counts_brace_scopes(
    source: bytes, marker: bytes, depth: int
) -> None:
    """T2: a node's tree depth is the number of its ancestors that are no ``ERROR`` node
    and open with a ``{`` the parser did not insert; it equals the text's depth there,
    so each of these nodes is consistent and sound."""
    node = _node_at(source, marker)
    assert doxygen.tree_depth(node) == depth
    assert doxygen.consistent(node, cpp_lexer.BraceDepth(source))
    assert doxygen.sound(node, cpp_lexer.BraceDepth(source))


def test_a_reading_the_parser_misplaces_is_not_consistent() -> None:
    """T2: where a struct's ``}`` is missing, the parser's recovery reads the next
    struct as a field of the first (outside any scope, in an ``ERROR``) and that
    struct's member at one scope where the text has two: neither node is consistent,
    so neither reading is ever taken over another. A struct after a complete one is."""
    broken = b"struct pbuf {\n  int a;\n\nstruct pbuf_rom {\n  int b;\n};\n"
    tree = _parse(broken.decode())
    depth = cpp_lexer.BraceDepth(broken)
    for marker, tree_depth, text_depth in (
        (b"struct pbuf_rom", 0, 1),
        (b"int b", 1, 2),
    ):
        at = broken.index(marker)
        node = tree.root_node.descendant_for_byte_range(at, at)
        while node.parent is not None and node.parent.start_byte == node.start_byte:
            node = node.parent
        assert (doxygen.tree_depth(node), depth.at(at)) == (tree_depth, text_depth)
        assert not doxygen.consistent(node, depth)
    whole = b"struct a {\n  int x;\n};\nstruct b {\n  int y;\n};\n"
    assert doxygen.consistent(_node_at(whole, b"int y"), cpp_lexer.BraceDepth(whole))


def test_an_inserted_node_does_not_make_a_reading_unsound() -> None:
    """T2: ``f(T x = {})`` makes the grammar insert a node, which holds no ``ERROR``
    node: the reading stays sound; an ``ERROR`` node makes it unsound."""
    good = b"class A {\n  static A make(L init = {}) {\n  }\n};\n"
    node = _node_at(good, b"static")
    assert node.has_error
    assert not doxygen.holds_error_node(node)
    assert doxygen.sound(node, cpp_lexer.BraceDepth(good))
    bad = b"class A {\n  int f(int a, ) ;\n};\n"
    broken = _node_at(bad, b"int f")
    assert doxygen.holds_error_node(broken) is broken.has_error


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            'class T {\n  DEPRECATED("6.0", "x")\n  int read() const;\n};\n',
            ['DEPRECATED("6.0", "x")'],
            id="t2_call_like",
        ),
        pytest.param(
            "class T {\n  WARN_UNUSED\n  static T make();\n};\n",
            ["WARN_UNUSED"],
            id="t2_alone_before_a_keyword",
        ),
        pytest.param(
            "class T {\n  WARN_UNUSED\n  DEPRECATED(1)\n  T make();\n};\n",
            ["WARN_UNUSED", "DEPRECATED(1)"],
            id="t2_alone_before_a_call_like_one",
        ),
        pytest.param(
            "class T {\n  PRIVATE_UNLESS_TESTED:\n  int x;\n};\n",
            ["PRIVATE_UNLESS_TESTED:"],
            id="t2_an_access_label",
        ),
        pytest.param(
            "struct L {\n  CHECK_VALUE\n  config_volatile int x;\n};\n",
            [],
            id="t2_a_macro_member_before_a_word",
        ),
        pytest.param(
            "struct L {\n  CHECK_VALUE /**< A check. */\n  volatile int x;\n};\n",
            [],
            id="t2_a_macro_member_with_a_member_comment",
        ),
        pytest.param(
            "struct L {\n  PACK_STRUCT_FIELD(u16_t len);\n};\n",
            [],
            id="t2_a_member_macro",
        ),
        pytest.param(
            "void f() {\n  DEPRECATED(1)\n  int x;\n}\n",
            [],
            id="t2_not_in_a_function_body",
        ),
        pytest.param(
            "namespace n {\nWARN_UNUSED\nstatic int g();\n}\n",
            [],
            id="t2_not_in_a_namespace",
        ),
        pytest.param(
            "class T {\n  int a; WARN_UNUSED\n  static T make();\n};\n",
            [],
            id="t2_not_after_code_on_its_row",
        ),
        pytest.param(
            'class T {\n  /* DEPRECATED("x") */\n  int read();\n};\n',
            [],
            id="t2_not_in_a_comment",
        ),
    ],
)
def test_the_decorators_of_class_bodies(source: str, expected: list[str]) -> None:
    """T2: a class body's decorators are read from its code tokens: a call-like macro
    alone on its rows before a member, a lone macro before a keyword or another
    decorator, a macro access label; never a member written as a macro, a macro in a
    function body or a namespace, after code on its row, or in a comment."""
    text = source.encode()
    assert [
        text[start:end].decode() for start, end in doxygen.member_decorators(text)
    ] == expected


@pytest.mark.parametrize(
    ("source", "bodies"),
    [
        pytest.param("void f() { a(); }\n", ["{ a(); }"], id="t2_a_function"),
        pytest.param(
            "int g() const noexcept { return 1; }\n",
            ["{ return 1; }"],
            id="t2_qualified",
        ),
        pytest.param(
            "A::A() : x(1) { y(); }\n", ["{ y(); }"], id="t2_after_an_initializer_list"
        ),
        pytest.param(
            "void f() { auto l = [](int a) { return a; }; }\n",
            ["{ auto l = [](int a) { return a; }; }"],
            id="t2_only_the_outermost",
        ),
        pytest.param("class Fin final { int f; };\n", [], id="t2_a_class_after_final"),
        pytest.param("struct S s = { 1, 2 };\n", [], id="t2_an_initializer"),
        pytest.param('extern "C" { int x; }\n', [], id="t2_a_linkage"),
        pytest.param("void f() {\n", ["{\n"], id="t2_unclosed_to_the_end"),
    ],
)
def test_the_function_bodies(source: str, bodies: list[str]) -> None:
    """T2: a ``{`` after a ``)`` or a function's qualifiers opens a function body, but
    not one that opens a class body; nested bodies are inside the outermost. The copy
    blanks their contents, which document nothing."""
    text = source.encode()
    assert [
        text[start : end + 1 if end < len(text) else end].decode()
        for start, end in doxygen.function_bodies(text)
    ] == bodies


def test_the_copy_blanks_function_bodies() -> None:
    """T2: a file whose parse holds an error gets a copy even without a breaking group or
    a decorator, its function bodies blanked: a statement macro the grammar cannot read
    there no longer breaks the class around it."""
    text = (
        "class V {\n  void check() {\n    JSON_TRY { run(); }\n"
        "    JSON_CATCH (E&) { }\n  }\n  int get();\n};\n"
    )
    tree = _parse(text)
    assert tree.root_node.has_error
    copy = doxygen.recovery_copy(text.encode(), tree.root_node, text.split("\n"))
    assert copy is not None
    rows = copy.text.decode().split("\n")
    assert rows[1] == "  void check() {"
    assert [row.strip() for row in rows[2:4]] == ["", ""]
    assert len(rows[2]) == len(text.split("\n")[2])
    assert not _parse(copy.text.decode()).root_node.has_error
    clean = "class V {\n  int get();\n};\n"
    assert doxygen.recovery_copy(clean.encode(), _parse(clean).root_node, []) is None
