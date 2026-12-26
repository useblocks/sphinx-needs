import configparser
import errno
import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePath
from typing import Literal
from urllib.parse import urlsplit
from urllib.request import pathname2url

from giturlparse import parse
from tree_sitter import Language, Parser, Query, QueryCursor, Tree
from tree_sitter import Node as TreeSitterNode

from sphinx_codelinks.analyse import cpp_macros

# The entity tables live with the naming in ``entity``; they stay importable from
# here, where they were.
from sphinx_codelinks.analyse.entity import (
    COMMENT_TYPES,
    ENTITY_HEAD_TYPES,
    FIRST_ENTITY_WRAPPER_TYPES,
    FIRST_ITEM_WRAPPER_TYPES,
    Association,
    CppNames,
    Mechanism,
    cpp_data_entity,
    cpp_data_target,
    cpp_wrapped_item,
    in_function_body,
    is_doc_comment,
    is_entity,
    is_trivia,
    is_wrapper,
    unwrap_entity,
)
from sphinx_codelinks.analyse.entity import (
    ENTITY_NODE_TYPES as ENTITY_NODE_TYPES,
)
from sphinx_codelinks.analyse.entity import (
    SCOPE_NODE_TYPES as SCOPE_NODE_TYPES,
)
from sphinx_codelinks.analyse.entity import (
    SCOPE_PREDICATES as SCOPE_PREDICATES,
)
from sphinx_codelinks.analyse.entity import (
    TRIVIA_TYPES as TRIVIA_TYPES,
)
from sphinx_codelinks.analyse.entity import (
    WRAPPER_TYPES as WRAPPER_TYPES,
)
from sphinx_codelinks.config import CommentCategory
from sphinx_codelinks.logger import get_logger
from sphinx_codelinks.source_discover.config import CommentType

logger = get_logger(__name__)

GIT_HOST_URL_TEMPLATE = {
    "github": "https://{host}/{project}/blob/{rev}/{path}#L{lineno}",
    "gitlab": "https://{host}/{project}/-/blob/{rev}/{path}#L{lineno}",
}
"""The blob-URL template of each host :func:`git_host` recognises. ``{host}`` is the
remote's own host, never a hard-coded one (#2653)."""

PYTHON_QUERY = """
                ; Match comments
                (comment) @comment

                ; Match docstrings inside modules, functions, or classes
                (module (expression_statement (string)) @comment)
                (function_definition (block (expression_statement (string)) @comment))
                (class_definition (block (expression_statement (string)) @comment))
            """
# The query of every grammar whose comments are one ``comment`` node kind.
SIMPLE_COMMENT_QUERY = """(comment) @comment"""
# ``html_comment`` is a separate node kind the TypeScript/TSX grammars emit
# for ``<!--`` comments: legacy one-line comments, valid in classic scripts only.
# Without matching it, markers written in that style are silently dropped.
TYPE_SCRIPT_QUERY = """
    (comment) @comment
    (html_comment) @comment
"""
RUST_QUERY = """
    (line_comment) @comment
    (block_comment) @comment
"""
# @PowerShell comment nodes open with # or <#, IMPL_PS_16, impl, [FE_POWERSHELL]
# PowerShell's grammar reads some ``#`` text inside an expandable (double-quoted)
# string as a comment node within the string: a ``#`` line of a here-string, unless
# it is the string's first line, and, in an ordinary ``"…"`` string, a ``#`` that
# follows an interpolation past whitespace alone. It is string content. The strings
# are captured as ``string`` and the subexpressions ``$( … )`` as ``string_code``, so
# that :func:`captured_comments` leaves out a comment inside a string unless it is in
# a subexpression of it, which is code. Where such a comment takes the string's
# closing quote in, it lands in an ``ERROR`` node and in no string: it starts with the
# whitespace before its ``#``, so only a node that starts with ``#`` or ``<#``, as
# every PowerShell comment does, is captured.
POWERSHELL_QUERY = """
    ((comment) @comment (#match? @comment "^<?#"))
    (expandable_string_literal) @string
    (expandable_here_string_literal) @string
    (sub_expression) @string_code
"""

# @Swift comment nodes outside string content, IMPL_SWIFT_4, impl, [FE_SWIFT]
# Swift names its ``//`` comments ``comment`` and its ``/* */`` comments, which nest,
# ``multiline_comment``: one pattern, so the captures come in source order. The grammar
# reads a ``/*`` that opens a string literal's text, or follows whitespace or an
# interpolation in it (``"/* x */"``, ``"\(a) /* x */"``, a ``"""`` line), as a
# ``multiline_comment`` inside the string: it is string content. The string literals
# are captured as ``string`` and the interpolations as ``string_code``, so that
# :func:`captured_comments` leaves out a comment inside a string unless it is in an
# interpolation, which is code: inside its expression (``interpolated_expression``),
# inside a raw string's ``\#( … )`` (``raw_str_interpolation``), or at the level of a
# line or multi-line string's ``\( … )``, which has no node of its own -- the grammar
# places a comment there in the string, after the interpolation's ``\(`` token
# (:func:`_in_open_interpolation`). No comment node is ever placed inside a regex
# literal.
SWIFT_QUERY = """
    [(comment) (multiline_comment)] @comment
    [(line_string_literal) (multi_line_string_literal) (raw_string_literal)] @string
    [(interpolated_expression) (raw_str_interpolation)] @string_code
"""

# JSON value node types that can be associated with a comment.
JSON_STRUCTURE_TYPES = {
    "pair",
    "object",
    "array",
    "string",
    "number",
    "true",
    "false",
    "null",
}

# TypeScript's own module variants. Legacy angle-bracket type assertions
# (``<T>x``) are valid syntax only here, not under the TSX grammar (see the
# CommentType.ts branch of init_tree_sitter for what goes wrong otherwise), so
# these three suffixes get the plain TypeScript grammar and everything else in
# the JS/TS family falls back to TSX.
TS_STRICT_GRAMMAR_SUFFIXES = {".ts", ".mts", ".cts"}


def ts_grammar_key(src_path: Path) -> str:
    """Return which tree-sitter-typescript grammar ``src_path`` needs.

    ``"typescript"`` for TypeScript's own module variants (``.ts``, ``.mts``,
    ``.cts``); ``"tsx"`` for the rest of the JavaScript/TypeScript family
    (``.tsx``, ``.jsx``, ``.js``, ``.mjs``, ``.cjs``). Used both to pick the
    grammar in ``init_tree_sitter`` and, by callers that parse many files, to
    cache one parser per grammar instead of rebuilding one per file.
    """
    return (
        "typescript" if src_path.suffix.lower() in TS_STRICT_GRAMMAR_SUFFIXES else "tsx"
    )


#: How many of a source file's first bytes are searched for a NUL byte, the sign of a
#: binary file.
BINARY_SAMPLE_SIZE = 2048


@dataclass(frozen=True)
class NotText:
    """Why a source file's bytes are not read as text: the first byte that stops them."""

    position: int
    """The byte's offset in the file, from 0."""
    line: int
    """The byte's line, from 1."""
    reason: str
    """What is wrong, worded for the warning that skips the file."""


def _line_of(data: bytes, position: int) -> int:
    """The line, from 1, of byte ``position`` of ``data``: LF, CRLF and a lone CR each
    end a line, as the analysis reads them."""
    before = data[:position]
    return before.count(b"\n") + before.count(b"\r") - before.count(b"\r\n") + 1


def decode_source(data: bytes) -> str | NotText:
    """The text of a source file's bytes, ``data``, decoded as UTF-8, or why it is not
    read.

    The whole file is decoded, strictly: a sample would cut a multi-byte character
    at its end in two, and miss an invalid byte after it. A NUL byte within the first
    :data:`BINARY_SAMPLE_SIZE` bytes makes it a binary file, valid UTF-8 or not. When
    both stop it, the earlier byte is named.
    """
    nul = data.find(b"\x00", 0, BINARY_SAMPLE_SIZE)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        if nul == -1 or exc.start < nul:
            line = _line_of(data, exc.start)
            return NotText(
                exc.start,
                line,
                f"not UTF-8 ({exc.reason}): byte 0x{data[exc.start]:02x} at position "
                f"{exc.start}, line {line}; save the file as UTF-8 to trace it",
            )
    else:
        if nul == -1:
            return text
    line = _line_of(data, nul)
    return NotText(
        nul,
        line,
        f"taken for a binary file: a NUL byte at position {nul}, line {line}, "
        f"within its first {BINARY_SAMPLE_SIZE} bytes",
    )


# @Tree-sitter parser initialization for multiple languages, IMPL_LANG_1, impl, [FE_C_SUPPORT, FE_CPP, FE_PY, FE_YAML, FE_RUST, FE_GO, FE_JSONC, FE_BASH, FE_TS, FE_POWERSHELL, FE_VHDL, FE_SWIFT]
def init_tree_sitter(
    comment_type: CommentType, src_path: Path | None = None
) -> tuple[Parser, Query]:
    """Build the (parser, query) pair for ``comment_type``.

    ``src_path`` only matters for ``CommentType.ts``, whose grammar varies by
    file suffix (see ``ts_grammar_key``); every other comment type ignores it
    and uses a single grammar. When ``src_path`` is omitted the TSX grammar is
    assumed, which is the safe default for the whole JS/TS family except
    TypeScript's own module variants.
    """
    if comment_type == CommentType.cpp:
        import tree_sitter_cpp

        parsed_language = Language(tree_sitter_cpp.language())
        query = Query(parsed_language, SIMPLE_COMMENT_QUERY)
    elif comment_type == CommentType.python:
        import tree_sitter_python

        parsed_language = Language(tree_sitter_python.language())
        query = Query(parsed_language, PYTHON_QUERY)
    elif comment_type == CommentType.cs:
        import tree_sitter_c_sharp

        parsed_language = Language(tree_sitter_c_sharp.language())
        query = Query(parsed_language, SIMPLE_COMMENT_QUERY)
    elif comment_type == CommentType.ts:
        # @TypeScript comment query for tree-sitter, IMPL_TS_3, impl, [FE_TS]
        import tree_sitter_typescript

        # Legacy angle-bracket type assertions (``<T>x``) are valid TypeScript
        # syntax in .ts/.mts/.cts, but the same text is JSX syntax under the TSX
        # grammar: ``<string>x`` parses as a jsx_opening_element and swallows the
        # rest of the file into a single jsx_text node, silently dropping every
        # marker after it. So the plain TypeScript grammar is required for those
        # three suffixes. The TSX grammar remains the fallback for the rest of
        # the JS/TS family (.tsx, .jsx, .js, .mjs, .cjs): JavaScript has no such
        # cast syntax, so TSX is safe there, and it additionally handles JSX
        # embedded in plain .js.
        if src_path is not None and ts_grammar_key(src_path) == "typescript":
            parsed_language = Language(tree_sitter_typescript.language_typescript())
        else:
            parsed_language = Language(tree_sitter_typescript.language_tsx())
        query = Query(parsed_language, TYPE_SCRIPT_QUERY)
    elif comment_type == CommentType.yaml:
        import tree_sitter_yaml

        parsed_language = Language(tree_sitter_yaml.language())
        query = Query(parsed_language, SIMPLE_COMMENT_QUERY)
    elif comment_type == CommentType.rust:
        import tree_sitter_rust

        parsed_language = Language(tree_sitter_rust.language())
        query = Query(parsed_language, RUST_QUERY)
    elif comment_type == CommentType.go:
        # @Go comment query for tree-sitter, IMPL_GO_3, impl, [FE_GO]
        import tree_sitter_go

        parsed_language = Language(tree_sitter_go.language())
        query = Query(parsed_language, SIMPLE_COMMENT_QUERY)
    elif comment_type == CommentType.jsonc:
        import tree_sitter_json

        parsed_language = Language(tree_sitter_json.language())
        query = Query(parsed_language, SIMPLE_COMMENT_QUERY)
    elif comment_type == CommentType.bash:
        # @Bash comment query for tree-sitter, IMPL_BASH_3, impl, [FE_BASH]
        import tree_sitter_bash

        parsed_language = Language(tree_sitter_bash.language())
        query = Query(parsed_language, SIMPLE_COMMENT_QUERY)
    elif comment_type == CommentType.powershell:
        # @PowerShell comment query for tree-sitter, IMPL_PS_3, impl, [FE_POWERSHELL]
        # ``#`` and ``<# #>`` comments are both ``comment`` nodes in this grammar.
        import tree_sitter_powershell

        parsed_language = Language(tree_sitter_powershell.language())
        query = Query(parsed_language, POWERSHELL_QUERY)
    elif comment_type == CommentType.vhdl:
        # @VHDL comment query for tree-sitter, IMPL_VHDL_3, impl, [FE_VHDL]
        import tree_sitter_vhdl

        parsed_language = Language(tree_sitter_vhdl.language())
        # VHDL names its ``--`` and ``/* */`` comments as Rust does
        query = Query(parsed_language, RUST_QUERY)
    elif comment_type == CommentType.swift:
        # @Swift comment query for tree-sitter, IMPL_SWIFT_3, impl, [FE_SWIFT]
        import tree_sitter_swift

        # the wheel's stub types the binding's result as an ``int``, the form
        # tree-sitter deprecated; at run time it is the language capsule
        parsed_language = Language(tree_sitter_swift.language())  # ty: ignore[deprecated]
        query = Query(parsed_language, SWIFT_QUERY)
    else:
        raise ValueError(f"Unsupported comment style: {comment_type}")
    parser = Parser(parsed_language)
    return parser, query


def parse_source(
    src_string: bytes, parser: Parser, comment_type: CommentType, src_path: Path
) -> tuple[Tree, CppNames | None]:
    """The one parse of a source file the analysis reads, and, for a C++ file, what the
    whole file decides about the names of its entities (:class:`CppNames`).

    Every analysis of a file's markers parses it here, so that every C++ name is made
    the one way. A C++ file is parsed from a copy with the namespace macros it defines
    itself rewritten (:mod:`sphinx_codelinks.analyse.cpp_macros`): the tree's offsets
    are the file's, and every comment, name, tagged scope and excerpt is read from
    ``src_string``, through :class:`CppNames` and ``SourceFile.node_text``, never from
    the copy. A ``.c`` file is C: it is parsed as written, and gets no file-level names.

    The whole buffer is parsed in one piece: read one byte at a time, a multi-byte
    UTF-8 character inside a token (a YAML scalar, an identifier, a Rust, Go or C#
    character literal) is lexed as invalid, which loses every YAML comment after it
    and the scope a marker binds to in bash, YAML or Go. Do not reintroduce a read
    callback: a chunk boundary inside a character breaks the parse the same way (a
    from-offset chunk of four bytes or more happens to work; a block-aligned one
    does not).
    """
    if comment_type != CommentType.cpp or not cpp_macros.applies(src_path):
        return parser.parse(src_string), None
    tree, macros = cpp_macros.parse(parser, src_string)
    return tree, CppNames(src_string, tree.root_node, macros)


def captured_comments(tree: Tree, query: Query) -> list[TreeSitterNode] | None:
    """The comment nodes ``query`` captures in ``tree``.

    A query may also capture ``string`` nodes, in which a grammar places comment
    nodes that are string content (PowerShell's double-quoted strings), and
    ``string_code`` nodes, the code such a string holds (PowerShell's ``$( … )``). A
    comment is left out when, of those, the nearest one around it is a ``string``.
    """
    query_cursor = QueryCursor(query)
    captures: dict[str, list[TreeSitterNode]] = query_cursor.captures(tree.root_node)
    comments = captures.get("comment")
    strings = {node.id for node in captures.get("string", ())}
    if comments and strings:
        code = {node.id for node in captures.get("string_code", ())}
        comments = [
            comment for comment in comments if not _in_string(comment, strings, code)
        ]
    return comments


# @PowerShell comments inside strings are string content, IMPL_PS_7, impl, [FE_POWERSHELL]
def _in_string(node: TreeSitterNode, strings: set[int], code: set[int]) -> bool:
    """Whether the nearest of ``strings`` and ``code`` (node ids) around ``node`` is a
    string -- and, when that string is ``node``'s parent, whether ``node`` stands
    outside every interpolation the string opened before it (Swift's, see
    :func:`_in_open_interpolation`)."""
    ancestor = node.parent
    direct = True
    while ancestor is not None:
        if ancestor.id in code:
            return False
        if ancestor.id in strings:
            return not (direct and _in_open_interpolation(node))
        ancestor = ancestor.parent
        direct = False
    return False


# @A comment at a Swift interpolation's own level is code, IMPL_SWIFT_13, impl, [FE_SWIFT]
def _in_open_interpolation(node: TreeSitterNode) -> bool:
    """Whether the comment ``node``, a child of a string literal, stands inside an
    interpolation the string opened before it: more ``\\(`` tokens than ``)`` tokens
    among its previous siblings.

    Swift's grammar gives a line or multi-line string's interpolation no node of its
    own: its ``\\(`` and ``)`` are tokens of the string, beside the
    ``interpolated_expression``, so a comment before or after the expression
    (``"\\(x /* c */)"``), or on a line of its own in a multi-line string, is the
    string's child. It is code all the same.
    """
    depth = 0
    sibling = node.prev_sibling
    while sibling is not None:
        if sibling.type == "\\(":
            depth += 1
        elif sibling.type == ")":
            depth -= 1
        sibling = sibling.prev_sibling
    return depth > 0


# @Comment extraction from source code using tree-sitter, IMPL_EXTR_1, impl, [FE_DEF]
def extract_comments(
    src_string: bytes, parser: Parser, query: Query
) -> list[TreeSitterNode] | None:
    """Get all comments from source files by tree-sitter.

    The buffer is parsed whole, as :func:`parse_source` explains; the analysis parses
    through :func:`parse_source`, and this is its comment capture alone.
    """
    return captured_comments(parser.parse(src_string), query)


def find_enclosing_scope(
    node: TreeSitterNode, comment_type: CommentType = CommentType.cpp
) -> TreeSitterNode | None:
    """The nearest entity ``node`` is inside of, if any. A wrapper ``node`` is inside of
    (a decorated definition, a template) counts as the entity it wraps; a PowerShell
    pipeline only when ``node`` is inside that entity, not in another of its commands."""
    current = node.parent
    while current is not None:
        if is_entity(current, comment_type):
            return current
        if is_wrapper(current, comment_type):
            wrapped = unwrap_entity(current, comment_type)
            if wrapped is not None and (
                current.type not in FIRST_ENTITY_WRAPPER_TYPES.get(comment_type, ())
                or _contains(wrapped, node)
            ):
                return wrapped
        current = current.parent
    return None


def _contains(outer: TreeSitterNode, node: TreeSitterNode) -> bool:
    """Whether ``node`` lies within ``outer``: a pipeline's entity is not around a
    comment in another command of the pipeline (``Describe 'x' { } | ForEach-Object {
    # c }``)."""
    return outer.start_byte <= node.start_byte and node.end_byte <= outer.end_byte


# The nodes a PowerShell script or script block holds its statements in. A comment
# before the first statement of a body, or after the last one on its row, is their
# sibling, not the statements'.
POWERSHELL_BODY_TYPES = frozenset(
    {"statement_list", "script_block", "script_block_body"}
)


def _first_named_inside(
    node: TreeSitterNode, wrappers: frozenset[str]
) -> TreeSitterNode:
    """``node``'s first named child, followed while the node is one of ``wrappers``, or
    ``node`` itself when it is none of them or wraps nothing."""
    while node.type in wrappers and node.named_children:
        node = node.named_children[0]
    return node


def _last_named_inside(
    node: TreeSitterNode, wrappers: frozenset[str]
) -> TreeSitterNode:
    """``node``'s last named child, followed while the node is one of ``wrappers``, or
    ``node`` itself when it is none of them or wraps nothing.

    No comment is skipped: where the trailing path looks into a body, a comment on the
    marker's row after the body's last statement is the marker itself, or beside the
    body with it, never last in the body (no input in a corpus of 610 files or in
    generated shapes reached one).
    """
    while node.type in wrappers and node.named_children:
        node = node.named_children[-1]
    return node


def find_next_scope(
    node: TreeSitterNode, comment_type: CommentType = CommentType.cpp
) -> TreeSitterNode | None:
    """The entity right after the comment ``node``, if only trivia stands between.

    Comments, blank lines and the language's other trivia (attributes, decorators) are
    skipped; anything else, a statement or a declaration that is no entity, ends the
    search. A comment Python's grammar places between a header (``def f():``) and its
    body is followed by the body's first statement; in every other grammar a block
    after a comment is the body of the entity the comment is inside. The entity found
    is looked through its wrappers (``@decorator``, ``template <…>``, ``export``).

    PowerShell's grammar places a comment before a body's first statement beside the
    body (its statement list, or the script block holding it), so such a comment is
    followed by that first statement too. So do Swift's, beside the body's statements,
    and VHDL's (see :data:`FIRST_ITEM_WRAPPER_TYPES`).
    """
    sibling = node.next_named_sibling
    while sibling is not None and is_trivia(sibling, comment_type):
        sibling = sibling.next_named_sibling
    if (
        comment_type == CommentType.python
        and sibling is not None
        and sibling.type == "block"
    ):
        sibling = next(
            (c for c in sibling.named_children if not is_trivia(c, comment_type)),
            None,
        )
    # @PowerShell next entity across statement bodies, IMPL_PS_6, impl, [FE_POWERSHELL]
    if comment_type == CommentType.powershell and sibling is not None:
        sibling = _first_named_inside(sibling, POWERSHELL_BODY_TYPES)
    if sibling is not None:
        sibling = _first_item(sibling, comment_type)
    return unwrap_entity(sibling, comment_type)


# @VHDL next entity through a wrapper's first item, IMPL_VHDL_4, impl, [FE_VHDL]
def _first_item(
    node: TreeSitterNode, comment_type: CommentType
) -> TreeSitterNode | None:
    """The first item of ``node`` when it is one of the language's first-item wrappers
    (:data:`FIRST_ITEM_WRAPPER_TYPES`), past comments and the child kinds the wrapper
    passes over (a VHDL design unit's context clauses); else ``node`` itself."""
    passed = FIRST_ITEM_WRAPPER_TYPES.get(comment_type, {}).get(node.type)
    if passed is None:
        return node
    return next(
        (
            child
            for child in node.named_children
            if not is_trivia(child, comment_type) and child.type not in passed
        ),
        None,
    )


def _code_before_on_row(node: TreeSitterNode) -> bool:
    """Whether code precedes the comment ``node`` on its first row.

    Walks the previous siblings, anonymous tokens included and comments skipped,
    climbing to the parent when there are none. A token that ends at column 0 of the
    row (a preprocessor directive's newline) is not on it, and an entity's head (an
    attribute, a decorator, a template header) is no code: the item it opens follows.
    """
    current: TreeSitterNode | None = node
    while current is not None:
        previous = current.prev_sibling
        while previous is not None and previous.type in COMMENT_TYPES:
            previous = previous.prev_sibling
        if previous is not None:
            if previous.type in ENTITY_HEAD_TYPES:
                return False
            return (
                previous.end_point.row == node.start_point.row
                and previous.end_point.column > 0
            )
        current = current.parent
    return False


def _entity_on_row(
    node: TreeSitterNode, comment_type: CommentType
) -> TreeSitterNode | None:
    """The entity that ends on the trailing comment ``node``'s row, before it.

    PowerShell's grammar places a comment after a body's last statement beside the
    body, so the entity is looked for at the end of that body.
    """
    previous = node.prev_named_sibling
    while previous is not None and previous.type in COMMENT_TYPES:
        previous = previous.prev_named_sibling
    if previous is not None and previous.end_point.row == node.start_point.row:
        # @PowerShell entity on a trailing marker's row, IMPL_PS_9, impl, [FE_POWERSHELL]
        if comment_type == CommentType.powershell:
            previous = _last_named_inside(previous, POWERSHELL_BODY_TYPES)
        if comment_type == CommentType.vhdl:
            return _innermost_on_row(previous, node.start_point.row, comment_type)
        return unwrap_entity(previous, comment_type)
    return None


# @VHDL entity on a trailing marker's row, IMPL_VHDL_6, impl, [FE_VHDL]
def _innermost_on_row(
    node: TreeSitterNode, row: int, comment_type: CommentType
) -> TreeSitterNode | None:
    """The innermost entity of ``node``'s subtree, ``node`` included, that ends on
    ``row``, following the last child that is no comment and ends there.

    VHDL's grammar places a comment after a declaration beside the declarative part
    that holds it (an architecture's ``signal s : bit; -- c`` is beside the
    architecture's head), and a comment after a port beside the port, so the entity
    a trailing comment follows is looked for down the subtree that ends on its row.

    The search does not enter a subprogram's parameter list: after
    ``procedure inc(variable v : inout integer); -- c`` the list ends on the row too,
    and the comment follows the subprogram, not its last parameter. A comment inside a
    list written over several rows starts its search at the parameter before it.
    """
    found = None
    current: TreeSitterNode | None = node
    while current is not None and current.type not in _ROW_SEARCH_STOP_TYPES:
        if is_entity(current, comment_type):
            found = current
        current = next(
            (
                child
                for child in reversed(current.named_children)
                if child.type not in COMMENT_TYPES and child.end_point.row == row
            ),
            None,
        )
    return found


# The nodes :func:`_innermost_on_row` does not enter: a VHDL subprogram's parameter list.
_ROW_SEARCH_STOP_TYPES = frozenset({"parameter_list_specification"})


def _is_file_header(node: TreeSitterNode) -> bool:
    """Whether the comment ``node`` is one of the comments before the file's first item,
    and a blank line separates the last of them from that item.

    A Swift shebang line (``#!/usr/bin/env swift``) is no item: Swift's grammar reads it
    as a node of its own, not as a comment, as every other grammar here does.
    """
    parent = node.parent
    if parent is None or parent.parent is not None:
        return False
    siblings = parent.children
    index = 0
    # @A Swift shebang line comes before the file header, IMPL_SWIFT_10, impl, [FE_SWIFT]
    if siblings and siblings[0].type == "shebang_line":
        index = 1
    in_block = False
    last_comment: TreeSitterNode | None = None
    while index < len(siblings) and siblings[index].type in COMMENT_TYPES:
        if siblings[index].id == node.id:
            in_block = True
        last_comment = siblings[index]
        index += 1
    if not in_block or last_comment is None or index >= len(siblings):
        return in_block
    return siblings[index].start_point.row - _last_row(last_comment) > 1


def _last_row(comment: TreeSitterNode) -> int:
    """The last row the ``comment`` node is written on."""
    if comment.end_point.column == 0:
        # a Rust doc line comment (``///``) takes its line break in its ``doc_comment``
        # child, so its node ends at column 0 of the next row
        return comment.end_point.row - 1
    return comment.end_point.row


# The openings of a C or C++ documentation comment for the member before it. Alone on
# its line, such a comment is never placed across a conditional's line.
_MEMBER_DOC_OPENINGS = (b"///<", b"//!<", b"/**<", b"/*!<")


# The tokens that open the line of a C or C++ preprocessor conditional, as the grammar
# names them (``# if`` is ``#if`` too).
_CONDITIONAL_DIRECTIVES = frozenset(
    {"#if", "#ifdef", "#ifndef", "#elif", "#elifdef", "#elifndef", "#else", "#endif"}
)


# The token that opens the line of a Swift conditional compilation block that rule 7
# reads: the block's ``#if`` alone.
_SWIFT_CONDITIONAL_DIRECTIVES = frozenset({"#if"})


def _directly_above_a_conditional(
    node: TreeSitterNode, directives: frozenset[str] = _CONDITIONAL_DIRECTIVES
) -> TreeSitterNode | None:
    """The node that opens with the line of a preprocessor conditional (``#if`` ...
    ``#endif``) right after the comment ``node``: past other comments only, and with no
    blank line between. ``None`` when anything else comes next.

    When ``node`` ends a conditional's arm, what comes next is the arm's parent's: the
    next ``#elif`` or ``#else``, or the ``#endif``.

    :param directives: The tokens that open such a line: every C and C++ conditional
        directive by default, :data:`_SWIFT_CONDITIONAL_DIRECTIVES` for Swift.
    :return: The whole conditional above its first line, one of its arms above
        ``#elif`` or ``#else``, and the bare token above ``#endif`` (and above a stray
        directive the grammar could not place).
    """
    last_row = _last_row(node)
    current = node
    while True:
        following = current.next_sibling
        outer = current
        while following is None and outer.parent is not None:
            outer = outer.parent
            following = outer.next_sibling
        if following is None or following.start_point.row - last_row > 1:
            return None
        if following.type not in COMMENT_TYPES:
            break
        last_row = _last_row(following)
        current = following
    opening = following
    while opening.child_count:
        opening = opening.children[0]
    return following if opening.type in directives else None


# The Swift nodes that hold declarations only: a comment whose every ancestor is one of
# them is outside any body of code, where rule 7 holds.
_SWIFT_DECLARATION_CONTEXTS = frozenset(
    {
        "source_file",
        "class_declaration",
        "class_body",
        "enum_class_body",
        "protocol_declaration",
        "protocol_body",
    }
)


def _swift_among_declarations(node: TreeSitterNode) -> bool:
    """Whether the Swift comment ``node`` sits among declarations: at file level, or in
    the body of a type, an extension or a protocol (a type's inside a function's body
    excluded), not in any body of code (a function's, a closure's, an accessor's, an
    ``if``'s) or in a declaration's head."""
    ancestor = node.parent
    while ancestor is not None:
        if ancestor.type not in _SWIFT_DECLARATION_CONTEXTS:
            return False
        ancestor = ancestor.parent
    return True


class Unattached(Enum):
    """Why :func:`associate` attached a comment to no entity, where the analysis
    warns about it; every other comment on nothing is ``None``."""

    above_conditional = "above_conditional"
    """Rule 7: a C or C++ comment directly above a preprocessor conditional's line,
    outside a function's body; a Swift comment directly above an ``#if`` line, among
    declarations."""


# A Doxygen or JSDoc tag saying a documentation comment documents the file, not the
# item after it: at the start of the text or after ASCII whitespace, ``*``, ``/`` or
# ``!``, and ending the word, which is ASCII (as Doxygen and JSDoc commands are).
_FILE_DOC_TAG = re.compile(
    r"(?:^|(?<=[ \t\n\r\f\v*/!]))[@\\]"
    r"(?:file|fileoverview|packageDocumentation|module)(?![A-Za-z0-9_])"
)


def documents_file(text: str) -> bool:
    """Whether a documentation comment's ``text`` says it documents the file.

    It does when a file tag (Doxygen's file command, JSDoc's fileoverview, module and
    packageDocumentation tags, see ``_FILE_DOC_TAG``) appears as a whole word, at the
    start or after whitespace or one of ``*/!``; an address such as ``a@file.com`` or a
    longer word such as ``@filename`` does not count.
    """
    return _FILE_DOC_TAG.search(text) is not None


# @A VHDL doc comment is its run of --! lines, IMPL_VHDL_7, impl, [FE_VHDL]
def _doc_block_text(
    node: TreeSitterNode, comment_type: CommentType, written: bytes
) -> str:
    """The text of the documentation block the doc comment ``node`` is part of, which
    rule 5 reads for a file tag.

    A block comment is its own block. VHDL has no block doc comment: Doxygen reads a
    run of ``--!`` lines on consecutive rows as one block, so a ``--! @file`` line
    makes the whole run document the file, the lines after it included.
    """
    if comment_type != CommentType.vhdl:
        return written.decode("utf-8", "replace")
    lines = [written]
    current = node
    while (previous := current.prev_sibling) is not None and _continues_doc_run(
        previous, current, comment_type
    ):
        lines.insert(0, previous.text or b"")
        current = previous
    current = node
    while (following := current.next_sibling) is not None and _continues_doc_run(
        current, following, comment_type
    ):
        lines.append(following.text or b"")
        current = following
    return b"\n".join(lines).decode("utf-8", "replace")


def _continues_doc_run(
    upper: TreeSitterNode, lower: TreeSitterNode, comment_type: CommentType
) -> bool:
    """Whether the comment ``lower`` continues the doc comment run ``upper`` is in: both
    documentation line comments, ``lower`` on the row after ``upper``'s last."""
    return (
        upper.type in COMMENT_TYPES
        and lower.type in COMMENT_TYPES
        and lower.start_point.row == _last_row(upper) + 1
        and is_doc_comment(upper, comment_type)
        and is_doc_comment(lower, comment_type)
    )


def _in_head_of(
    node: TreeSitterNode, entity: TreeSitterNode, comment_type: CommentType
) -> bool:
    """Whether the comment ``node`` sits in ``entity``'s head: inside, or right after, an
    attribute, a decorator or a template header that ``entity`` (or its wrapper) owns."""
    parent = node.parent
    head = parent if parent is not None and parent.type in ENTITY_HEAD_TYPES else None
    if head is None:
        previous = node.prev_sibling
        while previous is not None and previous.type in COMMENT_TYPES:
            previous = previous.prev_sibling
        if previous is not None and previous.type in ENTITY_HEAD_TYPES:
            head = previous
    owner = head.parent if head is not None else None
    if owner is None:
        return False
    if owner.id == entity.id:
        return True
    if not is_wrapper(owner, comment_type):
        return False
    wrapped = unwrap_entity(owner, comment_type)
    return wrapped is not None and wrapped.id == entity.id


def _is_inner_doc(text: bytes, comment_type: CommentType) -> bool:
    """Whether the comment ``text`` is a Rust inner doc comment (``//!``, ``/*!``): it
    documents what it is inside."""
    if comment_type != CommentType.rust:
        return False
    return text.startswith((b"//!", b"/*!"))


# PowerShell's comment-based-help keyword lines: a line of a comment that holds a
# help keyword alone, or a keyword that takes an argument and that one argument, with
# whitespace around, in any letter case, makes the comment help.
_POWERSHELL_HELP_KEYWORD = re.compile(
    r"^[ \t]*\.(?:"
    r"(?:SYNOPSIS|DESCRIPTION|EXAMPLE|INPUTS|OUTPUTS|NOTES|LINK|COMPONENT|ROLE"
    r"|FUNCTIONALITY)"
    r"|(?:PARAMETER|FORWARDHELPTARGETNAME|FORWARDHELPCATEGORY|REMOTEHELPRUNSPACE"
    r"|EXTERNALHELP)(?:[ \t]+[^ \t\r\n]+)?"
    r")[ \t\r]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _powershell_hash_run(node: TreeSitterNode) -> list[TreeSitterNode]:
    """The ``#`` comments on consecutive rows that the ``#`` comment ``node`` is one
    of, in order."""
    run = [node]
    previous = node.prev_named_sibling
    while (
        previous is not None
        and previous.type in COMMENT_TYPES
        and not (previous.text or b"").startswith(b"<#")
        and previous.end_point.row == run[0].start_point.row - 1
    ):
        run.insert(0, previous)
        previous = previous.prev_named_sibling
    following = node.next_named_sibling
    while (
        following is not None
        and following.type in COMMENT_TYPES
        and not (following.text or b"").startswith(b"<#")
        and following.start_point.row == run[-1].end_point.row + 1
    ):
        run.append(following)
        following = following.next_named_sibling
    return run


# @PowerShell comment-based help documents its function, IMPL_PS_14, impl, [FE_POWERSHELL]
def powershell_help_function(
    node: TreeSitterNode, text: bytes | None = None
) -> TreeSitterNode | None:
    """The function whose comment-based help the comment ``node`` is, first in its body.

    Help is a ``<# #>`` comment, or a run of ``#`` comments on consecutive rows,
    holding a comment-based-help keyword line: a line that holds a keyword
    (``.SYNOPSIS``, ``.DESCRIPTION``, ``.EXAMPLE``, ...) alone, or one that takes an
    argument with that argument (``.PARAMETER Path``), in any letter case. First in
    the body is before every statement of the function's body (its ``param`` block
    included), where the grammar places it as the function's child.

    :param text: The comment's text as the file writes it; ``node.text`` when not given.
    """
    parent = node.parent
    if parent is None or parent.type != "function_statement":
        return None
    body = next((c for c in parent.named_children if c.type == "script_block"), None)
    if body is not None and node.start_byte > body.start_byte:
        return None
    written = (node.text or b"") if text is None else text
    if written.startswith(b"<#"):
        help_text = written[2:-2] if written.endswith(b"#>") else written[2:]
    else:
        help_text = b"\n".join(
            (comment.text or b"")[1:] for comment in _powershell_hash_run(node)
        )
    if _POWERSHELL_HELP_KEYWORD.search(help_text.decode("utf-8", "replace")) is None:
        return None
    return parent


def _find_yaml_structure_in_block_node(
    block_node: TreeSitterNode,
) -> TreeSitterNode | None:
    """Find YAML structure elements within a block_node."""
    for grandchild in block_node.named_children:
        if grandchild.type == "block_mapping":
            for ggchild in grandchild.named_children:
                if ggchild.type == "block_mapping_pair":
                    return ggchild
        elif grandchild.type == "block_sequence":
            for ggchild in grandchild.named_children:
                if ggchild.type == "block_sequence_item":
                    return ggchild
    return None


def find_yaml_next_structure(node: TreeSitterNode) -> TreeSitterNode | None:
    """Find the next YAML structure element after the comment node."""
    current = node.next_named_sibling
    while current:
        if current.type in {
            "block_mapping_pair",
            "block_sequence_item",
            "flow_mapping",
            "flow_sequence",
        }:
            return current
        if current.type == "document":
            for child in current.named_children:
                if child.type == "block_node":
                    result = _find_yaml_structure_in_block_node(child)
                    if result:
                        return result
        if current.type == "block_node":
            result = _find_yaml_structure_in_block_node(current)
            if result:
                return result
        current = current.next_named_sibling
    return None


def find_prev_sibling_on_same_row(node: TreeSitterNode) -> TreeSitterNode | None:
    """Find a previous named sibling that is on the same row as the comment.

    Grammar-agnostic: used to detect inline comments in both YAML and JSONC.
    """
    comment_row = node.start_point.row
    current = node.prev_named_sibling

    while current:
        # Check if this sibling ends on the same row as the comment starts
        # This indicates it's an inline comment
        if current.end_point.row == comment_row:
            return current
        # If we find a sibling that ends before the comment row, we can stop
        # as we won't find any siblings on the same row going backwards
        if current.end_point.row < comment_row:
            break
        current = current.prev_named_sibling

    return None


def _yaml_associate(node: TreeSitterNode) -> Association | None:
    """The YAML structure (key-value pair, list item, etc.) a comment is attached to."""
    # First, check if this is an inline comment by looking for a previous sibling on the same row
    prev_sibling_same_row = find_prev_sibling_on_same_row(node)
    if prev_sibling_same_row:
        return Association(prev_sibling_same_row, "trailing")

    # If no previous sibling on same row, try to find the next named sibling (structure after the comment)
    structure = find_yaml_next_structure(node)
    if structure:
        return Association(structure, "leading")

    # If no next sibling found, traverse up to find parent structure
    parent = node.parent
    while parent:
        if parent.type in {"block_mapping_pair", "block_sequence_item"}:
            return Association(parent, "enclosing")
        parent = parent.parent

    return None


def find_yaml_associated_structure(node: TreeSitterNode) -> TreeSitterNode | None:
    """Find the YAML structure (key-value pair, list item, etc.) associated with a comment."""
    association = _yaml_associate(node)
    return association.node if association is not None else None


# @JSONC comment-to-structure association, IMPL_JSONC_2, impl, [FE_JSONC]
def _jsonc_associate(node: TreeSitterNode) -> Association | None:
    """Find the JSON structure (key/value pair, value, list item) for a comment.

    JSON is data rather than code, so association follows the same intent as YAML:
    an inline comment belongs to the value on its row, a leading comment belongs to
    the following structure, otherwise it belongs to the enclosing structure.
    """
    # Inline comment: a value/pair on the same row, before the comment
    prev_sibling_same_row = find_prev_sibling_on_same_row(node)
    if prev_sibling_same_row:
        return Association(prev_sibling_same_row, "trailing")

    # Leading comment: the next structure following the comment
    current = node.next_named_sibling
    while current:
        if current.type in JSON_STRUCTURE_TYPES:
            return Association(current, "leading")
        current = current.next_named_sibling

    # Otherwise: the enclosing structure
    parent = node.parent
    while parent:
        if parent.type in {"pair", "object", "array"}:
            return Association(parent, "enclosing")
        parent = parent.parent

    return None


def find_jsonc_associated_structure(node: TreeSitterNode) -> TreeSitterNode | None:
    """Find the JSON structure (key/value pair, value, list item) for a comment."""
    association = _jsonc_associate(node)
    return association.node if association is not None else None


# @Attach a marker to the adjacent code entity, IMPL_ENTITY_1, impl, [FE_DEF]
def associate(
    node: TreeSitterNode,
    comment_type: CommentType = CommentType.cpp,
    *,
    text: bytes | None = None,
) -> Association | Unattached | None:
    """The entity a comment is attached to, and how (see :data:`Mechanism`).

    The rules, in order:

    1. YAML and JSONC: the data structure on the comment's row, else the next one,
       else the enclosing one.
    2. A Python docstring documents the definition it is in.
    3. A Rust inner doc comment (``//!``) documents what it is inside, and PowerShell
       comment-based help first in a function's body documents that function (see
       :func:`powershell_help_function`).
    4. A trailing comment (code before it on its row) belongs to the entity on its
       row, else to the enclosing one; an attribute, a decorator or a template header
       before it is no code.
    5. The comments before the file's first item, when a blank line separates the last
       of them from it, belong to the file: no entity. A documentation comment is
       exempt: it documents the next item, blank lines or not (rustc, Doxygen) --
       unless it says it documents the file (``@file``, ``@fileoverview``). A Swift
       shebang line before them is no item.
    6. A leading comment belongs to the entity right after it, when only trivia
       stands between (comments, blank lines, attributes, decorators), through its
       wrappers; never across other code.
    7. A C or C++ comment directly above the line of a preprocessor conditional
       (``#if``, ``#ifdef``, ``#ifndef``, ``#elif``, ``#elifdef``, ``#elifndef``,
       ``#else``, ``#endif``, as the grammar reads them) -- past other comments,
       with no blank line between -- belongs to no entity anywhere outside a
       function's body (at file level, in a namespace, class, struct, union or enum
       body, or in an ``extern "C"`` block): clang attaches a comment to no
       declaration across a ``#`` line. With a blank line between, or in a
       function's body (a lambda's, or a class defined in one, included), rule 8
       holds. So does a Swift comment directly above an ``#if`` line among
       declarations (at file level, or in a type, extension or protocol body, not
       inside any body of code): swiftc attaches a documentation comment there to the
       conditional block, not to a declaration inside it. Swift's other directive
       lines (``#elseif``, ``#else``, ``#endif``) are not read.
       The exception, in C and C++: directly above an ``#if``, ``#ifdef`` or ``#ifndef``
       that wraps one declaration (:func:`~sphinx_codelinks.analyse.entity.cpp_wrapped_item`),
       the comment is attached to that declaration by rules 6, 8 and 9, as if the
       directive line were not there, unless it opens as a member's (``///<``).
    8. Otherwise, the enclosing entity, if any.
    9. In C and C++, where rule 4 or 8 leaves the comment on no entity, or on the
       entity around it (``enclosing``), the data entity it documents, if any
       (:func:`~sphinx_codelinks.analyse.entity.cpp_data_target`): a macro, a
       ``typedef`` or ``using`` alias, a variable outside every function body, or a
       type nested in a class. A member (a data member, a member alias or typedef, an
       enumerator) is no entity: the comment stays where rule 4 or 8 left it.

    A documentation comment attached by rule 4, 6 or 9 is a ``doc_comment``. By rule 8, a
    comment in the entity's head (after an attribute, a decorator or a template header
    the entity owns) leads it, and a trailing comment whose entity starts on its row
    (``def f():  # c``) is ``trailing``; any other is ``enclosing``.

    :param node: The comment node, or a Python docstring's ``expression_statement``.
    :param comment_type: The language of the file ``node`` was parsed from.
    :param text: The comment's text as the file writes it (``SourceComment.text``),
        where a C++ tree is parsed from a prepared copy; ``node.text`` when not given.
    :return: The association; :attr:`Unattached.above_conditional` when rule 7
        attaches the comment to no entity, and ``None`` when another rule does (file
        level).
    """
    if comment_type == CommentType.yaml:
        # YAML uses different structure association logic
        return _yaml_associate(node)

    if comment_type == CommentType.jsonc:
        # JSONC uses data-aware structure association logic
        return _jsonc_associate(node)

    written = (node.text or b"") if text is None else text
    declared: Mechanism = "doc_comment"
    if node.type == CommentCategory.docstring or _is_inner_doc(written, comment_type):
        scope = find_enclosing_scope(node, comment_type)
        return Association(scope, declared) if scope is not None else None
    if comment_type == CommentType.powershell:
        documented = powershell_help_function(node, written)
        if documented is not None:
            return Association(documented, declared)
    is_doc = is_doc_comment(node, comment_type, text=written)

    def enclosing(trailing: bool = False) -> Association | None:
        scope = find_enclosing_scope(node, comment_type)
        if scope is None:
            return None
        if _in_head_of(node, scope, comment_type):
            return Association(scope, declared if is_doc else "leading")
        if trailing and scope.start_point.row == node.start_point.row:
            return Association(scope, declared if is_doc else "trailing")
        return Association(scope, "enclosing")

    def or_data(association: Association | None, trailing: bool) -> Association | None:
        # rule 9: a C or C++ data entity, where the placement found no entity, or only
        # the one around the comment
        if comment_type != CommentType.cpp or (
            association is not None and association.mechanism != "enclosing"
        ):
            return association
        target = cpp_data_target(node, trailing=trailing)
        if target is None or target.member:
            return association
        mechanism: Mechanism = "trailing" if trailing else "leading"
        return Association(target.node, declared if is_doc else mechanism, target)

    def across_conditional(conditional: TreeSitterNode) -> Association | None:
        # rule 7's exception: the one item a conditional's first arm holds, placed by
        # rules 6, 8 and 9 as if the directive line were not there. ``conditional`` is
        # the very next thing after the comment, and no exception is read past it: a
        # stray ``#endif`` is a bare token there, which wraps nothing. One that is no
        # sibling of the comment follows the unfinished code the comment is in.
        if (
            written.startswith(_MEMBER_DOC_OPENINGS)
            or conditional.parent != node.parent
        ):
            return None
        item = cpp_wrapped_item(conditional)
        if item is None:
            return None
        mechanism: Mechanism = declared if is_doc else "leading"
        entity = unwrap_entity(item, comment_type)
        if entity is not None:
            return Association(entity, mechanism)
        target = cpp_data_entity(item)
        if target is None:
            return None
        if target.member:
            return enclosing()
        return Association(target.node, mechanism, target)

    if _code_before_on_row(node):
        entity = _entity_on_row(node, comment_type)
        if entity is None:
            return or_data(enclosing(trailing=True), trailing=True)
        return Association(entity, declared if is_doc else "trailing")
    if _is_file_header(node) and (
        not is_doc or documents_file(_doc_block_text(node, comment_type, written))
    ):
        return None
    entity = find_next_scope(node, comment_type)
    if entity is None:
        if (
            comment_type == CommentType.cpp
            and not in_function_body(node)
            and (conditional := _directly_above_a_conditional(node)) is not None
        ):
            return across_conditional(conditional) or Unattached.above_conditional
        # @Swift rule 7: a marker above an #if among declarations, IMPL_SWIFT_11, impl, [FE_SWIFT]
        if (
            comment_type == CommentType.swift
            and _swift_among_declarations(node)
            and _directly_above_a_conditional(node, _SWIFT_CONDITIONAL_DIRECTIVES)
            is not None
        ):
            return Unattached.above_conditional
        return or_data(enclosing(), trailing=False)
    return Association(entity, declared if is_doc else "leading")


def find_associated_scope(
    node: TreeSitterNode, comment_type: CommentType = CommentType.cpp
) -> TreeSitterNode | None:
    """Find the associated scope of a comment: the node :func:`associate` binds."""
    association = associate(node, comment_type)
    return association.node if isinstance(association, Association) else None


class GitUnreadable(Exception):
    """A git file or directory that is there but cannot be read (#2708): one this
    user may not read, a directory where a file belongs, a directory that cannot be
    searched. Raised by the readers below, caught once per analysis by
    :func:`read_git_state`, which warns and writes no remote links."""

    def __init__(self, path: Path, error: OSError, subtype: str) -> None:
        super().__init__(f"{path} cannot be read ({error})")
        self.path = path
        """What could not be read."""
        self.error = error
        """Why."""
        self.subtype = subtype
        """The warning's subtype: ``git_head`` when the commit cannot be found at all
        (the git directory, a gitfile, ``commondir``, ``HEAD``), ``git_ref`` for the
        ref ``HEAD`` names (a loose ref, ``packed-refs``)."""


class GitMissing(Exception):
    """What a reader below looked for is not in the repository: no commit, or no remote
    URL. The message says why, and is a warning's text as it stands."""

    def __init__(self, message: str, subtype: str, location: str) -> None:
        super().__init__(message)
        self.subtype = subtype
        """The warning's subtype."""
        self.location = location
        """The warning's location: the file that lacks it."""

    def warn(self) -> None:
        """Warn, as the readers do for a project's own repository."""
        logger.warning(str(self), subtype=self.subtype, location=self.location)


def _read_git_text(path: Path, errors: str = "surrogateescape") -> str:
    """The text of a git file -- a gitfile, ``commondir``, ``HEAD``, a ref, ``packed-refs``,
    ``config`` -- the one read every git file goes through; raises ``OSError``.

    git writes a ref name as the bytes it was given -- UTF-8 in practice, whatever the
    locale's encoding. By default an undecodable byte is kept as a surrogate rather
    than replaced, so two names that differ only there stay two names, and a path
    built from one re-encodes to the original bytes (POSIX file names are bytes; on
    Windows git writes the names in UTF-8, so no such name occurs).

    A pipe or a device is refused unopened: a git directory unpacked from an archive may
    hold one, and reading it might never end.
    """
    try:
        mode = os.stat(path).st_mode
    except (OSError, ValueError):
        pass  # the read below says why
    else:
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise OSError("not a regular file")
    return path.read_text(encoding="utf-8", errors=errors)


def _absent(error: OSError) -> bool:
    """Whether a failed read means the file is not there, rather than unreadable."""
    return isinstance(error, FileNotFoundError | NotADirectoryError)


def _read_present(
    path: Path, subtype: str, errors: str = "surrogateescape"
) -> str | None:
    """:func:`_read_git_text`, or ``None`` when ``path`` is not there; a file that is
    there and cannot be read raises :class:`GitUnreadable`."""
    try:
        return _read_git_text(path, errors)
    except OSError as error:
        if _absent(error):
            return None
        raise GitUnreadable(path, error, subtype) from error


def _git_dir(path: Path) -> Path | None:
    """The git directory for a checkout rooted at ``path``, or None if it is not one.

    In a plain checkout ``.git`` is a directory. In a LINKED WORKTREE it is a file
    holding ``gitdir: <path>`` -- git's documented gitfile format -- and the real
    directory is elsewhere, under the main repository's ``.git/worktrees/<name>``.
    Treating the file as "not a repository" is what made every worktree of this
    repository look unversioned (useblocks/sphinx-codelinks#106).

    The kind of ``.git`` and of the directory a gitfile names is asked of ``os.path``,
    which answers ``False`` where ``stat`` fails, the same on every Python (pathlib's
    re-raise ``EACCES`` below 3.14); a gitfile that cannot be read, or that names a
    directory whose ``stat`` fails other than by its absence, raises
    :class:`GitUnreadable` (#2708). A gitfile naming nothing is no git directory.
    """
    dot_git = path / ".git"
    if os.path.isdir(dot_git):
        return dot_git
    if os.path.isfile(dot_git):
        named = _named_by_gitfile(dot_git)
        if named is not None:
            target = Path(named)
            if not target.is_absolute():
                target = (path / target).resolve()
            if os.path.isdir(target):
                return target
            _raise_if_unreadable(target)
    return None


def _named_by_gitfile(dot_git: Path) -> str | None:
    """The path the ``.git`` file names, as it is written there; ``None`` for a file
    that is no gitfile."""
    content = _read_present(dot_git, "git_head", errors="replace")
    if content is None or not content.strip().startswith("gitdir:"):
        return None
    return content.strip().split(":", 1)[1].strip()


def _raise_if_unreadable(path: Path) -> None:
    """Raise :class:`GitUnreadable` when ``path``'s ``stat`` fails other than by its
    absence (a directory above it that cannot be searched)."""
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return
    except OSError as error:
        raise GitUnreadable(path, error, "git_head") from error


def _git_common_dir(git_dir: Path) -> Path:
    """The repository-wide git directory that ``git_dir`` belongs to.

    A linked worktree's git directory carries a ``commondir`` file naming the main
    repository's, and that is where ``config`` and every shared ref live -- only
    per-worktree state (``HEAD``, ``refs/bisect``, ``refs/worktree``) is local. A plain
    checkout has no ``commondir`` and the two are the same directory. A ``commondir``
    that is there and cannot be read raises :class:`GitUnreadable`.
    """
    commondir = git_dir / "commondir"
    text = _read_present(commondir, "git_head", errors="strict")
    if text is None:
        return git_dir
    target = Path(text.strip())
    if not target.is_absolute():
        target = (git_dir / target).resolve()
    return target


def find_git_root(src_dir: Path) -> Path | None:
    """The git root :func:`locate_git_root` finds, without its warning when none."""
    current = src_dir.resolve()
    # nearest first, ``src_dir`` itself included: a submodule's root, a nested
    # repository's or a linked worktree's inside the checkout is its own work tree,
    # never the enclosing repository's (#2706)
    for candidate in (current, *current.parents):
        try:
            if _git_dir(candidate) is not None:
                return candidate
        except GitUnreadable:
            # a work tree whose git directory cannot be read is still the nearest
            # one: the reading warns (``read_git_state``), never an outer repository
            return candidate
    return None


def locate_git_root(src_dir: Path) -> Path | None:
    """The nearest directory at or above ``src_dir`` holding a git directory (a ``.git``
    directory, or a gitfile naming one), warned about when there is none.

    ``src_dir`` itself is tested first, so a ``src_dir`` that is the root of a work tree
    inside another repository's -- a submodule, a nested repository, a linked worktree
    placed inside the main checkout -- gets its own commit and paths relative to it.
    """
    found = find_git_root(src_dir)
    if found is not None:
        return found
    logger.warning(
        f"git root is not found in the parent of {src_dir}",
        subtype="git_root",
        location=str(src_dir),
    )
    return None


def get_remote_url(git_root: Path, remote_name: str = "origin") -> str | None:
    """Get remote url from the git directory's config, or ``None`` with a warning.

    A git directory, gitfile or ``commondir`` that cannot be read raises
    :class:`GitUnreadable`; a ``config`` that cannot be read is warned about here.
    """
    try:
        return _read_remote_url(git_root, remote_name)
    except GitMissing as missing:
        missing.warn()
        return None


def _read_remote_url(git_root: Path, remote_name: str = "origin") -> str:
    """:func:`get_remote_url`, raising :class:`GitMissing` where it warns."""
    git_dir = _git_dir(git_root)
    # a worktree's remotes are the main repository's, so `config` is in the common dir
    config_path = (
        _git_common_dir(git_dir) if git_dir is not None else git_root / ".git"
    ) / "config"
    # read as git writes the file: a value as given, so no interpolation (a `%20` in
    # a URL is not a reference, and `%%` stays two characters), and UTF-8 whatever
    # the locale's encoding (a cp1252 read of a UTF-8 `Ł` fails) -- either one raised
    # here and stopped the whole analysis (useblocks/sphinx-needs#2617)
    try:
        text = _read_git_text(config_path, errors="replace")
    except OSError as error:
        # a directory, or a file this user may not read: warned, as a missing one
        # is, and the commit, which is all the links need, is kept
        why = "does not exist" if _absent(error) else f"cannot be read: {error}"
        raise GitMissing(
            f"{config_path} {why}", "git_config", str(config_path)
        ) from error
    config = configparser.ConfigParser(
        allow_no_value=True, strict=False, interpolation=None
    )
    config.read_string(text, source=str(config_path))
    section = f'remote "{remote_name}"'
    if section in config and "url" in config[section]:
        url: str = config[section]["url"]
        return url
    raise GitMissing(
        f"remote-url is not found in {config_path}", "git_remote", str(config_path)
    )


def _ref_file_name(ref: str) -> str:
    """The file name of the loose ref ``ref`` (as :func:`_read_git_text` decodes it).

    The file is named by the ref's own bytes, so they are what the path must give
    back: through the file-system encoding, which is not UTF-8 everywhere (a
    Latin-1 locale), the decoded name would name other bytes. Where the encoding is
    UTF-8 this is ``ref``; where the bytes do not decode (Windows, which takes no
    such names), ``ref`` is kept.
    """
    try:
        return os.fsdecode(ref.encode("utf-8", "surrogateescape"))
    except UnicodeDecodeError:
        return ref


def _display(path: Path | str) -> str:
    """``path`` for a message, an undecodable byte shown as U+FFFD (a surrogate does
    not encode, and a message is written out)."""
    return str(path).encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def _packed_ref(common_dir: Path, ref: str) -> str | None:
    """The sha ``packed-refs`` records for ``ref``, or None.

    A ref has no file of its own once ``git gc`` (or ``git pack-refs``) has run, which
    happens unattended on any long-lived checkout -- so a loose-file lookup alone reports
    "no rev" for a perfectly ordinary repository. The file is one ``<sha> <refname>`` per
    line; ``^<sha>`` lines are the peeled targets of annotated tags and are skipped, as
    is the leading ``#`` header.
    """
    packed = common_dir / "packed-refs"
    text = _read_present(packed, "git_ref")
    if text is None:
        return None
    for line in text.splitlines():
        if not line or line.startswith(("#", "^")):
            continue
        sha, _, name = line.partition(" ")
        if name.strip() == ref:
            return sha
    return None


def get_current_rev(git_root: Path) -> str | None:
    """Get current commit rev from the git directory's HEAD, or ``None`` with a warning.

    A git file that is there and cannot be read raises :class:`GitUnreadable`, for
    :func:`read_git_state` to warn about once.
    """
    try:
        return _read_current_rev(git_root)
    except GitMissing as missing:
        missing.warn()
        return None


def _read_current_rev(git_root: Path) -> str:
    """:func:`get_current_rev`, raising :class:`GitMissing` where it warns."""
    # HEAD is per-worktree, so it is read from the worktree's OWN git directory
    git_dir = _git_dir(git_root) or git_root / ".git"
    head_path = git_dir / "HEAD"
    head_text = _read_present(head_path, "git_head")
    if head_text is None:
        raise GitMissing(f"{head_path} does not exist", "git_head", str(head_path))
    head_content = head_text.strip()
    if not head_content.startswith("ref: "):
        # Detached HEAD (e.g. CI checkouts): .git/HEAD holds the commit SHA
        # directly, which is exactly the rev we want.
        return head_content

    ref = head_content.split(":", 1)[1].strip()
    common_dir = _git_common_dir(git_dir)
    ref_file = _ref_file_name(ref)
    # every branch is a SHARED ref, so in a worktree it lives in the common
    # directory; only refs/bisect and refs/worktree are per-worktree
    for ref_path in (git_dir / ref_file, common_dir / ref_file):
        # an ASCII sha; decoded as HEAD and packed-refs are, for one rule
        sha = _read_present(ref_path, "git_ref")
        if sha is not None:
            return sha.strip()
    packed = _packed_ref(common_dir, ref)
    if packed is not None:
        return packed
    # named as decoded, not by its file-system spelling (`Ã\x81` for a UTF-8 `Á`
    # under a Latin-1 locale)
    shown = _display(common_dir / ref)
    raise GitMissing(f"{shown} does not exist", "git_ref", shown)


@dataclass(frozen=True)
class GitProblem:
    """Why the files of a repository nested below ``src_dir`` get no remote link."""

    reason: str
    """The text; :func:`nested_failure` and :func:`another_repository` make it fit to
    print."""
    subtype: str
    """The warning's subtype."""


@dataclass(frozen=True)
class GitState:
    """What a project's analysis reads from its repository."""

    root: Path | None
    """The git root: the configured one, else the nearest above ``src_dir``."""
    remote_url: str | None
    """The ``origin`` remote's URL."""
    commit: str | None
    """The commit ``HEAD`` resolves to; ``None`` gives no remote links."""


@dataclass(frozen=True)
class NestedRepository:
    """The repository of a work tree nested below a project's ``src_dir`` (#2735). Its
    remote URL, which only a derived link needs, is :meth:`GitStates.nested_remote_url`'s."""

    root: Path
    """The work tree's root."""
    commit: str | None
    """The commit its ``HEAD`` resolves to."""
    problem: GitProblem | None = None
    """Why there is no commit: not warned about when read, as a project's own is, but
    where a link is left out for it."""


def read_git_state(project: str, src_dir: Path, git_root: Path | None) -> GitState:
    """What a project's repository says: its root, remote URL and commit.

    ``git_root`` is the configured one (already checked), else the root is the nearest
    work tree at or above ``src_dir`` (:func:`locate_git_root`). The commit is read
    first: a git file that is there and cannot be read (:class:`GitUnreadable`) is
    ONE warning naming it and the error, and no remote URL and no commit, so the
    project gets no remote links (#2708); a missing file keeps its own warning. An
    unreadable ``config`` alone is warned about by :func:`get_remote_url` and the
    commit kept, as the links need only the commit.
    """
    root = git_root.resolve() if git_root is not None else locate_git_root(src_dir)
    if root is None:
        return GitState(None, None, None)
    try:
        commit = get_current_rev(root)
        remote_url = get_remote_url(root)
    except GitUnreadable as unreadable:
        logger.warning(
            f"project {project!r}: {_unreadable_reason(unreadable)}; "
            "no remote links are written for it",
            subtype=unreadable.subtype,
        )
        return GitState(root, None, None)
    return GitState(root, remote_url, commit)


def nested_work_tree(
    directory: Path, src_dir: Path, memo: dict[Path, Path | None]
) -> Path | None:
    """The root of the nearest work tree at or above ``directory`` that lies strictly
    BELOW ``src_dir``; ``None`` when there is none, and ``directory`` is then in the
    project's own repository, or not below ``src_dir``.

    Which directory is one is :func:`_is_work_tree`'s to say, as git does when it looks
    upward: a ``.git`` directory that is no git directory is gone past, to the next
    directory up, and a ``.git`` file ends the search whatever it holds. The project's
    own look-up, :func:`find_git_root`, is the other way round in both.

    :param directory: Absolute, as ``src_dir`` is; a file's own directory.
    :param memo: The answer of every directory asked so far, filled in: each is looked
        at once, however many files it holds.
    """
    if directory in memo:
        # not needed for the answer: every marker asks, and this spares it the next test
        return memo[directory]
    if src_dir not in directory.parents:
        return None
    asked: list[Path] = []
    found: Path | None = None
    current = directory
    while current != src_dir:
        if current in memo:
            found = memo[current]
            break
        asked.append(current)
        if _is_work_tree(current):
            found = current
            break
        current = current.parent
    memo.update(dict.fromkeys(asked, found))
    return found


#: Windows' own numbers, whose ``errno`` is one for many: a name it does not take
#: (``ERROR_INVALID_NAME``) and a loop of links (``ERROR_CANT_RESOLVE_FILENAME``)
_WINDOWS_NOWHERE = (123, 1921)


def _nothing_there(error: OSError) -> bool:
    """Whether a failed look at a path means that there is nothing, whoever looks: it is
    absent, leads through a loop of links, or is a name no file system takes. Any other
    failure (no permission) leaves open what is there."""
    return (
        _absent(error)
        or error.errno in (errno.ELOOP, errno.ENAMETOOLONG)
        or getattr(error, "winerror", None) in _WINDOWS_NOWHERE
    )


def _is_work_tree(directory: Path) -> bool:
    """Whether ``directory`` is the root of a work tree -- a submodule's, a nested
    clone's, a linked one -- as git decides it (#2735): it holds, after following a
    link, a ``.git`` directory git takes for a git directory (:func:`_is_git_directory`),
    or a ``.git`` file, at which git stops with an error where it names none. A ``.git``
    that is there and cannot be looked at counts. One ``stat``, but for a directory."""
    dot_git = directory / ".git"
    try:
        mode = os.stat(dot_git).st_mode
    except OSError as error:
        return not _nothing_there(error)
    if stat.S_ISDIR(mode):
        return _is_git_directory(dot_git)
    return stat.S_ISREG(mode)


def _is_git_directory(git_dir: Path) -> bool:
    """Whether git takes ``git_dir`` for a git directory, by git's own test
    (``is_git_directory`` in its ``setup.c``): a ``HEAD`` that names a ref or a commit
    (:func:`_names_a_ref_or_a_commit`), and the directories ``objects`` and ``refs``,
    both in the common directory where a ``commondir`` names one. (git asks of the two
    only that they are there and executable, so it takes a program for one; this asks
    for a directory.)

    A part that is there and cannot be looked at or read counts as there: git run by
    somebody else may accept it. Who owns the directory (``safe.directory``) is not
    asked.
    """
    if not _names_a_ref_or_a_commit(git_dir / "HEAD"):
        return False
    try:
        common_dir = _git_common_dir(git_dir)
    except (GitUnreadable, UnicodeError):
        # not readable, or no text
        return True
    except (OSError, ValueError, RuntimeError):
        # a path no file system takes, or (a ``RuntimeError`` below Python 3.13) one
        # through a loop of links
        return False
    return _may_be_directory(common_dir / "objects") and _may_be_directory(
        common_dir / "refs"
    )


#: an object id begins with this many hex digits, SHA-1 or SHA-256; git asks for no more
_OBJECT_ID = re.compile(r"[0-9a-fA-F]{40}")


def _names_a_ref_or_a_commit(head: Path) -> bool:
    """Whether git takes ``head`` for a ``HEAD`` (``validate_headref`` in its
    ``refs.c``): a symbolic link whose target is written ``refs/...``, whether or not
    that is there, or a file that starts with ``ref:`` and a name in ``refs/``, or with
    an object id. A file that cannot be read counts (:func:`_is_git_directory`); a
    directory does not."""
    try:
        mode = os.lstat(head).st_mode
        if stat.S_ISLNK(mode):
            # Windows gives its own separators, whatever was written
            return os.readlink(head).replace(os.sep, "/").startswith("refs/")
    except OSError as error:
        return not _nothing_there(error)
    if stat.S_ISDIR(mode):
        return False
    try:
        text = _read_git_text(head)
    except OSError:
        return True
    if text.startswith("ref:"):
        # the blanks git's own ``isspace`` knows
        return text[4:].lstrip(" \t\n\r").startswith("refs/")
    return _OBJECT_ID.match(text) is not None


def _may_be_directory(path: Path) -> bool:
    """Whether ``path`` is a directory, or is there and cannot be looked at."""
    try:
        return stat.S_ISDIR(os.stat(path).st_mode)
    except OSError as error:
        return not _nothing_there(error)
    except ValueError:
        # a NUL in the name
        return False


def _unreadable_reason(unreadable: GitUnreadable) -> str:
    return f"{_display(unreadable.path)} cannot be read ({unreadable.error})"


#: the files of a nested ``.git`` whose names are git's, not text one of them holds
_GIT_FILES = frozenset({"HEAD", "commondir", "config", "packed-refs"})


def _printable(text: str) -> str:
    """``text`` for a warning about somebody else's files: what does not encode, and
    each control or format character (a terminal would run it) and line break, shown as
    U+FFFD."""
    return "".join(
        "\N{REPLACEMENT CHARACTER}"
        if (category := unicodedata.category(character))[0] == "C"
        or category in ("Zl", "Zp")
        else character
        for character in _display(text)
    )


def _not_to_be_looked_at(
    dot_git: Path, error: BaseException | None, subtype: str
) -> GitProblem:
    """The reason where nobody can tell whether the path a file of the nested ``.git``
    names is there: the path is that file's text, so it is not named."""
    why = getattr(error, "strerror", None) or "permission denied"
    return GitProblem(f"what {dot_git} leads to cannot be read ({why})", subtype)


def _nested_problem(root: Path, error: Exception, subtype: str) -> GitProblem:
    """``error``, raised reading the repository of the nested work tree ``root``, as the
    reason its files get no link; ``subtype`` is that of an error not the readers' own.

    The files are somebody else's, so no reason repeats what one of them holds: a path
    that text leads to is named only where something is there, and any other error is
    told in words of its own, not by its message.
    """
    dot_git = root / ".git"
    if isinstance(error, GitMissing):
        if error.subtype in ("git_ref", "git_head"):
            # no ``HEAD``, in what git takes for a git directory: it is a link to its
            # branch, which has no commit
            return GitProblem(
                f"{dot_git}: no commit is found for the branch HEAD names", "git_ref"
            )
        if not os.path.isdir(Path(error.location).parent):
            # the common directory: a part of the git directory, so it may be there
            return _not_to_be_looked_at(dot_git, error.__cause__, error.subtype)
        return GitProblem(str(error), error.subtype)
    if isinstance(error, GitUnreadable):
        named = error.path == dot_git or (
            error.path.parent == dot_git and error.path.name in _GIT_FILES
        )
        if named or os.path.lexists(error.path):
            return GitProblem(_unreadable_reason(error), error.subtype)
        if isinstance(error.error, PermissionError):
            return _not_to_be_looked_at(dot_git, error.error, error.subtype)
        # no such path can be (too long a name, a loop of links): it leads nowhere
        nowhere = (
            ": no commit is found for the branch HEAD names"
            if error.subtype == "git_ref"
            else " names no git directory"
        )
        return GitProblem(f"{dot_git}{nowhere}", error.subtype)
    if isinstance(error, configparser.Error):
        why = "its config is not valid"
    elif isinstance(error, RuntimeError):
        why = "a loop of links"
    elif isinstance(error, OSError):
        why = error.strerror or type(error).__name__
    else:
        why = "a file of it holds no text, or no path"
    return GitProblem(f"{dot_git} cannot be read ({why})", subtype)


#: a commit as git writes one, SHA-1 or SHA-256
_COMMIT = re.compile(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}")


def _read_nested_repository(root: Path) -> NestedRepository:
    """What the repository of the nested work tree ``root`` says, without a warning."""
    dot_git = root / ".git"
    try:
        git_dir = _git_dir(root)
        if git_dir is None and _named_by_gitfile(dot_git) is None:
            missing = "is not a git file"
        elif git_dir is None or not (
            # the look-up has asked it of a ``.git`` directory
            git_dir == dot_git or _is_git_directory(git_dir)
        ):
            missing = "names no git directory"
        elif _COMMIT.fullmatch(commit := _read_current_rev(root)):
            return NestedRepository(root, commit)
        else:
            # an empty ``HEAD`` or ref, as a crash leaves one, or text that is no
            # commit: somebody else's files, and ``HEAD`` may name any file, so the
            # text goes into no link and no message
            missing = "names no commit"
    except (GitMissing, GitUnreadable, OSError, ValueError, RuntimeError) as error:
        return NestedRepository(root, None, _nested_problem(root, error, "git_head"))
    return NestedRepository(root, None, GitProblem(f"{dot_git} {missing}", "git_head"))


def _read_nested_remote_url(root: Path) -> str | GitProblem:
    """The remote URL of the nested work tree ``root``, without a warning, or why no
    link is derived from it."""
    try:
        git_url = _read_remote_url(root)
    except (
        GitMissing,
        GitUnreadable,
        OSError,
        ValueError,
        RuntimeError,
        configparser.Error,
    ) as error:
        return _nested_problem(root, error, "git_config")
    if not git_url:
        # a `url` key without a value
        return GitProblem(f"remote-url is not found in {root / '.git'}", "git_remote")
    host = git_host(git_url)
    if host.template is None:
        return GitProblem(_refused_host(host), "git_host")
    return git_url


def _read_common_dir(root: Path) -> Path | None:
    """The common git directory of the work tree ``root``, resolved, which says which
    repository it is of; ``None`` where none is found."""
    try:
        git_dir = _git_dir(root)
        if git_dir is None:
            return None
        common_dir = _git_common_dir(git_dir).resolve()
    # below Python 3.13 ``resolve`` raises ``RuntimeError`` for a loop of links
    except (GitUnreadable, OSError, ValueError, RuntimeError):
        return None
    return common_dir if os.path.isdir(common_dir) else None


#: what a project's git reading is kept by (:attr:`GitStates.own`): the project, its
#: ``src_dir`` and its configured ``git_root``, all it depends on
GitStateKey = tuple[str, Path, Path | None]


@dataclass
class GitStates:
    """What the repositories of the traced files said, each read once however many
    analyses share this (a Sphinx build keeps one per build, #2708)."""

    own: dict[GitStateKey, GitState] = field(default_factory=dict)
    """Each project's own repository."""
    work_trees: dict[Path, dict[Path, Path | None]] = field(default_factory=dict)
    """By ``src_dir``, the nested work tree each directory is in
    (:func:`nested_work_tree`'s memo)."""
    nested: dict[Path, NestedRepository] = field(default_factory=dict)
    """The repository of each nested work tree, by its root."""
    nested_remotes: dict[Path, str | GitProblem] = field(default_factory=dict)
    """Its remote URL, or why no link is derived from it; read for a derived link
    only."""
    common_dirs: dict[Path, Path | None] = field(default_factory=dict)
    """The common git directory of each work tree compared, by its root."""
    reported: set[tuple[str, Path]] = field(default_factory=set)
    """The project and nested root of each warning made (:meth:`report`)."""

    def nested_repository(
        self, directory: Path, src_dir: Path
    ) -> NestedRepository | None:
        """The repository nested below ``src_dir`` that ``directory`` is in, or ``None``
        when that is the project's own."""
        root = nested_work_tree(
            directory, src_dir, self.work_trees.setdefault(src_dir, {})
        )
        if root is None:
            return None
        repository = self.nested.get(root)
        if repository is None:
            repository = self.nested[root] = _read_nested_repository(root)
        return repository

    def nested_remote_url(self, root: Path) -> str | GitProblem:
        """The remote URL of the nested work tree ``root``, one a link is derived from
        (:func:`git_host`), or why there is none."""
        found = self.nested_remotes.get(root)
        if found is None:
            found = self.nested_remotes[root] = _read_nested_remote_url(root)
        return found

    def _common_dir(self, root: Path) -> Path | None:
        if root not in self.common_dirs:
            self.common_dirs[root] = _read_common_dir(root)
        return self.common_dirs[root]

    def same_repository(self, one: Path, other: Path) -> bool:
        """Whether two work trees are of one repository (a linked work tree and its main
        one): their common git directories are the same, and both are found."""
        common_dir = self._common_dir(one)
        return common_dir is not None and common_dir == self._common_dir(other)

    def report(self, project: str, root: Path, problem: GitProblem) -> None:
        """Warn that ``project``'s files in the nested work tree ``root`` get no remote
        links: once per project and work tree, not once per file or directive."""
        if (project, root) in self.reported:
            return
        self.reported.add((project, root))
        logger.warning(
            f"project {project!r}: {problem.reason}", subtype=problem.subtype
        )


def nested_failure(root: Path, problem: GitProblem) -> GitProblem:
    """``problem`` as the warning for the nested work tree ``root``, which gives no
    commit, or no remote URL to derive a link from. For a host no link is derived for,
    a pattern is the cure: a project's of its own, as the project's does not name
    another repository, and would take the derived links of the others away. (It does
    name a linked work tree of its own repository, where the project's own warning
    says so; this one's advice holds there as well.)"""
    at = root.as_posix()
    text = f"{problem.reason}; no remote links are written for the files below {at}"
    if problem.subtype == "git_host":
        text += (
            f": trace {at} as a project of its own, with its own "
            "remote_url_pattern and set_remote_url = true, and exclude it from this one"
        )
    return GitProblem(_printable(text), problem.subtype)


def another_repository(root: Path) -> GitProblem:
    """The warning for the nested work tree ``root`` of another repository than the
    project's, whose commits the project's ``remote_url_pattern`` links to. A second
    clone of the project's own remote is another one: its commit is its own."""
    at = root.as_posix()
    text = (
        f"no remote links are written for the files of the repository at {at}: it is "
        "another repository or clone than the project's own, whose commits "
        f"remote_url_pattern links to; trace {at} as a project of its own, with its own "
        "remote_url_pattern, and exclude it from this one"
    )
    return GitProblem(_printable(text), "nested_repository")


def _is_azure_devops(host: str, git_url: str) -> bool:
    """Whether a remote is Azure DevOps (cloud or Server): giturlparse reads one as
    ``gitlab``, and its links have another shape (``?path=...&version=GC<commit>``).

    Asked only of hosts other than github.com and gitlab.com, where a group or
    repository may be named ``_git``."""
    return (
        host in ("dev.azure.com", "ssh.dev.azure.com")
        or host.endswith(".visualstudio.com")
        or "/_git/" in git_url
    )


#: why :func:`git_host` derives no link: the host is not one it derives links for, the
#: remote URL names no host, or the host is one but the URL's form is not one it reads
GitHostRefusal = Literal["host", "no-host", "form"]


@dataclass(frozen=True)
class GitHost:
    """Where a remote URL is hosted, as far as a blob link can be derived from it."""

    host: str
    """The host, lower-cased, with no user information and no port: what a warning
    names (``""`` when the remote URL names no host, a local path for one)."""
    template: str | None
    """The blob-URL template with ``{rev}``, ``{path}`` and ``{lineno}`` left to fill,
    or ``None`` when no link is derived."""
    refusal: GitHostRefusal | None = None
    """Why no link is derived, when none is. A host is named (``host`` is not ``""``)
    only for a remote read cleanly: never for one whose text after the authority holds
    an ``@``, whose host is no DNS name or IP address, or that giturlparse cannot read,
    where what looks like a host may be a credential."""


def _host_kind(host: str) -> Literal["github", "gitlab"] | None:
    """Which link template a (lower-cased) host takes, if any."""
    if host == "github.com":
        return "github"
    if host == "gitlab.com" or host.split(".", 1)[0] == "gitlab":
        return "gitlab"
    return None


@dataclass(frozen=True)
class _RemoteText:
    """A remote URL as its text spells it: scheme, host and port read off the text,
    never off giturlparse, so the letter case or user information of a URL cannot
    change what is decided about it."""

    scheme: str
    """Lower-cased; ``ssh`` for an scp-style ``[user@]host:path`` remote."""
    host: str
    """Lower-cased, without user information or port; ``""`` when the URL names none."""
    port: int | None
    """The port the URL names (``-1`` for one that is not a number), or ``None``."""
    scp: bool
    """Whether the remote is scp-style (no ``://``)."""
    canonical: str
    """The URL with its scheme and host lower-cased (``git+ssh`` and ``ssh+git`` written
    ``ssh``), an ``https`` URL's default port ``443`` left out, and its user information
    replaced by a fixed ``git`` -- never the real one: what giturlparse is given.
    giturlparse splits the authority at its FIRST ``@``, so a user name holding one
    (``user@corp.example:<token>@host``) would put the token into the path it reads."""
    unreadable: bool = False
    """Whether the text has a ``://`` but no host that can be read (a bracketed name)."""
    userinfo: str = ""
    """The user information as written (everything before the authority's LAST ``@``):
    what no derived link may carry (:func:`_without_userinfo`)."""
    path: str = ""
    """The text after the authority, which is all a derived link's path comes from."""


#: one owner, group or repository name as GitHub and GitLab spell them (letters, digits,
#: ``.``, ``_``, ``-``, and the ``~`` of an ssh home path); a path giturlparse splits into
#: anything else (a ``:``, an ``@``, a space) is not one a link is formed from
_NAME = re.compile(r"[A-Za-z0-9._~-]+")

#: a host name a warning may print: a DNS name or an IP address (lower-cased)
_HOSTNAME = re.compile(r"[a-z0-9._-]+|[0-9a-f:.]+")

#: the schemes git accepts as spellings of ``ssh``
_SSH_ALIASES = ("git+ssh", "ssh+git")


def _remote_text(git_url: str) -> _RemoteText:
    """Read the scheme, host and port of ``git_url`` off its text."""
    if "://" in git_url:
        scheme, rest = git_url.split("://", 1)
        scheme = scheme.lower()
        if scheme in _SSH_ALIASES:
            # git's own spellings of ssh, read as ssh as giturlparse reads them
            scheme = "ssh"
        netloc, slash, path = rest.partition("/")
        userinfo, at, hostport = netloc.rpartition("@")
        try:
            split = urlsplit(f"{scheme}://{netloc}")
            host = (split.hostname or "").lower()
        except ValueError:
            # a bracketed host that is no IP address, an unclosed bracket: unreadable
            return _RemoteText(scheme, "", None, False, git_url, unreadable=True)
        try:
            port = split.port
        except ValueError:
            # not a number, or out of range (``:abc``, ``:-1``, ``:443443``)
            port = -1
        if port is None or (scheme == "https" and port == 443):
            hostport = host
        else:
            hostport = hostport.lower()
        user = "git@" if at else ""
        canonical = f"{scheme}://{user}{hostport}{slash}{path}"
        return _RemoteText(
            scheme, host, port, False, canonical, userinfo=userinfo, path=path
        )
    head, colon, path = git_url.partition(":")
    userinfo, at, host = head.rpartition("@")
    if not colon or "/" in head or "\\" in head or len(head) == 1:
        # a local path (``/srv/repo.git``, ``C:\\repo``), not ``[user@]host:path``
        return _RemoteText("", "", None, False, git_url)
    host = host.lower()
    user = "git@" if at else ""
    return _RemoteText(
        "ssh", host, None, True, f"{user}{host}:{path}", userinfo=userinfo, path=path
    )


def git_host(git_url: str) -> GitHost:
    """The host of ``git_url`` and the blob-URL template a link to it is formed from.

    Total: no remote URL makes it raise. One it cannot read at all is a form no link is
    derived from (``GitHost("", None, "form")``).

    See :func:`_git_host` for which remotes get a template.
    """
    try:
        return _git_host(git_url)
    except Exception:
        # whatever giturlparse or urllib raise on a string no one anticipated: the
        # analysis must go on, and a missing link beats a crash
        return GitHost("", None, "form")


def _git_host(git_url: str) -> GitHost:
    """The decision behind :func:`git_host`.

    A template only where the host and the path are certain, because a missing link
    beats a wrong one:

    - ``github.com``;
    - ``gitlab.com``, and a self-hosted GitLab whose host's first label is ``gitlab``
      (``gitlab.example.com``), each with its OWN host -- and, for an ``https`` remote,
      its port, unless it is the default ``443``. giturlparse reports ``gitlab`` for
      every host it does not know (``git.example.com``, a Gitea, an Azure DevOps server),
      so its platform alone cannot tell a self-hosted GitLab from anything else: any
      other host gets none;
    - never Azure DevOps (``dev.azure.com``, ``*.visualstudio.com``, a ``/_git/`` path
      on any host but github.com and gitlab.com), nor Bitbucket, whose links have other
      shapes.

    The scheme, host and port are read off the URL's text (:func:`_remote_text`), in any
    letter case and with or without user information, so the spelling never changes
    the answer. For one of those hosts, a remote URL whose form is not one a link is
    derived from gets none either (``refusal="form"``): a scheme other than ``https``,
    ``ssh`` and ``git`` (``http://``, even with user information, which giturlparse
    reads as ``ssh``); a github.com URL that names a port other than an ``https``
    ``443``; a port that is not a number; an scp-style remote for which giturlparse
    reports a port -- it reads a numeric first path segment as one; a URL giturlparse
    does not split into owner and repository; and a github.com path deeper than owner
    and repository.

    A GitLab subgroup stays in the link's path (``group/sub/repo``).
    """
    remote = _remote_text(git_url)
    host = remote.host
    if remote.unreadable:
        return GitHost("", None, "form")
    if not host:
        return GitHost("", None, "no-host")
    if "@" in remote.path or not _HOSTNAME.fullmatch(host):
        # what was read as the host may not be one: user information cut short by a raw
        # `/` (``https://TOK/EN@host``), a credential where scp reads the host
        # (``TOKEN:x-oauth-basic@host:path``) -- a warning must not print it
        return GitHost("", None, "form")
    kind = _host_kind(host)
    if kind is None:
        if not parse(remote.canonical).valid:
            # not a remote giturlparse reads at all: nothing certain to name
            return GitHost("", None, "form")
        return GitHost(host, None, "host")
    if host not in ("github.com", "gitlab.com") and _is_azure_devops(host, git_url):
        return GitHost(host, None, "host")
    port = remote.port
    if (
        remote.scheme not in ("https", "ssh", "git")
        or port == -1
        or (kind == "github" and port is not None and port != 443)
    ):
        return GitHost(host, None, "form")
    parsed = parse(remote.canonical)
    if (
        not parsed.valid
        or parsed.platform not in ("github", "gitlab")
        or not parsed.owner
        or not parsed.repo
        or (remote.scp and parsed.port)
        or (kind == "github" and parsed.groups)
        or not all(
            _NAME.fullmatch(name)
            for name in (parsed.owner, *parsed.groups, parsed.repo)
        )
    ):
        return GitHost(host, None, "form")
    if kind == "github":
        project = f"{parsed.owner}/{parsed.repo}"
        return _without_userinfo(
            remote,
            GitHost(host, _fill_host(GIT_HOST_URL_TEMPLATE["github"], host, project)),
            host,
        )
    netloc = host
    if port is not None and port != 443 and remote.scheme == "https":
        # an ssh or git port is not the web server's; an https one is, unless the default
        netloc = f"{host}:{port}"
    project = "/".join([parsed.owner, *parsed.groups, parsed.repo])
    return _without_userinfo(
        remote,
        GitHost(host, _fill_host(GIT_HOST_URL_TEMPLATE["gitlab"], netloc, project)),
        netloc,
    )


def _without_userinfo(remote: _RemoteText, found: GitHost, netloc: str) -> GitHost:
    """``found``, unless its link carries the remote's credential: the last line of
    defence, behind the canonical URL that never gives giturlparse the user information.

    The credential is the user information's password (after its first ``:``), or the
    whole of it when it has none (``https://<token>@host``), from 3 characters on. A
    link's host is the validated host and its path comes from the text after the
    authority, so the credential can only be in the link by leaking when it is in the
    link's path but not in the remote's own path (``git@github.com:o/my_git_repo`` keeps
    its link: ``git`` is in that path, written there).
    """
    if found.template is None or not remote.userinfo:
        return found
    _user, colon, password = remote.userinfo.partition(":")
    secret = password if colon else remote.userinfo
    link_path = found.template.removeprefix(f"https://{netloc}")
    if len(secret) >= 3 and secret in link_path and secret not in remote.path:
        return GitHost(found.host, None, "form")
    return found


def _fill_host(template: str, host: str, project: str) -> str:
    """``template`` with its host and project filled in, the rest left to fill."""
    return template.replace("{host}", host).replace("{project}", project)


_GIT_HOST_CURE = (
    "no remote_url is derived for this analysis' markers. To link them, set the "
    "project's remote_url_pattern, with set_remote_url = true"
)


def _refused_host(host: GitHost) -> str:
    """Why no link is derived for ``host``."""
    if host.refusal == "form":
        named = f" (host {host.host})" if host.host else ""
        return f"The remote URL's form is not one a link is derived from{named}"
    if host.refusal == "no-host" or not host.host:
        return "The remote URL names no host"
    return f"Unsupported Git host: {host.host}"


def unsupported_git_host_message(host: GitHost) -> str:
    """The ``codelinks.git_host`` warning for a project's own remote no link is derived
    for (a nested repository's: :func:`nested_failure`)."""
    return f"{_refused_host(host)}; {_GIT_HOST_CURE}"


def form_https_url(
    git_url: str, rev: str, project_path: Path, filepath: Path, lineno: int
) -> str | None:
    """Build the blob URL for one traced source line, from the remote URL.

    :param git_url: The remote URL, in any form giturlparse accepts.
    :param rev: The commit the link should point at.
    :param project_path: The root ``filepath`` is made relative to.
    :param filepath: The traced file, under ``project_path``.
    :param lineno: The line to anchor on.
    :return: The URL, or ``None`` if :func:`git_host` derives no link for the host
        (the caller warns, once per analysis).
    """
    template = git_host(git_url).template
    if template is None:
        return None
    return template.format(
        rev=rev,
        path=pathname2url(str(filepath.absolute().relative_to(project_path))),
        lineno=str(lineno),
    )


def fill_remote_url(
    remote_url_pattern: str, commit: str | None, remote_path: PurePath, line: int | str
) -> str:
    """A project's ``remote_url_pattern`` filled in for one file and line.

    ``{path}`` is POSIX on every platform, as a URL path is. Called by
    ``SourceAnalyse.fill_pattern`` alone, which pairs the commit and the path of one
    repository, the file's: the one place a created need's ``remote-url``, a
    reference's remote URL and ``codelinks analyse``'s ``remote_url`` are formed.
    """
    return remote_url_pattern.format(
        commit=commit, path=remote_path.as_posix(), line=line
    )
