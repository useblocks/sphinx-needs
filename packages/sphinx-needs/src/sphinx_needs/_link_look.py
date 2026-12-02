"""A link type's look: how a diagram draws the edges of a link type.

Three properties: the ``line`` (``solid``, ``dashed``, ``dotted``, ``thick``), the
``arrow`` (``normal``, ``none``, ``both``, ``circle``, ``diamond``) and the ``color``
(``#rgb`` or ``#rrggbb``). A link type sets each with the key of its name, and the four
older keys, which hold PlantUML syntax (``style``, ``style_part``, ``style_start``,
``style_end``), are READ as them where that key is not set or not usable. This module is
the one place that reads them: :func:`read_link_look` takes the keys as a mapping and
returns the look and what it could not use. It knows nothing of a link type's other keys
or of an engine; the engines lower a resolved look, each its own way, and keep writing the
older keys as they did where no key takes their place (:func:`displaced_style`).

The executable contract is ``tests/fixtures/link_look_conformance.toml``.
"""

from __future__ import annotations

import string
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from sphinx_needs._styles import BLANKS, COLOUR_ACCEPTED, read_colour

#: The lines a link type's edges are drawn with.
LINES: tuple[str, ...] = ("solid", "dashed", "dotted", "thick")

#: The heads a link type's edges are drawn with.
ARROWS: tuple[str, ...] = ("normal", "none", "both", "circle", "diamond")

#: The three properties of a look, each the name of the key that sets it.
PROPERTIES: tuple[str, ...] = ("line", "arrow", "color")

#: Where a property of a look comes from: its own key, ``style``, or ``style_start``
#: followed by ``style_end``.
Source = Literal["key", "style", "ends"]

#: Case folding in ASCII alone: ``A`` to ``Z``, and no other character (``str.lower``
#: folds the Kelvin sign to ``k``, which a second implementation would not).
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)

#: The line words of ``style``, and the line each reads as.
_STYLE_LINES = {
    "solid": "solid",
    "dashed": "dashed",
    "dotted": "dotted",
    "bold": "thick",
}

#: The last character of ``style_start`` followed by ``style_end``, and the head it reads
#: as (``o`` is a hollow diamond on PlantUML, ``0`` a hollow circle).
_HEADS = {">": "normal", "o": "diamond", "0": "circle", "-": "none", ".": "none"}


def fold(text: str) -> str:
    """*text* with ``A`` to ``Z`` read as ``a`` to ``z``, and nothing else changed."""
    return text.translate(_ASCII_LOWER)


def style_tokens(style: object) -> list[str]:
    """The tokens of a ``style`` value: split at every ``,``, each piece trimmed of
    :data:`~sphinx_needs._styles.BLANKS`; a value that is no string has none."""
    if not isinstance(style, str):
        return []
    return [token.strip(BLANKS) for token in style.split(",")]


def _word(value: object, words: tuple[str, ...]) -> str | None:
    """The word of *words* a value is, trimmed and case folded, or ``None``."""
    if not isinstance(value, str):
        return None
    word = fold(value.strip(BLANKS))
    return word if word in words else None


@dataclass(frozen=True, slots=True)
class LinkLook:
    """The look of a link type's edges; each property ``None`` when nothing sets it."""

    line: str | None = None
    """One of :data:`LINES`."""
    arrow: str | None = None
    """One of :data:`ARROWS`."""
    color: str | None = None
    """``#rgb`` or ``#rrggbb``, as written with its blanks trimmed."""
    line_from: Source | None = None
    """Where :attr:`line` comes from."""
    arrow_from: Source | None = None
    """Where :attr:`arrow` comes from."""
    color_from: Source | None = None
    """Where :attr:`color` comes from."""


@dataclass(frozen=True, slots=True)
class LinkLookFinding:
    """A value of one of the three keys that is not usable: it is unset."""

    key: str
    """``line``, ``arrow`` or ``color``."""
    value: object
    """The value as written."""
    kind: Literal["value_unusable"] = "value_unusable"

    def message(self, link: str, where: str) -> str:
        """The warning's text, at the link type *link* of the configuration *where*."""
        accepted = (
            COLOUR_ACCEPTED
            if self.key == "color"
            else "one of " + ", ".join(LINES if self.key == "line" else ARROWS)
        )
        return (
            f"the value {self.value!r} of key {self.key!r} of link type {link!r} in "
            f"{where!r} is not usable (accepted: {accepted}); the key is unset"
        )


def read_link_look(
    keys: Mapping[str, object],
) -> tuple[LinkLook, list[LinkLookFinding]]:
    """The look the keys *keys* give, and each of ``line``, ``arrow`` and ``color`` that
    is not usable, in that order.

    Each property is resolved on its own: the key of its name when it is set and usable;
    else what the older keys read as it; else unset. A key absent from *keys* is not
    read, so a caller giving a link type's keys gives each older key's default where the
    link type does not write it (as its ``LinkDisplayConfig`` holds them). ``style_part``
    is not read.

    - ``line``: the first token of ``style`` that is ``solid``, ``dashed``, ``dotted`` or
      ``bold`` (read as ``thick``), case folded; else ``dotted`` when ``style_start``
      followed by ``style_end`` holds a ``.``.
    - ``color``: the first token of ``style`` that is a usable colour.
    - ``arrow``: ``style_start`` followed by ``style_end``, trimmed, when not empty: its
      last character read by :data:`_HEADS`; then, when its first character is ``<``,
      ``normal`` read as ``both`` and any other reading as unset.
    """
    findings: list[LinkLookFinding] = []
    line = _word(keys["line"], LINES) if "line" in keys else None
    arrow = _word(keys["arrow"], ARROWS) if "arrow" in keys else None
    color = read_colour(keys["color"]) if "color" in keys else None
    for key, usable in (("line", line), ("arrow", arrow), ("color", color)):
        if key in keys and usable is None:
            findings.append(LinkLookFinding(key, keys[key]))
    line_from: Source | None = "key" if line is not None else None
    arrow_from: Source | None = "key" if arrow is not None else None
    color_from: Source | None = "key" if color is not None else None

    tokens = style_tokens(keys.get("style"))
    start, end = keys.get("style_start", ""), keys.get("style_end", "")
    ends = (start if isinstance(start, str) else "") + (
        end if isinstance(end, str) else ""
    )
    if line is None:
        words = [_STYLE_LINES[w] for t in tokens if (w := fold(t)) in _STYLE_LINES]
        if words:
            line, line_from = words[0], "style"
        elif "." in ends:
            line, line_from = "dotted", "ends"
    if color is None:
        colours = [c for t in tokens if (c := read_colour(t)) is not None]
        if colours:
            color, color_from = colours[0], "style"
    if arrow is None and (trimmed := ends.strip(BLANKS)):
        head = _HEADS.get(trimmed[-1])
        if trimmed[0] == "<":
            head = "both" if head == "normal" else None
        if head is not None:
            arrow, arrow_from = head, "ends"
    look = LinkLook(line, arrow, color, line_from, arrow_from, color_from)
    return look, findings


def displaced_style(style: str, look: LinkLook, *, part: bool, drop_solid: bool) -> str:
    """The value of ``style`` (*part*: ``style_part``) an engine is given, *look* being
    the link type's.

    The value as written, unless a token of it goes: a line word (``solid``,
    ``dashed``, ``dotted``, ``bold``, case folded) where the key ``line`` sets the line,
    and a colour token (one starting with ``#``) where the key ``color`` sets the colour,
    each on an edge to a need alone; and ``solid`` where *drop_solid* (PlantUML refuses
    it, and loses the whole diagram). Only then is the value rebuilt, from the tokens
    kept, trimmed, empty ones dropped, joined by ``,``: a value with blanks that loses no
    token is given as it is.
    """
    tokens = style_tokens(style)
    kept = [
        token
        for token in tokens
        if not (drop_solid and fold(token) == "solid")
        and not (not part and look.line_from == "key" and fold(token) in _STYLE_LINES)
        and not (not part and look.color_from == "key" and token.startswith("#"))
    ]
    if kept == tokens:
        return style
    return ",".join(token for token in kept if token)


def lowered_line(look: LinkLook) -> str | None:
    """The line an engine draws on an edge to a need in place of what the older keys
    write: the key's, or, where the key ``arrow`` takes the place of ``style_start`` and
    ``style_end``, the dotted line they read as. ``None``: the older keys draw it."""
    if look.line_from == "key" or (
        look.line_from == "ends" and look.arrow_from == "key"
    ):
        return look.line
    return None
