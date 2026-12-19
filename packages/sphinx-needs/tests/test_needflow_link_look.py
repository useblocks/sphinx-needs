"""What a needflow writes for a link type's look, per engine.

A link type's ``line``, ``arrow`` and ``color`` are lowered by each engine: PlantUML in the
arrow (``-[dashed,#AA0000]-0``), Graphviz in the edge's attributes. The older keys
(``style``, ``style_part``, ``style_start``, ``style_end``) are written as they were --
PlantUML verbatim, Graphviz through its translation -- except where one of the three keys
takes the place of what they say: ``line`` of ``style``'s line words, ``color`` of its
colour tokens, ``arrow`` of the head of the ``style_start`` / ``style_end`` pair, whose
line (a ``.`` there) PlantUML keeps drawing, first in the brackets. PlantUML refuses a
``solid`` in the brackets (the whole diagram is lost), so it is dropped there, and every
line word with it where it is the last; and it refuses brackets right after the source
name, a blank or a head, so where ``style_start`` holds no line character (``-``, ``.``,
``=``, ``~``) they are written right after the first line character of the arrow
(``<-[dotted]>``). It refuses a blank around a token or an empty piece in the brackets,
so such a value is written trimmed, its empty pieces left out. A part edge takes the
link type's ``arrow``, and keeps the line and colour ``style_part`` and the ends drew.

Each row is one link type of one project, its edge from ``S_<row>`` to ``T_<row>`` and its
part edge from ``P_<row>`` to the part ``T_<row>.p``, and the pins are the exact text each
engine is given. What the engines then draw is ``test_link_look_engines.py``'s.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp
from sphinxcontrib.plantuml import plantuml

from sphinx_needs._link_look import style_tokens
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.directives.needflow import _graphviz
from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs_testkit import build_warnings

#: Each row: the link type's keys, then what PlantUML and Graphviz write for its edge to a
#: need and for its edge to a need part. ``None`` for a part edge: :data:`DEFAULT_PART`.
#: The legacy rows are what the engines wrote before the three keys existed.
#: A part edge of a link type that sets no head and no ``style_part``.
DEFAULT_PART = ("-[dotted]->", 'style="dotted", arrowhead=vee')

ROWS: dict[str, tuple[dict[str, Any], tuple[str, str], tuple[str, str] | None]] = {
    # --- nothing set
    "base": (
        {},
        ("-->", "arrowhead=vee"),
        ("-[dotted]->", 'style="dotted", arrowhead=vee'),
    ),
    # --- line
    "line_solid": ({"line": "solid"}, ("-->", 'arrowhead=vee, style="solid"'), None),
    "line_dashed": (
        {"line": "dashed"},
        ("-[dashed]->", 'arrowhead=vee, style="dashed"'),
        None,
    ),
    "line_dotted": (
        {"line": "dotted"},
        ("-[dotted]->", 'arrowhead=vee, style="dotted"'),
        None,
    ),
    "line_thick": (
        {"line": "thick"},
        ("-[bold]->", 'arrowhead=vee, style="bold"'),
        None,
    ),
    # --- arrow
    "arrow_normal": (
        {"arrow": "normal"},
        ("-->", "arrowhead=vee"),
        ("-[dotted]->", 'style="dotted", arrowhead=vee'),
    ),
    "arrow_none": (
        {"arrow": "none"},
        ("--", "arrowhead=none"),
        ("-[dotted]-", 'style="dotted", arrowhead=none'),
    ),
    "arrow_both": (
        {"arrow": "both"},
        ("<-->", "dir=both, arrowtail=vee, arrowhead=vee"),
        ("<-[dotted]->", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "arrow_circle": (
        {"arrow": "circle"},
        ("--0", "arrowhead=odot"),
        ("-[dotted]-0", 'style="dotted", arrowhead=odot'),
    ),
    "arrow_diamond": (
        {"arrow": "diamond"},
        ("--o", "arrowhead=odiamond"),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    # --- color
    "color_six": (
        {"color": "#00AA00"},
        ("-[#00AA00]->", 'arrowhead=vee, color="#00AA00"'),
        None,
    ),
    "color_three": (
        {"color": "#0A0"},
        ("-[#0A0]->", 'arrowhead=vee, color="#0A0"'),
        None,
    ),
    "color_trimmed": (
        {"color": " #DC143C\t"},
        ("-[#DC143C]->", 'arrowhead=vee, color="#DC143C"'),
        None,
    ),
    "color_black": (
        {"color": "#000000"},
        ("-[#000000]->", 'arrowhead=vee, color="#000000"'),
        None,
    ),
    # --- compositions
    "all3": (
        {"line": "dashed", "arrow": "circle", "color": "#AA0000"},
        ("-[dashed,#AA0000]-0", 'style="dashed", color="#AA0000", arrowhead=odot'),
        ("-[dotted]-0", 'style="dotted", arrowhead=odot'),
    ),
    "both_lc": (
        {"line": "dotted", "arrow": "both", "color": "#0000FF"},
        (
            "<-[dotted,#0000FF]->",
            'style="dotted", color="#0000FF", dir=both, arrowtail=vee, arrowhead=vee',
        ),
        ("<-[dotted]->", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "both_line": (
        {"line": "dashed", "arrow": "both"},
        ("<-[dashed]->", 'style="dashed", dir=both, arrowtail=vee, arrowhead=vee'),
        ("<-[dotted]->", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "upper_case": (
        {"line": "DASHED", "arrow": " Diamond "},
        ("-[dashed]-o", 'style="dashed", arrowhead=odiamond'),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    # --- precedence: a key takes the place of what the older keys say of it alone
    "prec_line": (
        {"line": "dashed", "style": "dotted,#AA0000"},
        ("-[#AA0000,dashed]->", 'color="#AA0000", arrowhead=vee, style="dashed"'),
        None,
    ),
    "prec_line_solid": (
        {"line": "solid", "style": "dashed"},
        ("-->", 'arrowhead=vee, style="solid"'),
        None,
    ),
    "prec_color": (
        {"color": "#0000FF", "style": "dotted,#AA0000"},
        ("-[dotted,#0000FF]->", 'style="dotted", arrowhead=vee, color="#0000FF"'),
        None,
    ),
    "prec_arrow": (
        {"arrow": "none", "style_start": "<-", "style_end": "down-->"},
        ("--", "arrowhead=none"),
        ("-[dotted]-", 'style="dotted", arrowhead=none'),
    ),
    # the arrow takes the place of a dotted pair, and the line the pair drew is kept:
    # on PlantUML `dashed` (the dash pattern of a `.`), on Graphviz nothing (its
    # translation never drew the `.`); the part edge keeps `style_part`'s line
    "prec_arrow_dot": (
        {"arrow": "diamond", "style_start": "<.", "style_end": ".>"},
        ("-[dashed]-o", "arrowhead=odiamond"),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    "colour_takes_every_hash": (
        {"color": "#00AA00", "style": "#red,dashed,#AA0000AA"},
        ("-[dashed,#00AA00]->", 'style="dashed", arrowhead=vee, color="#00AA00"'),
        None,
    ),
    # --- a key over a dotted pair of ends (`<.` and `.>`), each beside the row without
    # the key (`legacy_both_dotted`, or the `*_kept` row): a line word in the brackets
    # wins over a `.` on PlantUML, and nothing there makes it solid, so `line = "solid"`
    # writes the `.` as `-`, on an edge to a need alone
    "dots_bold_kept": (
        {"style": "bold", "style_start": "<.", "style_end": ".>"},
        ("<.[bold].>", 'style="bold", dir=both, arrowtail=vee, arrowhead=vee'),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_bold_arrow": (
        {"style": "bold", "style_start": "<.", "style_end": ".>", "arrow": "diamond"},
        ("-[bold]-o", 'style="bold", arrowhead=odiamond'),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    "dots_red_kept": (
        {"style": "dashed,#AA0000", "style_start": "<.", "style_end": ".>"},
        (
            "<.[dashed,#AA0000].>",
            'style="dashed", color="#AA0000", dir=both, arrowtail=vee, arrowhead=vee',
        ),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_red_arrow": (
        {
            "style": "dashed,#AA0000",
            "style_start": "<.",
            "style_end": ".>",
            "arrow": "diamond",
        },
        ("-[dashed,#AA0000]-o", 'style="dashed", color="#AA0000", arrowhead=odiamond'),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    "dots_part_empty_kept": (
        {"style_part": "", "style_start": "<.", "style_end": ".>"},
        ("<..>", "dir=both, arrowtail=vee, arrowhead=vee"),
        ("<..>", "dir=both, arrowtail=vee, arrowhead=vee"),
    ),
    "dots_part_empty_arrow": (
        {"style_part": "", "style_start": "<.", "style_end": ".>", "arrow": "diamond"},
        ("-[dashed]-o", "arrowhead=odiamond"),
        ("-[dashed]-o", "arrowhead=odiamond"),
    ),
    "dots_part_red_kept": (
        {"style_part": "#AA0000", "style_start": "<.", "style_end": ".>"},
        ("<..>", "dir=both, arrowtail=vee, arrowhead=vee"),
        ("<.[#AA0000].>", 'color="#AA0000", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_part_red_arrow": (
        {
            "style_part": "#AA0000",
            "style_start": "<.",
            "style_end": ".>",
            "arrow": "diamond",
        },
        ("-[dashed]-o", "arrowhead=odiamond"),
        ("-[dashed,#AA0000]-o", 'color="#AA0000", arrowhead=odiamond'),
    ),
    "dots_part_solid": (
        {"style_part": "solid", "style_start": "<.", "style_end": ".>"},
        ("<..>", "dir=both, arrowtail=vee, arrowhead=vee"),
        ("<-->", 'style="solid", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_part_solid_arrow": (
        {
            "style_part": "solid",
            "style_start": "<.",
            "style_end": ".>",
            "arrow": "diamond",
        },
        ("-[dashed]-o", "arrowhead=odiamond"),
        ("--o", 'style="solid", arrowhead=odiamond'),
    ),
    "dots_line_solid": (
        {"line": "solid", "style_start": "<.", "style_end": ".>"},
        ("<-->", 'dir=both, arrowtail=vee, arrowhead=vee, style="solid"'),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    # the `.` is taken out of an edge to a need for the key `line`, never out of an
    # edge to a part: its line stays the dot's
    "dots_part_empty_line_solid": (
        {"line": "solid", "style_part": "", "style_start": "<.", "style_end": ".>"},
        ("<-->", 'dir=both, arrowtail=vee, arrowhead=vee, style="solid"'),
        ("<..>", "dir=both, arrowtail=vee, arrowhead=vee"),
    ),
    "dots_line_dashed": (
        {"line": "dashed", "style_start": "<.", "style_end": ".>"},
        ("<.[dashed].>", 'dir=both, arrowtail=vee, arrowhead=vee, style="dashed"'),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_line_dotted": (
        {"line": "dotted", "style_start": "<.", "style_end": ".>"},
        ("<.[dotted].>", 'dir=both, arrowtail=vee, arrowhead=vee, style="dotted"'),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_line_thick": (
        {"line": "thick", "style_start": "<.", "style_end": ".>"},
        ("<.[bold].>", 'dir=both, arrowtail=vee, arrowhead=vee, style="bold"'),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_line_arrow": (
        {"line": "dotted", "arrow": "diamond", "style_start": "<.", "style_end": ".>"},
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    "dots_style_solid": (
        {"style": "solid", "style_start": "<.", "style_end": ".>"},
        ("<-->", 'style="solid", dir=both, arrowtail=vee, arrowhead=vee'),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    # every dot of the ends is written `-`, not the first of each
    "solid_two_dots": (
        {"style": "solid", "style_end": "..>"},
        ("--->", 'style="solid", arrowhead=vee'),
        ("-[dotted]..>", 'style="dotted", arrowhead=vee'),
    ),
    # a `.` in `style_start` alone is the pair's line too, kept under `arrow`
    "dot_start_arrow": (
        {"style_start": ".", "style_part": "", "arrow": "diamond"},
        ("-[dashed]-o", "arrowhead=odiamond"),
        ("-[dashed]-o", "arrowhead=odiamond"),
    ),
    # the kept `dashed` goes first in the brackets: the jar resets a `thickness=N` that
    # a later line word follows
    "dots_thick3_kept": (
        {"style": "thickness=3", "style_start": "<.", "style_end": ".>"},
        ("<.[thickness=3].>", "dir=both, arrowtail=vee, arrowhead=vee"),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "dots_thick3_arrow": (
        {
            "style": "thickness=3",
            "style_start": "<.",
            "style_end": ".>",
            "arrow": "diamond",
        },
        ("-[dashed,thickness=3]-o", "arrowhead=odiamond"),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    "dots_part_thick3_kept": (
        {"style_part": "thickness=3", "style_start": "<.", "style_end": ".>"},
        ("<..>", "dir=both, arrowtail=vee, arrowhead=vee"),
        ("<.[thickness=3].>", "dir=both, arrowtail=vee, arrowhead=vee"),
    ),
    "dots_part_thick3_arrow": (
        {
            "style_part": "thickness=3",
            "style_start": "<.",
            "style_end": ".>",
            "arrow": "diamond",
        },
        ("-[dashed]-o", "arrowhead=odiamond"),
        ("-[dashed,thickness=3]-o", "arrowhead=odiamond"),
    ),
    # --- an empty `style_start`: brackets are never written right after the source
    # name (PlantUML refuses them, and loses the whole diagram), so they go after the
    # first line character of `style_end`
    "one_style": (
        {"style": "dotted", "style_start": ""},
        ("-[dotted]>", 'style="dotted", arrowhead=vee'),
        ("-[dotted]>", 'style="dotted", arrowhead=vee'),
    ),
    "one_line": (
        {"line": "dotted", "style_start": "", "style_part": ""},
        ("-[dotted]>", 'arrowhead=vee, style="dotted"'),
        ("->", "arrowhead=vee"),
    ),
    "one_color": (
        {"color": "#0000FF", "style_start": "", "style_part": ""},
        ("-[#0000FF]>", 'arrowhead=vee, color="#0000FF"'),
        ("->", "arrowhead=vee"),
    ),
    "one_dot_line": (
        {"line": "dotted", "style_start": "", "style_end": ".>", "style_part": ""},
        (".[dotted]>", 'style="dotted"'),
        (".>", ""),
    ),
    "one_o_color": (
        {"color": "#0000FF", "style_start": "", "style_end": "-o", "style_part": ""},
        ("-[#0000FF]o", 'arrowhead=odiamond, color="#0000FF"'),
        ("-o", "arrowhead=odiamond"),
    ),
    # master wrote `[dotted]<->`, which the jar loses with the whole diagram
    # (`test_link_look_engines.JAR_FORMS`); `<-[dotted]>` is drawn as `<->` is, dotted
    "one_lt_line": (
        {"line": "dotted", "style_start": "", "style_end": "<->", "style_part": ""},
        ("<-[dotted]>", 'dir=both, arrowtail=vee, arrowhead=vee, style="dotted"'),
        ("<->", "dir=both, arrowtail=vee, arrowhead=vee"),
    ),
    "prec_part": (
        {
            "color": "#0000FF",
            "line": "thick",
            "style": "#00AA00",
            "style_part": "dashed,#AA0000",
        },
        ("-[bold,#0000FF]->", 'arrowhead=vee, style="bold", color="#0000FF"'),
        ("-[dashed,#AA0000]->", 'style="dashed", color="#AA0000", arrowhead=vee'),
    ),
    # --- a compound with blanks: the jar refuses a blank inside the brackets, and loses
    # the whole diagram (`test_link_look_engines.JAR_FORMS`), so PlantUML is given its
    # tokens trimmed. Master wrote `-[dotted, #AA0000]->` and `-[dotted, #AA0000]-`
    # for these two, each lost on the jar; Graphviz trims them, as before
    "blank_kept": (
        {"style": "dotted, #AA0000"},
        ("-[dotted,#AA0000]->", 'style="dotted", color="#AA0000", arrowhead=vee'),
        None,
    ),
    "blank_kept_arrow": (
        {"style": "dotted, #AA0000", "arrow": "none"},
        ("-[dotted,#AA0000]-", 'style="dotted", color="#AA0000", arrowhead=none'),
        ("-[dotted]-", 'style="dotted", arrowhead=none'),
    ),
    "blank_rebuilt": (
        {"style": "dotted, #AA0000", "line": "dashed"},
        ("-[#AA0000,dashed]->", 'color="#AA0000", arrowhead=vee, style="dashed"'),
        None,
    ),
    # --- the older keys alone: as before
    "legacy_dashed": (
        {"style": "dashed"},
        ("-[dashed]->", 'style="dashed", arrowhead=vee'),
        None,
    ),
    "legacy_colour": (
        {"style": "#00AA00"},
        ("-[#00AA00]->", 'color="#00AA00", arrowhead=vee'),
        None,
    ),
    "legacy_bold_colour": (
        {"style": "bold,#AA0000"},
        ("-[bold,#AA0000]->", 'style="bold", color="#AA0000", arrowhead=vee'),
        None,
    ),
    "legacy_end_o": (
        {"style_end": "-o"},
        ("--o", "arrowhead=odiamond"),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
    ),
    "legacy_end_dash": (
        {"style_end": "-"},
        ("--", "arrowhead=none"),
        ("-[dotted]-", 'style="dotted", arrowhead=none'),
    ),
    "legacy_reverse": (
        {"style_start": "<-", "style_end": "-"},
        ("<--", "dir=back, arrowtail=vee"),
        ("<-[dotted]-", 'style="dotted", dir=back, arrowtail=vee'),
    ),
    "legacy_both_dotted": (
        {"style_start": "<.", "style_end": ".>"},
        ("<..>", "dir=both, arrowtail=vee, arrowhead=vee"),
        ("<.[dotted].>", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "legacy_longer": (
        {"style_start": "--", "style_end": "->"},
        ("--->", "arrowhead=vee"),
        ("--[dotted]->", 'style="dotted", arrowhead=vee'),
    ),
    "legacy_down": (
        {"style_start": "<-", "style_end": "down-->", "style": "#00AA00"},
        (
            "<-[#00AA00]down-->",
            'color="#00AA00", dir=both, arrowtail=vee, arrowhead=vee',
        ),
        ("<-[dotted]down-->", 'style="dotted", dir=both, arrowtail=vee, arrowhead=vee'),
    ),
    "legacy_part_black": (
        {"style_part": "#000000"},
        ("-->", "arrowhead=vee"),
        ("-[#000000]->", 'color="#000000", arrowhead=vee'),
    ),
    "legacy_part_red": (
        {"style_part": "dotted,#AA0000"},
        ("-->", "arrowhead=vee"),
        ("-[dotted,#AA0000]->", 'style="dotted", color="#AA0000", arrowhead=vee'),
    ),
    "legacy_part_green": (
        {"style_part": "dotted,#00AA00"},
        ("-->", "arrowhead=vee"),
        ("-[dotted,#00AA00]->", 'style="dotted", color="#00AA00", arrowhead=vee'),
    ),
    # --- the one repaired spelling: PlantUML loses the diagram on `solid`
    "solid": (
        {"style": "solid"},
        ("-->", 'style="solid", arrowhead=vee'),
        None,
    ),
    "solid_part": (
        {"style_part": "solid,#777777"},
        ("-->", "arrowhead=vee"),
        ("-[#777777]->", 'style="solid", color="#777777", arrowhead=vee'),
    ),
    "solid_colour": (
        {"style": "solid, #00AA00"},
        ("-[#00AA00]->", 'style="solid", color="#00AA00", arrowhead=vee'),
        None,
    ),
    # in any case, with blanks (Graphviz reads a line word in its own case, as before)
    "solid_upper": ({"style": "SOLID"}, ("-->", "arrowhead=vee"), None),
    "solid_blanks": (
        {"style": " solid "},
        ("-->", 'style="solid", arrowhead=vee'),
        None,
    ),
    "solid_part_mixed": (
        {"style_part": "Solid,#777777"},
        ("-->", "arrowhead=vee"),
        ("-[#777777]->", 'color="#777777", arrowhead=vee'),
    ),
    # a `solid` in any case that is not the last line word is dropped too
    "solid_upper_first": (
        {"style": "SOLID,dashed", "style_part": "SOLID,dashed"},
        ("-[dashed]->", 'style="dashed", arrowhead=vee'),
        ("-[dashed]->", 'style="dashed", arrowhead=vee'),
    ),
    # where `solid` is the last line word, no line word is written for PlantUML: the
    # last is drawn, by the jar and by dot alike
    "solid_last": (
        {"style": "dashed,solid", "style_part": "dotted,solid"},
        ("-->", 'style="dashed", style="solid", arrowhead=vee'),
        ("-->", 'style="dotted", style="solid", arrowhead=vee'),
    ),
    "solid_first": (
        {"style": "solid,dashed", "style_part": "solid,dotted"},
        ("-[dashed]->", 'style="solid", style="dashed", arrowhead=vee'),
        ("-[dotted]->", 'style="solid", style="dotted", arrowhead=vee'),
    ),
}


def _repaired(keys: dict[str, Any]) -> bool:
    """Whether a row's PlantUML text is repaired, the jar losing master's: a
    ``style_start`` that holds no line character, or a ``style`` / ``style_part``
    with a blank around a token or an empty piece."""
    start = keys.get("style_start", "-")
    styles = [keys.get("style", ""), keys.get("style_part", "dotted")]
    return (isinstance(start, str) and not any(c in "-.=~" for c in start)) or any(
        isinstance(s, str)
        and s != ""
        and (s.split(",") != style_tokens(s) or not all(style_tokens(s)))
        for s in styles
    )


#: The rows whose PlantUML or Graphviz text the three keys, the `solid` repair, or the
#: repairs of brackets and blanks the jar refuses changed: every other row wrote the
#: same before.
CHANGED = {
    name
    for name, (keys, _, _) in ROWS.items()
    if {"line", "arrow", "color"} & set(keys)
    or "solid" in (str(keys.get("style", "")) + str(keys.get("style_part", ""))).lower()
    or _repaired(keys)
}

#: The warnings the rows make: Graphviz reads a line word in its own case, and knows no
#: ``thickness=N`` and no ``.`` start or end (as before).
ROW_WARNINGS = [
    "WARNING: Unknown link start/end style '.>' for graphviz engine [needs.needflow]",
    "WARNING: Unknown link style 'SOLID' for graphviz engine [needs.needflow]",
    "WARNING: Unknown link style 'Solid' for graphviz engine [needs.needflow]",
    "WARNING: Unknown link style 'thickness=3' for graphviz engine [needs.needflow]",
]


def _conf(links: dict[str, dict[str, Any]], extra: str = "") -> str:
    return (
        'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
        f"needs_links = {links!r}\n"
        'needs_id_regex = ".*"\n'
        "needs_views_include_parts = True\n" + extra
    )


def _needs(rows: list[str]) -> str:
    lines = []
    for row in rows:
        lines += [
            f".. req:: Source {row}",
            f"   :id: S_{row}",
            f"   :{row}: T_{row}",
            "",
            f".. req:: Part source {row}",
            f"   :id: P_{row}",
            f"   :{row}: T_{row}.p",
            "",
            f".. req:: Target {row}",
            f"   :id: T_{row}",
            "",
            "   :np:`(p) a part`",
            "",
        ]
    return "\n".join(lines)


def _index(rows: list[str], options: str = "") -> str:
    flows = "".join(
        f".. container:: {engine}\n\n   .. needflow::\n      :engine: {engine}\n"
        f"{options}\n"
        for engine in ("plantuml", "graphviz")
    )
    return "Links\n=====\n\n" + _needs(rows) + "\n" + flows


def _project(options: str = "") -> dict[str, Any]:
    links = {name: keys for name, (keys, _, _) in ROWS.items()}
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), _conf(links)),
            (Path("index.rst"), _index(list(ROWS), options)),
        ],
    }


def capture(app: SphinxTestApp) -> dict[str, str]:
    """The text each engine is given, by the container holding its needflow; the nodes
    are replaced, so nothing is rendered."""
    sources: dict[str, str] = {}

    def collect(_app: Any, doctree: nodes.document, _docname: str) -> None:
        for container in doctree.findall(nodes.container):
            for node in list(container.findall(nodes.Element)):
                if isinstance(node, plantuml):
                    sources[container["classes"][0]] = node["uml"]
                    node.replace_self(nodes.paragraph(text="(plantuml)"))
                elif isinstance(node, NeedflowGraphiz):
                    sources[container["classes"][0]] = node["resolved_content"]
                    node.replace_self(nodes.paragraph(text="(graphviz)"))

    app.connect("doctree-resolved", collect, priority=999)
    return sources


_PLANTUML_EDGE = re.compile(r"^(?P<source>\S+) (?P<arrow>.+) (?P<target>\S+)$", re.M)
_GRAPHVIZ_EDGE = re.compile(
    r'^"(?P<source>[^"]+)" -> "(?P<target>[^"]+)" \[(?P<params>.*)\];$', re.M
)


def plantuml_edges(source: str) -> dict[tuple[str, str], str]:
    """Each PlantUML edge's arrow, by its source and target entity."""
    return {
        (m["source"], m["target"]): m["arrow"] for m in _PLANTUML_EDGE.finditer(source)
    }


def graphviz_edges(source: str) -> dict[tuple[str, str], str]:
    """Each dot edge's attributes, less the ``ltail`` / ``lhead`` of a cluster, by its
    source and target."""
    return {
        (m["source"], m["target"]): re.sub(
            r', (?:ltail|lhead)="[^"]*"', "", m["params"]
        )
        for m in _GRAPHVIZ_EDGE.finditer(source)
    }


def _expected(engine: int, rows: set[str]) -> dict[tuple[str, str], str]:
    expected = {}
    for name, (_, whole, part) in ROWS.items():
        if name in rows:
            expected[(f"S_{name}", f"T_{name}")] = whole[engine]
            expected[(f"P_{name}", f"T_{name}.p")] = (part or DEFAULT_PART)[engine]
    return expected


def _problems(sources: dict[str, str], rows: set[str]) -> list[str]:
    found = (plantuml_edges(sources["plantuml"]), graphviz_edges(sources["graphviz"]))
    problems = []
    for engine, name in enumerate(("plantuml", "graphviz")):
        for edge, text in _expected(engine, rows).items():
            if found[engine].get(edge) != text:
                problems.append(
                    f"{name} {edge[0]}->{edge[1]}: {found[engine].get(edge)!r}, "
                    f"expected {text!r}"
                )
    return problems


#: The two ways a needflow draws a part: as a node of its own, and with
#: ``:show_parts:`` inside its need; an edge to it is written the same either way.
SHOW_PARTS = [
    pytest.param(_project(), id="parts-in-the-flow"),
    pytest.param(_project("      :show_parts:\n"), id="show-parts"),
]


@pytest.mark.parametrize("test_app", SHOW_PARTS, indirect=True)
def test_the_older_keys_alone_write_what_they_wrote(test_app: SphinxTestApp) -> None:
    """Every row that sets none of the three keys and no ``solid``: as before."""
    sources = capture(test_app)
    test_app.build()
    problems = _problems(sources, set(ROWS) - CHANGED)
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize("test_app", SHOW_PARTS, indirect=True)
def test_the_three_keys_and_the_repair_are_written(test_app: SphinxTestApp) -> None:
    sources = capture(test_app)
    # the translation of the older keys warns once, and is cached, per process
    _graphviz._style_params.cache_clear()
    _graphviz._arrow_params.cache_clear()
    test_app.build()
    problems = _problems(sources, CHANGED)
    assert problems == [], "\n".join(problems)
    assert sorted(build_warnings(test_app)) == ROW_WARNINGS


def test_the_rows_changed_are_the_ones_named() -> None:
    """Every row that sets none of the three keys, no ``solid`` and nothing the
    repairs of brackets and blanks rewrite is a row kept."""
    assert {
        name
        for name, (keys, _, _) in ROWS.items()
        if not ({"line", "arrow", "color"} & set(keys))
        and "solid"
        not in (str(keys.get("style", "")) + str(keys.get("style_part", ""))).lower()
        and not _repaired(keys)
    } == set(ROWS) - CHANGED
    assert {
        "solid_upper",
        "solid_part_mixed",
        "dots_part_solid",
        "one_style",
        "blank_kept",
    } <= CHANGED


# --- an older key that is no string --------------------------------------------------

_NO_STRING_INDEX = """\
No string
=========

.. req:: A
   :id: A_1
   :n_style: B_1
   :n_part: B_1

.. req:: P
   :id: P_1
   :n_style: B_1.p
   :n_part: B_1.p

.. req:: B
   :id: B_1

   :np:`(p) a part`

.. container:: plantuml

   .. needflow::
      :engine: plantuml
"""


#: Each value that is no string, and the brackets it is written in, as before: its
#: ``str()``, or nothing where it is falsy.
_NO_STRING: dict[str, tuple[Any, str]] = {
    "3": (3, "-[3]->"),
    "0": (0, "-->"),
    "False": (False, "-->"),
    "[]": ([], "-->"),
    "None": (None, "-->"),
}


@pytest.mark.parametrize(
    ("test_app", "value", "written"),
    [
        pytest.param(
            {
                "buildername": "html",
                "files": [
                    (
                        Path("conf.py"),
                        _conf(
                            {
                                "n_style": {"style": value},
                                "n_part": {"style_part": value},
                            }
                        ),
                    ),
                    (Path("index.rst"), _NO_STRING_INDEX + options),
                ],
            },
            value,
            written,
            id=f"{name}-{value_id}",
        )
        for name, options in (
            ("parts-in-the-flow", ""),
            ("show-parts", "      :show_parts:\n"),
        )
        for value_id, (value, written) in _NO_STRING.items()
    ],
    indirect=["test_app"],
)
def test_an_older_key_that_is_no_string_is_written_as_before(
    test_app: SphinxTestApp, value: Any, written: str
) -> None:
    """A ``style`` or ``style_part`` that is no string is written as it was (its
    ``str()``, or nothing where it is falsy), and said once per link type and key, a
    ``needs.config`` warning; Graphviz could not translate one before, and still cannot
    (not pinned here)."""
    sources = capture(test_app)
    test_app.build()
    assert sorted(build_warnings(test_app)) == sorted(
        f"WARNING: the value {value!r} of key {key!r} of link type {link!r} in "
        f"'needs_links' is not a string (got {type(value).__name__}); "
        + (
            "it gives no line and no colour, and a PlantUML needflow is given its "
            "text in the arrow's brackets, as before"
            if value
            else "it is read as an empty string"
        )
        + " [needs.config]"
        for link, key in (("n_style", "style"), ("n_part", "style_part"))
    )
    # as master wrote them: two edges of each source, one of each link type
    edges = re.findall(r"^([AP]_1) (\S+) (\S+)$", sources["plantuml"], re.M)
    assert sorted(edges) == sorted(
        [
            ("A_1", "-->", "B_1"),
            ("A_1", written, "B_1"),
            ("P_1", written, "B_1.p"),
            ("P_1", "-[dotted]->", "B_1.p"),
        ]
    )


# --- a value that is not usable --------------------------------------------------------

_LINES = "one of solid, dashed, dotted, thick"
_ARROWS = "one of normal, none, both, circle, diamond"
_COLOUR = "'#' and three or six hex digits, such as '#f00' or '#ff0000'"

#: Each link type with a value that is not usable, its warning, and what is then written:
#: as for a link type that does not write the key.
UNUSABLE: dict[str, tuple[dict[str, Any], list[str], tuple[str, str]]] = {
    "bad_wavy": (
        {"line": "wavy"},
        ["'wavy' of key 'line'", _LINES],
        ("-->", "arrowhead=vee"),
    ),
    "bad_bold": (
        {"line": "bold"},
        ["'bold' of key 'line'", _LINES],
        ("-->", "arrowhead=vee"),
    ),
    "bad_line_int": (
        {"line": 3},
        ["3 of key 'line'", _LINES],
        ("-->", "arrowhead=vee"),
    ),
    "bad_line_list": (
        {"line": ["dashed"], "style": "dashed"},
        ["['dashed'] of key 'line'", _LINES],
        ("-[dashed]->", 'style="dashed", arrowhead=vee'),
    ),
    "bad_open": (
        {"arrow": "open", "style_end": "-o"},
        ["'open' of key 'arrow'", _ARROWS],
        ("--o", "arrowhead=odiamond"),
    ),
    "bad_arrow_list": (
        {"arrow": ["none"]},
        ["['none'] of key 'arrow'", _ARROWS],
        ("-->", "arrowhead=vee"),
    ),
    "bad_eight": (
        {"color": "#00AA00FF", "style": "#AA0000"},
        ["'#00AA00FF' of key 'color'", _COLOUR],
        ("-[#AA0000]->", 'color="#AA0000", arrowhead=vee'),
    ),
    "bad_name": (
        {"color": "red"},
        ["'red' of key 'color'", _COLOUR],
        ("-->", "arrowhead=vee"),
    ),
    "bad_hash_name": (
        {"color": "#red"},
        ["'#red' of key 'color'", _COLOUR],
        ("-->", "arrowhead=vee"),
    ),
    "bad_colour_bool": (
        {"color": True},
        ["True of key 'color'", _COLOUR],
        ("-->", "arrowhead=vee"),
    ),
    "bad_colour_dict": (
        {"color": {"value": "#00AA00"}},
        ["{'value': '#00AA00'} of key 'color'", _COLOUR],
        ("-->", "arrowhead=vee"),
    ),
}


#: Each link type with an empty value, or one of blanks alone: unset, with no warning,
#: and what is then written: as for a link type that does not write the key.
EMPTY: dict[str, tuple[dict[str, Any], tuple[str, str]]] = {
    "empty_line": (
        {"line": "", "style": "dashed"},
        ("-[dashed]->", 'style="dashed", arrowhead=vee'),
    ),
    "blank_line": ({"line": " \t\n\r\f\v"}, ("-->", "arrowhead=vee")),
    "empty_arrow": ({"arrow": "", "style_end": "-"}, ("--", "arrowhead=none")),
    "blank_arrow": ({"arrow": "\v"}, ("-->", "arrowhead=vee")),
    "empty_colour": (
        {"color": "", "style": "#AA0000"},
        ("-[#AA0000]->", 'color="#AA0000", arrowhead=vee'),
    ),
    "blank_colour": ({"color": " "}, ("-->", "arrowhead=vee")),
}


def _warning(name: str, value_key: str, accepted: str, source: str) -> str:
    return (
        f"WARNING: the value {value_key} of link type {name!r} in {source!r} is not "
        f"usable (accepted: {accepted}); the key is unset [needs.config]"
    )


def _unusable_project() -> dict[str, Any]:
    links = {name: keys for name, (keys, _, _) in UNUSABLE.items()} | {
        name: keys for name, (keys, _) in EMPTY.items()
    }
    extra = (
        "needs_extra_links = [\n"
        '    {"option": "bad_extra", "color": "#0000FF80", "line": "Dashed"},\n'
        "]\n"
    )
    rows = [*UNUSABLE, *EMPTY, "bad_extra"]
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), _conf(links, extra)),
            (Path("index.rst"), _index(rows)),
        ],
    }


@pytest.mark.parametrize("test_app", [_unusable_project()], indirect=True)
def test_an_unusable_value_is_one_warning_and_unset(test_app: SphinxTestApp) -> None:
    sources = capture(test_app)
    test_app.build()
    expected = sorted(
        [
            _warning(name, value_key, accepted, "needs_links")
            for name, (_, (value_key, accepted), _) in UNUSABLE.items()
        ]
        + [
            _warning(
                "bad_extra", "'#0000FF80' of key 'color'", _COLOUR, "needs_extra_links"
            ),
            # the form's own deprecation, as before
            'WARNING: Config option "needs_extra_links" is deprecated. Please use '
            '"needs_links" instead. [needs.deprecated]',
        ]
    )
    assert sorted(build_warnings(test_app)) == expected
    found = (plantuml_edges(sources["plantuml"]), graphviz_edges(sources["graphviz"]))
    drawn = {
        name: (
            found[0][(f"S_{name}", f"T_{name}")],
            found[1][(f"S_{name}", f"T_{name}")],
        )
        for name in [*UNUSABLE, *EMPTY, "bad_extra"]
    }
    assert drawn == {
        **{name: written for name, (_, _, written) in UNUSABLE.items()},
        **{name: written for name, (_, written) in EMPTY.items()},
        "bad_extra": ("-[dashed]->", 'arrowhead=vee, style="dashed"'),
    }
    # a value that is not usable, or empty, is not stored in the link type's display:
    # code reading the display sees the key unset
    schema = SphinxNeedsData(test_app.env).get_schema()
    stored = {}
    for name, keys in [
        *((n, k) for n, (k, _, _) in UNUSABLE.items()),
        *((n, k) for n, (k, _) in EMPTY.items()),
        ("bad_extra", {"color": "#0000FF80"}),
    ]:
        link = schema.get_link_field(name)
        assert link is not None, name
        for key in {"line", "arrow", "color"} & set(keys):
            stored[(name, key)] = getattr(link.display, key)
    assert set(stored.values()) == {""}, stored
    extra_link = schema.get_link_field("bad_extra")
    assert extra_link is not None
    assert extra_link.display.line == "Dashed"


# --- a need type's declaration of a link type ----------------------------------------

_TYPES = """\
needs_types = [
    {"directive": "req", "title": "Req", "prefix": "R_", "links": {
        "traces": {"line": "dashed", "arrow": "diamond", "color": "#00AA00"},
        "verifies": {"line": "dotted"},
    }},
    {"directive": "spec", "title": "Spec", "prefix": "S_", "links": {
        "traces": {"line": "dashed", "arrow": "diamond", "color": "#00AA00"},
        "verifies": {"line": "dashed"},
    }},
    {"directive": "impl", "title": "Impl", "prefix": "I_", "links": {
        "checks": {"line": 3, "arrow": "open", "color": "#123456"},
    }},
]
"""

_TYPES_INDEX = """\
Types
=====

.. req:: A
   :id: R_1
   :traces: S_1
   :verifies: S_2

.. spec:: B
   :id: S_1
   :traces: R_1

.. spec:: B2
   :id: S_2

.. impl:: C
   :id: I_1
   :checks: I_2

.. impl:: D
   :id: I_2

.. container:: plantuml

   .. needflow::
      :engine: plantuml

.. container:: graphviz

   .. needflow::
      :engine: graphviz
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (
                    Path("conf.py"),
                    'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
                    'needs_id_regex = ".*"\n' + _TYPES,
                ),
                (Path("index.rst"), _TYPES_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_a_need_type_declaration_carries_the_keys(test_app: SphinxTestApp) -> None:
    """The keys are a link type's on every need type: the first declaration sets them,
    another value is refused as for ``color``; a value that is not a string is refused
    by its shape, one that is not usable is one finding."""
    sources = capture(test_app)
    test_app.build()
    assert sorted(build_warnings(test_app)) == sorted(
        [
            "WARNING: needs_types entry 3 ('impl').links['checks'] has a 'line' that is not a "
            "string (got int); the key is ignored [needs.config]",
            _warning("checks", "'open' of key 'arrow'", _ARROWS, "needs_types"),
            "WARNING: needs_types['spec'].links['verifies'] cannot be declared with line "
            "'dashed': its line is 'dotted' on every need type, as need type 'req' "
            "declares it; the entry is ignored [needs.type_conflict]",
        ]
    )
    found = (plantuml_edges(sources["plantuml"]), graphviz_edges(sources["graphviz"]))
    assert found[0][("R_1", "S_1")] == "-[dashed,#00AA00]-o"
    assert found[0][("S_1", "R_1")] == "-[dashed,#00AA00]-o"
    assert found[0][("I_1", "I_2")] == "-[#123456]->"
    # the first declaration's line; the second, which disagrees, is refused
    assert found[0][("R_1", "S_2")] == "-[dotted]->"
    assert found[1][("R_1", "S_1")].startswith(
        'style="dashed", color="#00AA00", arrowhead=odiamond'
    )
    assert found[1][("I_1", "I_2")] == 'arrowhead=vee, color="#123456"'


#: A link type need types alone declare, each its first declaration and a later one:
#: the colour ``#000000`` was the default a link type was given before it was drawn.
_BLACK_TYPES = """\
needs_types = [
    {"directive": "req", "title": "Req", "prefix": "R_", "links": {
        "black_later": {},
        "black_later_blanks": {},
        "black_first": {"color": "#000000"},
        "short_black_later": {},
        "red_later": {},
        "case_later": {"line": "dashed"},
        "red_first_black_later": {"color": "#AA0000"},
        "style_black_later": {},
        "line_black_later": {},
    }},
    {"directive": "spec", "title": "Spec", "prefix": "S_", "links": {
        "black_later": {"color": "#000000"},
        "black_later_blanks": {"color": " #000000\\t"},
        "black_first": {},
        "short_black_later": {"color": "#000"},
        "red_later": {"color": "#AA0000"},
        "case_later": {"line": "DASHED"},
        "red_first_black_later": {"color": "#000000"},
        "style_black_later": {"style": "#000000"},
        "line_black_later": {"line": "#000000"},
    }},
]
"""

_BLACK_INDEX = """\
Black
=====

.. req:: R
   :id: R_1
   :black_later: S_1
   :black_later_blanks: S_1
   :black_first: S_1
   :short_black_later: S_1
   :red_later: S_1
   :case_later: S_1
   :red_first_black_later: S_1
   :style_black_later: S_1
   :line_black_later: S_1

.. spec:: S
   :id: S_1
   :black_later: R_1
   :black_later_blanks: R_1
   :black_first: R_1
   :short_black_later: R_1
   :red_later: R_1
   :case_later: R_1
   :red_first_black_later: R_1
   :style_black_later: R_1
   :line_black_later: R_1

.. container:: plantuml

   .. needflow::
      :engine: plantuml

.. container:: graphviz

   .. needflow::
      :engine: graphviz
"""


def _refused_colour(
    name: str, colour: str, key: str = "color", own: str = ""
) -> list[str]:
    return [
        f"WARNING: needs_types['spec'].links[{name!r}] cannot be declared with {key} "
        f"{colour!r}: its {key} is {own!r} on every need type, as need type 'req' "
        "declares it; the entry is ignored [needs.type_conflict]",
        f"WARNING: Link type {name!r} is not declared on need type 'spec' and cannot be "
        f"set in need 'S_1'; the value 'R_1' is ignored [needs.undeclared_for_type]",
    ]


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (
                    Path("conf.py"),
                    'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
                    'needs_id_regex = ".*"\n' + _BLACK_TYPES,
                ),
                (Path("index.rst"), _BLACK_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_a_later_declaration_may_repeat_the_former_default_colour(
    test_app: SphinxTestApp,
) -> None:
    """A later need type's ``color = "#000000"`` (the former default, blanks trimmed)
    agrees with a first declaration that gives no colour, and leaves the colour unset:
    the link is kept, and drawn as it was. Any other colour there is refused, as before;
    a first ``#000000`` is a colour, and drawn black. The acceptance is ``color``'s
    alone, and only where the first gives no colour: a later ``#000000`` beside a first
    ``#AA0000`` is refused, and so is a later ``style`` or ``line`` of ``#000000``."""
    sources = capture(test_app)
    test_app.build()
    warnings = [
        re.sub(r"^.*?index\.rst:\d+: ", "", w) for w in build_warnings(test_app)
    ]
    assert sorted(warnings) == sorted(
        _refused_colour("short_black_later", "#000")
        + _refused_colour("red_later", "#AA0000")
        # any other value is compared as written: another case is another value
        + _refused_colour("case_later", "DASHED", "line", "dashed")
        + _refused_colour("red_first_black_later", "#000000", own="#AA0000")
        + _refused_colour("style_black_later", "#000000", "style")
        + _refused_colour("line_black_later", "#000000", "line")
    )
    data = SphinxNeedsData(test_app.env).get_needs_view()
    for name in ("black_later", "black_later_blanks", "black_first"):
        assert data["S_1"][name] == ["R_1"], name
        assert data["R_1"][name] == ["S_1"], name
    # the two kept links of spec to req drawn as they were, the first black one black
    plantuml_text = sources["plantuml"]
    assert plantuml_text.count("S_1 --> R_1") == 2
    assert plantuml_text.count("S_1 -[#000000]-> R_1") == 1
    assert plantuml_text.count("R_1 -[#000000]-> S_1") == 1
    graphviz_text = sources["graphviz"]
    assert graphviz_text.count('"S_1" -> "R_1" [arrowhead=vee];') == 2
    assert graphviz_text.count('"S_1" -> "R_1" [arrowhead=vee, color="#000000"];') == 1


#: A link type need types alone declare, derived: the first declaration a ``union``,
#: a later one a ``copy`` (which makes it a summary) beside ``color = "#000000"``.
_PATH_TYPES = """\
needs_links = {"satisfies": {}}
needs_types = [
    {"directive": "req", "title": "Req", "prefix": "R_"},
    {"directive": "a", "title": "A", "prefix": "A_", "links": {
        "lm": {"derive": {"kind": "union", "fields": ["satisfies"]}},
    }},
    {"directive": "b", "title": "B", "prefix": "B_", "links": {
        "lm": {
            "color": "#000000",
            "summary": True,
            "derive": {"kind": "copy", "field": "id", "over": "satisfies"},
        },
    }},
]
"""

_PATH_INDEX = """\
Path
====

.. req:: R
   :id: REQ_1

.. a:: A
   :id: A_001
   :satisfies: REQ_1

.. b:: B
   :id: B_001
   :satisfies: REQ_1
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (
                    Path("conf.py"),
                    'extensions = ["sphinx_needs"]\n'
                    'needs_id_regex = ".*"\n' + _PATH_TYPES,
                ),
                (Path("index.rst"), _PATH_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_a_path_rule_beside_the_former_default_colour_computes(
    test_app: SphinxTestApp,
) -> None:
    """Whether a ``copy`` makes a link type need types alone declare a summary is read
    with the same agreement: its declaration's ``color = "#000000"`` agrees with a first
    that gives no colour, so the link type is a summary, the declaration's
    ``summary = true`` agrees with it, and its rule computes the links, as before."""
    test_app.build()
    assert build_warnings(test_app) == []
    data = SphinxNeedsData(test_app.env)
    link = data.get_schema().get_link_field("lm")
    assert link is not None
    assert link.summary is True
    needs = data.get_needs_view()
    assert needs["A_001"]["lm"] == ["REQ_1"]
    assert needs["B_001"]["lm"] == ["REQ_1"]


# --- an external and an imported need at either end ----------------------------------

_EXTERNAL = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "EXT_1": {
                    "id": "EXT_1",
                    "type": "req",
                    "title": "External one",
                    "docname": "ext",
                    "content": "",
                    "ext": ["LOC_1"],
                },
                "EXT_2": {
                    "id": "EXT_2",
                    "type": "req",
                    "title": "External two",
                    "docname": "ext",
                    "content": "",
                },
            }
        }
    },
}

_IMPORTED = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "IMP_1": {
                    "id": "IMP_1",
                    "type": "req",
                    "title": "Imported",
                    "content": "",
                    "ext": ["EXT_2", "LOC_1"],
                },
            }
        }
    },
}

_ENDS_INDEX = """\
Ends
====

.. req:: Local one
   :id: LOC_1

.. req:: Local two
   :id: LOC_2
   :ext: EXT_2

.. needimport:: imported.json

.. container:: plantuml

   .. needflow::
      :engine: plantuml

.. container:: graphviz

   .. needflow::
      :engine: graphviz
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (
                    Path("conf.py"),
                    _conf(
                        {
                            "ext": {
                                "line": "dashed",
                                "arrow": "circle",
                                "color": "#00AA00",
                            }
                        },
                        'needs_external_needs = [{"base_url": "http://example.org", '
                        '"json_path": "external.json"}]\n',
                    ),
                ),
                (Path("external.json"), json.dumps(_EXTERNAL)),
                (Path("imported.json"), json.dumps(_IMPORTED)),
                (Path("index.rst"), _ENDS_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_an_external_or_imported_end_is_drawn_by_the_reading_project(
    test_app: SphinxTestApp,
) -> None:
    sources = capture(test_app)
    test_app.build()
    assert build_warnings(test_app) == []
    found = (plantuml_edges(sources["plantuml"]), graphviz_edges(sources["graphviz"]))
    edges = [
        ("EXT_1", "LOC_1"),
        ("LOC_2", "EXT_2"),
        ("IMP_1", "EXT_2"),
        ("IMP_1", "LOC_1"),
    ]
    assert {edge: found[0].get(edge) for edge in edges} == dict.fromkeys(
        edges, "-[dashed,#00AA00]-0"
    )
    assert {edge: found[1].get(edge) for edge in edges} == dict.fromkeys(
        edges, 'style="dashed", color="#00AA00", arrowhead=odot'
    )


# --- needs.json carries no look ------------------------------------------------------

#: The rows of the project, the ones without ``line`` and ``arrow`` when the digest was
#: taken: named, so that a row added later does not change the project.
NEEDS_JSON_ROWS = (
    "base",
    "color_six",
    "color_three",
    "color_trimmed",
    "color_black",
    "prec_color",
    "blank_kept",
    "legacy_dashed",
    "legacy_colour",
    "legacy_bold_colour",
    "legacy_end_o",
    "legacy_end_dash",
    "legacy_reverse",
    "legacy_both_dotted",
    "legacy_longer",
    "legacy_down",
    "legacy_part_black",
    "legacy_part_red",
    "legacy_part_green",
    "solid",
    "solid_part",
    "solid_colour",
)

#: The length and sha256 of the project's ``needs.json``, less its ``creator``.
NEEDS_JSON_DIGEST = (
    142133,
    "abf03cff2a23757eedfcbbeb9a12dbceefaf6718e6b9c1d98dfdfad6e3044dcb",
)


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "needs",
            "files": [
                (
                    Path("conf.py"),
                    _conf(
                        {name: ROWS[name][0] for name in NEEDS_JSON_ROWS},
                        "needs_reproducible_json = True\n",
                    ),
                ),
                (Path("index.rst"), "Json\n====\n\n" + _needs(list(NEEDS_JSON_ROWS))),
            ],
        }
    ],
    indirect=True,
)
def test_needs_json_is_as_it_was(test_app: SphinxTestApp) -> None:
    """A link type's look is not in ``needs.json``: a project of the older keys and
    ``color`` writes the bytes it wrote. The digest was taken before ``line`` and
    ``arrow`` existed and ``color`` was drawn, of the file less its ``creator`` (which
    names the release), and taken again when the schema's descriptions of
    ``is_modified`` and ``modifications`` changed (#2123), which moved nothing else."""
    test_app.build()
    text = Path(test_app.outdir, "needs.json").read_text(encoding="utf-8")
    text, count = re.subn(r'"creator": \{[^{}]*\}, ', "", text)
    assert count == 1
    assert (len(text), hashlib.sha256(text.encode()).hexdigest()) == NEEDS_JSON_DIGEST
