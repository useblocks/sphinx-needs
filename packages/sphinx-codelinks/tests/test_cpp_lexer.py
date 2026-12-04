"""The comment-aware lexer of ``analyse/cpp_lexer.py`` (package U, U3): where a C or C++
file's directive lines are, their conditional operands, and the code tokens between them.

The cases are ubCode's (``parse::active_arms`` and ``active_arms::conditionals`` unit
tests), case for case where the two read the same thing, so both tools find the same
directive lines.
"""

from __future__ import annotations

import pytest

from sphinx_codelinks.analyse import cpp_lexer


def _directives(source: str) -> list[tuple[str, str]]:
    return [
        (directive.keyword, directive.operand)
        for directive in cpp_lexer.directives(source.encode())
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "#define X 1 /* why */\nint a;\n", [("define", "")], id="u3_define"
        ),
        pytest.param("#include <vector>\n", [("include", "")], id="u3_include"),
        pytest.param(
            '#undef X\n#\n# 12 "f.c"\n',
            [("undef", ""), ("", ""), ("12", "")],
            id="u3_undef_null_line_marker",
        ),
        pytest.param(
            "  #  if A\nint a;\n#endif\n",
            [("if", "A"), ("endif", "")],
            id="u3_spaced_if",
        ),
        pytest.param(
            "# /* c */ ifdef A\n#endif\n",
            [("ifdef", "A"), ("endif", "")],
            id="u3_a_comment_before_the_keyword",
        ),
        pytest.param(
            "#if A\n#elifdef B\n#elifndef C\n#elif D\n#else\n#endif\n",
            [
                ("if", "A"),
                ("elifdef", "B"),
                ("elifndef", "C"),
                ("elif", "D"),
                ("else", ""),
                ("endif", ""),
            ],
            id="u3_every_conditional_keyword",
        ),
        pytest.param(
            "#ifx\n#endifx\n", [("ifx", ""), ("endifx", "")], id="u3_not_a_keyword"
        ),
        pytest.param(
            "#en\\\ndif\nint a;\n", [("endif", "")], id="u3_a_spliced_keyword"
        ),
        pytest.param(
            "%:if 1\nint a;\n%:endif\n%:define X\n",
            [("if", "1"), ("endif", ""), ("define", "")],
            id="u3_digraphs",
        ),
        pytest.param(
            "  /* c */ #ifdef V\nint v;\n#endif\n",
            [("ifdef", "V"), ("endif", "")],
            id="u3_after_a_comment_on_its_row",
        ),
        pytest.param(
            "int n = 1'000;\n#endif\n", [("endif", "")], id="u3_digit_separator"
        ),
        pytest.param(
            "﻿#ifdef A\n#endif\n",
            [("ifdef", "A"), ("endif", "")],
            id="u3_after_a_byte_order_mark",
        ),
        pytest.param(
            "int a; /* one\ntwo */ #if X\n#endif\n",
            [("endif", "")],
            id="u3_after_a_comment_begun_after_code",
        ),
    ],
)
def test_a_directive_is_read_as_the_compiler_reads_it(
    source: str, expected: list[tuple[str, str]]
) -> None:
    """A ``#`` (or ``%:``) opens a directive when only blank space, splices and comments
    stand before it on its line; its keyword is read past blank space and block
    comments and through splices; any directive is found, the conditionals with their
    operand. A comment that began after code on an earlier row does not start a line."""
    assert _directives(source) == expected


@pytest.mark.parametrize(
    "source",
    [
        pytest.param('const char *s = "\\n#if X";\n', id="u3_string"),
        pytest.param('const char *s =\n"#if 0";\n', id="u3_string_on_its_own_line"),
        pytest.param('const char *s = "a\\\n#if X";\n', id="u3_spliced_string"),
        pytest.param("char c = '#'; char d = '%';\n", id="u3_character"),
        pytest.param('auto s = R"x(\n#if Y\n)x";\n', id="u3_raw_string"),
        pytest.param('auto s = u8R"(\n#endif\n)";\n', id="u3_prefixed_raw_string"),
        pytest.param("/*\n#if Z\n*/\nint z;\n", id="u3_block_comment"),
        pytest.param("// a \\\n#endif\nint w;\n", id="u3_continued_line_comment"),
        pytest.param("int a; # if x\n", id="u3_after_code"),
        pytest.param("int a = 5 %:if;\n", id="u3_a_percent_sign_after_code"),
    ],
)
def test_no_directive_in_a_literal_a_comment_or_after_code(source: str) -> None:
    """A ``#`` inside a string, a character literal, a raw string or a comment, or after
    code on its line, starts no directive."""
    assert _directives(source) == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            'auto s = R"too_long_delimiter_x(\n#if A\n)too_long_delimiter_x";\n',
            [("if", "A")],
            id="u3_a_long_delimiter_is_a_plain_string",
        ),
        pytest.param(
            'auto s = R"a b(\n#if A\n)a b";\n',
            [("if", "A")],
            id="u3_a_blank_in_the_delimiter_is_a_plain_string",
        ),
        pytest.param(
            'auto s = R"x(\n#if A\n', [], id="u3_an_unclosed_raw_string_runs_to_the_end"
        ),
        pytest.param(
            'const char *s = "open\n#if A\n#endif\n',
            [("if", "A"), ("endif", "")],
            id="u3_an_unclosed_string_ends_at_its_line",
        ),
        pytest.param(
            "/* never closed\n#if A\n", [], id="u3_an_unclosed_comment_runs_to_the_end"
        ),
    ],
)
def test_where_a_literal_or_a_comment_ends(
    source: str, expected: list[tuple[str, str]]
) -> None:
    """A raw string's delimiter is at most 16 bytes and holds no blank space, else the
    literal is a plain string, which ends at its line; a raw string or a block comment
    without its end runs to the text's end."""
    assert _directives(source) == expected


@pytest.mark.parametrize(
    ("source", "operand"),
    [
        pytest.param("#if A /* why */ && B\n#endif\n", "A && B", id="u3_block_comment"),
        pytest.param("#if A // why\n#endif\n", "A", id="u3_line_comment"),
        pytest.param("#if A/**/B\n#endif\n", "A B", id="u3_comment_between_tokens"),
        pytest.param(
            "#if A /* one\n two */ || B\n#endif\n", "A || B", id="u3_multi_line_comment"
        ),
        pytest.param(
            "#if A && \\\n  B\n#endif\n", "A && B", id="u3_splice_between_tokens"
        ),
        pytest.param(
            "#if defi\\\nned(X)\n#endif\n", "defined(X)", id="u3_splice_in_a_token"
        ),
        pytest.param("#if A && \\\r\n B\n#endif\n", "A && B", id="u3_crlf_splice"),
        pytest.param(
            "#if A /* c */ \\\n || B // d\n#endif\n",
            "A || B",
            id="u3_comment_and_splice",
        ),
        pytest.param("#if \t A   ==\t1 \n#endif\n", "A == 1", id="u3_blank_runs"),
        pytest.param("#if C == '/'\n#endif\n", "C == '/'", id="u3_character_literal"),
        pytest.param(
            '#if S == "//x"\n#endif\n',
            'S == "//x"',
            id="u3_comment_marker_in_a_literal",
        ),
        pytest.param("#if A \r\n#endif\r\n", "A", id="u3_crlf"),
        pytest.param("#ifdef  X // why\n#endif\n", "X", id="u3_ifdef_operand"),
        pytest.param("#if 0 /* off */\n#endif\n", "0", id="u3_a_constant"),
    ],
)
def test_the_operand_is_normalised(source: str, operand: str) -> None:
    """A conditional's operand is its text after the keyword without its comments (each
    one ending a piece) and splices (joined, a token they cut included), every blank run
    one space, none at either end; a literal's text stays."""
    assert _directives(source)[0][1] == operand


def test_a_directive_runs_through_its_last_line() -> None:
    """A directive line runs to the line feed that ends it: a splice continues it, and a
    block comment that spans rows takes it to the row where the comment ends."""
    source = b"#if A && \\\n  B\nint a;\n#else /* x\ny */ int b;\n#endif\n"
    found = cpp_lexer.directives(source)
    assert [(d.keyword, source[d.hash : d.end]) for d in found] == [
        ("if", b"#if A && \\\n  B"),
        ("else", b"#else /* x\ny */ int b;"),
        ("endif", b"#endif"),
    ]
    assert found[1].operand == "int b;"


def test_the_code_tokens() -> None:
    """The code tokens lie outside comments and directive lines: an identifier, a
    literal (a prefixed or raw one whole, a pp-number), any other character, ``::`` as
    one token."""
    source = (
        b"#define API x\n"
        b"/* c */ class API Foo : public ::ns::Base { // d\n"
        b'  int x = 1e+5; const char *s = u8"a"; auto r = R"(\n#if)";\n'
        b"};\n"
    )
    tokens = cpp_lexer.code_tokens(source)
    assert [(t.kind, source[t.start : t.end].decode()) for t in tokens] == [
        (cpp_lexer.WORD, "class"),
        (cpp_lexer.WORD, "API"),
        (cpp_lexer.WORD, "Foo"),
        (cpp_lexer.PUNCT, ":"),
        (cpp_lexer.WORD, "public"),
        (cpp_lexer.PUNCT, "::"),
        (cpp_lexer.WORD, "ns"),
        (cpp_lexer.PUNCT, "::"),
        (cpp_lexer.WORD, "Base"),
        (cpp_lexer.PUNCT, "{"),
        (cpp_lexer.WORD, "int"),
        (cpp_lexer.WORD, "x"),
        (cpp_lexer.PUNCT, "="),
        (cpp_lexer.LITERAL, "1e+5"),
        (cpp_lexer.PUNCT, ";"),
        (cpp_lexer.WORD, "const"),
        (cpp_lexer.WORD, "char"),
        (cpp_lexer.PUNCT, "*"),
        (cpp_lexer.WORD, "s"),
        (cpp_lexer.PUNCT, "="),
        (cpp_lexer.LITERAL, 'u8"a"'),
        (cpp_lexer.PUNCT, ";"),
        (cpp_lexer.WORD, "auto"),
        (cpp_lexer.WORD, "r"),
        (cpp_lexer.PUNCT, "="),
        (cpp_lexer.LITERAL, 'R"(\n#if)"'),
        (cpp_lexer.PUNCT, ";"),
        (cpp_lexer.PUNCT, "}"),
        (cpp_lexer.PUNCT, ";"),
    ]


def test_the_row_of_an_offset() -> None:
    """A line feed is on the row it ends."""
    rows = cpp_lexer.Rows(b"ab\ncd\n")
    assert [rows.of(offset) for offset in range(7)] == [0, 0, 0, 1, 1, 1, 2]


@pytest.mark.parametrize(
    ("source", "marker", "depth"),
    [
        pytest.param(b"namespace n { class A { int @; }; }", b"@", 2, id="t2_nested"),
        pytest.param(b"void f() { } @", b"@", 0, id="t2_closed"),
        pytest.param(b'const char *s = "{"; @', b"@", 0, id="t2_a_literal_holds_none"),
        pytest.param(b"/* { */ // {\n@", b"@", 0, id="t2_a_comment_holds_none"),
        pytest.param(b"#define OPEN {\n@", b"@", 0, id="t2_a_directive_holds_none"),
        pytest.param(b"char c = '}'; {\n@", b"@", 1, id="t2_a_character_holds_none"),
        pytest.param(b"} @", b"@", -1, id="t2_a_closing_brace_too_many"),
        pytest.param(b"x{@}", b"@", 1, id="t2_at_a_brace_counts_the_ones_before"),
    ],
)
def test_the_brace_depth_counts_code_braces(
    source: bytes, marker: bytes, depth: int
) -> None:
    """T2: the lexical brace depth at an offset is the ``{`` code tokens before it less
    the ``}`` ones: never a brace in a literal, a comment or a directive line; it may go
    below zero."""
    text = source.replace(marker, b" ")
    assert cpp_lexer.BraceDepth(text).at(source.index(marker)) == depth
