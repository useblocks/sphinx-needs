# @Test suite for tree-sitter parsing utilities and language support, TEST_LANG_1, test, [IMPL_LANG_1, IMPL_EXTR_1]
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from tree_sitter import Node as TreeSitterNode
from tree_sitter import Parser, Query

from sphinx_codelinks.analyse import utils
from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.config import SourceAnalyseConfig
from sphinx_codelinks.source_discover.config import COMMENT_FILETYPE, CommentType


# The fixtures build the parsers the way analysis does, through init_tree_sitter.
@pytest.fixture(scope="session")
def init_cpp_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.cpp)


@pytest.fixture(scope="session")
def init_python_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.python)


@pytest.fixture(scope="session")
def init_csharp_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.cs)


@pytest.fixture(scope="session")
def init_yaml_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.yaml)


@pytest.fixture(scope="session")
def init_rust_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.rust)


@pytest.fixture(scope="session")
def init_typescript_tree_sitter() -> tuple[Parser, Query]:
    # A .tsx file: the TSX grammar, which the JSX fixtures below need
    return utils.init_tree_sitter(CommentType.ts, Path("fixture.tsx"))


@pytest.fixture(scope="session")
def init_go_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.go)


@pytest.fixture(scope="session")
def init_jsonc_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.jsonc)


@pytest.fixture(scope="session")
def init_bash_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.bash)


@pytest.fixture(scope="session")
def init_powershell_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.powershell)


def test_init_tree_sitter_powershell(init_powershell_tree_sitter):
    """Both PowerShell comment forms, ``#`` and ``<# #>``, are comment nodes."""
    parser, query = init_powershell_tree_sitter
    comments = utils.extract_comments(b"# a\n<# b #>\nfunction f { }\n", parser, query)
    assert comments
    assert [comment.text for comment in comments] == [b"# a", b"<# b #>"]


@pytest.mark.parametrize(
    "code",
    [
        # a here-string whose ``#`` line is not its first line
        b'$stub = @"\nfunction Test-It {\n# @Generated, IMPL_GEN, impl\n}\n"@\n',
        # an interpolating here-string
        b'$name = "px"\n$t = @"\nHello $name\n# @Interp, IMPL_INTERP, impl\n"@\n',
    ],
)
def test_a_hash_line_in_a_powershell_here_string_is_no_comment(
    code, init_powershell_tree_sitter
):
    """The grammar reads a ``#`` line inside an expandable here-string as a comment
    node; it is string content, so extraction leaves it out."""
    parser, query = init_powershell_tree_sitter
    comments = utils.extract_comments(code + b"# real\nfunction f { }\n", parser, query)
    assert comments
    assert [comment.text for comment in comments] == [b"# real"]


@pytest.mark.parametrize(
    "code",
    [
        # an ordinary double-quoted string that interpolates before its ``#`` line
        # and on it
        b'$c = "one $x\n# @Fake, ID_FAKE, impl $y\nthree"\n',
        # the interpolation first in the string
        b'$c = "$x\n# @Fake, ID_FAKE, impl $y\nthree"\n',
        # a subexpression is an interpolation too
        b'$c = "one $($x)\n# @Fake, ID_FAKE, impl $($y)\nthree"\n',
        # a string passed to a command, the ``#`` indented
        b'Write-Host "one $x\n    # @Fake $y, ID_FAKE, impl\nthree"\n',
        # the ``#`` on the interpolation's own line
        b'$c = "one $x # @Fake, ID_FAKE, impl $y\nthree"\n',
        # right after the interpolation: the comment node starts with its ``#``
        b'$c = "$x# @Fake, ID_FAKE, impl $y\nthree"\n',
    ],
)
def test_a_hash_line_in_an_interpolating_powershell_string_is_no_comment(
    code, init_powershell_tree_sitter
):
    """After an interpolation in a double-quoted string, the grammar may read a ``#``
    that follows it past whitespace alone as a comment node inside the string, as it
    does in a here-string: it is string content, never a marker."""
    parser, query = init_powershell_tree_sitter
    comments = utils.extract_comments(code + b"# real\nfunction f { }\n", parser, query)
    assert comments
    assert [comment.text for comment in comments] == [b"# real"]


@pytest.mark.parametrize(
    "code",
    [
        # the string's closing quote on the ``#`` line: the grammar's comment takes the
        # quote in and lands under an ERROR node, in no string
        b'$s = "one $x\n# @Fake, ID_F, impl"\n',
        b'$s = "one $x # @Fake, ID_F, impl"\n',
        b'Write-Host "$x\n    # @Fake, ID_F, impl"\n',
    ],
)
def test_a_powershell_comment_token_that_is_no_comment_is_left_out(
    code, init_powershell_tree_sitter
):
    """A PowerShell comment opens with ``#`` or ``<#``; the comment node the grammar
    makes of a ``#`` after an interpolation starts with the whitespace before it, and
    where it is in no string node (the string's quote is lost to it), it is still no
    comment of the file."""
    parser, query = init_powershell_tree_sitter
    comments = utils.extract_comments(code, parser, query) or []
    assert [c.text for c in comments if not (c.text or b"").startswith(b"#")] == []


@pytest.mark.parametrize(
    "code",
    [
        # a subexpression in a here-string is code
        b'$s = @"\n$( # in code\n 1 )\n"@\n',
        # and in an ordinary double-quoted string
        b'$s = "a $( # in code\n 1 ) b"\n',
    ],
)
def test_a_comment_in_a_powershell_subexpression_is_a_comment(
    code, init_powershell_tree_sitter
):
    """A comment inside ``$( … )`` is a comment of the code the string interpolates,
    not string content: it is kept, string or not around it."""
    parser, query = init_powershell_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert comments
    assert [comment.text for comment in comments] == [b"# in code"]


@pytest.fixture(scope="session")
def init_swift_tree_sitter() -> tuple[Parser, Query]:
    return utils.init_tree_sitter(CommentType.swift)


def _in_source_order(comments: list[TreeSitterNode] | None) -> list[bytes]:
    """The comments' texts in source order: a query's captures come in no set order."""
    return [c.text or b"" for c in sorted(comments or [], key=lambda c: c.start_byte)]


def test_init_tree_sitter_swift(init_swift_tree_sitter):
    """Swift's line comments (``//``, ``///``) are ``comment`` nodes and its block
    comments (``/* */``, ``/** */``) ``multiline_comment`` nodes; a nested block
    comment is one comment, as Swift reads it."""
    parser, query = init_swift_tree_sitter
    code = b"// a\n/// b\n/* c */\n/** d */\n/* e /* f */ g */\nfunc f() {}\n"
    comments = utils.extract_comments(code, parser, query)
    assert _in_source_order(comments) == [
        b"// a",
        b"/// b",
        b"/* c */",
        b"/** d */",
        b"/* e /* f */ g */",
    ]


@pytest.mark.parametrize(
    "code",
    [
        # the grammar reads a ``/*`` that opens a string's text as a comment node
        # inside the string
        b'let s = "/* @Fake, ID_FAKE, impl */"\n',
        b'let s = " /* @Fake, ID_FAKE, impl */"\n',
        b'f("/* @Fake, ID_FAKE, impl */")\n',
        # after an interpolation, the ``/*`` is in the string, not in the code
        b'let s = "\\(x) /* @Fake, ID_FAKE, impl */"\n',
        b'let s = #"\\#(x) /* @Fake, ID_FAKE, impl */"#\n',
        # a line of a multi-line string
        b'let s = """\n/* @Fake, ID_FAKE, impl */\n"""\n',
        # no comment node at all
        b'let s = "x /* @Fake, ID_FAKE, impl */"\n',
        b'let s = "// @Fake, ID_FAKE, impl"\n',
        b'let s = """\n// @Fake, ID_FAKE, impl\n"""\n',
        b'let s = #"// @Fake, ID_FAKE, impl"#\n',
        b'let s = "\\(x) // @Fake, ID_FAKE, impl"\n',
        b"let r = #/ab // @Fake, ID_FAKE, impl/#\n",
    ],
)
def test_a_comment_inside_a_swift_literal_is_no_comment(code, init_swift_tree_sitter):
    """``//`` and ``/* */`` inside a string or a regex literal are content, never a
    marker, even where the grammar parses a ``/* */`` there as a comment node."""
    parser, query = init_swift_tree_sitter
    comments = utils.extract_comments(code + b"// real\n", parser, query)
    assert _in_source_order(comments) == [b"// real"]


@pytest.mark.parametrize(
    "code",
    [
        b'let s = "\\(f(/* in code */ 1)) /* text */"\n',
        b'let s = #"\\#(f(/* in code */ 1)) /* text */"#\n',
        b'let s = """\n\\(f(/* in code */ 1))\n/* text */\n"""\n',
        # at the interpolation's own level, beside its expression: still code
        b'let s = "\\(x /* in code */) /* text */"\n',
        b'let s = "/* text */ \\(/* in code */ x)"\n',
        b'let s = "\\(a) \\(x /* in code */)"\n',
        b'let s = """\n\\(\n/* in code */\nx\n)\n/* text */\n"""\n',
        b'let s = #"\\#(x /* in code */) /* text */"#\n',
    ],
)
def test_a_comment_in_a_swift_interpolation_is_a_comment(code, init_swift_tree_sitter):
    """A comment inside a string's interpolation, ``\\( … )`` or a raw string's
    ``\\#( … )``, is in code, and kept; the string's own text is not."""
    parser, query = init_swift_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert _in_source_order(comments) == [b"/* in code */"]


def _swift_attached_to(
    source: str, parser: Parser, query: Query
) -> tuple[str, str, str] | utils.Unattached | None:
    """What the comment holding ``marker`` in the Swift ``source`` is attached to: the
    entity's node kind, its first line (stripped) and the mechanism;
    :attr:`~utils.Unattached.above_conditional` for nothing by rule 7, ``None`` for nothing by any other
    rule."""
    comments = utils.extract_comments(source.encode(), parser, query) or []
    marker = next(c for c in comments if b"marker" in (c.text or b""))
    association = utils.associate(marker, CommentType.swift)
    if association is None or isinstance(association, utils.Unattached):
        return association
    first_line = (association.node.text or b"").decode().splitlines()[0].strip()
    return association.node.type, first_line, association.mechanism


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # a block comment is a comment: trivia between a marker and its entity, ...
        pytest.param(
            "// marker\n/* note */\nfunc f() {}\n",
            ("function_declaration", "func f() {}", "leading"),
            id="block-comment-is-trivia",
        ),
        # ... part of the file header, ...
        pytest.param(
            "/* marker */\n\nfunc f() {}\n", None, id="block-comment-file-header"
        ),
        # ... and no code before a trailing marker
        pytest.param(
            "func f() {} /* note */ // marker\n",
            ("function_declaration", "func f() {}", "trailing"),
            id="block-comment-before-a-trailing-marker",
        ),
        # a shebang line is no item: the comments after it are the file header
        pytest.param(
            "#!/usr/bin/env swift\n// marker\n\nfunc main() {}\n",
            None,
            id="shebang-then-file-header",
        ),
        pytest.param(
            "#!/usr/bin/env swift\n// marker\nfunc main() {}\n",
            ("function_declaration", "func main() {}", "leading"),
            id="shebang-then-leading",
        ),
        # attributes and modifiers head their declaration
        pytest.param(
            "@MainActor // marker\npublic final class A {}\n",
            ("class_declaration", "@MainActor // marker", "leading"),
            id="marker-after-an-attribute-on-its-row",
        ),
        pytest.param(
            "class C {\n    @Published\n    // marker\n    var x = 1\n}\n",
            ("property_declaration", "@Published", "leading"),
            id="marker-between-an-attribute-and-its-property",
        ),
        pytest.param(
            "@available(iOS 15, *)\n/// marker\nfunc f() {}\n",
            ("function_declaration", "@available(iOS 15, *)", "doc_comment"),
            id="doc-comment-between-an-attribute-and-its-function",
        ),
        # a comment before a body's first statement leads it
        pytest.param(
            "func f() {\n    // marker\n    func local() {}\n}\n",
            ("function_declaration", "func local() {}", "leading"),
            id="marker-first-in-a-body-before-a-local-function",
        ),
        pytest.param(
            "func f() {\n    // marker\n    print(1)\n}\n",
            ("function_declaration", "func f() {", "enclosing"),
            id="marker-first-in-a-body-before-a-statement",
        ),
        # rule 7: directly above an ``#if`` among declarations
        pytest.param(
            "// marker\n#if DEBUG\nfunc f() {}\n#endif\n",
            utils.Unattached.above_conditional,
            id="above-if-at-file-level",
        ),
        pytest.param(
            "class C {\n    // marker\n    #if os(iOS)\n    func f() {}\n    #endif\n}\n",
            utils.Unattached.above_conditional,
            id="above-if-in-a-class-body",
        ),
        pytest.param(
            "/// marker\n// note\n#if DEBUG\nfunc f() {}\n#endif\n",
            utils.Unattached.above_conditional,
            id="above-if-past-another-comment",
        ),
        pytest.param(
            "// marker\n\n#if DEBUG\nfunc f() {}\n#endif\n",
            None,
            id="blank-line-before-if",
        ),
        pytest.param(
            "#if DEBUG\nfunc f() {}\n// marker\n#else\nfunc g() {}\n#endif\n",
            None,
            id="above-else-is-not-read",
        ),
        pytest.param(
            "func f() {\n    // marker\n    #if DEBUG\n    print(1)\n    #endif\n}\n",
            ("function_declaration", "func f() {", "enclosing"),
            id="above-if-in-a-function-body",
        ),
        pytest.param(
            "func f() {\n    class L {\n        // marker\n        #if DEBUG\n"
            "        func g() {}\n        #endif\n    }\n}\n",
            ("class_declaration", "class L {", "enclosing"),
            id="above-if-in-a-class-in-a-function-body",
        ),
        pytest.param(
            "#if DEBUG\n// marker\nfunc f() {}\n#endif\n",
            ("function_declaration", "func f() {}", "leading"),
            id="inside-if",
        ),
        # documentation comments
        pytest.param(
            "/// marker\n\nfunc f() {}\n",
            ("function_declaration", "func f() {}", "doc_comment"),
            id="doc-line-comment-exempt-from-the-file-header",
        ),
        pytest.param(
            "/** marker */\nfunc f() {}\n",
            ("function_declaration", "func f() {}", "doc_comment"),
            id="doc-block-comment",
        ),
        pytest.param(
            "//// marker\nfunc f() {}\n",
            ("function_declaration", "func f() {}", "leading"),
            id="four-slashes-is-no-doc-comment",
        ),
        pytest.param(
            "/*** marker */\nfunc f() {}\n",
            ("function_declaration", "func f() {}", "leading"),
            id="three-stars-is-no-doc-comment",
        ),
        # a marker in an accessor documents its property
        pytest.param(
            "struct S {\n    var p: Int {\n        get { 1 }\n        // marker\n"
            "        set {}\n    }\n}\n",
            ("property_declaration", "var p: Int {", "enclosing"),
            id="marker-between-accessors",
        ),
        # variables are no entities
        pytest.param("let x = 1 // marker\n", None, id="top-level-variable"),
    ],
)
def test_associate_swift(source, expected, init_swift_tree_sitter):
    """Swift's attachment: block comments are comments, attributes and modifiers head
    their declaration, a shebang line is no item, a comment before a body's first
    statement leads it, and rule 7 holds above an ``#if`` among declarations."""
    assert _swift_attached_to(source, *init_swift_tree_sitter) == expected


@pytest.mark.parametrize(
    ("code", "top_level"),
    [
        # after a declaration or an import, an ERROR takes in the statements before it
        (
            b"func a() {}\n/* @Block, ID_B, impl */ func b() {}\n",
            ["ERROR", "multiline_comment", "function_declaration"],
        ),
        (
            b"import A\n/** doc */ import B\n",
            ["ERROR", "multiline_comment", "import_declaration"],
        ),
        # after a statement ending in an expression, the comment and the code after it
        # on its row are read into that expression: a declaration there is lost
        (b"let x = 1\n/* c */ let y = 2\n", ["property_declaration"]),
        (b"var x = 1\n/* c */ func g() {}\n", ["property_declaration"]),
    ],
)
def test_a_swift_block_comment_before_code_on_its_row_is_a_grammar_error(
    code, top_level, init_swift_tree_sitter
):
    """A known tree-sitter-swift limitation (documented in ``analyse.rst``): at
    statement level, a block comment followed by code on its row is a syntax error,
    recovered in one of two ways. After a declaration or an import, an ``ERROR`` takes
    in the statements before it. After a statement that ends in an expression, the
    tree-sitter core (since 0.26) reads the comment and the code after it on its row
    into that expression, so the first statement spans both rows and a declaration
    after the comment is no entity. The comment is still captured either way, so its
    marker is extracted; what is lost is the attachment of the markers around it.
    When the grammar or the core changes this, this test fails: update the
    documentation."""
    parser, query = init_swift_tree_sitter
    tree = parser.parse(code)
    assert tree.root_node.has_error
    assert [child.type for child in tree.root_node.children] == top_level
    comments = utils.captured_comments(tree, query)
    assert [c.type for c in comments or []] == ["multiline_comment"]


def test_a_swift_string_opening_a_block_comment_hides_code_to_a_later_close(
    init_swift_tree_sitter,
):
    """A known tree-sitter-swift limitation (documented in ``analyse.rst``): a string
    whose text opens ``/*`` with a later ``*/`` in another string is parsed as one
    comment inside the string up to that ``*/``, with no syntax error: the code
    between, and its markers, are silently hidden. (A ``*/`` anywhere else leaves the
    string open, a syntax error that loses the code after it too.) When the grammar
    fixes this, this test fails: update the documentation."""
    parser, query = init_swift_tree_sitter
    code = b'let s = "/*"\n// @Hidden, ID_H, impl\nfunc f() {}\nlet t = "*/"\n'
    tree = parser.parse(code)
    assert not tree.root_node.has_error
    assert [child.type for child in tree.root_node.named_children] == [
        "property_declaration"
    ]
    assert utils.captured_comments(tree, query) == []


def test_a_swift_block_comment_in_a_type_body_is_no_grammar_error(
    init_swift_tree_sitter,
):
    """In a type's body, the same shape parses: the limitation is statement level."""
    parser, _ = init_swift_tree_sitter
    tree = parser.parse(b"class C {\n    func a() {}\n    /* c */ func b() {}\n}\n")
    assert not tree.root_node.has_error


def test_every_comment_type_is_wired():
    """A comment type is a ``CommentType`` member plus an entry in each of several
    tables; a member one of them misses fails here, rather than as a ``KeyError`` in
    discovery or as no scope at all."""
    members = set(CommentType)
    assert set(COMMENT_FILETYPE) == {member.value for member in members}
    # YAML and JSONC bind to data structures, not scopes (find_associated_scope)
    assert set(utils.SCOPE_NODE_TYPES) == members - {
        CommentType.yaml,
        CommentType.jsonc,
    }
    assert set(utils.WRAPPER_TYPES) <= set(utils.ENTITY_NODE_TYPES)
    assert set(utils.TRIVIA_TYPES) <= set(utils.ENTITY_NODE_TYPES)
    for comment_type, predicates in utils.SCOPE_PREDICATES.items():
        assert set(predicates) <= utils.SCOPE_NODE_TYPES[comment_type]
    for member in members:
        utils.init_tree_sitter(member)


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                void dummy_func1(){
                }
            """,
            "void dummy_func1()",
        ),
        (
            b"""
                void dummy_func2(){
                }
                // @req-id: need_001
                void dummy_func1(){
                }
            """,
            "void dummy_func1()",
        ),
        (
            b"""
                void dummy_func1(){
                    a = 1;
                    /* @req-id: need_001 */
                }
            """,
            "void dummy_func1()",
        ),
        (
            b"""
                void dummy_func1(){
                    // @req-id: need_001
                    a = 1;
                }
                void dummy_func2(){
                }
            """,
            "void dummy_func1()",
        ),
    ],
)
def test_find_associated_scope_cpp(code, result, init_cpp_tree_sitter):
    parser, query = init_cpp_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.cpp
    )
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


#: What :func:`_attached_to` gives for a marker rule 7 attaches to nothing
ABOVE_CONDITIONAL = utils.Unattached.above_conditional


def _attached_to(
    source: str, parser: Parser, query: Query
) -> tuple[str, str, str] | utils.Unattached | None:
    """What the comment holding ``marker`` in the C++ ``source`` is attached to: the
    entity's node kind, its first line and the mechanism; :data:`ABOVE_CONDITIONAL`
    for nothing by rule 7, ``None`` for nothing by any other rule."""
    comments = utils.extract_comments(source.encode(), parser, query) or []
    marker = next(c for c in comments if b"marker" in (c.text or b""))
    association = utils.associate(marker, CommentType.cpp)
    if association is None or isinstance(association, utils.Unattached):
        return association
    first_line = (association.node.text or b"").decode().splitlines()[0]
    return association.node.type, first_line, association.mechanism


#: The conditionals a marker can stand directly above, each the body of a namespace or a
#: class with the marker as its first line: those that wrap one declaration, which the
#: marker documents ...
WRAPPING_ARMS = {
    "one-arm": "#if FEATURE_B\nvoid active() {}\n#endif\n",
    "ifdef": "#ifdef FEATURE_B\nvoid active() {}\n#endif\n",
    "ifndef": "#ifndef FEATURE_B\nvoid active() {}\n#endif\n",
    "else-same-function": (
        "#if FEATURE_B\nvoid active() { fast(); }\n"
        "#else\nvoid active() { slow(); }\n#endif\n"
    ),
    "declaration-only": "#if FEATURE_B\nvoid declared();\n#endif\n",
    "short-macro-after-the-parameters": (
        "#if FEATURE_B\nvoid declared(int a) EXPORT;\n#endif\n"
    ),
    "long-macro-after-the-parameters": (
        "#if FEATURE_B\nvoid declared(int a, char b)\n    PRIVILEGED_FUNCTION;\n#endif\n"
    ),
}

#: ... and those that do not, above which a marker is on nothing
CONDITIONAL_ARMS = {
    "two-functions": "#if FEATURE_B\nvoid active() {}\nvoid idle() {}\n#endif\n",
    "else-different-functions": (
        "#if FEATURE_B\nvoid active() {}\n#else\nvoid fallback() {}\n#endif\n"
    ),
    "elif": (
        "#if FEATURE_A\nvoid a() {}\n#elif FEATURE_B\nvoid b() {}\n"
        "#else\nvoid c() {}\n#endif\n"
    ),
    "else-without-a-name": (
        "#if FEATURE_B\nvoid active() {}\n#else\nFALLBACK(active);\n#endif\n"
    ),
    "else-with-a-word-too-many": (
        "#if FEATURE_B\nvoid active() {}\n#else OTHER\nvoid fallback();\n#endif\n"
    ),
    "cplusplus": "#ifdef __cplusplus\nvoid active() {}\n#endif\n",
    "macro-of-another-prototype-too": (
        "#if FEATURE_B\nvoid a(int a, char b) PRIVILEGED_FUNCTION;\n"
        "void b(int a, char b) PRIVILEGED_FUNCTION;\n#endif\n"
    ),
    "macro-with-arguments": (
        "#if FEATURE_B\nvoid a(int a, char b)\nREGISTER_IT_WITH_THIS(1);\n#endif\n"
    ),
}

#: The marker as the last line of an arm, directly above the next directive of the
#: same conditional
ARM_ENDINGS = {
    "above-else": (
        "#if FEATURE_B\nvoid active() {}\n// marker\n#else\nvoid fallback() {}\n#endif\n"
    ),
    "above-elif": (
        "#if FEATURE_A\nvoid a() {}\n// marker\n#elif FEATURE_B\nvoid b() {}\n#endif\n"
    ),
    "above-elifdef": (
        "#ifdef FEATURE_A\nvoid a() {}\n// marker\n#elifdef FEATURE_B\nvoid b() {}\n"
        "#endif\n"
    ),
    "above-endif": "#if FEATURE_B\nvoid active() {}\n// marker\n#endif\n",
    "above-endif-after-else": (
        "#if FEATURE_B\nvoid a() {}\n#else\nvoid b() {}\n// marker\n#endif\n"
    ),
}

CONTAINERS = {
    "namespace": ("namespace lib {\n", "}\n"),
    "class": ("class Widget {\n", "};\n"),
}


@pytest.mark.parametrize("container", list(CONTAINERS))
@pytest.mark.parametrize(
    "body",
    [
        *(
            pytest.param(f"// marker\n{arms}", id=name)
            for name, arms in CONDITIONAL_ARMS.items()
        ),
        *(pytest.param(body, id=name) for name, body in ARM_ENDINGS.items()),
        pytest.param(
            "/// marker\n" + CONDITIONAL_ARMS["two-functions"], id="doc-comment"
        ),
        pytest.param(
            "// marker\n// and its second line\n" + CONDITIONAL_ARMS["two-functions"],
            id="comment-run",
        ),
        pytest.param(
            "/* marker\n */\n" + CONDITIONAL_ARMS["two-functions"], id="block-comment"
        ),
        *(
            pytest.param(f"{opening} marker{end}\n" + WRAPPING_ARMS["one-arm"], id=name)
            for name, opening, end in (
                ("member-comment", "///<", ""),
                ("member-comment-bang", "//!<", ""),
                ("member-comment-block", "/**<", " */"),
                ("member-comment-block-bang", "/*!<", " */"),
            )
        ),
    ],
)
def test_marker_directly_above_a_conditional_is_on_nothing(
    container: str, body: str, init_cpp_tree_sitter: tuple[Parser, Query]
) -> None:
    """A marker directly above a preprocessor conditional's line, in a namespace or a
    class body, is attached to nothing, as clang attaches it: it would otherwise trace
    every unit of the container, whichever arm is compiled. ``#elif``, ``#else`` and
    ``#endif`` count as the opening directives do, and other comments may stand between
    when no blank line does. The exception is a conditional that wraps one declaration
    (the next test), which a member comment (``///<``) never documents."""
    head, tail = CONTAINERS[container]

    assert _attached_to(head + body + tail, *init_cpp_tree_sitter) is ABOVE_CONDITIONAL


#: What makes the grammar leave a stray directive below the marker as a bare token: an
#: error node around both, and the text before and after it
IN_AN_ERROR = {
    "file-level": ("}\n", ""),
    "class": ("class Widget {\n[[x]]\n", "};\n"),
    "struct": ("struct Widget {\n[[x]]\n", "};\n"),
}


@pytest.mark.parametrize("place", list(IN_AN_ERROR))
@pytest.mark.parametrize(
    "between",
    [
        pytest.param("#endif\n", id="endif"),
        pytest.param("#else\n", id="else"),
        pytest.param("#endif\n#endif\n", id="two-endifs"),
        pytest.param("#else\n#endif\n", id="else-and-endif"),
        pytest.param("// and more\n#endif\n", id="comment-then-endif"),
        pytest.param("#endif\n// and more\n", id="endif-then-comment"),
    ],
)
def test_marker_above_a_stray_directive_is_not_above_the_next_if(
    place: str, between: str, init_cpp_tree_sitter: tuple[Parser, Query]
) -> None:
    """The exception is read only where the conditional is the very next thing after the
    marker and the comments joined to it. A stray ``#endif`` or ``#else`` that the
    grammar leaves as a bare token is that next thing, so the marker is on nothing, and
    not on the declaration the ``#if`` after it wraps, which it was attached to."""
    head, tail = IN_AN_ERROR[place]
    wraps_one = "# if A\nvoid f(int a) {}\n#endif A\n"
    source = f"{head}// marker\n{between}{wraps_one}{tail}"

    assert _attached_to(source, *init_cpp_tree_sitter) is ABOVE_CONDITIONAL


#: Unfinished code whose error node holds the marker and the ``#if`` below it: the text
#: before the marker
UNFINISHED = {
    "file-level": "#ifdef B\n",
    "class": "class Widget {\n[[x]]\n",
    "struct": "struct Widget {\n[[x]]\n",
}


@pytest.mark.parametrize("place", list(UNFINISHED))
@pytest.mark.parametrize(
    "between",
    [
        pytest.param("", id="nothing"),
        pytest.param("// and more\n", id="comment"),
    ],
)
def test_marker_in_an_error_directly_above_an_if_documents_what_it_wraps(
    place: str, between: str, init_cpp_tree_sitter: tuple[Parser, Query]
) -> None:
    """The control of the test above: an error node around the marker is no reason to
    refuse. With nothing but a comment between the marker and its ``#if``, the marker is
    attached to the declaration the ``#if`` wraps."""
    wraps_one = "# if A\nvoid f(int a) {}\n#endif A\n"
    source = f"{UNFINISHED[place]}// marker\n{between}{wraps_one}"

    comments = utils.extract_comments(source.encode(), *init_cpp_tree_sitter) or []
    parent = comments[0].parent
    assert parent is not None
    assert parent.type == "ERROR", "the premise: the marker is in an error node"
    assert _attached_to(source, *init_cpp_tree_sitter) == (
        "function_definition",
        "void f(int a) {}",
        "leading",
    )


@pytest.mark.parametrize(
    "unfinished",
    [
        pytest.param("[[x]]\n", id="attribute"),
        pytest.param("template <class T>\nint\n", id="template-header"),
        pytest.param("using\nint\n", id="using"),
    ],
)
def test_marker_in_unfinished_code_above_a_conditional_is_on_nothing(
    unfinished: str, init_cpp_tree_sitter: tuple[Parser, Query]
) -> None:
    """A marker the grammar puts inside unfinished code is no sibling of the ``#if`` on
    the next line, which follows that code: it does not document what the ``#if``
    wraps."""
    source = f"int first;\n{unfinished}// marker\n#if A\nvoid f(int a);\n#endif\n"

    assert _attached_to(source, *init_cpp_tree_sitter) is ABOVE_CONDITIONAL


@pytest.mark.parametrize("container", list(CONTAINERS))
@pytest.mark.parametrize("arms", list(WRAPPING_ARMS))
@pytest.mark.parametrize(
    ("comment", "mechanism"),
    [
        pytest.param("// marker\n", "leading", id="comment"),
        pytest.param("/// marker\n", "doc_comment", id="doc-comment"),
        pytest.param(
            "// marker\n// and its second line\n", "leading", id="comment-run"
        ),
        pytest.param("/* marker\n */\n", "leading", id="block-comment"),
    ],
)
def test_marker_above_a_conditional_that_wraps_one_declaration_documents_it(
    container: str,
    arms: str,
    comment: str,
    mechanism: str,
    init_cpp_tree_sitter: tuple[Parser, Query],
) -> None:
    """Directly above an ``#if``, ``#ifdef`` or ``#ifndef`` whose first arm holds one
    declaration, and whose other arms declare nothing else, a marker is attached to that
    declaration as if the directive line were not there."""
    head, tail = CONTAINERS[container]
    source = head + comment + WRAPPING_ARMS[arms] + tail

    attached = _attached_to(source, *init_cpp_tree_sitter)
    assert isinstance(attached, tuple)
    kind, first_line, how = attached
    assert kind in ("function_definition", "declaration", "field_declaration")
    assert first_line == WRAPPING_ARMS[arms].splitlines()[1]
    assert how == mechanism


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            "struct S {\n// marker\n" + CONDITIONAL_ARMS["two-functions"] + "};\n",
            id="struct",
        ),
        pytest.param(
            "union U {\n// marker\n#if FEATURE_B\nint a;\nint c;\n#endif\nfloat b;\n};\n",
            id="union",
        ),
        pytest.param(
            "enum E {\n// marker\n#if FEATURE_B\nA,\nC,\n#endif\nB,\n};\n", id="enum"
        ),
        pytest.param(
            'namespace lib {\nextern "C" {\n// marker\n'
            + CONDITIONAL_ARMS["two-functions"]
            + "}\n}\n",
            id="extern-c-block-in-a-namespace",
        ),
    ],
)
def test_marker_directly_above_a_conditional_is_on_nothing_in_any_body(
    source: str, init_cpp_tree_sitter: tuple[Parser, Query]
) -> None:
    """Not only in a namespace or class body: anywhere outside a function's body, a
    struct, union or enum body and an ``extern "C"`` block included, a marker directly
    above a conditional is attached to nothing, where the struct, union or enum, or
    the namespace around the block, held it."""
    assert _attached_to(source, *init_cpp_tree_sitter) is ABOVE_CONDITIONAL


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "// marker\n" + CONDITIONAL_ARMS["two-functions"],
            ABOVE_CONDITIONAL,
            id="file-level-first",
        ),
        pytest.param(
            "void first() {}\n// marker\n" + CONDITIONAL_ARMS["two-functions"],
            ABOVE_CONDITIONAL,
            id="file-level-after-an-item",
        ),
        pytest.param(
            "// marker\n\n" + WRAPPING_ARMS["one-arm"], None, id="file-header"
        ),
        pytest.param("void first() {}\n// marker\n", None, id="file-level-at-the-end"),
        pytest.param(
            "void outer() {\n// marker\n#if FEATURE_B\nfast();\n#endif\n}\n",
            ("function_definition", "void outer() {", "enclosing"),
            id="function-body",
        ),
        pytest.param(
            "namespace lib {\nvoid outer() {\n// marker\n#ifdef FEATURE_B\nfast();\n"
            "#endif\n}\n}\n",
            ("function_definition", "void outer() {", "enclosing"),
            id="function-body-in-a-namespace",
        ),
        pytest.param(
            "namespace lib {\nvoid first() {} // marker\n"
            + WRAPPING_ARMS["one-arm"]
            + "}\n",
            ("function_definition", "void first() {}", "trailing"),
            id="trailing",
        ),
        pytest.param(
            "namespace lib {\n// marker\n\n" + WRAPPING_ARMS["one-arm"] + "}\n",
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="blank-line-namespace",
        ),
        pytest.param(
            "class Widget {\n// marker\n\n" + WRAPPING_ARMS["one-arm"] + "};\n",
            ("class_specifier", "class Widget {", "enclosing"),
            id="blank-line-class",
        ),
        pytest.param(
            "namespace lib {\n// marker\n// and its second line\n\n"
            + WRAPPING_ARMS["one-arm"]
            + "}\n",
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="blank-line-after-a-comment-run",
        ),
        pytest.param(
            "namespace lib {\n#if FEATURE_B\nvoid active() {}\n// marker\n\n#endif\n}\n",
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="blank-line-above-endif",
        ),
        pytest.param(
            "namespace lib {\n// marker\n#define FAST 1\nvoid active() {}\n}\n",
            ("preproc_def", "#define FAST 1", "leading"),
            id="above-define",
        ),
        pytest.param(
            'namespace lib {\n// marker\n#include "fast.h"\nvoid active() {}\n}\n',
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="above-include",
        ),
        pytest.param(
            "class Widget {\n// marker\n#pragma pack(1)\nvoid active() {}\n};\n",
            ("class_specifier", "class Widget {", "enclosing"),
            id="above-pragma",
        ),
        pytest.param(
            "namespace lib {\n#if FEATURE_B\n// marker\nvoid active() {}\n#endif\n}\n",
            ("function_definition", "void active() {}", "leading"),
            id="inside-the-arm",
        ),
        pytest.param(
            "void outer() {\nstruct L {\n// marker\n"
            + WRAPPING_ARMS["one-arm"]
            + "};\n}\n",
            ("struct_specifier", "struct L {", "enclosing"),
            id="class-local-to-a-function",
        ),
        pytest.param(
            "namespace lib {\nauto l = []() {\n// marker\n#if FEATURE_B\nactive();\n"
            "#endif\n};\nvoid after() {}\n}\n",
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="lambda-in-a-namespace",
        ),
        pytest.param(
            "namespace lib {\n// marker\n%:if FEATURE_B\nvoid active() {}\n%:endif\n}\n",
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="digraph-if",
        ),
        pytest.param(
            "namespace lib {\n#if FEATURE_B\nvoid active() {}\n// marker\n%:endif\n}\n",
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="digraph-endif",
        ),
        pytest.param(
            "namespace lib {\n#define F(x) \\\n  /* marker */ \\\n  # if x\n"
            "void active() {}\n}\n",
            ("namespace_definition", "namespace lib {", "enclosing"),
            id="define-continuation",
        ),
    ],
)
def test_marker_near_a_conditional_keeps_its_attachment(
    source: str,
    expected: tuple[str, str, str] | utils.Unattached | None,
    init_cpp_tree_sitter: tuple[Parser, Query],
) -> None:
    """Around a preprocessor conditional, every other marker keeps the attachment it
    has: at file level it is on nothing anyway, by rule 7 when directly above the
    conditional and by another rule (a file header, nothing after it) otherwise; in a function's body it is the
    function's; a trailing marker is its row's entity's; a blank line between makes it
    a comment on the namespace or class as a whole; any other directive (``#include``,
    ``#pragma``) breaks the attachment to the next entity as any code does, and a
    ``#define`` is a data entity itself, which the marker documents; and inside the arm, the marker leads the definition, which is the remedy.

    A lambda's body and a class defined in a function are a function's body too. And
    the directive is read as the grammar reads it: a digraph (``%:if``) is no
    conditional to it, nor is a ``# if`` line that continues a ``#define``."""
    assert _attached_to(source, *init_cpp_tree_sitter) == expected


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                def dummy_func1():
                    # @req-id: need_001
                    pass
            """,
            "def dummy_func1()",
        ),
        (
            b"""
                def dummy_func1():
                    # @req-id: need_002
                    def dummy_func2():
                        pass
                    pass
            """,
            "def dummy_func2()",
        ),
        (
            b"""
                def dummy_func1():
                '''@req-id: need_002'''
                    def nested_dummy_func():
                        pass
                    pass
            """,
            "def dummy_func1()",
        ),
        (
            b"""
                def dummy_func1():
                    def nested_dummy_func():
                        '''@req-id: need_002'''
                        pass
                    pass
            """,
            "def nested_dummy_func()",
        ),
        (
            b"""
                def dummy_func1():
                    def nested_dummy_func():
                        # @req-id: need_002
                        pass
                    pass
            """,
            "def nested_dummy_func()",
        ),
        (
            b"""
                def dummy_func1():
                    def nested_dummy_func():
                        pass
                    # @req-id: need_002
                    pass
            """,
            "def dummy_func1()",
        ),
    ],
)
def test_find_associated_scope_python(code, result, init_python_tree_sitter):
    parser, query = init_python_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.python
    )
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert func_def.startswith(result)


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                public class DummyClass1
                {
                }
            """,
            "public class DummyClass1",
        ),
        (
            b"""
                public class DummyClass2
                {
                    // @req-id: need_001
                    public void DummyFunc2()
                    {
                    }
                }
            """,
            "public void DummyFunc2",
        ),
        (
            b"""
                public class DummyClass3
                {
                    // @req-id: need_001
                    public string Property1 { get; set; }
                }
            """,
            "public string Property1",
        ),
    ],
)
def test_find_associated_scope_csharp(code, result, init_csharp_tree_sitter):
    parser, query = init_csharp_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.cs
    )
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert func_def.startswith(result)


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                # @req-id: need_001
                database:
                  host: localhost
                  port: 5432
            """,
            "database:",
        ),
        (
            b"""
                services:
                  web:
                    # @req-id: need_002
                    image: nginx:latest
                    ports:
                      - "80:80"
            """,
            "image: nginx:latest",
        ),
        (
            b"""
                # @req-id: need_003
                version: "3.8"
                services:
                  app:
                    build: .
            """,
            "version:",
        ),
        (
            b"""
                items:
                  # @req-id: need_004
                  - name: item1
                    value: test
                  - name: item2
                    value: test2
            """,
            "- name: item1",
        ),
    ],
)
def test_find_associated_scope_yaml(code, result, init_yaml_tree_sitter):
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.yaml
    )
    assert node
    assert node.text
    yaml_structure = node.text.decode("utf-8")
    assert result in yaml_structure


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                fn dummy_func1() {
                }
            """,
            "fn dummy_func1()",
        ),
        (
            b"""
                fn dummy_func2() {
                }
                // @req-id: need_001
                fn dummy_func1() {
                }
            """,
            "fn dummy_func1()",
        ),
        (
            b"""
                fn dummy_func1() {
                    let a = 1;
                    /* @req-id: need_001 */
                }
            """,
            "fn dummy_func1()",
        ),
        (
            b"""
                fn dummy_func1() {
                    // @req-id: need_001
                    let a = 1;
                }
                fn dummy_func2() {
                }
            """,
            "fn dummy_func1()",
        ),
        (
            b"""
                /// @req-id: need_001
                fn dummy_func1() {
                }
            """,
            "fn dummy_func1()",
        ),
        (
            b"""
                struct MyStruct {
                    // @req-id: need_001
                    field: i32,
                }
            """,
            "struct MyStruct",
        ),
    ],
)
def test_find_associated_scope_rust(code, result, init_rust_tree_sitter):
    parser, query = init_rust_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.rust
    )
    assert node
    assert node.text
    rust_def = node.text.decode("utf-8")
    assert result in rust_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        # leading comment is associated with the following key/value pair
        (
            b'{\n  // @req-id: need_001\n  "alpha": 1\n}\n',
            '"alpha": 1',
        ),
        # inline comment is associated with the array item on the same row
        (
            b'{\n  "items": [\n    "first", // @req-id: need_001\n    "second"\n  ]\n}\n',
            '"first"',
        ),
        # inline comment is associated with the pair on the same row
        (
            b'{\n  "alpha": 1, // @req-id: need_001\n  "beta": 2\n}\n',
            '"alpha": 1',
        ),
        # block comment is associated with the following pair
        (
            b'{\n  /* @req-id: need_001 */\n  "beta": 2\n}\n',
            '"beta": 2',
        ),
        # trailing comment falls back to the enclosing object
        (
            b'{\n  "alpha": 1\n  // @req-id: need_001\n}\n',
            '"alpha"',
        ),
    ],
)
def test_find_associated_scope_jsonc(code, result, init_jsonc_tree_sitter):
    parser, query = init_jsonc_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.jsonc
    )
    assert node
    assert node.text
    jsonc_structure = node.text.decode("utf-8")
    assert result in jsonc_structure


@pytest.mark.parametrize(
    ("code", "result"),
    [
        # comment above a POSIX-style function definition
        (
            b"""
                # @req-id: need_001
                greet() {
                    echo hi
                }
            """,
            "greet()",
        ),
        # comment above the `function` keyword form
        (
            b"""
                # @req-id: need_002
                function greet {
                    echo hi
                }
            """,
            "function greet",
        ),
        # comment inside a function body falls back to the enclosing function
        (
            b"""
                greet() {
                    # @req-id: need_003
                    echo hi
                }
            """,
            "greet()",
        ),
    ],
)
def test_find_associated_scope_bash(code, result, init_bash_tree_sitter):
    parser, query = init_bash_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.bash
    )
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert func_def.startswith(result)


@pytest.mark.parametrize(
    ("code", "result"),
    [
        # comment above a function
        (
            b"""# @req-id: need_001
function Start-Px {
    param([string] $Config)
}
""",
            "function Start-Px",
        ),
        # comment above a filter, PowerShell's pipeline function
        (b"# @req-id: need_002\nfilter Get-Odd { $_ }\n", "filter Get-Odd"),
        # comment after a function body's last statement falls back to the function
        (
            b"""function Start-Px {
    Write-Host 'start'
    # @req-id: need_003
}
""",
            "function Start-Px",
        ),
        # comment above a class
        (b"# @req-id: need_004\nclass Proxy { }\n", "class Proxy"),
        # comment above a method inside a class
        (
            b"""class Proxy {
    # @req-id: need_005
    [string] Start([string] $c) { return $c }
}
""",
            "[string] Start",
        ),
        # comment above a Pester It inside a Describe
        (
            b"""Describe 'px' {
    # @req-id: need_006
    It 'starts' {
        1 | Should -Be 1
    }
}
""",
            "It 'starts'",
        ),
        # PowerShell is case-insensitive, and so are Pester's block names
        (
            b"""describe 'px' {
    # @req-id: need_007
    it 'lower' { }
}
""",
            "it 'lower'",
        ),
        # comment above a Describe
        (b"# @req-id: need_008\nDescribe 'px' { }\n", "Describe 'px'"),
        # comment inside an It body falls back to the It
        (
            b"""Describe 'px' {
    It 'starts' {
        1 | Should -Be 1
        # @req-id: need_009
    }
}
""",
            "It 'starts'",
        ),
        # a plain command after the comment is code: it belongs to the Describe it is
        # in, not to the It past the command, as in every other language
        (
            b"""Describe 'px' {
    # @req-id: need_012
    BeforeAll { $x = 1 }
    It 'a' { }
}
""",
            "Describe 'px'",
        ),
        # a Context is a scope like an It
        (
            b"""Describe 'px' {
    # @req-id: need_013
    Context 'ctx' { }
}
""",
            "Context 'ctx'",
        ),
        # a block called through Pester's module qualifier is a Pester block too
        (
            b"""Describe 'px' {
    # @req-id: need_014
    Pester\\It 'qualified' { }
}
""",
            "Pester\\It 'qualified'",
        ),
        # comment above a property inside a class
        (
            b"""class Proxy {
    # @req-id: need_015
    [string] $Name
    [void] Start() { }
}
""",
            "[string] $Name",
        ),
        # comment above an enum
        (b"# @req-id: need_016\nenum Mode { Direct }\n", "enum Mode"),
    ],
)
def test_find_associated_scope_powershell(code, result, init_powershell_tree_sitter):
    parser, query = init_powershell_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert comments
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.powershell
    )
    assert node
    assert node.text
    assert node.text.decode("utf-8").startswith(result)


@pytest.mark.parametrize(
    "command",
    [
        b"Write-Host 'x'",
        # an It of another module is not Pester's
        b"Other\\It 'x' { }",
        # a plain command is code: the function past it is not the marker's
        b"Set-StrictMode -Version Latest\nfunction Start-Px { }",
    ],
)
def test_a_non_pester_command_is_no_scope(command, init_powershell_tree_sitter):
    """Only Pester's blocks are scopes among commands: a marker above any other
    command, at file level, binds to nothing, and not to an entity after it."""
    parser, query = init_powershell_tree_sitter
    comments = utils.extract_comments(
        b"# @req-id: need_010\n" + command + b"\n", parser, query
    )
    assert comments
    assert utils.find_associated_scope(comments[0], CommentType.powershell) is None


def _powershell_attached(
    source: str, parser: Parser, query: Query
) -> tuple[str, str] | None:
    """The first line of the entity the comment holding ``marker`` in the PowerShell
    ``source`` is attached to, and the mechanism; ``None`` for nothing."""
    comments = utils.extract_comments(source.encode(), parser, query) or []
    marker = next(c for c in comments if b"marker" in (c.text or b""))
    association = utils.associate(marker, CommentType.powershell)
    if association is None or isinstance(association, utils.Unattached):
        return None
    first_line = (association.node.text or b"").decode().splitlines()[0]
    return first_line.strip(), association.mechanism


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "function Outer {\n    <#\n    .SYNOPSIS\n    marker\n    #>\n"
            "    function Inner { }\n}\n",
            ("function Outer {", "doc_comment"),
            id="help-block-before-a-nested-function",
        ),
        pytest.param(
            "function Outer {\n    <# marker\n    .synopsis #>\n    [CmdletBinding()]\n"
            "    param()\n    Get-X\n}\n",
            ("function Outer {", "doc_comment"),
            id="help-block-before-param-lower-case-keyword",
        ),
        pytest.param(
            "filter Outer {\n    <# .DESCRIPTION\n    marker #>\n    Get-X\n}\n",
            ("filter Outer {", "doc_comment"),
            id="help-block-in-a-filter",
        ),
        pytest.param(
            "function Outer { <# marker\n    .SYNOPSIS #> Get-X }\n",
            ("function Outer { <# marker", "doc_comment"),
            id="help-block-on-the-function-row",
        ),
        pytest.param(
            "function Outer {\n    # .SYNOPSIS\n    #   Does it.\n    # marker\n"
            "    function Inner { }\n}\n",
            ("function Outer {", "doc_comment"),
            id="help-hash-run-keyword-above-the-marker",
        ),
        pytest.param(
            "function Outer {\n    # marker\n    # .EXAMPLE\n    function Inner { }\n}\n",
            ("function Outer {", "doc_comment"),
            id="help-hash-run-keyword-below-the-marker",
        ),
        # a plain comment first in a body keeps the rule of every language
        pytest.param(
            "function Outer {\n    # marker\n    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="plain-comment-before-a-nested-function",
        ),
        pytest.param(
            "function Outer {\n    <# marker #>\n    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="plain-block-before-a-nested-function",
        ),
        # a keyword that does not open a line is no help keyword
        pytest.param(
            "function Outer {\n    <# see .SYNOPSIS marker #>\n    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="keyword-inside-a-line",
        ),
        # a blank line ends a run of # comments: the help is another run
        pytest.param(
            "function Outer {\n    # .SYNOPSIS\n\n    # marker\n    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="hash-run-broken-by-a-blank-line",
        ),
        # help after a statement is not first in the body
        pytest.param(
            "function Outer {\n    $x = 1\n    <# .SYNOPSIS\n    marker #>\n"
            "    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="help-after-a-statement",
        ),
        # only a function's body: a script block's help is a plain comment
        pytest.param(
            "Describe 'd' {\n    <# .SYNOPSIS\n    marker #>\n    It 'a' { }\n}\n",
            ("It 'a' { }", "leading"),
            id="help-in-a-pester-block",
        ),
        # help before the function binds it as any comment does
        pytest.param(
            "<#\n.SYNOPSIS\nmarker\n#>\nfunction Outer { }\n",
            ("function Outer { }", "leading"),
            id="help-before-the-function",
        ),
        # help at the end of a body is inside it
        pytest.param(
            "function Outer {\n    Get-X\n    <# .SYNOPSIS\n    marker #>\n}\n",
            ("function Outer {", "enclosing"),
            id="help-at-the-end-of-the-body",
        ),
        # a keyword line holds the keyword alone, or with its one argument
        pytest.param(
            "function Outer {\n    # .NOTES: a detail, not help\n    # marker\n"
            "    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="keyword-followed-by-a-colon",
        ),
        pytest.param(
            "function Outer {\n    #   .Description = $x.Description\n    # marker\n"
            "    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="commented-out-assignment",
        ),
        pytest.param(
            "function Outer {\n    <# .SYNOPSIS Starts it.\n    marker #>\n"
            "    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="argument-to-a-keyword-that-takes-none",
        ),
        pytest.param(
            "function Outer {\n    <# .PARAMETER Path Extra\n    marker #>\n"
            "    function Inner { }\n}\n",
            ("function Inner { }", "leading"),
            id="two-arguments",
        ),
        pytest.param(
            "function Outer {\n    <#\n      .Parameter Path  \n    marker #>\n"
            "    function Inner { }\n}\n",
            ("function Outer {", "doc_comment"),
            id="parameter-with-its-argument",
        ),
    ],
)
def test_powershell_help_first_in_a_body_documents_the_function(
    source, expected, init_powershell_tree_sitter
):
    """Comment-based help (a ``<# #>`` block, or a run of ``#`` lines, holding a help
    keyword line such as ``.SYNOPSIS``) first in a function's body documents that
    function: a marker in it is the function's
    documentation comment, even when a nested function follows. A plain comment there
    keeps the rule of every language, and binds the next statement's entity."""
    parser, query = init_powershell_tree_sitter
    assert _powershell_attached(source, parser, query) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "# marker\n[DscResource()]\nclass K { }\n",
            None,
            id="above-attribute-at-file-start",
        ),
        pytest.param(
            "function a { }\n# marker\n[DscResource()]\nclass K { }\n",
            None,
            id="above-attribute-after-code",
        ),
        pytest.param(
            'function a { }\n# marker\n[SuppressMessage("A", "")]\nclass K { }\n',
            None,
            id="above-attribute-with-arguments",
        ),
        pytest.param(
            "function a { }\n[Flags()]\nenum E { # marker\n    A = 1\n}\n",
            ("enum E { # marker", "trailing"),
            id="trailing-the-enum-line",
        ),
        pytest.param(
            "function a { }\n[DscResource()]\nclass K { # marker\n}\n",
            ("class K { # marker", "trailing"),
            id="trailing-the-class-line",
        ),
    ],
)
def test_a_marker_above_a_powershell_attribute_binds_nothing(
    source, expected, init_powershell_tree_sitter
):
    """The grammar cannot read an attribute before a class or an enum: what it makes of
    one depends on the code around it (an ``ERROR`` node, a type literal statement
    holding one, a cast that takes the class in), so a marker above the attribute binds
    nothing, as the documentation says. A marker trailing the class's or the enum's
    line, with the attribute on a line of its own, binds it. A grammar that learns
    attributes fails this test: then the documented limitation goes."""
    parser, query = init_powershell_tree_sitter
    assert _powershell_attached(source, parser, query) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "function f { } # marker\n",
            ("function f { }", "trailing"),
            id="function",
        ),
        pytest.param(
            "Describe 'd' {\n    It 'x' { } # marker\n}\n",
            ("It 'x' { }", "trailing"),
            id="it-in-describe",
        ),
        pytest.param(
            "Describe 'top' { } # marker\nfunction f { }\n",
            ("Describe 'top' { }", "trailing"),
            id="describe-at-file-level",
        ),
        pytest.param(
            "Describe 'd' {\n    Context 'c' {\n    } # marker\n}\n",
            ("Context 'c' {", "trailing"),
            id="context-closing-on-the-row",
        ),
        pytest.param(
            "Set-StrictMode -Version 3 # marker\nfunction f { }\n",
            None,
            id="plain-command",
        ),
        pytest.param(
            "Describe 'd' {\n    Write-Host 'x' # marker\n}\n",
            ("Describe 'd' {", "enclosing"),
            id="plain-command-in-describe",
        ),
    ],
)
def test_a_trailing_powershell_marker_binds_the_entity_on_its_row(
    source, expected, init_powershell_tree_sitter
):
    """A trailing comment belongs to the entity that ends on its row, a Pester block
    included, which the grammar wraps in a pipeline; on a plain command's row it falls
    back to the enclosing entity, as in every other language."""
    parser, query = init_powershell_tree_sitter
    assert _powershell_attached(source, parser, query) == expected


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                function dummyFunc1() {
                }
            """,
            "function dummyFunc1()",
        ),
        (
            b"""
                class DummyClass {
                    // @req-id: need_001
                    method1() {
                    }
                }
            """,
            "method1()",
        ),
        # leading comment on an exported function must descend into
        # export_statement, not resolve to no scope
        (
            b"""
                // @req-id: need_001
                export function dummyFunc1() {
                }
            """,
            "function dummyFunc1()",
        ),
        # leading comment on an exported class
        (
            b"""
                // @req-id: need_001
                export class DummyClass {
                }
            """,
            "class DummyClass",
        ),
        # leading comment on an exported const arrow function
        (
            b"""
                // @req-id: need_001
                export const dummyFunc1 = () => {
                };
            """,
            "dummyFunc1",
        ),
        # arrow-function const still resolves to itself
        (
            b"""
                // @req-id: need_001
                const dummyFunc1 = () => {
                };
            """,
            "dummyFunc1",
        ),
        # JSX-returning component parses cleanly and resolves scope (.tsx content)
        (
            b"""
                // @req-id: need_001
                export function Button() {
                    return <button>Click me</button>;
                }
            """,
            "function Button()",
        ),
    ],
)
def test_find_associated_scope_typescript(code, result, init_typescript_tree_sitter):
    parser, query = init_typescript_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.ts
    )
    assert node
    assert node.text
    ts_def = node.text.decode("utf-8")
    assert result in ts_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                def dummy_func1():
                    # @req-id: need_001
                    pass
            """,
            "def dummy_func1()",
        ),
        (
            b"""
                def dummy_func1():
                '''@req-id: need_001'''
                    pass
            """,
            "def dummy_func1()",
        ),
        (
            b"""
                def dummy_func1():
                    def nested_dummy_func1():
                        '''@req-id: need_001'''
                        pass
                    pass
            """,
            "def nested_dummy_func1()",
        ),
        (
            b"""
                def dummy_func1():
                    '''@req-id: need_001'''
                    def nested_dummy_func1():
                        pass
                    pass
            """,
            "def dummy_func1()",
        ),
    ],
)
def test_find_enclosing_scope_python(code, result, init_python_tree_sitter):
    parser, query = init_python_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_enclosing_scope(
        comments[0], CommentType.python
    )
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                # @req-id: need_001
                def dummy_func1():
                    pass
            """,
            "def dummy_func1()",
        ),
        (
            b"""
                # @req-id: need_001
                # @req-id: need_002
                def dummy_func1():
                    pass
            """,
            "def dummy_func1()",
        ),
    ],
)
def test_find_next_scope_python(code, result, init_python_tree_sitter):
    parser, query = init_python_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_next_scope(comments[0], CommentType.python)
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                void dummy_func1(){
                }
            """,
            "void dummy_func1()",
        ),
        (
            b"""
                /* @req-id: need_001 */
                void dummy_func1(){
                }
            """,
            "void dummy_func1()",
        ),
    ],
)
def test_find_next_scope_cpp(code, result, init_cpp_tree_sitter):
    parser, query = init_cpp_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_next_scope(comments[0], CommentType.cpp)
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                public class DummyClass1
                {
                }
            """,
            "public class DummyClass1",
        ),
        (
            b"""

                public class DummyClass1
                {
                    /* @req-id: need_001 */
                    /* @req-id: need_002 */
                    public void DummyFunc1()
                    {
                    }
                }
            """,
            "public void DummyFunc1",
        ),
    ],
)
def test_find_next_scope_csharp(code, result, init_csharp_tree_sitter):
    parser, query = init_csharp_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_next_scope(comments[0], CommentType.cs)
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                function dummyFunc1() {
                }
            """,
            "function dummyFunc1()",
        ),
        (
            b"""
                // @req-id: need_001
                export function dummyFunc1() {
                }
            """,
            "function dummyFunc1()",
        ),
    ],
)
def test_find_next_scope_typescript(code, result, init_typescript_tree_sitter):
    parser, query = init_typescript_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_next_scope(comments[0], CommentType.ts)
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


def test_a_plain_const_breaks_adjacency_typescript(init_typescript_tree_sitter):
    """A plain (non-function) const between the comment and a function is code, not
    trivia: the comment is attached to neither, here to the file."""
    code = b"""
        // @req-id: need_001
        const helperFlag = true;
        function dummyFunc1() {
        }
    """
    parser, query = init_typescript_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert comments
    assert utils.find_next_scope(comments[0], CommentType.ts) is None
    assert utils.find_associated_scope(comments[0], CommentType.ts) is None


def test_find_associated_scope_typescript_jsx_no_parse_error(
    init_typescript_tree_sitter,
):
    """A JSX-returning component must parse cleanly under the TSX grammar."""
    code = b"""
        // @req-id: need_001
        export function Button() {
            return <button>Click me</button>;
        }
    """
    parser, _ = init_typescript_tree_sitter
    tree = parser.parse(code)
    assert not tree.root_node.has_error


@pytest.mark.parametrize(
    ("name", "grammar"),
    [
        ("a.ts", "typescript"),
        ("a.mts", "typescript"),
        ("a.cts", "typescript"),
        ("A.TS", "typescript"),
        ("a.Mts", "typescript"),
        # a declaration file's suffix is ``.ts``: TypeScript, as any ``.ts`` file
        ("a.d.ts", "typescript"),
        ("a.tsx", "tsx"),
        ("a.js", "tsx"),
        ("a.jsx", "tsx"),
        ("a.mjs", "tsx"),
        ("a.cjs", "tsx"),
    ],
)
def test_ts_grammar_key(name: str, grammar: str) -> None:
    """TypeScript's own suffixes, in any case, get the TypeScript grammar, where a
    ``<T>x`` cast is legal; every other suffix of the family gets TSX."""
    assert utils.ts_grammar_key(Path(name)) == grammar


def test_typescript_ts_suffix_recovers_markers_around_angle_bracket_cast():
    """A ``.ts`` file must use the plain TypeScript grammar, not TSX.

    ``<string>x`` is a legacy angle-bracket type assertion: valid TypeScript
    syntax, but JSX syntax under the TSX grammar. There it parses as a
    ``jsx_opening_element`` and swallows the rest of the file into a single
    ``jsx_text`` node, silently dropping every marker after it (``has_error``
    is also set). ``init_tree_sitter`` must pick the plain TypeScript grammar
    for a ``.ts`` path, via ``ts_grammar_key``, so markers both above and
    below the cast all survive.
    """
    code = b"""// @Top, IMPL_TOP
const v = <string>x;
// @Bottom, IMPL_BOTTOM
const y = 2;
// @Third, IMPL_THIRD
"""
    parser, query = utils.init_tree_sitter(CommentType.ts, Path("dummy.ts"))
    tree = parser.parse(code)
    assert not tree.root_node.has_error

    comments = utils.extract_comments(code, parser, query)
    assert comments is not None
    comments.sort(key=lambda node: node.start_point.row)
    texts = [node.text.decode("utf-8") for node in comments if node.text]
    assert texts == [
        "// @Top, IMPL_TOP",
        "// @Bottom, IMPL_BOTTOM",
        "// @Third, IMPL_THIRD",
    ]


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                void dummy_func1(){
                // @req-id: need_001
                }
            """,
            "void dummy_func1()",
        ),
        (
            b"""
                void dummy_func1(){
                /* @req-id: need_001 */
                }
            """,
            "void dummy_func1()",
        ),
    ],
)
def test_find_enclosing_scope_cpp(code, result, init_cpp_tree_sitter):
    parser, query = init_cpp_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_enclosing_scope(
        comments[0], CommentType.cpp
    )
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                public class DummyClass1
                {
                    // @req-id: need_001
                }
            """,
            "public class DummyClass1",
        ),
        (
            b"""
                public class DummyClass1
                {
                    public void DummyFunc1()
                    {
                        /* @req-id: need_001 */
                    }
                }
            """,
            "public void DummyFunc1()",
        ),
        (
            b"""
                public class DummyClass1
                {
                    public string DummyProperty1
                    {
                        get
                        {
                            /* @req-id: need_001 */
                            return "dummy";
                        }
                    }
                }
            """,
            "public string DummyProperty1",
        ),
    ],
)
def test_find_enclosing_scope_csharp(code, result, init_csharp_tree_sitter):
    parser, query = init_csharp_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_enclosing_scope(
        comments[0], CommentType.cs
    )
    assert node
    assert node.text
    func_def = node.text.decode("utf-8")
    assert result in func_def


@pytest.mark.parametrize(
    ("code", "num_comments", "result"),
    [
        (
            b"""
                // @req-id: need_001
                void dummy_func1(){
                }
            """,
            1,
            "// @req-id: need_001",
        ),
        (
            b"""
                void dummy_func1(){
                // @req-id: need_001
                }
            """,
            1,
            "// @req-id: need_001",
        ),
        (
            b"""
                /* @req-id: need_001 */
                void dummy_func1(){
                }
            """,
            1,
            "/* @req-id: need_001 */",
        ),
        (
            b"""
                //  @req-id: need_001
                //
                //
                void dummy_func1(){
                }
            """,
            3,
            "//  @req-id: need_001",
        ),
    ],
)
def test_cpp_comment(code, num_comments, result, init_cpp_tree_sitter):
    parser, query = init_cpp_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert len(comments) == num_comments
    comments.sort(key=lambda x: x.start_point.row)
    assert comments[0].text
    assert comments[0].text.decode("utf-8") == result


@pytest.mark.parametrize(
    ("code", "num_comments", "result"),
    [
        (
            b"""
                # @req-id: need_001
                def dummy_func1():
                    pass
            """,
            1,
            "# @req-id: need_001",
        ),
        (
            b"""
                def dummy_func1():
                    # @req-id: need_001
                    pass
            """,
            1,
            "# @req-id: need_001",
        ),
        (
            b"""
                # single line comment
                # @req-id: need_001
                def dummy_func1():
                    pass
            """,
            2,
            "# single line comment",
        ),
        (
            b"""
                def dummy_func1():
                    '''
                    @req-id: need_001
                    '''
                    pass
            """,
            1,
            "'''\n                    @req-id: need_001\n                    '''",
        ),
        (
            b"""
                def dummy_func1():
                    text = '''@req-id: need_001, need_002, this docstring shall not be extracted as comment'''
                    # @req-id: need_001
                    pass
            """,
            1,
            "# @req-id: need_001",
        ),
    ],
)
def test_python_comment(code, num_comments, result, init_python_tree_sitter):
    parser, query = init_python_tree_sitter
    comments: list[TreeSitterNode] = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)
    assert len(comments) == num_comments
    assert comments[0].text
    assert comments[0].text.decode("utf-8") == result


@pytest.mark.parametrize(
    ("code", "num_comments", "result"),
    [
        (
            b"""
                // @req-id: need_001
                void DummyFunc1(){
                }
            """,
            1,
            "// @req-id: need_001",
        ),
        (
            b"""
                void DummyFunc1(){
                // @req-id: need_001
                }
            """,
            1,
            "// @req-id: need_001",
        ),
        (
            b"""
                /* @req-id: need_001 */
                void DummyFunc1(){
                }
            """,
            1,
            "/* @req-id: need_001 */",
        ),
        (
            b"""
                //  @req-id: need_001
                //
                //
                void DummyFunc1(){
                }
            """,
            3,
            "//  @req-id: need_001",
        ),
    ],
)
def test_csharp_comment(code, num_comments, result, init_csharp_tree_sitter):
    parser, query = init_csharp_tree_sitter
    comments: list[TreeSitterNode] = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)
    assert len(comments) == num_comments
    assert comments[0].text
    assert comments[0].text.decode("utf-8") == result


@pytest.mark.parametrize(
    ("code", "num_comments", "result"),
    [
        (
            b"""
                // @req-id: need_001
                function dummyFunc1() {
                }
            """,
            1,
            "// @req-id: need_001",
        ),
        (
            b"""
                /* @req-id: need_001 */
                const value = 1;
            """,
            1,
            "/* @req-id: need_001 */",
        ),
    ],
)
def test_typescript_comment(code, num_comments, result, init_typescript_tree_sitter):
    parser, query = init_typescript_tree_sitter
    comments: list[TreeSitterNode] = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)
    assert len(comments) == num_comments
    assert comments[0].text
    assert comments[0].text.decode("utf-8") == result


@pytest.mark.parametrize(
    ("code", "num_comments", "result"),
    [
        (
            b"""
                # @req-id: need_001
                database:
                  host: localhost
            """,
            1,
            "# @req-id: need_001",
        ),
        (
            b"""
                services:
                  web:
                    # @req-id: need_001
                    image: nginx:latest
            """,
            1,
            "# @req-id: need_001",
        ),
        (
            b"""
                # Top level comment
                # @req-id: need_001
                version: "3.8"
            """,
            2,
            "# Top level comment",
        ),
    ],
)
def test_yaml_comment(code, num_comments, result, init_yaml_tree_sitter):
    parser, query = init_yaml_tree_sitter
    comments: list[TreeSitterNode] = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)
    assert len(comments) == num_comments
    assert comments[0].text
    assert comments[0].text.decode("utf-8") == result


@pytest.mark.parametrize(
    ("code", "num_comments", "result"),
    [
        (
            b"""
                // @req-id: need_001
                func dummyFunc1() {
                }
            """,
            1,
            "// @req-id: need_001",
        ),
        (
            b"""
                func dummyFunc1() {
                // @req-id: need_001
                }
            """,
            1,
            "// @req-id: need_001",
        ),
        (
            b"""
                /* @req-id: need_001 */
                func dummyFunc1() {
                }
            """,
            1,
            "/* @req-id: need_001 */",
        ),
        (
            b"""
                //  @req-id: need_001
                //
                //
                func dummyFunc1() {
                }
            """,
            3,
            "//  @req-id: need_001",
        ),
    ],
)
def test_go_comment(code, num_comments, result, init_go_tree_sitter):
    parser, query = init_go_tree_sitter
    comments: list[TreeSitterNode] = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)
    assert len(comments) == num_comments
    assert comments[0].text
    assert comments[0].text.decode("utf-8") == result


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                func dummyFunc1() {
                }
            """,
            "func dummyFunc1()",
        ),
        (
            b"""
                func dummyFunc2() {
                }
                // @req-id: need_001
                func dummyFunc1() {
                }
            """,
            "func dummyFunc1()",
        ),
        (
            b"""
                /* @req-id: need_001 */
                func dummyFunc1() {
                }
            """,
            "func dummyFunc1()",
        ),
    ],
)
def test_find_associated_scope_go(code, result, init_go_tree_sitter):
    parser, query = init_go_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_associated_scope(
        comments[0], CommentType.go
    )
    assert node
    assert node.text
    go_def = node.text.decode("utf-8")
    assert result in go_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                // @req-id: need_001
                func dummyFunc1() {
                }
            """,
            "func dummyFunc1()",
        ),
        (
            b"""
                // @req-id: need_001
                type DummyStruct struct {
                    Field int
                }
            """,
            "type DummyStruct struct",
        ),
    ],
)
def test_find_next_scope_go(code, result, init_go_tree_sitter):
    parser, query = init_go_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_next_scope(comments[0], CommentType.go)
    assert node
    assert node.text
    go_def = node.text.decode("utf-8")
    assert result in go_def


@pytest.mark.parametrize(
    ("code", "result"),
    [
        (
            b"""
                func dummyFunc1() {
                    // @req-id: need_001
                }
            """,
            "func dummyFunc1()",
        ),
        (
            b"""
                func dummyFunc1() {
                    /* @req-id: need_001 */
                }
            """,
            "func dummyFunc1()",
        ),
    ],
)
def test_find_enclosing_scope_go(code, result, init_go_tree_sitter):
    parser, query = init_go_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    node: TreeSitterNode | None = utils.find_enclosing_scope(
        comments[0], CommentType.go
    )
    assert node
    assert node.text
    go_def = node.text.decode("utf-8")
    assert result in go_def


@pytest.mark.parametrize(
    ("git_url", "rev", "project_path", "filepath", "lineno", "result"),
    [
        (
            "git@github.com:useblocks/sphinx-codelinks.git",
            "beef1234",
            Path(__file__).parent.parent,
            # ABSOLUTE, and under `project_path`. `form_https_url` resolves the
            # filepath with `.absolute()`, i.e. against the CWD, so a relative one
            # here only agrees with `project_path` when pytest happens to run from
            # the package directory -- which it does not when the whole workspace's
            # suite is invoked from the repository root
            Path(__file__).parent.parent / "example" / "to" / "here",
            3,
            "https://github.com/useblocks/sphinx-codelinks/blob/beef1234/example/to/here#L3",
        )
    ],
)
def test_form_https_url(
    git_url, rev, project_path, filepath, lineno, result
):  # need to have these args
    url = utils.form_https_url(git_url, rev, project_path, filepath, lineno=lineno)
    assert url == result


def get_git_path() -> str:
    """Get the path to the git executable."""
    git_path = shutil.which("git")
    if not git_path:
        raise FileNotFoundError("Git executable not found")
    if not Path(git_path).is_file():
        raise FileNotFoundError("Git executable path is invalid")
    return git_path


def init_git_repo(repo_path: Path, remote_url: str) -> Path:
    """Initialize a git repository for testing."""
    git_dir = repo_path / "test_repo"
    src_dir = git_dir / "src"
    src_dir.mkdir(parents=True)

    git_path = get_git_path()
    if not git_path:
        raise FileNotFoundError("Git executable not found")
    if not Path(git_path).is_file():
        raise FileNotFoundError("Git executable path is invalid")

    # Initialize git repo
    subprocess.run([git_path, "init"], cwd=git_dir, check=True, capture_output=True)
    subprocess.run(
        [git_path, "config", "user.email", "test@example.com"], cwd=git_dir, check=True
    )
    subprocess.run(
        [git_path, "config", "user.name", "Test User"], cwd=git_dir, check=True
    )

    # Create a test file and commit
    test_file = src_dir / "test_file.py"
    test_file.write_text("# Test file\nprint('hello')\n")
    subprocess.run([git_path, "add", "."], cwd=git_dir, check=True)
    subprocess.run(
        [git_path, "commit", "-m", "Initial commit"], cwd=git_dir, check=True
    )

    # Add a remote
    subprocess.run(
        [git_path, "remote", "add", "origin", remote_url],
        cwd=git_dir,
        check=True,
    )

    return git_dir


@pytest.fixture(
    params=[
        ("test_repo_git", "git@github.com:test-user/test-repo.git"),
        ("test_repo_https", "https://github.com/test-user/test-repo.git"),
    ]
)
def git_repo(tmp_path: str, request: pytest.FixtureRequest) -> tuple[Path, str]:
    """Create git repos for testing."""
    repo_name, remote_url = request.param
    repo_path = Path(tmp_path) / repo_name
    repo_path = init_git_repo(repo_path, remote_url)
    return repo_path, remote_url


def get_current_commit_hash(git_dir: Path) -> str:
    """Get the current commit hash of the git repository."""
    git_path = get_git_path()
    result = subprocess.run(
        [git_path, "rev-parse", "HEAD"],
        cwd=git_dir,
        check=True,
        capture_output=True,
        text=True,
    )

    return str(result.stdout.strip())


def test_locate_git_root(git_repo: tuple[Path, str]) -> None:
    repo_path = git_repo[0]
    src_dir = repo_path / "src"
    git_root = utils.locate_git_root(src_dir)
    assert git_root == repo_path


def test_get_remote_url(git_repo: tuple[Path, str]) -> None:
    repo_path, expected_url = git_repo
    remote_url = utils.get_remote_url(repo_path)
    assert remote_url == expected_url


def test_get_current_rev(git_repo: tuple[Path, str]) -> None:
    repo_path, _ = git_repo
    current_rev = get_current_commit_hash(repo_path)
    assert current_rev == utils.get_current_rev(repo_path)


@pytest.fixture(params=["detached", "branch"])
def git_worktree(
    tmp_path: Path, request: pytest.FixtureRequest
) -> tuple[Path, str, str]:
    """A LINKED WORKTREE of a scratch repository, in both shapes git makes.

    A worktree is not a checkout with a `.git` directory: `.git` is a FILE holding
    `gitdir: <path>`, `config` lives in the main repository's git directory (named by
    the worktree's `commondir`), and only per-worktree state -- `HEAD` among it -- is in
    the worktree's own. `detached` puts a SHA in `HEAD`; `branch` puts `ref:
    refs/heads/...`, whose target is a shared ref in the common directory.

    This repository is worked in worktrees as a matter of routine, so a helper that
    demands a `.git` directory fails for every developer while staying green in CI
    (useblocks/sphinx-codelinks#106).
    """
    remote_url = "https://github.com/test-user/test-repo.git"
    repo_path = init_git_repo(tmp_path / "main", remote_url)
    git_path = get_git_path()
    worktree_path = tmp_path / "worktree"
    add = [git_path, "worktree", "add"]
    add += (
        ["--detach", str(worktree_path), "HEAD"]
        if request.param == "detached"
        else [str(worktree_path), "-b", "a-worktree-branch"]
    )
    subprocess.run(add, cwd=repo_path, check=True, capture_output=True)
    assert (worktree_path / ".git").is_file(), "a linked worktree's .git is a file"
    return worktree_path, remote_url, get_current_commit_hash(repo_path)


def test_locate_git_root_worktree(git_worktree: tuple[Path, str, str]) -> None:
    worktree_path, _, _ = git_worktree
    assert utils.locate_git_root(worktree_path / "src") == worktree_path


def _git(cwd: Path, *args: str) -> str:
    """Run git in ``cwd`` with an identity, and file-protocol submodules allowed."""
    command = [get_git_path(), "-c", "user.name=t", "-c", "user.email=t@t"]
    command += ["-c", "commit.gpgsign=false", "-c", "protocol.file.allow=always"]
    result = subprocess.run(
        [*command, *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


@pytest.mark.parametrize(
    "shape", ["nested_repository", "submodule", "worktree_inside_the_checkout"]
)
def test_find_git_root_of_a_nested_work_tree_root(tmp_path: Path, shape: str) -> None:
    """A ``src_dir`` that is the root of a work tree inside another repository's work
    tree has that work tree as its git root: the nearest one wins (#2706).

    The walk used to test the start directory LAST, after all its parents, so the
    outer repository won: its commit and an outer-relative path went into every
    remote link of a submodule traced at its root. A ``src_dir`` below the nested root
    already got the nearest root, and still does.
    """
    remote_url = "https://github.com/test-user/test-repo.git"
    outer = init_git_repo(tmp_path / "outer", remote_url)
    if shape == "nested_repository":
        nested = init_git_repo(outer / "nested", remote_url)
    elif shape == "submodule":
        library = init_git_repo(tmp_path / "library", remote_url)
        _git(outer, "submodule", "add", "-q", str(library), "ext")
        nested = outer / "ext"
        assert (nested / ".git").is_file(), "a submodule's .git is a gitfile"
    else:
        nested = outer / ".worktrees" / "feat"
        _git(outer, "worktree", "add", "-q", "-b", "feat", str(nested))
    # its own commit: the outer one (same tree, same second) can have the same hash
    _git(nested, "commit", "-q", "--allow-empty", "-m", "the nested work tree's")
    assert get_current_commit_hash(nested) != get_current_commit_hash(outer)

    assert utils.find_git_root(nested) == nested
    assert utils.locate_git_root(nested) == nested
    assert utils.find_git_root(nested / "src") == nested
    assert utils.get_current_rev(nested) == get_current_commit_hash(nested)


def test_get_remote_url_worktree(git_worktree: tuple[Path, str, str]) -> None:
    worktree_path, remote_url, _ = git_worktree
    assert utils.get_remote_url(worktree_path) == remote_url


def test_get_current_rev_worktree(git_worktree: tuple[Path, str, str]) -> None:
    worktree_path, _, rev = git_worktree
    assert utils.get_current_rev(worktree_path) == rev


def test_get_current_rev_packed_refs(git_worktree: tuple[Path, str, str]) -> None:
    """`git gc` packs the loose refs away, and the branch ref is then in `packed-refs`.

    Nothing unusual has to happen for this: `git gc` runs unattended on any long-lived
    checkout, and afterwards there is no `refs/heads/<branch>` FILE in either the
    worktree's git directory or the common one. It is the same failure shape as
    useblocks/sphinx-codelinks#106 reached by a different route -- and CI never sees it,
    because `actions/checkout` and Read the Docs both leave a detached HEAD.
    """
    worktree_path, _, rev = git_worktree
    git_path = get_git_path()
    subprocess.run(
        [git_path, "pack-refs", "--all"],
        cwd=worktree_path,
        check=True,
        capture_output=True,
    )
    git_dir = utils._git_dir(worktree_path)
    assert git_dir is not None
    common = utils._git_common_dir(git_dir)
    assert not list((common / "refs" / "heads").glob("*")), (
        "the loose refs should be gone"
    )

    assert utils.get_current_rev(worktree_path) == rev


def test_get_current_rev_detached_head(tmp_path: Path) -> None:
    """In a detached HEAD (e.g. CI checkouts) .git/HEAD holds the commit SHA
    directly; get_current_rev returns it rather than warning and giving up."""
    git_root = tmp_path / "repo"
    (git_root / ".git").mkdir(parents=True)
    sha = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
    (git_root / ".git" / "HEAD").write_text(f"{sha}\n")

    assert utils.get_current_rev(git_root) == sha


@pytest.mark.parametrize(
    "remote_url",
    [
        "https://example.local/Org/Department%20Name/_git/repo",
        "https://example.local/Org/100%%25/_git/repo",
    ],
    ids=["percent-escape", "double-percent"],
)
def test_get_remote_url_with_percent(tmp_path: Path, remote_url: str) -> None:
    """A `%` in the remote URL is read as git wrote it (useblocks/sphinx-needs#2617).

    Git stores the value verbatim -- a percent-escaped path segment (as Azure DevOps
    URLs carry for a name with a space) or a literal `%%` -- and `configparser`'s
    default interpolation either refused the first (`InterpolationSyntaxError`, which
    stopped every analysis of the repository) or read the second as a single `%`.
    """
    repo_path = init_git_repo(tmp_path, remote_url)
    git_value = subprocess.run(
        [get_git_path(), "config", "--get", "remote.origin.url"],
        cwd=repo_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert git_value == remote_url, "git round-trips the URL unchanged"

    assert utils.get_remote_url(repo_path) == remote_url


def _locale_is_cp1252(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every read that names no encoding decode as cp1252, as on Windows.

    A read without an explicit encoding takes the locale's (`io.text_encoding`), and
    on Windows outside UTF-8 mode that is the ANSI code page -- cp1252 for a Western
    locale -- while git writes its files in UTF-8. Patching `io.text_encoding`
    reproduces that on every platform, in process; an explicit encoding is unaffected.
    """

    def text_encoding(encoding: str | None, stacklevel: int = 2) -> str:
        return "cp1252" if encoding is None else encoding

    monkeypatch.setattr(io, "text_encoding", text_encoding)


def test_get_remote_url_non_ascii_config_under_a_legacy_locale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-ASCII value anywhere in `.git/config` does not stop the read.

    `Ł` is `C5 81` in UTF-8 and `0x81` has no cp1252 character, so a config read in
    the locale encoding raised `UnicodeDecodeError` on Windows (useblocks/sphinx-needs#2617).
    """
    remote_url = "https://github.com/test-user/test-repo.git"
    repo_path = init_git_repo(tmp_path, remote_url)
    git_path = get_git_path()
    subprocess.run(
        [git_path, "config", "user.name", "Łukasz"], cwd=repo_path, check=True
    )
    subprocess.run(
        [git_path, "config", "branch.Ámbito.remote", "origin"],
        cwd=repo_path,
        check=True,
    )
    _locale_is_cp1252(monkeypatch)
    with pytest.raises(UnicodeDecodeError):
        # the simulation holds: a read in the locale encoding fails on this file
        (repo_path / ".git" / "config").read_text()

    assert utils.get_remote_url(repo_path) == remote_url


def test_get_current_rev_non_ascii_branch_under_a_legacy_locale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A branch whose name is not ASCII is followed from `HEAD` in any locale.

    `HEAD` holds `ref: refs/heads/Ámbito`; `Á` is `C3 81` in UTF-8, which a read in
    cp1252 refused (useblocks/sphinx-needs#2617).
    """
    repo_path = init_git_repo(tmp_path, "https://github.com/test-user/test-repo.git")
    subprocess.run(
        [get_git_path(), "checkout", "-b", "Ámbito"],
        cwd=repo_path,
        check=True,
        capture_output=True,
    )
    rev = get_current_commit_hash(repo_path)
    _locale_is_cp1252(monkeypatch)
    with pytest.raises(UnicodeDecodeError):
        (repo_path / ".git" / "HEAD").read_text()

    assert utils.get_current_rev(repo_path) == rev


class _Warnings:
    """Stands in for the analysis' logger and keeps each warning's message, subtype and
    location."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str]] = []
        self.locations: list[str | None] = []

    def warning(
        self, msg: str, *, subtype: str = "", location: str | None = None
    ) -> None:
        self.seen.append((msg, subtype))
        self.locations.append(location)


def test_get_remote_url_config_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `config` that cannot be read is warned about and gives no URL, as a missing one.

    A directory stands in for every unreadable file (one this user may not read, too):
    the read raises `OSError` on every platform, and it must not stop the analysis.
    """
    repo_path = init_git_repo(tmp_path, "https://github.com/test-user/test-repo.git")
    config = repo_path / ".git" / "config"
    config.unlink()
    config.mkdir()
    warnings = _Warnings()
    monkeypatch.setattr(utils, "logger", warnings)

    assert utils.get_remote_url(repo_path) is None
    assert len(warnings.seen) == 1, warnings.seen
    message, subtype = warnings.seen[0]
    assert subtype == "git_config"
    assert message.startswith(f"{config} cannot be read: ")
    assert warnings.locations == [str(config)]


_RAW_BYTE_NAMES = pytest.mark.skipif(
    sys.platform == "win32",
    reason="git for Windows writes ref names in UTF-8, so a name holding a byte that "
    "is not UTF-8 cannot occur there",
)


def _git_bytes(repo_path: Path, *args: str | bytes) -> str:
    """Run git with arguments that may be raw bytes (a ref name that is not UTF-8)."""
    command = [os.fsencode(get_git_path()), b"-C", os.fsencode(repo_path)]
    command += [arg if isinstance(arg, bytes) else arg.encode() for arg in args]
    result = subprocess.run(command, check=True, capture_output=True)
    return result.stdout.decode().strip()


def _two_commits_two_branches(repo_path: Path) -> tuple[str, str]:
    r"""Check out `\xc1mbito` at the second commit, with `\xc0mbito` at the first.

    The two names differ only in a byte that is not UTF-8; a decode that replaces
    such bytes reads both as `\ufffdmbito`. Returns (HEAD's commit, the other's).
    """
    _git_bytes(repo_path, "commit", "-q", "--allow-empty", "-m", "two")
    two = _git_bytes(repo_path, "rev-parse", "HEAD")
    one = _git_bytes(repo_path, "rev-parse", "HEAD~1")
    _git_bytes(repo_path, "update-ref", b"refs/heads/\xc0mbito", one)
    _git_bytes(repo_path, "update-ref", b"refs/heads/\xc1mbito", two)
    _git_bytes(repo_path, "symbolic-ref", "HEAD", b"refs/heads/\xc1mbito")
    assert _git_bytes(repo_path, "rev-parse", "HEAD") == two
    return two, one


@_RAW_BYTE_NAMES
def test_get_current_rev_raw_byte_branch_packed(tmp_path: Path) -> None:
    """In `packed-refs`, HEAD's branch is told from one differing in a non-UTF-8 byte.

    Read with replacement both names were the same string, and the first line of
    `packed-refs` -- the OTHER branch -- gave its commit, silently.
    """
    repo_path = init_git_repo(tmp_path, "https://github.com/test-user/test-repo.git")
    head, _other = _two_commits_two_branches(repo_path)
    _git_bytes(repo_path, "pack-refs", "--all")
    assert not list((repo_path / ".git" / "refs" / "heads").iterdir())

    assert utils.get_current_rev(repo_path) == head


@_RAW_BYTE_NAMES
def test_get_current_rev_raw_byte_branch_loose(tmp_path: Path) -> None:
    """A loose ref whose name holds a non-UTF-8 byte is found by that name."""
    repo_path = init_git_repo(tmp_path, "https://github.com/test-user/test-repo.git")
    head, _other = _two_commits_two_branches(repo_path)

    assert utils.get_current_rev(repo_path) == head


@_RAW_BYTE_NAMES
def test_get_current_rev_raw_byte_branch_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A HEAD naming a missing non-UTF-8 branch is warned about, in text that encodes.

    The name is kept as a surrogate to find its file, and a surrogate cannot be
    written out: the message shows the byte as U+FFFD instead.
    """
    repo_path = init_git_repo(tmp_path, "https://github.com/test-user/test-repo.git")
    _git_bytes(repo_path, "symbolic-ref", "HEAD", b"refs/heads/\xc1mbito")
    warnings = _Warnings()
    monkeypatch.setattr(utils, "logger", warnings)

    assert utils.get_current_rev(repo_path) is None
    assert len(warnings.seen) == 1, warnings.seen
    message, subtype = warnings.seen[0]
    assert subtype == "git_ref"
    assert "\ufffdmbito does not exist" in message
    message.encode("utf-8")


@pytest.fixture(scope="module")
def latin1_locale(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The environment of a Python whose file-system encoding is Latin-1, not UTF-8.

    Compiled into a scratch `LOCPATH`, so the machine needs `localedef` and glibc's
    locale sources but no installed locale; skipped where they are missing, and off
    Linux (macOS and Windows file names are UTF-8 in any locale).
    """
    if sys.platform != "linux":
        pytest.skip("only a POSIX file-system encoding follows the locale (Linux)")
    localedef = shutil.which("localedef")
    if localedef is None:
        pytest.skip("no localedef to compile a Latin-1 locale")
    locpath = tmp_path_factory.mktemp("locale")
    subprocess.run(
        [
            localedef,
            "-i",
            "en_US",
            "-f",
            "ISO-8859-1",
            str(locpath / "en_US.ISO-8859-1"),
        ],
        capture_output=True,
        check=False,
    )
    env = {
        **os.environ,
        "LOCPATH": str(locpath),
        "LC_ALL": "en_US.ISO-8859-1",
        "PYTHONUTF8": "0",
        "PYTHONCOERCECLOCALE": "0",
    }
    encoding = subprocess.run(
        [sys.executable, "-c", "import sys; print(sys.getfilesystemencoding())"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if encoding != "iso8859-1":
        pytest.skip(f"the Latin-1 locale could not be compiled (got {encoding!r})")
    return env


@_RAW_BYTE_NAMES
@pytest.mark.parametrize("packed", [False, True], ids=["loose", "packed"])
@pytest.mark.parametrize(
    "name",
    ["refs/heads/Ámbito".encode(), b"refs/heads/\xc1mbito"],
    ids=["utf-8-name", "raw-byte-name"],
)
def test_get_current_rev_under_a_latin1_file_system_encoding(
    tmp_path: Path, latin1_locale: dict[str, str], name: bytes, packed: bool
) -> None:
    """HEAD's branch is found where file names are not encoded in UTF-8.

    The ref name is decoded from HEAD as UTF-8, but its loose ref is the file named by
    the name's own bytes: built through a Latin-1 file-system encoding, the decoded
    `Ámbito` named the bytes `C1 6D ...` rather than `C3 81 6D ...`, and the branch
    was not found where a locale-encoding read of HEAD had found it.
    """
    repo_path = init_git_repo(tmp_path, "https://github.com/test-user/test-repo.git")
    rev = _git_bytes(repo_path, "rev-parse", "HEAD")
    _git_bytes(repo_path, "update-ref", name, rev)
    _git_bytes(repo_path, "symbolic-ref", "HEAD", name)
    if packed:
        _git_bytes(repo_path, "pack-refs", "--all")
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from sphinx_codelinks.analyse import utils\n"
        "print(utils.get_current_rev(Path(sys.argv[1])))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(repo_path)],
        env=latin1_locale,
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.strip() == rev, result.stderr


# ========== YAML-specific tests ==========


@pytest.mark.parametrize(
    ("code", "expected_structure"),
    [
        # Basic key-value pair
        (
            b"""
                # Comment before key
                database:
                  host: localhost
            """,
            "database:",
        ),
        # Comment in nested structure
        (
            b"""
                services:
                  web:
                    # Comment before image
                    image: nginx:latest
            """,
            "image: nginx:latest",
        ),
        # Comment before list item
        (
            b"""
                items:
                  # Comment before list item
                  - name: item1
                    value: test
            """,
            "- name: item1",
        ),
        # Comment in document structure
        (
            b"""---
# Comment in document
version: "3.8"
services:
  app:
    build: .
            """,
            "version:",
        ),
        # Flow mapping structure
        (
            b"""
                # Comment before flow mapping
                config: {debug: true, port: 8080}
            """,
            "config:",
        ),
    ],
)
def test_find_yaml_next_structure(code, expected_structure, init_yaml_tree_sitter):
    """Test the find_yaml_next_structure function."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert comments, "No comments found in the code"

    next_structure = utils.find_yaml_next_structure(comments[0])
    assert next_structure, "No next structure found"
    structure_text = next_structure.text.decode("utf-8")
    assert expected_structure in structure_text


@pytest.mark.parametrize(
    ("code", "expected_structure"),
    [
        # Comment associated with key-value pair
        (
            b"""
                # Database configuration
                database:
                  host: localhost
                  port: 5432
            """,
            "database:",
        ),
        # Comment associated with nested structure
        (
            b"""
                services:
                  web:
                    # Web service image
                    image: nginx:latest
                    ports:
                      - "80:80"
            """,
            "image: nginx:latest",
        ),
        # Comment associated with list item
        (
            b"""
                dependencies:
                  # First dependency
                  - name: redis
                    version: "6.0"
                  - name: postgres
                    version: "13"
            """,
            "- name: redis",
        ),
        # Comment inside parent structure
        (
            b"""
                app:
                  # Internal comment
                  name: myapp
                  version: "1.0"
            """,
            "name: myapp",
        ),
    ],
)
def test_find_yaml_associated_structure(
    code, expected_structure, init_yaml_tree_sitter
):
    """Test the find_yaml_associated_structure function."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert comments, "No comments found in the code"

    associated_structure = utils.find_yaml_associated_structure(comments[0])
    assert associated_structure, "No associated structure found"
    structure_text = associated_structure.text.decode("utf-8")
    assert expected_structure in structure_text


@pytest.mark.parametrize(
    ("code", "expected_results"),
    [
        # Multiple comments in sequence
        (
            b"""
                # First comment
                # Second comment
                database:
                  host: localhost
            """,
            ["database:", "database:"],  # Both comments should associate with database
        ),
        # Comments at different nesting levels
        (
            b"""
                # Top level comment
                services:
                  web:
                    # Nested comment
                    image: nginx:latest
            """,
            ["services:", "image: nginx:latest"],
        ),
    ],
)
def test_multiple_yaml_comments(code, expected_results, init_yaml_tree_sitter):
    """Test handling of multiple YAML comments in the same file."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)

    assert len(comments) == len(expected_results), (
        f"Expected {len(expected_results)} comments, found {len(comments)}"
    )

    for i, comment in enumerate(comments):
        associated_structure = utils.find_yaml_associated_structure(comment)
        assert associated_structure, f"No associated structure found for comment {i}"
        structure_text = associated_structure.text.decode("utf-8")
        assert expected_results[i] in structure_text


@pytest.mark.parametrize(
    ("code", "has_structure"),
    [
        # Comment at end of file with no following structure
        (
            b"""
database:
  host: localhost
# End of file comment
            """,
            True,  # This will actually find the parent database structure
        ),
        # Comment with only whitespace after
        (
            b"""
                # Lonely comment


            """,
            False,
        ),
        # Comment before valid structure
        (
            b"""
                # Valid comment
                key: value
            """,
            True,
        ),
    ],
)
def test_yaml_edge_cases(code, has_structure, init_yaml_tree_sitter):
    """Test edge cases in YAML comment processing."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)

    if comments:
        structure = utils.find_yaml_associated_structure(comments[0])
        if has_structure:
            assert structure, "Expected to find associated structure"
        else:
            assert structure is None, "Expected no associated structure"
    else:
        assert not has_structure, "No comments found but structure was expected"


@pytest.mark.parametrize(
    ("code", "expected_structures"),
    [
        # Simpler nested YAML structure
        (
            b"""# Global configuration
version: "3.8"

# Services section
services:
  web:
    image: nginx:latest
    # Port configuration
    ports:
      - "80:80"
            """,
            [
                "version:",  # Global configuration
                "services:",  # Services section
                '- "80:80"',  # Port configuration
            ],
        ),
    ],
)
def test_complex_yaml_structure(code, expected_structures, init_yaml_tree_sitter):
    """Test complex nested YAML structures with multiple comments."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)

    assert len(comments) == len(expected_structures), (
        f"Expected {len(expected_structures)} comments, found {len(comments)}"
    )

    for i, comment in enumerate(comments):
        associated_structure = utils.find_yaml_associated_structure(comment)
        assert associated_structure, f"No associated structure found for comment {i}"
        structure_text = associated_structure.text.decode("utf-8")
        assert expected_structures[i] in structure_text, (
            f"Expected '{expected_structures[i]}' in structure text: '{structure_text}'"
        )


@pytest.mark.parametrize(
    ("code", "expected_type"),
    [
        # Block mapping pair
        (
            b"""
                # Comment
                key: value
            """,
            "block_mapping_pair",
        ),
        # Block sequence item
        (
            b"""
                items:
                  # Comment
                  - item1
            """,
            "block_sequence_item",
        ),
        # Nested block mapping
        (
            b"""
                services:
                  # Comment
                  web:
                    image: nginx
            """,
            "block_mapping_pair",
        ),
    ],
)
def test_yaml_structure_types(code, expected_type, init_yaml_tree_sitter):
    """Test that YAML structures return the correct node types."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    assert comments, "No comments found"

    structure = utils.find_yaml_associated_structure(comments[0])
    assert structure, "No associated structure found"
    assert structure.type == expected_type, (
        f"Expected type {expected_type}, got {structure.type}"
    )


def test_yaml_document_structure(init_yaml_tree_sitter):
    """Test YAML document structure handling."""
    code = b"""---
# Document comment
apiVersion: v1
kind: ConfigMap
metadata:
  name: my-config
data:
  # Data comment
  config.yml: |
    setting: value
    """

    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)

    # Should find both comments
    assert len(comments) >= 2, f"Expected at least 2 comments, found {len(comments)}"

    # First comment should associate with apiVersion
    first_structure = utils.find_yaml_associated_structure(comments[0])
    assert first_structure, "No structure found for first comment"
    first_text = first_structure.text.decode("utf-8")
    assert "apiVersion:" in first_text

    # Second comment should associate with config.yml
    second_structure = utils.find_yaml_associated_structure(comments[1])
    assert second_structure, "No structure found for second comment"
    second_text = second_structure.text.decode("utf-8")
    assert "config.yml:" in second_text


def test_yaml_inline_comments_current_behavior(init_yaml_tree_sitter):
    """Test improved behavior of inline comments in YAML after the fix."""
    code = b"""key1: value1  # inline comment about key1
key2: value2
key3: value3  # inline comment about key3
"""

    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)

    assert len(comments) == 2, f"Expected 2 comments, found {len(comments)}"

    # Fixed behavior: inline comment about key1 now correctly associates with key1
    first_structure = utils.find_yaml_associated_structure(comments[0])
    assert first_structure, "No structure found for first comment"
    first_text = first_structure.text.decode("utf-8")
    assert "key1:" in first_text, f"Expected 'key1:' in '{first_text}'"

    # Fixed behavior: inline comment about key3 now correctly associates with key3
    second_structure = utils.find_yaml_associated_structure(comments[1])
    assert second_structure, "No structure found for second comment"
    second_text = second_structure.text.decode("utf-8")
    assert "key3:" in second_text, f"Expected 'key3:' in '{second_text}'"


@pytest.mark.parametrize(
    ("code", "expected_associations"),
    [
        # Basic inline comment case
        (
            b"""key1: value1  # comment about key1
key2: value2
            """,
            ["key1:"],  # Now correctly associates with key1
        ),
        # Multiple inline comments
        (
            b"""database:
  host: localhost  # production server
  port: 5432       # default postgres port
  user: admin
            """,
            [
                "host: localhost",
                "port: 5432",
            ],  # Now correctly associates with the right structures
        ),
    ],
)
def test_yaml_inline_comments_fixed_behavior(
    code, expected_associations, init_yaml_tree_sitter
):
    """Test that inline comments now correctly associate with the structure they comment on."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)

    assert len(comments) == len(expected_associations), (
        f"Expected {len(expected_associations)} comments, found {len(comments)}"
    )

    for i, comment in enumerate(comments):
        structure = utils.find_yaml_associated_structure(comment)
        assert structure, f"No structure found for comment {i}"
        structure_text = structure.text.decode("utf-8")
        assert expected_associations[i] in structure_text, (
            f"Expected '{expected_associations[i]}' in structure text: '{structure_text}'"
        )


@pytest.mark.parametrize(
    ("code", "expected_associations"),
    [
        # Inline comments with list items
        (
            b"""items:
  - name: item1  # first item
  - name: item2  # second item
            """,
            [
                "name: item1",
                "name: item2",
            ],  # The inline comment finds the key-value pair within the list item
        ),
        # Mixed inline and block comments
        (
            b"""# Block comment for database
database:
  host: localhost  # inline comment for host
  port: 5432
  # Block comment for user
  user: admin
            """,
            ["database:", "host: localhost", "user: admin"],
        ),
        # Inline comments in nested structures
        (
            b"""services:
  web:
    image: nginx  # web server image
    ports:
      - "80:80"   # http port
            """,
            ["image: nginx", '- "80:80"'],
        ),
    ],
)
def test_yaml_inline_comments_comprehensive(
    code, expected_associations, init_yaml_tree_sitter
):
    """Comprehensive test for inline comment behavior in various YAML structures."""
    parser, query = init_yaml_tree_sitter
    comments = utils.extract_comments(code, parser, query)
    comments.sort(key=lambda x: x.start_point.row)

    assert len(comments) == len(expected_associations), (
        f"Expected {len(expected_associations)} comments, found {len(comments)}"
    )

    for i, comment in enumerate(comments):
        structure = utils.find_yaml_associated_structure(comment)
        assert structure, (
            f"No structure found for comment {i}: '{comment.text.decode('utf-8')}'"
        )
        structure_text = structure.text.decode("utf-8")
        assert expected_associations[i] in structure_text, (
            f"Comment {i} '{comment.text.decode('utf-8')}' -> Expected '{expected_associations[i]}' in '{structure_text}'"
        )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("a@file.com", False, id="address"),
        pytest.param("x@module", False, id="no-left-boundary"),
        pytest.param("* @file", True, id="after-star"),
        pytest.param("\\file widget.h", True, id="backslash-at-start"),
        pytest.param("@filename", False, id="longer-word"),
        pytest.param("@file_x", False, id="underscore"),
        pytest.param("/// @fileoverview Widgets.", True, id="fileoverview"),
        pytest.param("@fileͅ x", True, id="non-ascii-mark-ends-the-word"),
    ],
)
def test_documents_file(text: str, expected: bool) -> None:
    """A file tag counts at the start of the text or after whitespace, ``*``, ``/`` or
    ``!``, and only as a whole ASCII word: an address or a longer word never counts,
    and a non-ASCII mark ends the word rather than extending it."""
    assert utils.documents_file(text) is expected


@pytest.mark.parametrize(
    "line",
    [
        ".COMPONENT",
        ".ROLE",
        ".FUNCTIONALITY",
        ".FORWARDHELPTARGETNAME Get-Item",
        ".FORWARDHELPCATEGORY Cmdlet",
        ".REMOTEHELPRUNSPACE $session",
        ".EXTERNALHELP Px-help.xml",
        ".forwardhelptargetname",
    ],
)
def test_every_powershell_help_keyword_makes_help(line, init_powershell_tree_sitter):
    """Each of PowerShell's comment-based-help keywords, the rarer ones included, makes
    a comment first in a function's body that function's help."""
    parser, query = init_powershell_tree_sitter
    source = f"function Outer {{\n    <#\n    {line}\n    marker\n    #>\n    function Inner {{ }}\n}}\n"
    assert _powershell_attached(source, parser, query) == (
        "function Outer {",
        "doc_comment",
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "Describe 'outer' {\n    # marker\n    Describe 'x' { } | Out-Null\n}\n",
            ("Describe 'x' { }", "leading"),
            id="leading-entity-first",
        ),
        pytest.param(
            "Describe 'outer' {\n    It 'tx' { } | Out-Null # marker\n}\n",
            ("It 'tx' { }", "trailing"),
            id="trailing-entity-first",
        ),
        pytest.param(
            "Describe 'outer' {\n    # marker\n    Get-Thing | It 'y' { }\n}\n",
            ("It 'y' { }", "leading"),
            id="leading-entity-after-a-command",
        ),
        pytest.param(
            "Describe 'outer' {\n    # marker\n    It 'a' { } && It 'b' { }\n}\n",
            ("It 'a' { }", "leading"),
            id="leading-chain-of-two-entities",
        ),
        # the comment is in ForEach-Object's block, not in the Describe before it
        pytest.param(
            "Describe 'outer' {\n    Describe 'x' { } | ForEach-Object {\n"
            "        # marker\n        $_\n    }\n}\n",
            ("Describe 'outer' {", "enclosing"),
            id="enclosing-past-a-pipeline-entity-it-is-not-in",
        ),
        pytest.param(
            "Describe 'outer' {\n    # marker\n    Get-Thing | Out-Null\n}\n",
            ("Describe 'outer' {", "enclosing"),
            id="pipeline-of-no-entity",
        ),
    ],
)
def test_a_powershell_pipeline_is_its_first_entity(
    source, expected, init_powershell_tree_sitter
):
    """A pipeline (or a chain of them) is the first of its commands, in source order,
    that is an entity, on the leading and the trailing path alike; without one it is no
    entity. A comment inside a command of a pipeline is in that command, never in the
    pipeline's entity when it is another command."""
    parser, query = init_powershell_tree_sitter
    assert _powershell_attached(source, parser, query) == expected


def _branch(repo_path: Path) -> str:
    """The branch ``HEAD`` names (``main`` or ``master``, as git was set up)."""
    return _git(repo_path, "symbolic-ref", "--short", "HEAD")


def _analyse_git(src_dir: Path, monkeypatch: pytest.MonkeyPatch) -> tuple:
    """What a project's analysis reads from its repository, and what it warned."""
    warnings = _Warnings()
    monkeypatch.setattr(utils, "logger", warnings)
    analyse = SourceAnalyse(
        SourceAnalyseConfig(src_files=[], src_dir=src_dir), name="p"
    )
    return (
        analyse.git_root,
        analyse.git_remote_url,
        analyse.git_commit_rev,
        warnings.seen,
    )


def _cannot_be_read(path: Path, subtype: str, seen: list[tuple[str, str]]) -> None:
    """``seen`` is the one warning for ``path``, which cannot be read (#2708)."""
    assert len(seen) == 1, seen
    message, found = seen[0]
    assert found == subtype
    assert message.startswith(f"project 'p': {path} cannot be read ("), message
    assert message.endswith("); no remote links are written for it"), message


def _repository_shapes(tmp_path: Path, shape: str) -> tuple[Path, Path, Path, str]:
    """A repository (or a branch worktree of one) and its git file of ``shape``:
    ``(work tree, the file, the main repository, the warning's subtype)``."""
    main = init_git_repo(
        tmp_path / "main", "https://github.com/test-user/test-repo.git"
    )
    git_dir = main / ".git"
    if shape == "head":
        return main, git_dir / "HEAD", main, "git_head"
    if shape == "loose_ref":
        return main, git_dir / "refs" / "heads" / _branch(main), main, "git_ref"
    if shape == "packed_refs":
        _git(main, "pack-refs", "--all")
        assert not list((git_dir / "refs" / "heads").iterdir())
        return main, git_dir / "packed-refs", main, "git_ref"
    worktree = tmp_path / "worktree"
    _git(main, "worktree", "add", "-q", "-b", "a-worktree-branch", str(worktree))
    return worktree, git_dir / "worktrees" / "worktree" / "commondir", main, "git_head"


@pytest.mark.parametrize("shape", ["head", "loose_ref", "packed_refs", "commondir"])
def test_a_git_file_that_cannot_be_read_is_warned_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    """A git file that is there and cannot be read -- ``HEAD``, a loose ref,
    ``packed-refs``, a worktree's ``commondir`` -- is one warning naming it and the
    error, and no commit, so no remote links, instead of an exception that stopped the
    build (#2708).

    A directory stands in for every unreadable file (one this user may not read, too):
    the read raises ``OSError`` on every platform and as root, where a mode does not
    bind. The mode-000 twins below are the same cases for a user they bind.
    """
    work_tree, unreadable, _main, subtype = _repository_shapes(tmp_path, shape)
    unreadable.unlink()
    unreadable.mkdir()

    root, remote_url, commit, seen = _analyse_git(work_tree / "src", monkeypatch)

    assert (root, remote_url, commit) == (work_tree, None, None)
    _cannot_be_read(unreadable, subtype, seen)
    # the system's words, as for any file it refuses to read
    assert "Errno" in seen[0][0]


def test_a_git_file_that_cannot_be_read_through_the_read_seam(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every git file is read through one function, so a read that fails as a mode
    would make it fail (``PermissionError``) is the same one warning, on every
    platform and as root."""
    work_tree, head, _main, _subtype = _repository_shapes(tmp_path, "head")
    real = utils._read_git_text

    def refuse_head(path: Path, errors: str = "surrogateescape") -> str:
        if path == head:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, errors)

    monkeypatch.setattr(utils, "_read_git_text", refuse_head)

    root, remote_url, commit, seen = _analyse_git(work_tree / "src", monkeypatch)

    assert (root, remote_url, commit) == (work_tree, None, None)
    _cannot_be_read(head, "git_head", seen)
    assert "[Errno 13] Permission denied" in seen[0][0]


_MODES_BIND = pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions that bind the running user",
)


@_MODES_BIND
@pytest.mark.parametrize(
    ("shape", "locked", "named"),
    [
        pytest.param("head", ".git", ".git/HEAD", id="git-directory"),
        pytest.param("head", ".git/HEAD", ".git/HEAD", id="head"),
        pytest.param("loose_ref", "<file>", "<file>", id="loose-ref"),
        pytest.param("loose_ref", ".git/refs/heads", "<file>", id="refs-heads"),
        pytest.param("packed_refs", "<file>", "<file>", id="packed-refs"),
        pytest.param("commondir", "<file>", "<file>", id="worktree-commondir"),
        pytest.param(
            "commondir",
            ".git/worktrees/worktree",
            ".git/worktrees/worktree/HEAD",
            id="worktree-git-directory",
        ),
        pytest.param(
            "commondir",
            ".git/worktrees",
            ".git/worktrees/worktree",
            id="worktrees-not-searchable",
        ),
    ],
)
def test_a_git_file_this_user_may_not_read_is_warned_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    locked: str,
    named: str,
) -> None:
    """The cases of :func:`test_a_git_file_that_cannot_be_read_is_warned_once` made by
    a mode (000), as the issue found them, and the directories above: each one
    warning naming the first file that could not be read (#2708). A probe for a
    file's kind answers ``False`` where ``stat`` fails (``os.path``), the same on every
    Python: pathlib's re-raise ``EACCES`` below 3.14."""
    work_tree, file, main, subtype = _repository_shapes(tmp_path, shape)
    locked_path = file if locked == "<file>" else main / locked
    named_path = file if named == "<file>" else main / named
    if named_path.parent.name == "worktree" or named_path.name == "worktree":
        subtype = "git_head"
    locked_path.chmod(0)
    try:
        root, remote_url, commit, seen = _analyse_git(work_tree / "src", monkeypatch)
    finally:
        locked_path.chmod(0o755)

    assert (root, remote_url, commit) == (work_tree, None, None)
    _cannot_be_read(named_path, subtype, seen)
    assert "Permission denied" in seen[0][0]


@pytest.mark.parametrize("container", ["", "class Widget {\n"], ids=["file", "class"])
@pytest.mark.parametrize("separator", [" ", "\n"], ids=["same-row", "next-row"])
@pytest.mark.parametrize("length", [1, 6, 10, 11, 20, 40])
def test_the_length_of_a_macro_after_the_parameters_changes_nothing(
    length: int,
    separator: str,
    container: str,
    init_cpp_tree_sitter: tuple[Parser, Query],
) -> None:
    """The grammar recovers from a macro after a prototype's parameters in one of two
    shapes, by the length of its name; the marker above the ``#if`` is on the prototype in
    both, and above two such macros on nothing in both."""
    head, tail = container, "};\n" if container else ""
    prototype = "void declared(int a, char b)" + separator + "M" * length

    def attached(rest: str) -> tuple[str, str, str] | utils.Unattached | None:
        arms = f"// marker\n#if FEATURE_B\n{prototype}{rest};\n#endif\n"
        return _attached_to(head + arms + tail, *init_cpp_tree_sitter)

    documented = attached("")
    assert isinstance(documented, tuple)
    assert documented[1].startswith("void declared(int a, char b)")
    assert documented[2] == "leading"
    assert attached(" N") is ABOVE_CONDITIONAL
