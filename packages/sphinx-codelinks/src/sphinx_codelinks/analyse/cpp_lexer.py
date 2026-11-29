"""The comment-aware lexer of a C or C++ file's text: where its directive lines are, and
its code tokens, as the compiler reads them.

A port of ubCode's ``ubc_codelinks::parse::active_arms`` lexer (``walk``,
``directive_keyword``, ``directive_end``, and ``conditionals``' operand), so that both
tools find the same directive lines: the conditional arms of the same entity in sibling
arms (X3) and the recovery copy's groups (Z2) are read from them, and the misread
declaration heads (W1) from the code tokens between them.

- The text is read byte by byte (a UTF-8 byte order mark it starts with is skipped). A
  ``\\``-newline (``\\`` then a line feed, or a carriage return and a line feed) is a
  splice, read through anywhere. Spaces, tabs, carriage returns, vertical tabs and form
  feeds are blank. A ``//`` comment runs to the line feed that ends it (a splice
  continues it); a ``/*`` comment to its ``*/`` or the text's end.
- A string or character literal (``"``, ``'``) runs past its closing quote, a
  backslash taking the byte after it, or up to the line feed (not past it) when it has
  none. An identifier is an ASCII letter or ``_`` and ASCII letters, digits and ``_``;
  right before a ``"``, ``R``, ``LR``, ``uR``, ``UR`` and ``u8R`` open a raw string
  (``R"delim(…)delim"``: its delimiter at most 16 bytes, holding no space, tab, line
  feed, form feed or carriage return, else a plain string; no ``(`` at all, a plain
  string; no closing ``)delim"``, to the text's end), and ``L``, ``u``, ``U``, ``u8``
  right before a ``"`` or ``'`` prefix a literal. A pp-number is a digit, or ``.`` and
  a digit, then ASCII letters, digits, ``_``, ``.``, ``'`` and a ``+`` or ``-`` right
  after ``e``, ``E``, ``p`` or ``P``. Any other character is one token.
- A ``#`` (or its digraph ``%:``) opens a directive when nothing but blank space,
  splices and comments stands before it on its line: a line feed starts a line, a
  literal, an identifier, a number or any other character ends the start; comments do
  not (so ``/* … */ #if`` opens one, and a ``#`` right after a comment that began after
  code on an earlier line does not). Its keyword is the run of ASCII letters, digits
  and ``_`` after the ``#`` and any blank space, splices and block comments, read
  through the splices inside it (empty for a null directive, a line marker's number).
  The directive runs to the line feed that ends it: a splice continues it, a comment in
  it is skipped whole (a block comment spanning lines takes the directive with it), a
  literal in it is skipped as a literal.
- A conditional directive's keyword is ``if``, ``ifdef``, ``ifndef``, ``elif``,
  ``elifdef``, ``elifndef``, ``else`` or ``endif``. Its operand is its text after the
  keyword without its comments (each one ending a piece) and splices, its blank runs
  one space, none at either end.

Offsets are bytes of the text (line breaks normalised to line feeds by the caller).
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import dataclass

BYTE_ORDER_MARK = b"\xef\xbb\xbf"

CONDITIONAL_KEYWORDS = frozenset(
    {"if", "ifdef", "ifndef", "elif", "elifdef", "elifndef", "else", "endif"}
)
"""The keywords of the directives that select the arms of a conditional."""

_BLANK = b" \t\r\x0b\x0c"
_RAW_PREFIXES = frozenset({b"R", b"LR", b"uR", b"UR", b"u8R"})
_PREFIXES = frozenset({b"L", b"u", b"U", b"u8"})
_RAW_DELIMITER_BLANK = re.compile(rb"[ \t\n\x0c\r]")
_OPERAND_BLANK = re.compile(r"[ \t\n\x0c\r\x0b]+")

# What the lexer reads at an offset, in the order it tries them: a splice, a line feed,
# blank space, a comment, a directive's ``#`` (or ``%:``), a literal, an identifier, a
# pp-number, ``::``, any other character (a whole UTF-8 sequence).
_TOKEN = re.compile(
    rb"(?P<splice>\\\r?\n)"
    rb"|(?P<newline>\n)"
    rb"|(?P<blank>[ \t\r\x0b\x0c]+)"
    rb"|(?P<line_comment>//(?:\\\r?\n|[^\n])*)"
    rb"|(?P<block_comment>/\*)"
    rb"|(?P<hash>\#|%:)"
    rb"|(?P<quote>[\"'])"
    rb"|(?P<word>[A-Za-z_][A-Za-z0-9_]*)"
    rb"|(?P<number>(?:[0-9]|\.[0-9])(?:[eEpP][+-]|[A-Za-z0-9_.'])*)"
    rb"|(?P<scope>::)"
    rb"|(?P<other>[\x00-\x7f]|[\xc0-\xff][\x80-\xbf]*|[\x80-\xbf])"
)

WORD = "word"
"""A code token that is an identifier (a keyword too)."""
LITERAL = "literal"
"""A code token that is a string, character or raw string literal, or a pp-number."""
PUNCT = "punct"
"""A code token that is any other character (``::`` is one token)."""


@dataclass(frozen=True)
class Token:
    """A code token: its kind (:data:`WORD`, :data:`LITERAL`, :data:`PUNCT`) and bytes."""

    kind: str
    start: int
    end: int


@dataclass(frozen=True)
class Directive:
    """A directive line."""

    hash: int
    """The offset of its ``#`` (or ``%:``)."""
    keyword: str
    """Its keyword: the run of ASCII letters, digits and ``_`` after the ``#`` (``""``
    for a null directive, a line marker's number for ``# 12 "f.c"``)."""
    end: int
    """The offset of the line feed that ends it (or the text's end)."""
    operand: str
    """A conditional directive's operand (``""`` for any other)."""


def splice(text: bytes, at: int) -> int | None:
    """The offset after a ``\\``-newline splice at ``at``, if there is one."""
    if text[at : at + 1] != b"\\":
        return None
    if text[at + 1 : at + 2] == b"\n":
        return at + 2
    if text[at + 1 : at + 3] == b"\r\n":
        return at + 3
    return None


def quoted(text: bytes, at: int) -> int:
    """Where the string or character literal opening at ``at`` ends: past its closing
    quote, or at the line feed that ends its line when it has none (a backslash takes
    the byte after it, a line feed too)."""
    quote = text[at]
    index = at + 1
    size = len(text)
    while index < size:
        byte = text[index]
        if byte == 0x5C:
            index += 2
        elif byte == 0x0A:
            return index
        elif byte == quote:
            return index + 1
        else:
            index += 1
    return size


def raw_string(text: bytes, at: int) -> int:
    """Where the raw string whose ``"`` is at ``at`` ends: past ``)delimiter"``, or the
    text's end; a plain string (:func:`quoted`) when there is no ``(`` or the delimiter
    is longer than 16 bytes or holds blank space."""
    open_at = text.find(b"(", at)
    if open_at < 0:
        return quoted(text, at)
    delimiter = text[at + 1 : open_at]
    if len(delimiter) > 16 or _RAW_DELIMITER_BLANK.search(delimiter):
        return quoted(text, at)
    closing = b")" + delimiter + b'"'
    end = text.find(closing, open_at + 1)
    return len(text) if end < 0 else end + len(closing)


def line_comment_end(text: bytes, at: int) -> int:
    """The offset of the line feed that ends the ``//`` comment at ``at`` (a splice
    continues it), or the text's end."""
    size = len(text)
    while at < size and text[at] != 0x0A:
        after = splice(text, at)
        at = after if after is not None else at + 1
    return at


def block_comment_end(text: bytes, at: int) -> int:
    """The offset just past the ``*/`` that ends the block comment at ``at``, or the
    text's end."""
    end = text.find(b"*/", at + 2)
    return len(text) if end < 0 else end + 2


def _word_end(text: bytes, start: int, end: int) -> tuple[int, bool]:
    """Where the identifier ``start:end`` ends, past the literal it prefixes when it is
    a raw-string or encoding prefix; and whether it prefixed one."""
    word = text[start:end]
    after = text[end : end + 1]
    if after == b'"' and word in _RAW_PREFIXES:
        return raw_string(text, end), True
    if after in (b'"', b"'") and word in _PREFIXES:
        return quoted(text, end), True
    return end, False


def directive_keyword(text: bytes, after: int) -> tuple[str, int]:
    """The keyword of the directive whose ``#`` (or ``%:``) ends at ``after``: the
    identifier after any blank space, splices and block comments, without the splices
    inside it; and the offset just past it."""
    at = after
    size = len(text)
    while at < size:
        joined = splice(text, at)
        if joined is not None:
            at = joined
        elif text[at] in _BLANK:
            at += 1
        elif text.startswith(b"/*", at):
            at = block_comment_end(text, at)
        else:
            break
    keyword = bytearray()
    while at < size:
        joined = splice(text, at)
        if joined is not None:
            at = joined
        elif chr(text[at]).isascii() and (chr(text[at]).isalnum() or text[at] == 0x5F):
            keyword.append(text[at])
            at += 1
        else:
            break
    return keyword.decode("ascii"), at


def directive_end(
    text: bytes, start: int, pieces: list[tuple[int, int]] | None = None
) -> int:
    """The offset of the line feed that ends the directive line from ``start`` (or the
    text's end): a splice continues it, a comment is skipped whole, a literal as a
    literal. With ``pieces``, each run of it outside its comments is added there."""
    at = start
    piece_start = start
    size = len(text)
    while at < size:
        joined = splice(text, at)
        if joined is not None:
            at = joined
            continue
        if text.startswith(b"//", at):
            comment_end = line_comment_end(text, at)
        elif text.startswith(b"/*", at):
            comment_end = block_comment_end(text, at)
        else:
            comment_end = None
        if comment_end is not None:
            if pieces is not None and piece_start < at:
                pieces.append((piece_start, at))
            piece_start = comment_end
            at = comment_end
        elif text[at] == 0x0A:
            break
        elif text[at] in (0x22, 0x27):
            at = quoted(text, at)
        else:
            at += 1
    if pieces is not None and piece_start < at:
        pieces.append((piece_start, at))
    return at


def operand(text: bytes, pieces: Sequence[tuple[int, int]]) -> str:
    """A conditional directive's operand from the ``pieces`` of its line outside its
    comments: each piece's splices removed, the pieces joined by a space, every run of
    spaces, tabs, line feeds, carriage returns, vertical tabs and form feeds one space,
    none at either end."""
    parts = []
    for start, end in pieces:
        piece = bytearray()
        at = start
        while at < end:
            joined = splice(text, at)
            if joined is not None:
                at = joined
            else:
                piece.append(text[at])
                at += 1
        parts.append(piece.decode("utf-8", errors="replace") + " ")
    return " ".join(word for word in _OPERAND_BLANK.split("".join(parts)) if word)


def walk(
    text: bytes,
    on_directive: Callable[[int, int], int],
    on_token: Callable[[Token], None] | None = None,
) -> None:
    """Lex ``text`` (see the module docs): ``on_directive`` is handed each directive's
    ``#`` offset and the offset after it (or after ``%:``) and returns the offset to go
    on from; ``on_token`` each code token outside directive lines."""
    at = len(BYTE_ORDER_MARK) if text.startswith(BYTE_ORDER_MARK) else 0
    size = len(text)
    line_start = True
    while at < size:
        found = _TOKEN.match(text, at)
        if found is None:  # the last alternative matches every byte
            break
        kind = found.lastgroup
        end = found.end()
        if kind == "newline":
            line_start = True
        elif kind in ("splice", "blank", "line_comment"):
            pass
        elif kind == "block_comment":
            end = block_comment_end(text, at)
        elif kind == "hash" and line_start:
            end = on_directive(at, end)
        else:
            line_start = False
            token_kind = PUNCT
            if kind == "quote":
                end = quoted(text, at)
                token_kind = LITERAL
            elif kind == "word":
                end, prefixed = _word_end(text, at, end)
                token_kind = LITERAL if prefixed else WORD
            elif kind == "number":
                token_kind = LITERAL
            if on_token is not None:
                on_token(Token(token_kind, at, end))
        at = end


def directives(text: bytes) -> list[Directive]:
    """Every directive line of ``text``, in order: a conditional's with its operand."""
    found: list[Directive] = []

    def on_directive(hash_at: int, after: int) -> int:
        keyword, keyword_end = directive_keyword(text, after)
        if keyword in CONDITIONAL_KEYWORDS:
            pieces: list[tuple[int, int]] = []
            line_end = directive_end(text, keyword_end, pieces)
            found.append(Directive(hash_at, keyword, line_end, operand(text, pieces)))
        else:
            line_end = directive_end(text, hash_at)
            found.append(Directive(hash_at, keyword, line_end, ""))
        return line_end

    walk(text, on_directive)
    return found


def code_tokens(text: bytes) -> list[Token]:
    """The code tokens of ``text`` outside comments and directive lines, in order."""
    tokens: list[Token] = []
    walk(text, lambda _hash, after: directive_end(text, after), tokens.append)
    return tokens


class BraceDepth:
    """The lexical brace depth of a text at each offset: how many ``{`` code tokens
    (:func:`code_tokens`: outside comments, literals and directive lines) start before
    it, less how many ``}`` code tokens do. It may be negative where a ``}`` closes no
    ``{``."""

    def __init__(self, text: bytes) -> None:
        self._opening: list[int] = []
        self._closing: list[int] = []
        for token in code_tokens(text):
            if token.kind != PUNCT or token.end != token.start + 1:
                continue
            byte = text[token.start]
            if byte == 0x7B:
                self._opening.append(token.start)
            elif byte == 0x7D:
                self._closing.append(token.start)

    def at(self, offset: int) -> int:
        """The depth at ``offset``: the braces that start before it."""
        return bisect_left(self._opening, offset) - bisect_left(self._closing, offset)


class Rows:
    """The row of each offset of a text."""

    def __init__(self, text: bytes) -> None:
        self._breaks = [found.start() for found in re.finditer(b"\n", text)]

    def of(self, offset: int) -> int:
        """The 0-based row the byte at ``offset`` is on (a line feed on its row)."""
        return bisect_left(self._breaks, offset)
