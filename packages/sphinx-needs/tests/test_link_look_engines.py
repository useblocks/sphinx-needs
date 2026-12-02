"""A link type's look, drawn by the real engines.

Every row is one link type whose edge is drawn, through a real build, by the committed
PlantUML jar and by ``dot``; each SVG is read back and the edge's drawing is LOOKED AT:
its line (the dash pattern and width of its path), its colour (the path's stroke) and its
heads (a filled arrowhead, a hollow diamond or a hollow circle, at each end). The text each
engine is given is pinned by ``test_needflow_link_look.py``; this module pins that the
text draws what the documentation says. The older keys' heads are drawn too, as
``style_start`` / ``style_end`` are read as an ``arrow`` (``-o`` is a hollow DIAMOND on
the jar, ``-0`` a hollow circle). And the one spelling the jar refuses: ``solid`` in the
brackets loses the whole diagram, which is why it is no longer written.
"""

from __future__ import annotations

import math
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs_testkit import build_warnings

#: Each row: the link type's keys, then what the jar and dot draw, each as
#: ``(line, arrow, colour)``, a colour ``None`` being the engine's own.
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
    # reading calls dotted; dot: today's translation reads the heads of `<..>`, not its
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
    # --- the repaired spelling
    "solid": ({"style": "solid"}, ("solid", "normal", None), ("solid", "normal", None)),
    "solid_colour": (
        {"style": "solid,#777777"},
        ("solid", "normal", "777777"),
        ("solid", "normal", "777777"),
    ),
}

#: The one warning the rows make, dot's translation lacking ``-0`` (as before).
GRAPHVIZ_WARNINGS = [
    "WARNING: Unknown link start/end style '-0' for graphviz engine [needs.needflow]"
]


def _conf() -> str:
    links = {name: keys for name, (keys, _, _) in ROWS.items()}
    return (
        'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
        f"needs_links = {links!r}\n"
        'needs_id_regex = ".*"\n'
        'needs_diagram_template = "{{id}}"\n'
        'plantuml_output_format = "svg"\n'
        'graphviz_output_format = "svg"\n'
    )


def _index(engine: str) -> str:
    lines = ["Engine", "======", ""]
    for name in ROWS:
        lines += [
            f".. req:: S_{name}",
            f"   :id: S_{name}",
            f"   :{name}: T_{name}",
            "",
            f".. req:: T_{name}",
            f"   :id: T_{name}",
            "",
        ]
    lines += [".. needflow::", f"   :engine: {engine}", ""]
    return "\n".join(lines)


def _project(engine: str) -> dict[str, Any]:
    return {
        "buildername": "html",
        "files": [(Path("conf.py"), _conf()), (Path("index.rst"), _index(engine))],
        "plantuml": engine == "plantuml",
    }


def _norm(colour: str) -> str:
    colour = colour.lstrip("#").upper()
    return "".join(c * 2 for c in colour) if len(colour) == 3 else colour


def _points(text: str) -> list[tuple[float, float]]:
    numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
    return list(zip(numbers[::2], numbers[1::2], strict=True))


def _head(element: str) -> str:
    """What one head element of an edge draws: ``normal`` (a filled arrowhead),
    ``diamond`` (a hollow rhombus) or ``circle`` (a hollow circle)."""
    fill = re.search(r'\bfill="([^"]*)"', element)
    hollow = fill is None or fill[1].lower() in ("none", "#fff", "#ffffff", "white")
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


def _look_plantuml(group: str) -> tuple[Any, ...]:
    path = re.search(r"<path [^>]*style=\"([^\"]*)\"", group)
    assert path is not None, group
    style = dict(
        item.split(":", 1) for item in path[1].strip(";").split(";") if ":" in item
    )
    dash = style.get("stroke-dasharray")
    line = (
        {"7,7": "dashed", "1,3": "dotted"}.get(dash, dash)
        if dash
        else ("thick" if style.get("stroke-width") == "2" else "solid")
    )
    colour = _norm(style["stroke"])
    heads = [
        _head(match[0]) for match in re.finditer(r"<(?:polygon|ellipse) [^>]*/>", group)
    ]
    return (line, _arrow(heads), None if colour == "181818" else colour)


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
    stroke = attrs.get("stroke", "black")
    heads = [
        _head(match[0])
        for match in re.finditer(r"<(?:\w+:)?(?:polygon|ellipse) [^>]*/>", group)
    ]
    return (line, _arrow(heads), None if stroke == "black" else _norm(stroke))


def _svg(app: SphinxTestApp, prefix: str) -> str:
    [path] = Path(app.outdir, "_images").glob(f"{prefix}*.svg")
    return path.read_text(encoding="utf-8")


def _plantuml_edges(svg: str) -> dict[str, str]:
    """Each link's drawing in a PlantUML SVG, by its source entity."""
    parts = re.split(r"<!--link (\S+) to \S+-->", svg)
    return {
        parts[index]: parts[index + 1].split("<!--")[0]
        for index in range(1, len(parts) - 1, 2)
    }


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


@pytest.mark.parametrize("test_app", [_project("plantuml")], indirect=True)
def test_the_jar_draws_every_row(test_app: SphinxTestApp) -> None:
    test_app.build()
    assert build_warnings(test_app) == []
    edges = _plantuml_edges(_svg(test_app, "plantuml"))
    drawn = {
        name: _look_plantuml(edges.get(f"S_{name}", ""))
        if f"S_{name}" in edges
        else None
        for name in ROWS
    }
    assert drawn == {name: jar for name, (_, jar, _) in ROWS.items()}


@pytest.mark.parametrize("test_app", [_project("graphviz")], indirect=True)
def test_dot_draws_every_row(test_app: SphinxTestApp) -> None:
    sources: list[str] = []

    def collect(_app: Any, doctree: nodes.document, _docname: str) -> None:
        sources.extend(n["resolved_content"] for n in doctree.findall(NeedflowGraphiz))

    test_app.connect("doctree-resolved", collect, priority=900)
    test_app.build()
    assert build_warnings(test_app) == GRAPHVIZ_WARNINGS
    # Sphinx reads no stderr of a dot run that succeeds
    [source] = sources
    said = subprocess.run(
        ["dot", "-Tsvg"], input=source, capture_output=True, text=True, check=True
    ).stderr
    assert said == ""
    edges = _graphviz_edges(_svg(test_app, "needflow"))
    drawn = {
        name: _look_graphviz(edges[f"S_{name}"]) if f"S_{name}" in edges else None
        for name in ROWS
    }
    assert drawn == {name: dot for name, (_, _, dot) in ROWS.items()}


# --- the spelling the jar refuses --------------------------------------------------

#: Each arrow the jar is given, and whether it draws the diagram: ``solid`` in the
#: brackets, in any case and with blanks, loses it; the same arrow without it draws.
SOLID_FORMS = {
    "-[solid]->": False,
    "-[SOLID]->": False,
    "-[ solid ]->": False,
    "-[solid,#777777]->": False,
    "-[Solid,#777777]->": False,
    "-->": True,
    "-[#777777]->": True,
    "-[dashed]->": True,
}


def test_the_jar_loses_the_diagram_on_solid(
    tmp_path: Path, plantuml_command: str
) -> None:
    files = []
    for index, arrow in enumerate(SOLID_FORMS):
        path = tmp_path / f"form{index}.puml"
        path.write_text(
            f'@startuml\nrectangle "A" as A\nrectangle "B" as B\nA {arrow} B\n@enduml\n',
            encoding="utf-8",
        )
        files.append(path)
    subprocess.run(
        [*shlex.split(plantuml_command), "-tsvg", *map(str, files)],
        capture_output=True,
        check=False,
    )
    drawn = {
        arrow: "<!--link A to B-->"
        in path.with_suffix(".svg").read_text(encoding="utf-8")
        for arrow, path in zip(SOLID_FORMS, files, strict=True)
    }
    assert drawn == SOLID_FORMS


# --- a colour name in `style`, which the documentation no longer teaches -------------


def test_the_jar_loses_a_colour_name_and_draws_hash_red(
    tmp_path: Path, plantuml_command: str
) -> None:
    """``red`` in the brackets loses the whole diagram; ``#red`` is drawn red."""
    files = []
    for index, arrow in enumerate(("-[red]->", "-[dotted,#red]->")):
        path = tmp_path / f"name{index}.puml"
        path.write_text(
            f'@startuml\nrectangle "A" as A\nrectangle "B" as B\nA {arrow} B\n@enduml\n',
            encoding="utf-8",
        )
        files.append(path)
    subprocess.run(
        [*shlex.split(plantuml_command), "-tsvg", *map(str, files)],
        capture_output=True,
        check=False,
    )
    lost, red = (path.with_suffix(".svg").read_text(encoding="utf-8") for path in files)
    assert "<!--link A to B-->" not in lost
    assert _look_plantuml(_plantuml_edges(red)["A"]) == ("dotted", "normal", "FF0000")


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
