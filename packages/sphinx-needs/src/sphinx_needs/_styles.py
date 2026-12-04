"""The stylesheet: what a style class means for a diagram node (``needs_styles``).

A need's ``style`` names classes; an entry of ``needs_styles`` gives a class a ``node``
look -- a ``fill``, a ``text`` colour, a ``border`` colour, a ``shape`` -- and the diagrams
draw the look the need's classes give. This module is the one place that reads the
stylesheet: the grammar of a class name, of a colour and of a shape name, what loading a
stylesheet reports (:func:`read_stylesheet`, :func:`validate_styles`), and the look of a
node (:func:`resolve_node_look`), which the needflow model and ``flow()`` call. The
engines draw resolved values only: how a look becomes PlantUML or dot is theirs.

The executable contract is ``tests/fixtures/stylesheet_conformance.toml``.
"""

from __future__ import annotations

import builtins
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from sphinx_needs.logging import get_logger, log_warning

LOGGER = get_logger(__name__)

#: The blanks trimmed from both ends of a colour, a shape name and a class token, and
#: nothing else: space, tab, line feed, carriage return, form feed, vertical tab. Python's
#: own ``str.strip()`` trims more (a no-break space, U+001C to U+001F, ...), which a
#: second implementation of the contract would not.
BLANKS = " \t\n\r\f\v"

#: A class name, compared with case.
_CLASS_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")

#: A colour: ``#`` and three or six hex digits, in either case, and nothing else.
_COLOUR = re.compile(r"#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})")

#: The shape names a ``node`` look takes, engine-neutral; each engine draws its own.
SHAPES: tuple[str, ...] = (
    "rectangle",
    "rounded",
    "circle",
    "ellipse",
    "diamond",
    "hexagon",
    "cylinder",
    "document",
    "folder",
    "box3d",
)

#: The properties of a ``node`` target.
NODE_PROPERTIES: tuple[str, ...] = ("fill", "text", "border", "shape")

#: The one target this version reads.
_NODE = "node"

#: An entry without a ``node`` target (a ``node`` of ``None`` is a node that is no mapping).
_ABSENT = object()

#: What a colour accepts, as a finding says it.
COLOUR_ACCEPTED = "'#' and three or six hex digits, such as '#f00' or '#ff0000'"

FindingKind = Literal[
    "styles_type",
    "class_name",
    "entry_type",
    "target_unknown",
    "target_type",
    "property_unknown",
    "value_unusable",
]


@dataclass(frozen=True, slots=True)
class NodeLook:
    """The look of a diagram node that a need's classes give; each property ``None``
    when no class sets it."""

    fill: str | None = None
    """The fill colour, as written with its :data:`BLANKS` trimmed (``#rgb`` or
    ``#rrggbb``)."""
    text: str | None = None
    """The text colour, as :attr:`fill`."""
    border: str | None = None
    """The border colour, as :attr:`fill`."""
    shape: str | None = None
    """The shape name, one of :data:`SHAPES`."""


@dataclass(frozen=True, slots=True)
class StyleFinding:
    """A problem of the stylesheet, at a class, a target and a property."""

    kind: FindingKind
    class_name: str | None = None
    target: str | None = None
    property: str | None = None
    value: object = None

    # ``builtins.property``: the field ``property`` shadows the name in this body
    @builtins.property
    def message(self) -> str:
        """The warning's text: the place, the value, and what is accepted."""
        kind = type(self.value).__name__
        cls = f"class {self.class_name!r} in 'needs_styles'"
        target = f"the target {self.target!r} of {cls}"
        prop = f"property {self.property!r} of target {self.target!r} of {cls}"
        match self.kind:
            case "styles_type":
                return (
                    "'needs_styles' must be a mapping of class names to entries, "
                    f"but is {kind}; it is read as empty"
                )
            case "class_name":
                return (
                    f"the entry {self.class_name!r} in 'needs_styles' is not named by "
                    "a class name (a letter or '_', then letters, digits, '_' or "
                    "'-'); it is ignored"
                )
            case "entry_type":
                return (
                    f"the entry of {cls} must be a mapping of targets, but is {kind}; "
                    "it is ignored"
                )
            case "target_unknown":
                return (
                    f"{target} is not read (the one target read is '{_NODE}'); "
                    "it is ignored"
                )
            case "target_type":
                return (
                    f"{target} must be a mapping of properties "
                    f"({', '.join(NODE_PROPERTIES)}), but is {kind}; it is ignored"
                )
            case "property_unknown":
                return (
                    f"the {prop} is unknown (accepted: {', '.join(NODE_PROPERTIES)}); "
                    "it is ignored"
                )
            case "value_unusable":
                accepted = (
                    f"one of {', '.join(SHAPES)}"
                    if self.property == "shape"
                    else COLOUR_ACCEPTED
                )
                return (
                    f"the value {self.value!r} of {prop} is not usable "
                    f"(accepted: {accepted}); the property is unset"
                )


def _trim(text: str) -> str:
    """*text* without the :data:`BLANKS` at either end."""
    return text.strip(BLANKS)


def read_colour(value: object) -> str | None:
    """The usable spelling of a colour *value*: a string that, with its :data:`BLANKS`
    trimmed, is ``#`` and three or six hex digits in either case; ``None`` for any other
    value. A link type's ``color`` is read by this function too."""
    if not isinstance(value, str):
        return None
    value = _trim(value)
    return value if _COLOUR.fullmatch(value) else None


def _read_value(prop: str, value: object) -> str | None:
    """The usable spelling of *value* for the property *prop*, or ``None``."""
    if prop != "shape":
        return read_colour(value)
    if not isinstance(value, str):
        return None
    value = _trim(value).lower()
    return value if value in SHAPES else None


def _read_entry(
    name: str, entry: object, findings: list[StyleFinding] | None
) -> NodeLook:
    """The node look of the entry *entry* of the class *name*, each problem appended to
    *findings* (when given) and its property left unset."""
    if not isinstance(entry, Mapping):
        if findings is not None:
            findings.append(StyleFinding("entry_type", name, value=entry))
        return NodeLook()
    node: object = _ABSENT
    for target, value in entry.items():
        if target == _NODE:
            node = value
        elif findings is not None:
            findings.append(StyleFinding("target_unknown", name, str(target)))
    if node is _ABSENT:
        return NodeLook()
    if not isinstance(node, Mapping):
        if findings is not None:
            findings.append(StyleFinding("target_type", name, _NODE, value=node))
        return NodeLook()
    props: dict[str, str] = {}
    for prop, value in node.items():
        if prop not in NODE_PROPERTIES:
            if findings is not None:
                findings.append(
                    StyleFinding("property_unknown", name, _NODE, str(prop), value)
                )
        elif (usable := _read_value(prop, value)) is not None:
            props[prop] = usable
        elif findings is not None:
            findings.append(StyleFinding("value_unusable", name, _NODE, prop, value))
    return NodeLook(**props)


def read_stylesheet(
    styles: object,
) -> tuple[dict[str, NodeLook], list[StyleFinding]]:
    """Read a whole ``needs_styles`` value: the look of each usable entry, and every
    problem, in the order written.

    Unusable means unset: an entry under no class name, or that is no mapping, is
    ignored; a target other than ``node`` is ignored; an unknown property or an unusable
    value is unset and the entry's other properties are kept; a value that is no mapping
    is read as empty.
    """
    if not isinstance(styles, Mapping):
        return {}, [StyleFinding("styles_type", value=styles)]
    looks: dict[str, NodeLook] = {}
    findings: list[StyleFinding] = []
    for name, entry in styles.items():
        if not isinstance(name, str) or not _CLASS_NAME.fullmatch(name):
            findings.append(StyleFinding("class_name", str(name)))
            continue
        looks[name] = _read_entry(name, entry, findings)
    return looks, findings


def validate_styles(styles: object) -> None:
    """Report every problem of a ``needs_styles`` value, each one ``needs.config``
    warning with no location.

    Called once per build, at ``config-inited``; two problems of the same text (an entry
    under the number ``3`` and one under the string ``"3"``) are two warnings.
    """
    for finding in read_stylesheet(styles)[1]:
        log_warning(LOGGER, finding.message, "config", None)


def class_list(style: object) -> list[str]:
    """The classes a ``style`` value names: split on ``,``, each token trimmed of
    :data:`BLANKS`, an empty token dropped, a token that is no class name ignored, a
    repeated class kept where it first stands."""
    if not isinstance(style, str):
        return []
    classes: list[str] = []
    for token in style.split(","):
        token = _trim(token)
        if _CLASS_NAME.fullmatch(token) and token not in classes:
            classes.append(token)
    return classes


def resolve_node_look(style: object, styles: object) -> NodeLook:
    """The look of a node whose need carries *style*, from the stylesheet *styles*.

    Property by property, the last class of the need's :func:`class_list` that sets the
    property wins. A class with no entry contributes nothing; a built-in style name has
    no look unless the stylesheet has an entry of that name. What the stylesheet cannot
    use is unset here, silently: :func:`validate_styles` reported it at load.
    """
    if not isinstance(styles, Mapping) or not styles:
        return NodeLook()
    props: dict[str, str] = {}
    for name in class_list(style):
        if name not in styles:
            continue
        look = _read_entry(name, styles[name], None)
        for prop in NODE_PROPERTIES:
            if (value := getattr(look, prop)) is not None:
                props[prop] = value
    return NodeLook(**props)
