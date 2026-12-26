"""The list of need IDs written after a need-ID reference marker.

One grammar reads the IDs of a reference marker (``SourceAnalyse.extract_marker``), so
that every reader of such a list -- ubCode's ``markers::id_list`` is to be held to the
same cases, the shared ``need_refs.yaml`` ones -- reads it alike. The text it is given
starts right after the marker:

1. Text that starts with ``{``, with no space between it and the marker (the arguments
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

The whitespace is Python's (``str.split``, whose characters the regular expressions'
``\\s`` matches exactly), where ubCode's port is to use Rust's ``char::is_whitespace``:
the two differ on U+001C to U+001F, the documented non-goal of the shared
``need_refs.yaml`` cases. Offsets are positions in the ``str``, so they count code
points; ubCode's are to count UTF-8 bytes.
"""

import re

_ALIAS_OPEN = "{"
"""What opens an alias's arguments when it follows the marker directly (rule 1)."""

_ALIAS_ID = re.compile(r"[^\s,\[\]]+")
"""One ID between an alias's braces (rule 3 alone)."""

_ID_OR_SPAN = re.compile(r"(\([^)]*\)?|\{[^}]*\}?)|[^\s,\[\]({]+")
"""One removed span (rule 2, group 1) or one ID (rule 3), whichever starts first.

A span runs to its first closer or the text's end. An ID stops at a separator and at an
opener, which starts a span, but takes a closer that closes no span."""


# @Read the need IDs of a reference marker, IMPL_ID_LIST_1, impl, [FE_LNK]
def spans(text: str) -> list[tuple[int, int]]:
    """The half-open ``(start, end)`` range in ``text`` of each ID, in order.

    :param text: The text after a reference marker, untrimmed: a ``{`` right at its
        start is an alias's arguments (rule 1).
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
    return [
        match.span() for match in _ID_OR_SPAN.finditer(text) if match.group(1) is None
    ]


def split(text: str) -> list[str]:
    """The IDs of ``text``, in order (see :func:`spans` for the text).

    :param text: The text after a reference marker, untrimmed.
    :return: The IDs.
    """
    return [text[start:end] for start, end in spans(text)]


# The reading the grammar replaced, kept for one migration warning
# (``id_list_changed``) that a later release is to remove with it.

_MARKS = frozenset("()[]{}")
"""The characters without which the grammar reads a text as the old split does: rule 3
minus the brackets is that split, and rules 1 and 2 need a brace or a parenthesis."""

_CHANGED_DOCS = "see how the ids are read in the codelinks documentation"
"""Where a ``id_list_changed`` warning sends the reader: words, not a link, because
ubCode writes the same message and the shared cases snapshot it."""


def before(text: str) -> list[str]:
    """The ids ``text`` gave before this grammar: split on ``,`` and whitespace
    alone, empty pieces dropped (the trimming that came first changes no piece).

    :param text: The text after a reference marker, its closing ``*/`` removed.
    :return: The ids.
    """
    return text.replace(",", " ").split()


def changed(text: str, ids: list[str]) -> list[str] | None:
    """The ids ``text`` gave before this grammar, where they differ from ``ids``.

    Text holding none of ``()[]{}`` reads alike by both and is not read again, so the
    old reading costs nothing where it cannot differ.

    :param text: The text after a reference marker, its closing ``*/`` removed.
    :param ids: What :func:`split` reads from ``text``.
    :return: The old ids, or ``None`` when they are ``ids``, in order.
    """
    if _MARKS.isdisjoint(text):
        return None
    old = before(text)
    return None if old == ids else old


def changed_message(ids: list[str], old: list[str]) -> str:
    """The message of an ``id_list_changed`` warning, the same words in ubCode.

    :param ids: The ids read now (none for a marker that is no reference any more).
    :param old: The ids read before this grammar.
    :return: The message.
    """
    return (
        f"reference ids now read as {', '.join(ids) or 'none'} "
        f"(before: {', '.join(old)}; {_CHANGED_DOCS})"
    )
