"""The node looks of ``needs_styles``, drawn by the real engines.

Every row renders on the real engine with its label and colours: the ten shapes, each
with a class fill, text colour and border alone and together, with and without a need
type colour, on a plain node and on a need drawn as a container, by the committed
PlantUML jar and by ``dot``, through a real build, each SVG read back for the label and
the colours asked for, and ``dot`` saying nothing on stderr (a shape it lacks is a box
and a warning there). The shape written per row is pinned by
``test_needflow_styles.py``. ``flow()`` of every class shape, wrapped in a block by its
template, renders on the jar. And a hand-written list of the forms the lowering avoids,
on the engines directly: each loses the PlantUML diagram (a ``diamond`` keyword, a
block on ``usecase``, the fill written after ``line:``, a ``#`` inside ``line:``, four
hex digits) or draws wrong on Graphviz (a bare hex is black; ``box`` without
``rounded`` has square corners).
"""

from __future__ import annotations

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

SHAPES = (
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

#: The class forms: which classes a need carries besides its shape, and the colours
#: the drawing must then show (fill, text, border; ``None`` is not checked).
FORMS = {
    "F": ("f", ("FFDDDD", None, None)),
    "T": ("t", (None, "0000AA", None)),
    "B": ("b", (None, None, "CC0000")),
    "FTB": ("f, t, b", ("FFDDDD", "0000AA", "CC0000")),
}
TYPE_FILL = "BFD8D2"

STYLES = {
    "f": {"node": {"fill": "#FFDDDD"}},
    "t": {"node": {"text": "#0000AA"}},
    "b": {"node": {"border": "#cc0000"}},
    **{f"sh_{shape}": {"node": {"shape": shape}} for shape in SHAPES},
}


def _rows() -> list[tuple[str, str, tuple[str | None, str | None, str | None], bool]]:
    """Each drawn need: its id, its style, the colours it must show, and whether it
    is drawn as a container."""
    rows = []
    for shape in SHAPES:
        for typed in (True, False):
            for form, (classes, colours) in FORMS.items():
                fill = colours[0] or (TYPE_FILL if typed else None)
                rows.append(
                    (
                        f"{shape.upper()}_{form}_{'T' if typed else 'N'}",
                        f"sh_{shape}, {classes}",
                        (fill, colours[1], colours[2]),
                        False,
                    )
                )
            rows.append(
                (
                    f"C_{shape.upper()}_{'T' if typed else 'N'}",
                    f"sh_{shape}, f, t, b",
                    ("FFDDDD", "0000AA", "CC0000"),
                    True,
                )
            )
    return rows


ROWS = _rows()


def _source(engine: str) -> str:
    lines = ["Engine", "======", ""]
    for need_id, style, _colours, container in ROWS:
        directive = "bb" if need_id.endswith("_T") else "nc"
        lines += [
            f".. {directive}:: {need_id}",
            f"   :id: {need_id}",
            f"   :style: {style}",
        ]
        if container:
            lines += ["", "   It holds :np:`(p) a part`."]
        lines.append("")
    lines += [".. needflow::", f"   :engine: {engine}", ""]
    return "\n".join(lines)


def _conf(engine: str) -> str:
    return (
        'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
        'needs_id_regex = ".*"\n'
        "needs_types = [\n"
        '    {"directive": "bb", "title": "BB", "prefix": "BB_", '
        f'"color": "#{TYPE_FILL}", "style": "node"}},\n'
        '    {"directive": "nc", "title": "NC", "prefix": "NC_", "color": "", '
        '"style": "rectangle"},\n'
        "]\n"
        'needs_diagram_template = "{{id}}"\n'
        "needs_views_include_parts = True\n"
        f"needs_styles = {STYLES!r}\n"
        'plantuml_output_format = "svg"\n'
        'graphviz_output_format = "svg"\n'
    )


def _norm(colour: str) -> str:
    colour = colour.lstrip("#").upper()
    return "".join(c * 2 for c in colour) if len(colour) == 3 else colour


def _check(
    body: str, label: str, colours: tuple[str | None, str | None, str | None]
) -> list[str]:
    """What the drawn group *body* of a node lacks: its label, or a colour."""
    problems = []
    if f">{label}<" not in body:
        problems.append("no label")
    fill, text, border = colours
    fills = {
        _norm(c)
        for c in re.findall(
            r'<(?:\w+:)?(?:rect|path|polygon|ellipse)[^>]*\bfill="(#[0-9A-Fa-f]{3,6})"',
            body,
        )
    }
    strokes = {_norm(c) for c in re.findall(r'stroke(?::|=")(#[0-9A-Fa-f]{3,6})', body)}
    texts = {
        _norm(c)
        for c in re.findall(
            rf'<(?:\w+:)?text[^>]*\bfill="(#[0-9A-Fa-f]{{3,6}})"[^>]*>{re.escape(label)}<',
            body,
        )
    }
    if fill and fill not in fills:
        problems.append(f"fill {fill} not in {sorted(fills)}")
    if text and text not in texts:
        problems.append(f"text {text} not in {sorted(texts)}")
    if border and border not in strokes:
        problems.append(f"border {border} not in {sorted(strokes)}")
    return problems


def _plantuml_groups(svg: str) -> dict[str, str]:
    """Each entity's (or block's) drawing in a PlantUML SVG, by entity name."""
    parts = re.split(r"<!--(?:entity|cluster) (\S+)-->", svg)
    return {
        parts[index]: parts[index + 1].split("<!--")[0]
        for index in range(1, len(parts) - 1, 2)
    }


def _graphviz_groups(svg: str) -> dict[str, str]:
    """Each node's (or cluster's) drawing in a dot SVG, by its title."""
    return {
        match["title"]: match["body"]
        for match in re.finditer(
            # the SVG sphinx-needs writes may carry a namespace prefix (``ns0:g``)
            r'<(?:\w+:)?g id="(?:node|clust)\d+" class="(?:node|cluster)">\s*'
            r"<(?:\w+:)?title>(?P<title>[^<]*)</(?:\w+:)?title>(?P<body>.*?)</(?:\w+:)?g>",
            svg,
            re.S,
        )
    }


def _svg(app: SphinxTestApp, prefix: str) -> str:
    [path] = Path(app.outdir, "_images").glob(f"{prefix}*.svg")
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), _conf("plantuml")),
                (Path("index.rst"), _source("plantuml")),
            ],
            "plantuml": True,
        }
    ],
    indirect=True,
)
def test_plantuml_draws_every_row(test_app: Any) -> None:
    test_app.build()
    warnings = build_warnings(test_app)
    # the one thing said: PlantUML has no diamond
    assert len(warnings) == 1 and "diamond" in warnings[0], warnings
    groups = _plantuml_groups(_svg(test_app, "plantuml"))
    problems = {}
    for need_id, _style, colours, container in ROWS:
        if found := _check(groups.get(need_id, ""), need_id, colours):
            problems[need_id] = found
        if container:
            part = f"{need_id}.p"
            if found := _check(groups.get(part, ""), "p", colours):
                problems[part] = found
    assert problems == {}


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), _conf("graphviz")),
                (Path("index.rst"), _source("graphviz")),
            ],
        }
    ],
    indirect=True,
)
def test_graphviz_draws_every_row(test_app: Any) -> None:
    sources: list[str] = []

    def collect(_app: Any, doctree: nodes.document, _docname: str) -> None:
        sources.extend(n["resolved_content"] for n in doctree.findall(NeedflowGraphiz))

    test_app.connect("doctree-resolved", collect, priority=900)
    test_app.build()
    assert build_warnings(test_app) == []
    # Sphinx reads no stderr of a dot run that succeeds; a shape dot lacks is drawn as a
    # box, and only said there
    [source] = sources
    said = subprocess.run(
        ["dot", "-Tsvg"], input=source, capture_output=True, text=True, check=True
    ).stderr
    assert said == ""
    groups = _graphviz_groups(_svg(test_app, "needflow"))
    problems = {}
    for need_id, _style, colours, container in ROWS:
        title = f"cluster_{need_id}" if container else need_id
        if found := _check(groups.get(title, ""), need_id, colours):
            problems[title] = found
        if container:
            part = f"{need_id}.p"
            if found := _check(groups.get(part, ""), "p", colours):
                problems[part] = found
        elif need_id.startswith("ROUNDED_") and not re.search(
            r'<(?:\w+:)?path[^>]*d="M[^"]*C', groups.get(title, "")
        ):
            # rounded corners are drawn as curves, a box's square ones as a polygon
            problems[title] = ["not rounded"]
    assert problems == {}


# --- flow() wrapped in a block by its template -------------------------------------


def _wrapped_flow_project() -> list[tuple[Path, str]]:
    """A need of each class shape; a needuml and a needarch wrapping ``flow()`` of the
    ``circle`` one in ``{ ... }``, and a needuml wrapping ``flow()`` of each."""
    needs = "".join(
        f".. nc:: W_{shape.upper()}\n   :id: W_{shape.upper()}\n"
        f"   :style: sh_{shape}, f, t, b\n\n"
        for shape in SHAPES
    )
    every = "".join(
        f'   {{{{flow("W_{shape.upper()}")}}}} {{\n'
        f'   card "in" as IN_{shape.upper()}\n   }}\n'
        for shape in SHAPES
    )
    index = (
        "Wrapped\n=======\n\n"
        + needs
        + ".. needuml::\n\n"
        + '   {{flow("W_CIRCLE")}} {\n   card "in" as IN_UML\n   }\n\n'
        + ".. nc:: Holder\n   :id: HOLDER\n\n   .. needarch::\n\n"
        + '      {{flow("W_CIRCLE")}} {\n      card "in" as IN_ARCH\n      }\n\n'
        + ".. needuml::\n\n"
        + every
    )
    return [(Path("conf.py"), _conf("plantuml")), (Path("index.rst"), index)]


@pytest.mark.parametrize(
    "test_app",
    [{"buildername": "html", "files": _wrapped_flow_project(), "plantuml": True}],
    indirect=True,
)
def test_plantuml_draws_flow_of_every_class_shape_wrapped_in_a_block(
    test_app: Any,
) -> None:
    test_app.build()
    warnings = build_warnings(test_app)
    # the one thing said: PlantUML has no diamond
    assert len(warnings) == 1 and "diamond" in warnings[0], warnings
    svgs = sorted(Path(test_app.outdir, "_images").glob("plantuml*.svg"))
    assert len(svgs) == 3, svgs
    drawn: set[str] = set()
    for svg in svgs:
        drawn |= set(_plantuml_groups(svg.read_text(encoding="utf-8")))
    expected = {"IN_UML", "IN_ARCH", "W_CIRCLE"}
    expected |= {f"{kind}_{shape.upper()}" for kind in ("W", "IN") for shape in SHAPES}
    assert expected - drawn == set()


# --- the forms the lowering avoids ---------------------------------------------------

#: Each PlantUML form the lowering avoids, and the form it writes instead.
PLANTUML_AVOIDED = {
    "diamond-keyword": ('diamond "A" as A', 'rectangle "A" as A'),
    "block-on-usecase": (
        'usecase "A" as A {\nrectangle "P" as P\n}\nB --> P',
        'rectangle "A" as A {\nrectangle "P" as P\n}\nB --> P',
    ),
    "fill-after-line": (
        'database "A" as A #line:CC0000;FFDDDD',
        'database "A" as A #FFDDDD;line:CC0000',
    ),
    "hash-inside-line": (
        'database "A" as A #FFDDDD;line:#CC0000',
        'database "A" as A #FFDDDD;line:CC0000',
    ),
    "hash-inside-text": (
        'database "A" as A #FFDDDD;text:#0000AA',
        'database "A" as A #FFDDDD;text:0000AA',
    ),
    "four-digits": ('database "A" as A #F008', 'database "A" as A #FF0000'),
}


def _draws(svg: str) -> bool:
    """Whether a PlantUML SVG draws the node ``A``, rather than an error."""
    return "A" in _plantuml_groups(svg)


def test_plantuml_loses_the_diagram_on_each_avoided_form(
    tmp_path: Path, plantuml_command: str
) -> None:
    files = []
    for name, (avoided, written) in PLANTUML_AVOIDED.items():
        for arm, line in (("avoided", avoided), ("written", written)):
            path = tmp_path / f"{name}-{arm}.puml"
            path.write_text(
                f'@startuml\nrectangle "B" as B\n{line}\nB --> A\n@enduml\n'
                if "B -->" not in line
                else f'@startuml\nrectangle "B" as B\n{line}\n@enduml\n',
                encoding="utf-8",
            )
            files.append(path)
    subprocess.run(
        [*shlex.split(plantuml_command), "-tsvg", *map(str, files)],
        capture_output=True,
        check=False,
    )
    drawn = {
        path.stem: _draws(path.with_suffix(".svg").read_text(encoding="utf-8"))
        for path in files
    }
    assert drawn == {
        f"{name}-{arm}": arm == "written"
        for name in PLANTUML_AVOIDED
        for arm in ("avoided", "written")
    }


def _dot(tmp_path: Path, name: str, node: str) -> tuple[str, str]:
    path = tmp_path / f"{name}.dot"
    path.write_text(f'digraph g {{\n"A" [label="A", {node}];\n}}\n', encoding="utf-8")
    result = subprocess.run(
        ["dot", "-Tsvg", str(path)], capture_output=True, text=True, check=True
    )
    return _graphviz_groups(result.stdout)["A"], result.stderr


def test_graphviz_draws_a_bare_hex_black(tmp_path: Path) -> None:
    written, said = _dot(tmp_path, "written", 'style="filled", fillcolor="#FFDDDD"')
    assert 'fill="#ffdddd"' in written.lower() and said == ""
    avoided, said = _dot(tmp_path, "bare", 'style="filled", fillcolor="FFDDDD"')
    assert 'fill="#000000"' in avoided and "FFDDDD" in said


def test_graphviz_rounds_a_box_only_with_the_rounded_style(tmp_path: Path) -> None:
    rounded, _ = _dot(tmp_path, "rounded", 'shape="box", style="rounded"')
    square, _ = _dot(tmp_path, "box", 'shape="box"')
    assert re.search(r'<path[^>]*d="M[^"]*C', rounded)
    assert "<path" not in square and "<polygon" in square
