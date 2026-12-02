"""What a needflow writes for a link type's look, per engine.

A link type's ``line``, ``arrow`` and ``color`` are lowered by each engine: PlantUML in the
arrow (``-[dashed,#AA0000]-0``), Graphviz in the edge's attributes. The older keys
(``style``, ``style_part``, ``style_start``, ``style_end``) are written as they were --
PlantUML verbatim, Graphviz through its translation -- except where one of the three keys
takes the place of what they say: ``line`` of ``style``'s line word, ``color`` of its
colour, ``arrow`` of the whole ``style_start`` / ``style_end`` pair. PlantUML refuses a
``solid`` in the brackets (the whole diagram is lost), so it is dropped there. A part edge
takes the link type's ``arrow``, and its line and colour from ``style_part`` alone.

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
    "prec_arrow_dot": (
        {"arrow": "diamond", "style_start": "<.", "style_end": ".>"},
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
        ("-[dotted]-o", 'style="dotted", arrowhead=odiamond'),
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
    # --- a compound with blanks is not rebuilt unless something takes its place
    "blank_kept": (
        {"style": "dotted, #AA0000"},
        ("-[dotted, #AA0000]->", 'style="dotted", color="#AA0000", arrowhead=vee'),
        None,
    ),
    "blank_kept_arrow": (
        {"style": "dotted, #AA0000", "arrow": "none"},
        ("-[dotted, #AA0000]-", 'style="dotted", color="#AA0000", arrowhead=none'),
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
}

#: The rows whose PlantUML or Graphviz text the three keys, or the `solid` repair,
#: changed: every other row wrote the same before.
CHANGED = {
    name
    for name, (keys, _, _) in ROWS.items()
    if {"line", "arrow", "color"} & set(keys)
} | {"solid", "solid_part", "solid_colour"}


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
    assert _problems(sources, set(ROWS) - CHANGED) == []


@pytest.mark.parametrize("test_app", SHOW_PARTS, indirect=True)
def test_the_three_keys_and_the_repair_are_written(test_app: SphinxTestApp) -> None:
    sources = capture(test_app)
    test_app.build()
    assert _problems(sources, CHANGED) == []
    assert build_warnings(test_app) == []


def test_the_rows_changed_are_the_ones_named() -> None:
    """Every row that sets none of the three keys and no ``solid`` is a row kept."""
    assert {
        name
        for name, (keys, _, _) in ROWS.items()
        if not ({"line", "arrow", "color"} & set(keys))
        and "solid" not in str(keys.get("style", "")) + str(keys.get("style_part", ""))
    } == set(ROWS) - CHANGED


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
    "bad_line_empty": (
        {"line": ""},
        ["'' of key 'line'", _LINES],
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
    "bad_arrow_empty": (
        {"arrow": ""},
        ["'' of key 'arrow'", _ARROWS],
        ("-->", "arrowhead=vee"),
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
    "bad_colour_empty": (
        {"color": ""},
        ["'' of key 'color'", _COLOUR],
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


def _warning(name: str, value_key: str, accepted: str, source: str) -> str:
    return (
        f"WARNING: the value {value_key} of link type {name!r} in {source!r} is not "
        f"usable (accepted: {accepted}); the key is unset [needs.config]"
    )


def _unusable_project() -> dict[str, Any]:
    links = {name: keys for name, (keys, _, _) in UNUSABLE.items()}
    extra = (
        "needs_extra_links = [\n"
        '    {"option": "bad_extra", "color": "#0000FF80", "line": "Dashed"},\n'
        "]\n"
    )
    rows = [*UNUSABLE, "bad_extra"]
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
        for name in [*UNUSABLE, "bad_extra"]
    }
    assert drawn == {
        **{name: written for name, (_, _, written) in UNUSABLE.items()},
        "bad_extra": ("-[dashed]->", 'arrowhead=vee, style="dashed"'),
    }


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

#: The length and sha256 of the project's ``needs.json``, less its ``creator``.
NEEDS_JSON_DIGEST = (
    142077,
    "4ad380e02e4bcadd1ad8288f6d4174633bd730dc70d30aac70fc3cd670cab46d",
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
                        {
                            name: keys
                            for name, (keys, _, _) in ROWS.items()
                            if not ({"line", "arrow"} & set(keys))
                        },
                        "needs_reproducible_json = True\n",
                    ),
                ),
                (
                    Path("index.rst"),
                    "Json\n====\n\n"
                    + _needs(
                        [n for n in ROWS if not ({"line", "arrow"} & set(ROWS[n][0]))]
                    ),
                ),
            ],
        }
    ],
    indirect=True,
)
def test_needs_json_is_as_it_was(test_app: SphinxTestApp) -> None:
    """A link type's look is not in ``needs.json``: a project of the older keys and
    ``color`` writes the bytes it wrote. The digest was taken before ``line`` and
    ``arrow`` existed and ``color`` was drawn, of the file less its ``creator`` (which
    names the release)."""
    test_app.build()
    text = Path(test_app.outdir, "needs.json").read_text(encoding="utf-8")
    text, count = re.subn(r'"creator": \{[^{}]*\}, ', "", text)
    assert count == 1
    assert (len(text), hashlib.sha256(text.encode()).hexdigest()) == NEEDS_JSON_DIGEST
