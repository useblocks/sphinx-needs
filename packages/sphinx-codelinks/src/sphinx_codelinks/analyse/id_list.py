"""The list of need IDs written after a need-ID reference marker or a trace command.

One grammar reads the IDs of a reference marker (``SourceAnalyse.extract_marker``) and,
once Doxygen needs read them, of a Doxygen trace command, so the two cannot read a list
differently. It is ubCode's ``markers::id_list``, held to the same cases. The text it is
given starts right after the marker or the command:

1. Text that starts with ``{``, with no space between it and the command (the arguments
   of a Doxygen alias, as in ``\\implements{A,B}``), holds the IDs that rule 3 splits
   from between that ``{`` and the first ``}``, or the text's end when there is none.
   Nothing after the ``}`` is read, and rule 2 does not apply between the braces.
2. Any other text loses, read from left to right, every span from a ``(`` to the next
   ``)`` and from a ``{`` to the next ``}``, both included, or to the text's end when
   the span is not closed: Doxygen's ``(short description)``, a JSDoc type. A span does
   not nest (the first ``)`` closes a ``(``), and a removed span separates the text on
   either side of it, as whitespace does.
3. The rest is split on ``,``, ``[``, ``]`` and whitespace; empty pieces are dropped.
   Any other character belongs to an ID, so a namespaced ``ns::REQ_1`` and a part
   ``REQ_1.p1`` are one ID each, and a ``)`` or ``}`` that closes no span is part of the
   ID it touches.

A trace command's list may continue on the lines below its own: when its text runs to the
line's end and leaves a ``[`` open (:func:`leaves_bracket_open`), each following line
belongs to the list up to the ``]`` that closes it (:func:`continuation_end`), and is read
by rules 2 and 3 alone (:func:`split_continuation`); a span of rule 2 never continues from
one line to the next.

The whitespace is Python's (``str.split``, whose characters the regular expressions'
``\\s`` matches exactly), where ubCode's is Rust's ``char::is_whitespace``: the two differ
on U+001C to U+001F, the documented non-goal of the shared ``need_refs.yaml`` cases.
Offsets are positions in the ``str``, so they count code points; ubCode's count UTF-8
bytes.
"""

import re

_ALIAS_OPEN = "{"
"""What opens an alias's arguments when it follows the command directly (rule 1)."""

_ALIAS_ID = re.compile(r"[^\s,\[\]]+")
"""One ID between an alias's braces (rule 3 alone)."""

_ID_OR_SPAN = re.compile(r"(\([^)]*\)?|\{[^}]*\}?)|[^\s,\[\]({]+")
"""One removed span (rule 2, group 1) or one ID (rule 3), whichever starts first.

A span runs to its first closer or the text's end. An ID stops at a separator and at an
opener, which starts a span, but takes a closer that closes no span."""

_SPAN_OR_BRACKET = re.compile(r"\([^)]*\)?|\{[^}]*\}?|([\[\]])")
"""One removed span (rule 2), or one bracket outside every span (group 1)."""


# @Read the need IDs of a reference marker or a trace command, IMPL_ID_LIST_1, impl, [FE_LNK, FE_DOXYGEN_NEEDS]
def spans(text: str) -> list[tuple[int, int]]:
    """The half-open ``(start, end)`` range in ``text`` of each ID, in order.

    :param text: The text after a reference marker or a trace command, untrimmed: a
        ``{`` right at its start is an alias's arguments (rule 1).
    :return: The ranges, as ``str`` offsets: ``text[start:end]`` is the ID.
    """
    if text.startswith(_ALIAS_OPEN):
        close = text.find("}", 1)
        return [
            match.span()
            for match in _ALIAS_ID.finditer(
                text, 1, len(text) if close == -1 else close
            )
        ]
    return _plain_spans(text)


def _plain_spans(text: str) -> list[tuple[int, int]]:
    """Rules 2 and 3 alone: the range of each ID, removed spans separating."""
    return [
        match.span() for match in _ID_OR_SPAN.finditer(text) if match.group(1) is None
    ]


def split(text: str) -> list[str]:
    """The IDs of ``text``, in order (see :func:`spans` for the text).

    :param text: The text after a reference marker or a trace command, untrimmed.
    :return: The IDs.
    """
    return [text[start:end] for start, end in spans(text)]


_COMMAND_SIGILS = ("@", "\\")
"""What a word starts with that is a command, never an ID, in a trace command's list."""


# @A trace command's list ends before a command-like word, IMPL_ID_LIST_3, impl, [FE_DOXYGEN_NEEDS]
def command_word(text: str) -> int | None:
    """Where a trace command's list ends before a word that starts with ``@`` or ``\\``:
    the offset of the first piece of rule 3 (rule 2's spans removed first) that starts
    with one, which is a command, not an ID (a mistyped ``@satisfy``, a ``\\Satisfies``);
    ``None`` when no piece does, or in the alias form (rule 1). Only a Doxygen trace
    command's list ends so; a reference marker's IDs are read as before.

    :param text: A trace command's text, or the part of a line that continues its list.
    :return: The ``str`` offset of that word in ``text``, or ``None``.
    """
    if text.startswith(_ALIAS_OPEN):
        return None
    for start, end in _plain_spans(text):
        if text.startswith(_COMMAND_SIGILS, start) and end > start:
            return start
    return None


# @Continue a trace command's list on the lines below, IMPL_ID_LIST_2, impl, [FE_DOXYGEN_NEEDS]
def leaves_bracket_open(text: str) -> bool:
    """Whether the list ``text`` leaves a ``[`` open: in the text rule 3 splits, the last
    ``[`` has no ``]`` after it (``[A, B`` does, ``[[A]`` does not).

    A trace command's list that runs to its line's end and leaves a ``[`` open continues
    on the following lines (:func:`continuation_end`). A list in the alias form (rule 1)
    never leaves one open: its arguments end at their ``}`` or nowhere.

    :param text: The text after a trace command, untrimmed.
    :return: Whether the list goes on below.
    """
    if text.startswith(_ALIAS_OPEN):
        return False
    last = None
    for match in _SPAN_OR_BRACKET.finditer(text):
        if match.group(1) is not None:
            last = match.group(1)
    return last == "["


def continuation_end(line: str) -> int | None:
    """On a line that continues a list left open, the offset just past the ``]`` that
    closes the list: the first ``]`` outside the spans rule 2 removes, which never
    continue from an earlier line.

    :param line: The line, whole.
    :return: The ``str`` offset past that ``]``, or ``None`` when the line holds none, so
        the whole line belongs to the list (and the list goes on below it).
    """
    for match in _SPAN_OR_BRACKET.finditer(line):
        if match.group(1) == "]":
            return match.end()
    return None


# @A bracket list ends at its closing bracket, IMPL_ID_LIST_4, impl, [FE_DOXYGEN_NEEDS]
def bracket_list_end(text: str) -> int | None:
    """Where a trace command's list in the bracket form ends: when ``text`` (the text
    after the command) opens, past its blanks (``str.split``'s whitespace), with ``[``,
    the offset just past the first ``]`` after it outside the spans rule 2 removes
    (:func:`continuation_end`), so that the rest of the line is text, as after the
    ``]`` of a continued list; ``None`` when ``text`` does not open with ``[``, opens
    with an alias's ``{`` (rule 1), or holds no such ``]``.

    :param text: A trace command's text.
    :return: The ``str`` offset past that ``]``, or ``None``.
    """
    stripped = text.lstrip()
    if not stripped.startswith("["):
        return None
    opened = len(text) - len(stripped) + 1
    closed = continuation_end(text[opened:])
    return None if closed is None else opened + closed


def split_continuation(text: str) -> list[str]:
    """The IDs of the part of a line that continues a list (up to and including the ``]``
    :func:`continuation_end` finds, or the whole line): rules 2 and 3, never rule 1, so a
    ``{`` that starts the line opens a removed span.

    :param text: That part of the line.
    :return: The IDs.
    """
    return [text[start:end] for start, end in _plain_spans(text)]
