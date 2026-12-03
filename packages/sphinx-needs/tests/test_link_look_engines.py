"""A link type's look, drawn by the real engines.

Every row is one link type whose edge is drawn, through a real build, by the committed
PlantUML jar and by ``dot``; each SVG is read back and the edge's drawing is LOOKED AT:
its line (the dash pattern and width of its path), its colour (the path's stroke, and
the stroke and fill of each head, which must agree with it) and its heads (a filled
arrowhead, a hollow diamond or a hollow circle, at each end). The rows of
:data:`PART_ROWS` draw an edge to a need part too, and every build is made with parts as
nodes of their own and with ``:show_parts:``. The text each engine is given is pinned by
``test_needflow_link_look.py``; this module pins that the text draws what the
documentation says, and that a key changes its own property and nothing else an engine
drew, the width of its stroke included (:data:`CONTROL_PAIRS`). The older keys' heads
are drawn too, as ``style_start`` / ``style_end`` are read as an ``arrow`` (``-o`` is a
hollow DIAMOND on the jar, ``-0`` a hollow circle).

The arrows the jar is given by hand (:data:`JAR_FORMS`) pin the facts the reading and
the lowering stand on: a ``.`` of the arrow is drawn in the dash pattern of
``[dashed]``; of two line words or two colours in the brackets, the last is drawn; a line
word in the brackets wins over a ``.``, and nothing in them makes a dotted arrow solid;
a line word after ``thickness=N`` draws the line at the width of 1; and the spellings the
jar refuses, losing the whole diagram: ``solid``, a blank or an empty piece inside the
brackets, and brackets written right after the source name.

It needs both tools, ``java`` with the committed jar and graphviz's ``dot``, and asserts
rather than skips without them.
"""

from __future__ import annotations

import math
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.directives.needflow import _graphviz
from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs_testkit import build_warnings

#: A dotted pair of ends, ``<..>``: on the jar a dashed line with a head at each end.
DOTS = {"style_start": "<.", "style_end": ".>"}

#: Each row: the link type's keys, then what the jar and dot draw on its edge to a need,
#: each as ``(line, arrow, colour)``, a colour ``None`` being the engine's own.
ROWS: dict[str, tuple[dict[str, Any], tuple[Any, ...], tuple[Any, ...]]] = {
    "line_solid": (
        {"line": "solid"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "line_dashed": (
        {"line": "dashed"},
        ("dashed", "normal", None),
        ("dashed", "normal", None),
    ),
    "line_dotted": (
        {"line": "dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    "line_thick": (
        {"line": "thick"},
        ("thick", "normal", None),
        ("thick", "normal", None),
    ),
    "arrow_normal": (
        {"arrow": "normal"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "arrow_none": ({"arrow": "none"}, ("solid", "none", None), ("solid", "none", None)),
    "arrow_both": ({"arrow": "both"}, ("solid", "both", None), ("solid", "both", None)),
    "arrow_circle": (
        {"arrow": "circle"},
        ("solid", "circle", None),
        ("solid", "circle", None),
    ),
    "arrow_diamond": (
        {"arrow": "diamond"},
        ("solid", "diamond", None),
        ("solid", "diamond", None),
    ),
    "color_six": (
        {"color": "#00AA00"},
        ("solid", "normal", "00AA00"),
        ("solid", "normal", "00AA00"),
    ),
    "color_three": (
        {"color": "#0A0"},
        ("solid", "normal", "00AA00"),
        ("solid", "normal", "00AA00"),
    ),
    "color_both": (
        {"color": "#0000FF", "arrow": "both"},
        ("solid", "both", "0000FF"),
        ("solid", "both", "0000FF"),
    ),
    "color_diamond": (
        {"color": "#0000FF", "arrow": "diamond"},
        ("solid", "diamond", "0000FF"),
        ("solid", "diamond", "0000FF"),
    ),
    "all3": (
        {"line": "dashed", "arrow": "circle", "color": "#AA0000"},
        ("dashed", "circle", "AA0000"),
        ("dashed", "circle", "AA0000"),
    ),
    "both_line": (
        {"line": "dotted", "arrow": "both"},
        ("dotted", "both", None),
        ("dotted", "both", None),
    ),
    "both_lc": (
        {"line": "thick", "arrow": "both", "color": "#0000FF"},
        ("thick", "both", "0000FF"),
        ("thick", "both", "0000FF"),
    ),
    # --- the heads of style_start / style_end, as they are read as an arrow
    "f3_default": ({}, ("solid", "normal", None), ("solid", "normal", None)),
    "f3_none": ({"style_end": "-"}, ("solid", "none", None), ("solid", "none", None)),
    "f3_diamond": (
        {"style_end": "-o"},
        ("solid", "diamond", None),
        ("solid", "diamond", None),
    ),
    # dot: today's translation has no `-0`, so dot draws its own head (and says so)
    "f3_circle": (
        {"style_end": "-0"},
        ("solid", "circle", None),
        ("solid", "normal", None),
    ),
    # the jar draws a `.` of the arrow in the dash pattern of `[dashed]`, which the
    # reading calls dashed; dot: today's translation reads the heads of `<..>`, not its
    # dots
    "f3_both_dotted": (
        {"style_start": "<.", "style_end": ".>"},
        ("dashed", "both", None),
        ("solid", "both", None),
    ),
    "f3_down": (
        {"style_start": "<-", "style_end": "down-->"},
        ("solid", "both", None),
        ("solid", "both", None),
    ),
    "f3_start_lt": (
        {"style_start": "<"},
        ("solid", "both", None),
        ("solid", "both", None),
    ),
    # --- of two line words or two colours of `style`, both engines draw the last
    "last_dashed_dotted": (
        {"style": "dashed,dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    "last_dotted_dashed": (
        {"style": "dotted,dashed"},
        ("dashed", "normal", None),
        ("dashed", "normal", None),
    ),
    "last_dotted_bold": (
        {"style": "dotted,bold"},
        ("thick", "normal", None),
        ("thick", "normal", None),
    ),
    "last_bold_dotted": (
        {"style": "bold,dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    "last_colours": (
        {"style": "#AA0000,#00AA00"},
        ("solid", "normal", "00AA00"),
        ("solid", "normal", "00AA00"),
    ),
    "last_colours_turned": (
        {"style": "#00AA00,#AA0000"},
        ("solid", "normal", "AA0000"),
        ("solid", "normal", "AA0000"),
    ),
    # --- the repaired spelling: `solid` is not written for the jar, and where it is
    # the last line word no line word is (dot draws the last of them)
    "solid": ({"style": "solid"}, ("solid", "normal", None), ("solid", "normal", None)),
    "solid_colour": (
        {"style": "solid,#777777"},
        ("solid", "normal", "777777"),
        ("solid", "normal", "777777"),
    ),
    "solid_upper": (
        {"style": "SOLID"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "solid_blanks": (
        {"style": " solid "},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "solid_last": (
        {"style": "dashed,solid"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "solid_first": (
        {"style": "solid,dashed"},
        ("dashed", "normal", None),
        ("dashed", "normal", None),
    ),
    "solid_last_bold": (
        {"style": "bold,solid"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    # --- a key over a dotted pair of ends, each beside its control (CONTROL_PAIRS)
    "dots": (DOTS, ("dashed", "both", None), ("solid", "both", None)),
    "dots_arrow": (
        {**DOTS, "arrow": "diamond"},
        ("dashed", "diamond", None),
        ("solid", "diamond", None),
    ),
    "dots_bold": (
        {**DOTS, "style": "bold"},
        ("thick", "both", None),
        ("thick", "both", None),
    ),
    "dots_bold_arrow": (
        {**DOTS, "style": "bold", "arrow": "diamond"},
        ("thick", "diamond", None),
        ("thick", "diamond", None),
    ),
    "dots_red": (
        {**DOTS, "style": "dashed,#AA0000"},
        ("dashed", "both", "AA0000"),
        ("dashed", "both", "AA0000"),
    ),
    "dots_red_arrow": (
        {**DOTS, "style": "dashed,#AA0000", "arrow": "diamond"},
        ("dashed", "diamond", "AA0000"),
        ("dashed", "diamond", "AA0000"),
    ),
    "dots_part_empty": (
        {**DOTS, "style_part": ""},
        ("dashed", "both", None),
        ("solid", "both", None),
    ),
    "dots_part_empty_arrow": (
        {**DOTS, "style_part": "", "arrow": "diamond"},
        ("dashed", "diamond", None),
        ("solid", "diamond", None),
    ),
    "dots_part_red": (
        {**DOTS, "style_part": "#AA0000"},
        ("dashed", "both", None),
        ("solid", "both", None),
    ),
    "dots_part_red_arrow": (
        {**DOTS, "style_part": "#AA0000", "arrow": "diamond"},
        ("dashed", "diamond", None),
        ("solid", "diamond", None),
    ),
    "dots_part_solid": (
        {**DOTS, "style_part": "solid"},
        ("dashed", "both", None),
        ("solid", "both", None),
    ),
    "dots_part_solid_arrow": (
        {**DOTS, "style_part": "solid", "arrow": "diamond"},
        ("dashed", "diamond", None),
        ("solid", "diamond", None),
    ),
    "dots_line_solid": (
        {**DOTS, "line": "solid"},
        ("solid", "both", None),
        ("solid", "both", None),
    ),
    "dots_part_empty_line_solid": (
        {**DOTS, "style_part": "", "line": "solid"},
        ("solid", "both", None),
        ("solid", "both", None),
    ),
    "dots_line_dashed": (
        {**DOTS, "line": "dashed"},
        ("dashed", "both", None),
        ("dashed", "both", None),
    ),
    "dots_line_dotted": (
        {**DOTS, "line": "dotted"},
        ("dotted", "both", None),
        ("dotted", "both", None),
    ),
    "dots_line_thick": (
        {**DOTS, "line": "thick"},
        ("thick", "both", None),
        ("thick", "both", None),
    ),
    "dots_line_arrow": (
        {**DOTS, "line": "dotted", "arrow": "diamond"},
        ("dotted", "diamond", None),
        ("dotted", "diamond", None),
    ),
    # a `solid` style over the dots: the dots are written `-` for the jar
    "dots_style_solid": (
        {**DOTS, "style": "solid"},
        ("solid", "both", None),
        ("solid", "both", None),
    ),
    # every dot of the ends, not the first of each, is written `-` for a solid line
    "solid_two_dots": (
        {"style": "solid", "style_end": "..>"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    # a `.` in `style_start` alone is read as the pair's line too
    "dot_start": (
        {"style_start": ".", "style_part": ""},
        ("dashed", "normal", None),
        ("solid", "normal", None),
    ),
    "dot_start_arrow": (
        {"style_start": ".", "style_part": "", "arrow": "diamond"},
        ("dashed", "diamond", None),
        ("solid", "diamond", None),
    ),
    # a `solid` that is not the last line word is dropped in any case
    "solid_upper_first": (
        {"style": "SOLID,dashed", "style_part": "SOLID,dashed"},
        ("dashed", "normal", None),
        ("dashed", "normal", None),
    ),
    # --- a `style_start` that is empty: brackets are never written right after the
    # source name (the jar refuses them, and loses the whole diagram), so the first
    # character of `style_end` is written before them
    "one": (
        {"style_start": "", "style_part": ""},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "one_line": (
        {"style_start": "", "style_part": "", "line": "dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    "one_color": (
        {"style_start": "", "style_part": "", "color": "#0000FF"},
        ("solid", "normal", "0000FF"),
        ("solid", "normal", "0000FF"),
    ),
    "one_solid": (
        {"style_start": "", "style_part": "solid"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "one_solid_line": (
        {"style_start": "", "style_part": "solid", "line": "dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    "one_solid_color": (
        {"style_start": "", "style_part": "solid", "color": "#0000FF"},
        ("solid", "normal", "0000FF"),
        ("solid", "normal", "0000FF"),
    ),
    "one_dsolid": (
        {"style_start": "", "style_part": "dashed,solid"},
        ("solid", "normal", None),
        ("solid", "normal", None),
    ),
    "one_dsolid_line": (
        {"style_start": "", "style_part": "dashed,solid", "line": "dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    "one_dsolid_color": (
        {"style_start": "", "style_part": "dashed,solid", "color": "#0000FF"},
        ("solid", "normal", "0000FF"),
        ("solid", "normal", "0000FF"),
    ),
    "one_dot": (
        {"style_start": "", "style_end": ".>", "style_part": ""},
        ("dashed", "normal", None),
        ("solid", "normal", None),
    ),
    "one_dot_line": (
        {"style_start": "", "style_end": ".>", "style_part": "", "line": "dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    # the older keys alone, lost before on the jar
    "one_style": (
        {"style_start": "", "style": "dotted"},
        ("dotted", "normal", None),
        ("dotted", "normal", None),
    ),
    # --- `arrow` over a dotted pair beside a stroke width: the kept `dashed` goes
    # first in the brackets, as the jar resets a width a later line word follows
    "thick3": (
        {**DOTS, "style": "thickness=3"},
        ("dashed width 3", "both", None),
        ("solid", "both", None),
    ),
    "thick3_arrow": (
        {**DOTS, "style": "thickness=3", "arrow": "diamond"},
        ("dashed width 3", "diamond", None),
        ("solid", "diamond", None),
    ),
    "part_thick3": (
        {**DOTS, "style_part": "thickness=3"},
        ("dashed", "both", None),
        ("solid", "both", None),
    ),
    "part_thick3_arrow": (
        {**DOTS, "style_part": "thickness=3", "arrow": "diamond"},
        ("dashed", "diamond", None),
        ("solid", "diamond", None),
    ),
}

#: The rows that draw an edge to a need part too, and what the jar and dot draw on it.
#: A part edge takes the link type's arrow, and keeps the line and colour ``style_part``
#: (``dotted`` by default) and the ends drew.
PART_ROWS: dict[str, tuple[tuple[Any, ...], tuple[Any, ...]]] = {
    "all3": (("dotted", "circle", None), ("dotted", "circle", None)),
    "dots": (("dotted", "both", None), ("dotted", "both", None)),
    "dots_arrow": (("dotted", "diamond", None), ("dotted", "diamond", None)),
    "dots_bold": (("dotted", "both", None), ("dotted", "both", None)),
    "dots_bold_arrow": (("dotted", "diamond", None), ("dotted", "diamond", None)),
    "dots_red": (("dotted", "both", None), ("dotted", "both", None)),
    "dots_red_arrow": (("dotted", "diamond", None), ("dotted", "diamond", None)),
    "dots_part_empty": (("dashed", "both", None), ("solid", "both", None)),
    "dots_part_empty_arrow": (("dashed", "diamond", None), ("solid", "diamond", None)),
    "dots_part_red": (("dashed", "both", "AA0000"), ("solid", "both", "AA0000")),
    "dots_part_red_arrow": (
        ("dashed", "diamond", "AA0000"),
        ("solid", "diamond", "AA0000"),
    ),
    "dots_part_solid": (("solid", "both", None), ("solid", "both", None)),
    "dots_part_solid_arrow": (("solid", "diamond", None), ("solid", "diamond", None)),
    "dots_line_solid": (("dotted", "both", None), ("dotted", "both", None)),
    "dots_part_empty_line_solid": (("dashed", "both", None), ("solid", "both", None)),
    "dots_line_dashed": (("dotted", "both", None), ("dotted", "both", None)),
    "dots_line_dotted": (("dotted", "both", None), ("dotted", "both", None)),
    "dots_line_thick": (("dotted", "both", None), ("dotted", "both", None)),
    "dots_line_arrow": (("dotted", "diamond", None), ("dotted", "diamond", None)),
    "dots_style_solid": (("dotted", "both", None), ("dotted", "both", None)),
    "dot_start": (("dashed", "normal", None), ("solid", "normal", None)),
    "dot_start_arrow": (("dashed", "diamond", None), ("solid", "diamond", None)),
    "solid_upper_first": (("dashed", "normal", None), ("dashed", "normal", None)),
    "one": (("solid", "normal", None), ("solid", "normal", None)),
    "one_line": (("solid", "normal", None), ("solid", "normal", None)),
    "one_color": (("solid", "normal", None), ("solid", "normal", None)),
    "one_solid": (("solid", "normal", None), ("solid", "normal", None)),
    "one_solid_line": (("solid", "normal", None), ("solid", "normal", None)),
    "one_solid_color": (("solid", "normal", None), ("solid", "normal", None)),
    "one_dsolid": (("solid", "normal", None), ("solid", "normal", None)),
    "one_dsolid_line": (("solid", "normal", None), ("solid", "normal", None)),
    "one_dsolid_color": (("solid", "normal", None), ("solid", "normal", None)),
    "one_dot": (("dashed", "normal", None), ("solid", "normal", None)),
    "one_dot_line": (("dashed", "normal", None), ("solid", "normal", None)),
    "one_style": (("dotted", "normal", None), ("dotted", "normal", None)),
    "thick3": (("dotted", "both", None), ("dotted", "both", None)),
    "thick3_arrow": (("dotted", "diamond", None), ("dotted", "diamond", None)),
    "part_thick3": (("dashed width 3", "both", None), ("solid", "both", None)),
    "part_thick3_arrow": (
        ("dashed width 3", "diamond", None),
        ("solid", "diamond", None),
    ),
}

#: Each row that sets a key, the row that differs from it only by that key, and the key:
#: whatever the key does not name is drawn the same on both (on an edge to a need part,
#: ``line`` and ``color`` name nothing).
CONTROL_PAIRS: list[tuple[str, str, frozenset[str]]] = [
    ("dots_arrow", "dots", frozenset({"arrow"})),
    ("dots_bold_arrow", "dots_bold", frozenset({"arrow"})),
    ("dots_red_arrow", "dots_red", frozenset({"arrow"})),
    ("dots_part_empty_arrow", "dots_part_empty", frozenset({"arrow"})),
    ("dots_part_red_arrow", "dots_part_red", frozenset({"arrow"})),
    ("dots_part_solid_arrow", "dots_part_solid", frozenset({"arrow"})),
    ("dots_line_solid", "dots", frozenset({"line"})),
    ("dots_part_empty_line_solid", "dots_part_empty", frozenset({"line"})),
    ("dots_line_dashed", "dots", frozenset({"line"})),
    ("dots_line_dotted", "dots", frozenset({"line"})),
    ("dots_line_thick", "dots", frozenset({"line"})),
    ("dots_line_arrow", "dots", frozenset({"line", "arrow"})),
    ("dot_start_arrow", "dot_start", frozenset({"arrow"})),
    ("one_line", "one", frozenset({"line"})),
    ("one_color", "one", frozenset({"color"})),
    ("one_solid_line", "one_solid", frozenset({"line"})),
    ("one_solid_color", "one_solid", frozenset({"color"})),
    ("one_dsolid_line", "one_dsolid", frozenset({"line"})),
    ("one_dsolid_color", "one_dsolid", frozenset({"color"})),
    ("one_dot_line", "one_dot", frozenset({"line"})),
    ("thick3_arrow", "thick3", frozenset({"arrow"})),
    ("part_thick3_arrow", "part_thick3", frozenset({"arrow"})),
]

#: The warnings the rows make, dot's translation lacking ``-0`` and a ``.`` start or end,
#: reading a line word in its own case, and no ``thickness=N`` (as before).
GRAPHVIZ_WARNINGS = [
    "WARNING: Unknown link start/end style '-0' for graphviz engine [needs.needflow]",
    "WARNING: Unknown link style 'SOLID' for graphviz engine [needs.needflow]",
    "WARNING: Unknown link start/end style '.>' for graphviz engine [needs.needflow]",
    "WARNING: Unknown link style 'thickness=3' for graphviz engine [needs.needflow]",
]

#: The two ways a needflow draws a part: as a node of its own, and inside its need.
SHOW_PARTS = {"parts-in-the-flow": "", "show-parts": "   :show_parts:\n"}


def _conf() -> str:
    links = {name: keys for name, (keys, _, _) in ROWS.items()}
    return (
        'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
        f"needs_links = {links!r}\n"
        'needs_id_regex = ".*"\n'
        "needs_views_include_parts = True\n"
        'needs_diagram_template = "{{id}}"\n'
        'plantuml_output_format = "svg"\n'
        'graphviz_output_format = "svg"\n'
    )


def _index(engine: str, options: str) -> str:
    lines = ["Engine", "======", ""]
    for name in ROWS:
        lines += [
            f".. req:: S_{name}",
            f"   :id: S_{name}",
            f"   :{name}: T_{name}",
            "",
        ]
        if name in PART_ROWS:
            lines += [
                f".. req:: P_{name}",
                f"   :id: P_{name}",
                f"   :{name}: T_{name}.p",
                "",
            ]
        lines += [f".. req:: T_{name}", f"   :id: T_{name}", ""]
        if name in PART_ROWS:
            lines += ["   :np:`(p) a part`", ""]
    lines += [".. needflow::", f"   :engine: {engine}", options]
    return "\n".join(lines)


def _project(engine: str, options: str) -> dict[str, Any]:
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), _conf()),
            (Path("index.rst"), _index(engine, options)),
        ],
        "plantuml": engine == "plantuml",
    }


def _norm(colour: str) -> str:
    colour = colour.lstrip("#").upper()
    return "".join(c * 2 for c in colour) if len(colour) == 3 else colour


def _points(text: str) -> list[tuple[float, float]]:
    numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
    return list(zip(numbers[::2], numbers[1::2], strict=True))


def _hollow(fill: str | None) -> bool:
    return fill is None or fill.lower() in ("none", "#fff", "#ffffff", "white")


def _head(element: str, fill: str | None) -> str:
    """What one head element of an edge draws: ``normal`` (a filled arrowhead),
    ``diamond`` (a hollow rhombus) or ``circle`` (a hollow circle)."""
    hollow = _hollow(fill)
    if re.match(r"<(?:\w+:)?ellipse\b", element):
        return "circle" if hollow else "filled circle"
    points = re.search(r'\bpoints="([^"]*)"', element)
    assert points is not None, element
    distinct = list(dict.fromkeys(_points(points[1])))
    if hollow and len(distinct) == 4:
        # a rhombus: the far corner lies beyond the two side corners' midpoint
        tip, side1, back, side2 = distinct
        mid = ((side1[0] + side2[0]) / 2, (side1[1] + side2[1]) / 2)
        if math.dist(tip, back) > 1.5 * math.dist(tip, mid):
            return "diamond"
    return "normal" if not hollow else f"hollow {len(distinct)}"


def _arrow(heads: list[str]) -> str:
    if not heads:
        return "none"
    if heads == ["normal", "normal"]:
        return "both"
    if len(heads) == 1:
        return heads[0]
    return "+".join(heads)


def _colour(line: str, heads: list[tuple[str, str | None]], own: bool) -> Any:
    """The colour of an edge: its line's, which every head's stroke, and a filled head's
    fill, must be drawn in too; ``None`` for the engine's own (*own*)."""
    seen = {_norm(stroke) for stroke, _ in heads} | {
        _norm(fill) for _, fill in heads if not _hollow(fill)
    }
    if seen - {_norm(line)}:
        return f"line {_norm(line)}, heads {sorted(seen)}"
    return None if own else _norm(line)


def _look_plantuml(group: str) -> tuple[Any, ...]:
    path = re.search(r"<path [^>]*style=\"([^\"]*)\"", group)
    assert path is not None, group
    style = dict(
        item.split(":", 1) for item in path[1].strip(";").split(";") if ":" in item
    )
    dash = style.get("stroke-dasharray")
    width = style.get("stroke-width", "1")
    line = (
        {"7,7": "dashed", "1,3": "dotted"}.get(dash, dash)
        if dash
        else ("thick" if width == "2" else "solid")
    )
    if width != ("2" if line == "thick" else "1"):
        # a stroke of another width (`thickness=3`): the line, and its width
        line = f"{line} width {width}"
    heads = []
    paints = []
    for match in re.finditer(r"<(?:polygon|ellipse) [^>]*/>", group):
        fill = re.search(r'\bfill="([^"]*)"', match[0])
        stroke = re.search(r"stroke:([^;\"]*)", match[0])
        assert stroke is not None, match[0]
        heads.append(_head(match[0], fill and fill[1]))
        paints.append((stroke[1], fill and fill[1]))
    stroke = style["stroke"]
    return (line, _arrow(heads), _colour(stroke, paints, _norm(stroke) == "181818"))


def _look_graphviz(group: str) -> tuple[Any, ...]:
    path = re.search(r"<(?:\w+:)?path ([^>]*)/>", group)
    assert path is not None, group
    attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', path[1]))
    dash = attrs.get("stroke-dasharray")
    line = (
        {"5,2": "dashed", "1,5": "dotted"}.get(dash, dash)
        if dash
        else ("thick" if attrs.get("stroke-width") == "2" else "solid")
    )
    heads = []
    paints = []
    for match in re.finditer(r"<(?:\w+:)?(?:polygon|ellipse) [^>]*/>", group):
        fill = re.search(r'\bfill="([^"]*)"', match[0])
        stroke = re.search(r'\bstroke="([^"]*)"', match[0])
        heads.append(_head(match[0], fill and fill[1]))
        paints.append(
            (_named(stroke[1] if stroke else "black"), fill and _named(fill[1]))
        )
    stroke = attrs.get("stroke", "black")
    return (line, _arrow(heads), _colour(_named(stroke), paints, stroke == "black"))


def _named(colour: str) -> str:
    """dot's own colour, which it writes by name."""
    return "#000000" if colour == "black" else colour


def _svg(app: SphinxTestApp, prefix: str) -> str:
    [path] = Path(app.outdir, "_images").glob(f"{prefix}*.svg")
    return path.read_text(encoding="utf-8")


def _plantuml_edges(svg: str) -> dict[str, str]:
    """Each link's drawing in a PlantUML SVG, by its source entity.

    The jar writes ``<!--link S to T-->`` for most links, but ``<!--reverse link ...-->``
    for one whose head is at its source or that points up or left (``S <- T``,
    ``S -left-> T``), and ``<!--link T to S-->`` for one with a head at each end that
    points up (``S <-up-> T``), naming the two ends in either order: every link is found
    under each of its two names, so that a source finds it whatever the jar wrote.

    So each name looked up must be an end of one link only in the SVG: a name at the end
    of two links is given the first one's drawing (the callers draw one link per diagram,
    or name every source once)."""
    edges: dict[str, str] = {}
    for match in re.finditer(r"<!--(?:reverse )?link (\S+) to (\S+)-->", svg):
        drawing = svg[match.end() :].split("<!--", 1)[0]
        edges.setdefault(match[1], drawing)
        edges.setdefault(match[2], drawing)
    return edges


def _graphviz_edges(svg: str) -> dict[str, str]:
    """Each edge's drawing in a dot SVG, by its source node."""
    return {
        match["source"]: match["body"]
        for match in re.finditer(
            r'<(?:\w+:)?g id="edge\d+" class="edge">\s*<(?:\w+:)?title>'
            r"(?P<source>[^<&]*?)(?:-|&#45;)&gt;[^<]*</(?:\w+:)?title>(?P<body>.*?)</(?:\w+:)?g>",
            svg,
            re.S,
        )
    }


def _drawn(edges: dict[str, str], look: Any) -> dict[str, Any]:
    """Each row's drawing, by ``S_<row>`` (the edge to a need) and ``P_<row>`` (to a
    part)."""
    drawn = {}
    for name in ROWS:
        for end in ("S", "P") if name in PART_ROWS else ("S",):
            key = f"{end}_{name}"
            drawn[key] = look(edges[key]) if key in edges else None
    return drawn


def _expected(engine: int) -> dict[str, Any]:
    expected = {}
    for name, (_, *need) in ROWS.items():
        expected[f"S_{name}"] = need[engine]
        if name in PART_ROWS:
            expected[f"P_{name}"] = PART_ROWS[name][engine]
    return expected


def _differing(drawn: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    """Each edge drawn otherwise than expected: what was drawn, and what was expected."""
    assert set(drawn) == set(expected)
    return {
        key: (drawn[key], expected[key])
        for key in expected
        if drawn[key] != expected[key]
    }


def _broken_pairs(drawn: dict[str, Any]) -> list[str]:
    """Each control pair whose drawings differ in a property the key does not name."""
    broken = []
    for row, control, keys in CONTROL_PAIRS:
        for end in ("S", "P"):
            if f"{end}_{row}" not in drawn:
                continue
            named = keys if end == "S" else keys & {"arrow"}
            for index, prop in enumerate(("line", "arrow", "color")):
                one, other = drawn[f"{end}_{row}"], drawn[f"{end}_{control}"]
                if prop not in named and (one[index] != other[index]):
                    broken.append(f"{end}_{row} vs {end}_{control}: {prop}")
    return broken


@pytest.mark.parametrize(
    "test_app",
    [pytest.param(_project("plantuml", o), id=i) for i, o in SHOW_PARTS.items()],
    indirect=True,
)
def test_the_jar_draws_every_row(test_app: SphinxTestApp) -> None:
    test_app.build()
    assert build_warnings(test_app) == []
    drawn = _drawn(_plantuml_edges(_svg(test_app, "plantuml")), _look_plantuml)
    # each edge as expected, and (asserted beside it, as it is what a key may change)
    # every control pair drawn the same in what its key does not name
    differing = _differing(drawn, _expected(0))
    broken = _broken_pairs(drawn)
    assert (differing, broken) == ({}, []), "\n".join(
        [f"{k}: {v}" for k, v in differing.items()] + broken
    )


#: The first graphviz whose ``dot`` reads a three-digit colour such as ``#0A0`` (the
#: ``color_three`` row; graphviz #2377, 9.0.0): an older one warns ``#0A0 is not a known
#: color`` and draws it black.
DOT_THREE_DIGIT_COLOURS = (9, 0, 0)


def _dot_version(said: str | None = None) -> tuple[int, ...]:
    """The version of the ``dot`` on ``PATH``, from what ``dot -V`` says (or ``said``)."""
    if said is None:
        said = subprocess.run(
            ["dot", "-V"], capture_output=True, text=True, check=True
        ).stderr
    match = re.search(r"version (\d+)\.(\d+)\.(\d+)", said)
    assert match, f"cannot read dot's version from {said!r}"
    return tuple(int(part) for part in match.groups())


@pytest.mark.parametrize(
    ("said", "version", "enough"),
    [
        ("dot - graphviz version 2.43.0 (0)\n", (2, 43, 0), False),
        ("dot - graphviz version 8.1.0 (20230707.0739)\n", (8, 1, 0), False),
        ("dot - graphviz version 9.0.0 (20230911.1827)\n", (9, 0, 0), True),
        ("dot - graphviz version 14.1.2 (20251231.1)\n", (14, 1, 2), True),
    ],
)
def test_the_dot_guard_reads_the_version(
    said: str, version: tuple[int, ...], enough: bool
) -> None:
    """The guard of :func:`test_dot_draws_every_row` reads ``dot -V`` as graphviz
    writes it, and compares by number (``14`` is above ``9``)."""
    assert _dot_version(said) == version
    assert (_dot_version(said) >= DOT_THREE_DIGIT_COLOURS) is enough


def _require_dot_three_digit_colours() -> None:
    """Fail -- not skip -- on a ``dot`` too old for the rows, before anything is built,
    so that such a machine fails on this sentence and on nothing else."""
    version = _dot_version()
    assert version >= DOT_THREE_DIGIT_COLOURS, (
        "this test needs graphviz 9.0.0 or newer, the first dot to read a three-digit "
        f"colour such as #0A0; this dot is {'.'.join(map(str, version))}"
    )


@pytest.mark.parametrize(
    ("version", "fails"), [((2, 43, 0), True), ((8, 1, 0), True), ((9, 0, 0), False)]
)
def test_the_dot_guard_fails_rather_than_skips(
    monkeypatch: pytest.MonkeyPatch, version: tuple[int, ...], fails: bool
) -> None:
    """On a ``dot`` older than graphviz 9.0.0 the guard FAILS, with the sentence that
    names the version needed: a skip would read as green on such a machine."""
    monkeypatch.setattr(
        sys.modules[__name__], "_dot_version", lambda said=None: version
    )
    if not fails:
        _require_dot_three_digit_colours()
        return
    # BaseException: a skip (pytest's Skipped) is no AssertionError, and is caught here
    with pytest.raises(BaseException) as raised:
        _require_dot_three_digit_colours()
    assert raised.type is AssertionError
    assert str(raised.value).startswith(
        "this test needs graphviz 9.0.0 or newer, the first dot to read a three-digit "
        f"colour such as #0A0; this dot is {'.'.join(map(str, version))}"
    )


@pytest.mark.parametrize(
    "test_app",
    [pytest.param(_project("graphviz", o), id=i) for i, o in SHOW_PARTS.items()],
    indirect=True,
)
def test_dot_draws_every_row(test_app: SphinxTestApp) -> None:
    _require_dot_three_digit_colours()
    sources: list[str] = []

    def collect(_app: Any, doctree: nodes.document, _docname: str) -> None:
        sources.extend(n["resolved_content"] for n in doctree.findall(NeedflowGraphiz))

    test_app.connect("doctree-resolved", collect, priority=900)
    # the translation of the older keys is cached, and warns once, per process: a
    # second build in this worker would otherwise make none of its warnings
    _graphviz._style_params.cache_clear()
    _graphviz._arrow_params.cache_clear()
    test_app.build()
    assert build_warnings(test_app) == GRAPHVIZ_WARNINGS
    # Sphinx reads no stderr of a dot run that succeeds
    [source] = sources
    said = subprocess.run(
        ["dot", "-Tsvg"], input=source, capture_output=True, text=True, check=True
    ).stderr
    assert said == ""
    drawn = _drawn(_graphviz_edges(_svg(test_app, "needflow")), _look_graphviz)
    # each edge as expected, and (asserted beside it, as it is what a key may change)
    # every control pair drawn the same in what its key does not name
    differing = _differing(drawn, _expected(1))
    broken = _broken_pairs(drawn)
    assert (differing, broken) == ({}, []), "\n".join(
        [f"{k}: {v}" for k, v in differing.items()] + broken
    )


def test_a_head_in_another_colour_than_its_line_is_seen() -> None:
    """The reading of a drawing tells a head that is not in its line's colour (a
    positive control of :func:`_colour`, on each engine's SVG)."""
    jar = (
        '<path d="M0,0 L9,9" style="stroke:#0A0;stroke-width:1;" fill="none"/>'
        '<polygon points="1,1,2,2,3,1,1,1" fill="#181818" '
        'style="stroke:#181818;stroke-width:1;"/>'
    )
    assert _look_plantuml(jar)[2] == "line 00AA00, heads ['181818']"
    dot = (
        '<path fill="none" stroke="#00aa00" d="M0,0C1,1 2,2 3,3" />'
        '<polygon fill="black" stroke="black" points="1,1 2,2 3,1 1,1" />'
    )
    assert _look_graphviz(dot)[2] == "line 00AA00, heads ['000000']"


def test_the_control_pairs_differ_by_their_key_alone() -> None:
    """Each pair of :data:`CONTROL_PAIRS` writes the same keys but the one it names."""
    for row, control, keys in CONTROL_PAIRS:
        one, other = ROWS[row][0], ROWS[control][0]
        assert {k: v for k, v in one.items() if k not in keys} == other, row
        assert keys <= set(one), row


# --- what the jar draws for an arrow written by hand ---------------------------------

#: Each arrow the jar is given, and what it draws, as ``(line, arrow, colour)``; ``None``
#: where the jar refuses the arrow, losing the whole diagram.
JAR_FORMS: dict[str, tuple[Any, ...] | None] = {
    # a `.` of the arrow is drawn in the dash pattern of `[dashed]`, not `[dotted]`
    "-->": ("solid", "normal", None),
    "-[dashed]->": ("dashed", "normal", None),
    "-[dotted]->": ("dotted", "normal", None),
    ".>": ("dashed", "normal", None),
    "..>": ("dashed", "normal", None),
    "<..>": ("dashed", "both", None),
    "-.>": ("dashed", "normal", None),
    ".->": ("dashed", "normal", None),
    "-.": ("dashed", "none", None),
    # of two line words or two colours in the brackets, the last is drawn
    "-[dashed,dotted]->": ("dotted", "normal", None),
    "-[dotted,dashed]->": ("dashed", "normal", None),
    "-[dotted,bold]->": ("thick", "normal", None),
    "-[bold,dotted]->": ("dotted", "normal", None),
    "-[#AA0000,#00AA00]->": ("solid", "normal", "00AA00"),
    "-[#00AA00,#AA0000]->": ("solid", "normal", "AA0000"),
    # a line word in the brackets wins over a `.`; nothing there makes it solid
    ".[dotted].>": ("dotted", "normal", None),
    ".[bold].>": ("thick", "normal", None),
    ".[dashed].>": ("dashed", "normal", None),
    ".[plain].>": ("dashed", "normal", None),
    "<.[dotted].>": ("dotted", "both", None),
    "<.[bold].>": ("thick", "both", None),
    # `solid`, in any case, with blanks and in any place, loses the diagram
    "-[solid]->": None,
    "-[SOLID]->": None,
    "-[ solid ]->": None,
    "-[solid,#777777]->": None,
    "-[Solid,#777777]->": None,
    "-[dashed,solid]->": None,
    "-[solid,dashed]->": None,
    "-[bold,solid]->": None,
    "-[#777777]->": ("solid", "normal", "777777"),
    # so does a blank or an empty piece inside the brackets
    "-[dotted, #AA0000]->": None,
    "-[dotted, #AA0000]-": None,
    "-[dashed,]->": None,
    "-[dotted,#AA0000]->": ("dotted", "normal", "AA0000"),
    # brackets right after the source name lose the diagram (an empty `style_start`);
    # with the first character of the end before them, each is drawn
    "[dotted]->": None,
    "-[dotted]>": ("dotted", "normal", None),
    "[#0000FF]->": None,
    "-[#0000FF]>": ("solid", "normal", "0000FF"),
    "[dashed]->": None,
    "-[dashed]>": ("dashed", "normal", None),
    "[dotted].>": None,
    ".[dotted]>": ("dotted", "normal", None),
    "[dotted]-->": None,
    "[dotted]-o": None,
    "-[dotted]o": ("dotted", "diamond", None),
    "[#0000FF]-o": None,
    "-[#0000FF]o": ("solid", "diamond", "0000FF"),
    # an end that starts with neither `-` nor `.` is written as it was: lost
    "<->": ("solid", "both", None),
    "[dotted]<->": None,
    # a line word after `thickness=N` draws the line at width 1, before it at N
    "-[thickness=3,dashed]-o": ("dashed", "diamond", None),
    "-[dashed,thickness=3]-o": ("dashed width 3", "diamond", None),
    "-[thickness=3]->": ("solid width 3", "normal", None),
}


def _jar(tmp_path: Path, command: str, arrows: list[str]) -> list[str | None]:
    """Each arrow drawn by the jar, alone in a diagram from ``A`` to ``B``: the SVG's
    drawing of the link, or ``None`` where the diagram is lost."""
    files = []
    for index, arrow in enumerate(arrows):
        path = tmp_path / f"form{index}.puml"
        path.write_text(
            f'@startuml\nrectangle "A" as A\nrectangle "B" as B\nA {arrow} B\n@enduml\n',
            encoding="utf-8",
        )
        files.append(path)
    subprocess.run(
        [*shlex.split(command), "-tsvg", *map(str, files)],
        capture_output=True,
        check=False,
    )
    return [
        _plantuml_edges(path.with_suffix(".svg").read_text(encoding="utf-8")).get("A")
        for path in files
    ]


def test_the_jar_draws_each_form(tmp_path: Path, plantuml_command: str) -> None:
    drawings = _jar(tmp_path, plantuml_command, list(JAR_FORMS))
    drawn = {
        arrow: None if drawing is None else _look_plantuml(drawing)
        for arrow, drawing in zip(JAR_FORMS, drawings, strict=True)
    }
    assert drawn == JAR_FORMS


# --- a colour name in `style`, which the documentation no longer teaches -------------


def test_the_jar_loses_a_colour_name_and_draws_hash_red(
    tmp_path: Path, plantuml_command: str
) -> None:
    """``red`` in the brackets loses the whole diagram; ``#red`` is drawn red."""
    lost, red = _jar(tmp_path, plantuml_command, ["-[red]->", "-[dotted,#red]->"])
    assert lost is None
    assert red is not None
    assert _look_plantuml(red) == ("dotted", "normal", "FF0000")


def test_dot_draws_hash_red_black(tmp_path: Path) -> None:
    """``#red`` is no colour to dot: the edge is black, and dot says so on stderr only."""
    path = tmp_path / "red.dot"
    path.write_text(
        'digraph g {\n"A"; "B";\n"A" -> "B" [style="dotted", color="#red", '
        "arrowhead=vee];\n}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        ["dot", "-Tsvg", str(path)], capture_output=True, text=True, check=True
    )
    assert _look_graphviz(_graphviz_edges(result.stdout)["A"]) == (
        "dotted",
        "normal",
        "000000",
    )
    assert "#red" in result.stderr
