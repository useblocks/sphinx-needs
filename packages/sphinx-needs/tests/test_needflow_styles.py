"""A style class's node look, as the diagrams draw it.

``needs_styles`` says what a class means for a diagram node (``fill``, ``text``,
``border``, ``shape``); a need's ``style`` names its classes. These tests read the
diagram source each engine is handed -- a needflow on PlantUML and on Graphviz, and the
``flow()`` of a needuml and a needarch -- and hold, one cell each: every property on
every form a need is drawn in (a plain node, a need drawn as a container, a part), the
order the property is decided in, the routes by which ``style`` gets its value, that a
project without an entry draws byte for byte what it drew, and that a stylesheet edit
re-renders without reading a source.

One project (:data:`CELLS`), built once (:func:`cells`); a second for the routes of
``style`` (:data:`ROUTES`). The real engines draw the same rows in
``test_styles_engines.py``.
"""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp
from sphinxcontrib.plantuml import plantuml

from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs_testkit import (
    build_warnings,
    copy_srcdir_to_tmpdir,
    create_src_files_in_tmpdir,
    make_plantuml_inert,
)

TESTS = Path(__file__).parent

#: The ten shape names, and the PlantUML keyword and Graphviz shape each is drawn as.
SHAPES = {
    "rectangle": ("rectangle", "rectangle"),
    "rounded": ("card", "box"),
    "circle": ("usecase", "circle"),
    "ellipse": ("usecase", "ellipse"),
    "diamond": ("rectangle", "diamond"),
    "hexagon": ("hexagon", "hexagon"),
    "cylinder": ("database", "cylinder"),
    "document": ("file", "note"),
    "folder": ("folder", "folder"),
    "box3d": ("node", "box3d"),
}

#: The PlantUML keyword of each shape on a need that may hold a block: a need drawn
#: with a part inside it in a needflow, and every ``flow()``. A keyword that cannot
#: hold one (``usecase``) is a ``rectangle`` there.
CONTAINER = {
    "rectangle": "rectangle",
    "rounded": "card",
    "circle": "rectangle",
    "ellipse": "rectangle",
    "diamond": "rectangle",
    "hexagon": "hexagon",
    "cylinder": "database",
    "document": "file",
    "folder": "folder",
    "box3d": "node",
}

STYLES = {
    "fill": {"node": {"fill": "#FFDDDD"}},
    "fill2": {"node": {"fill": "#DDEEFF"}},
    "text": {"node": {"text": "#0000AA"}},
    "border": {"node": {"border": "#CC0000"}},
    **{f"sh_{shape}": {"node": {"shape": shape}} for shape in SHAPES},
}

CONF = f"""\
extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]
needs_id_regex = ".*"
needs_types = [
    {{"directive": "bb", "title": "BB", "prefix": "BB_", "color": "#BFD8D2", "style": "agent"}},
    {{"directive": "nc", "title": "NC", "prefix": "NC_", "color": "", "style": "rectangle"}},
]
needs_diagram_template = "{{{{id}}}}"
needs_views_include_parts = True
needs_styles = {STYLES!r}
needs_graphviz_styles = {{"dashed": {{"node": {{"style": "dashed"}}}}}}
"""


def _need(directive: str, need_id: str, style: str | None, content: str = "") -> str:
    lines = [f".. {directive}:: {need_id}", f"   :id: {need_id}"]
    if style is not None:
        lines.append(f"   :style: {style}")
    if content:
        lines += ["", f"   {content}"]
    return "\n".join(lines) + "\n\n"


CELL_NEEDS = (
    _need("nc", "F", "fill")
    + _need("nc", "T", "text")
    + _need("nc", "B", "border")
    + _need("nc", "FTB", "fill, text, border")
    + _need("bb", "TYPE_FILL", "fill")
    + _need("bb", "TYPE_TEXT", "text")
    + "".join(_need("bb", f"S_{shape.upper()}", f"sh_{shape}") for shape in SHAPES)
    + _need("nc", "LAST1", "fill, fill2")
    + _need("nc", "LAST2", "fill2, fill")
    + _need("nc", "REPEAT", "fill, fill2, fill")
    + _need("bb", "BUILTIN", "red")
    + _need("bb", "PLAIN", None)
    + _need(
        "bb",
        "PARTS",
        "fill, text, border, sh_cylinder",
        "It has :np:`(a) one part` and :np:`(b) another`.",
    )
    + _need("bb", "NOBLOCK", "sh_circle", "It has :np:`(a) one part`.")
    + _need("bb", "DIABLOCK", "sh_diamond", "It has :np:`(a) one part`.")
    + _need(
        "bb",
        "CHILDBLOCK",
        "sh_circle",
        ".. nc:: CHILDBLOCK_KID\n      :id: CHILDBLOCK_KID",
    )
    + "".join(
        _need("bb", f"C_{shape.upper()}", f"sh_{shape}", "It has :np:`(a) one part`.")
        for shape in SHAPES
    )
)


def _flows(options: str = "") -> str:
    """A needflow on each engine, each in a container named after it."""
    out = ""
    for engine in ("plantuml", "graphviz"):
        out += f".. container:: {engine}\n\n   .. needflow::\n      :engine: {engine}\n"
        out += '      :filter: docname == "cells"\n'
        out += "".join(f"      {line}\n" for line in options.splitlines())
        out += "\n"
    return out


UML_NEEDS = (
    _need("nc", "UF", "fill")
    + _need("nc", "UT", "text")
    + _need("nc", "UB", "border")
    + _need("bb", "US", "sh_cylinder")
    + _need("bb", "UTYPE", None)
    + _need("bb", "UFTB", "fill, text, border")
    + _need("bb", "UBC", "border")
    + "".join(_need("bb", f"U_{shape.upper()}", f"sh_{shape}") for shape in SHAPES)
)
FLOW_IDS = (
    "UF",
    "UT",
    "UB",
    "US",
    "UTYPE",
    "UFTB",
    "UBC",
    *(f"U_{shape.upper()}" for shape in SHAPES),
)
FLOW_CALLS = "".join(f'{{{{flow("{need_id}")}}}}\n' for need_id in FLOW_IDS)
UML = (
    "Uml\n===\n\n"
    + UML_NEEDS
    + ".. container:: needuml\n\n   .. needuml::\n\n"
    + "".join(f"      {line}\n" for line in FLOW_CALLS.splitlines())
    + "\n.. bb:: Arch holder\n   :id: ARCH\n\n"
    + "   .. container:: needarch\n\n      .. needarch::\n\n"
    + "".join(f"         {line}\n" for line in FLOW_CALLS.splitlines())
)

CELLS = {
    "conf.py": CONF,
    "index.rst": "Index\n=====\n\n.. toctree::\n\n   cells\n   bordered\n"
    "   highlighted\n   twice\n   dashed\n   uml\n",
    "cells.rst": "Cells\n=====\n\n" + CELL_NEEDS + _flows(),
    "bordered.rst": "Bordered\n========\n\n" + _flows(":border_color: 00FF00"),
    "highlighted.rst": "Highlighted\n===========\n\n"
    + _flows(':border_color: 00FF00\n:highlight: id in ["FTB", "PARTS"]'),
    "twice.rst": "Twice\n=====\n\n" + _flows(),
    "dashed.rst": "Dashed\n======\n\n.. container:: graphviz\n\n   .. needflow::\n"
    '      :engine: graphviz\n      :config: dashed\n      :filter: docname == "cells"\n',
    "uml.rst": UML,
}


# --- building and reading ------------------------------------------------------------


def capture(app: SphinxTestApp) -> dict[str, list[str]]:
    """Each diagram source as the page is written, by page and container
    (``cells/plantuml``), in document order."""
    sources: dict[str, list[str]] = {}

    def collect(_app: Any, doctree: nodes.document, docname: str) -> None:
        for container in doctree.findall(nodes.container):
            name = f"{docname}/{container['classes'][0]}"
            for node in container.findall(NeedflowGraphiz):
                sources.setdefault(name, []).append(node["resolved_content"])
            for node in container.findall(plantuml):
                sources.setdefault(name, []).append(node["uml"])

    app.connect("doctree-resolved", collect, priority=900)
    return sources


def every_source(app: SphinxTestApp) -> list[str]:
    """Every diagram source of the build, in the order the pages are written."""
    sources: list[str] = []

    def collect(_app: Any, doctree: nodes.document, docname: str) -> None:
        for node in doctree.findall(NeedflowGraphiz):
            sources.append(f"{docname}: {node['resolved_content']}")
        for node in doctree.findall(plantuml):
            sources.append(f"{docname}: {node['uml']}")

    app.connect("doctree-resolved", collect, priority=900)
    return sources


@dataclass
class Build:
    sources: dict[str, list[str]]
    warnings: list[str]
    read: list[str]


def build(srcdir: Path, *, freshenv: bool = True) -> Build:
    app = SphinxTestApp(
        "html",
        srcdir=srcdir,
        freshenv=freshenv,
        status=io.StringIO(),
        warning=io.StringIO(),
    )
    try:
        if getattr(app.config, "plantuml", None) == "plantuml":
            make_plantuml_inert(app)
        read: list[str] = []
        app.connect(
            "env-before-read-docs", lambda _a, _e, docnames: read.extend(docnames)
        )
        sources = capture(app)
        app.build()
        return Build(sources, build_warnings(app), sorted(read))
    finally:
        app.cleanup()


# `scope="session"`, though only this module reads it, and the same for `routes`: a
# module-scoped fixture is torn down whenever a worker's next test is in another module, so
# under `--dist worksteal` each return to this module rebuilt the project (see
# `test_needflow_show_parts.py`'s `built`, where that cost the most). Nothing needs the
# teardown: `build()` cleans the application up before it returns, and the tests only
# read what it returns.
@pytest.fixture(scope="session")
def cells(tmp_path_factory: pytest.TempPathFactory) -> Build:
    files = [(Path(name), text) for name, text in CELLS.items()]
    return build(create_src_files_in_tmpdir(files, tmp_path_factory.mktemp("cells")))


_PUML_NODE = re.compile(
    r'^(?P<keyword>\S+) "(?P<text>[^"]*)" as (?P<entity>[^\s{\[]+)'
    r"(?: \[\[[^\]]*\]\])?(?: (?P<colours>#[^\s{]+))?(?P<block> ?\{)?$"
)


@dataclass(frozen=True)
class PumlNode:
    keyword: str
    colours: str
    block: bool


def puml_nodes(source: str) -> dict[str, PumlNode]:
    """Each node line of a PlantUML source, by entity name."""
    found = {}
    for line in source.splitlines():
        if match := _PUML_NODE.match(line.strip()):
            found[match["entity"]] = PumlNode(
                match["keyword"], match["colours"] or "", bool(match["block"])
            )
    return found


_DOT_NODE = re.compile(r'^\s*"(?P<id>[^"]+)" \[(?P<params>.*)\];$')
_DOT_PARAM = re.compile(
    r'\b(shape|style|fillcolor|fontcolor|color)=("(?:[^"\\]|\\.)*"|\w+)'
)
_DOT_CLUSTER = re.compile(r'^\s*subgraph "cluster_(?P<id>[^"]+)" \{$')
_DOT_CLUSTER_PARAM = re.compile(r"^  (?P<key>\w+)=(?P<value>.*);$")


def _unquote(value: str) -> str:
    return value[1:-1] if value.startswith('"') else value


def dot_nodes(source: str) -> dict[str, dict[str, str]]:
    """The look of each node of a dot source (``shape``, ``style``, ``fillcolor``,
    ``fontcolor``, ``color``), by need id; a cluster as ``cluster_<id>``."""
    found: dict[str, dict[str, str]] = {}
    lines = source.splitlines()
    for index, line in enumerate(lines):
        if match := _DOT_CLUSTER.match(line):
            params: dict[str, str] = {}
            for inner in lines[index + 1 :]:
                if not (param := _DOT_CLUSTER_PARAM.match(inner)):
                    break
                if param["key"] in {
                    "shape",
                    "style",
                    "fillcolor",
                    "fontcolor",
                    "color",
                }:
                    params[param["key"]] = _unquote(param["value"])
            found[f"cluster_{match['id']}"] = params
        elif match := _DOT_NODE.match(line):
            rest = match["params"]
            # the label comes first and is free text; the look follows the tooltip
            rest = rest[rest.find("tooltip=") :] if "tooltip=" in rest else rest
            found[match["id"]] = {
                key: _unquote(value) for key, value in _DOT_PARAM.findall(rest)
            }
    return found


def puml(built: Build, name: str, index: int = 0) -> dict[str, PumlNode]:
    return puml_nodes(built.sources[name][index])


def dot(built: Build, name: str) -> dict[str, dict[str, str]]:
    [source] = built.sources[name]
    return dot_nodes(source)


# --- PlantUML needflow ---------------------------------------------------------------


def test_plantuml_fill(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["F"] == PumlNode("rectangle", "#FFDDDD", False)


def test_plantuml_text(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["T"] == PumlNode(
        "rectangle", "#text:0000AA", False
    )


def test_plantuml_border(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["B"] == PumlNode(
        "rectangle", "#line:CC0000", False
    )


def test_plantuml_fill_text_and_border_together(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["FTB"] == PumlNode(
        "rectangle", "#FFDDDD;line:CC0000;text:0000AA", False
    )


@pytest.mark.parametrize("shape", SHAPES)
def test_plantuml_shape(cells: Build, shape: str) -> None:
    keyword = SHAPES[shape][0]
    assert puml(cells, "cells/plantuml")[f"S_{shape.upper()}"] == PumlNode(
        keyword, "#BFD8D2", False
    )


def test_plantuml_draws_a_diamond_as_a_rectangle_and_says_so_once(
    cells: Build,
) -> None:
    """Two needflows draw the diamond (``cells`` and ``twice``): one warning."""
    said = [w for w in cells.warnings if "diamond" in w]
    assert len(said) == 1, cells.warnings
    assert "rectangle" in said[0] and said[0].endswith("[needs.needflow]"), said
    assert puml(cells, "twice/plantuml")["S_DIAMOND"].keyword == "rectangle"


def test_plantuml_part_takes_its_needs_fill_text_and_border_not_its_shape(
    cells: Build,
) -> None:
    drawn = puml(cells, "cells/plantuml")
    for part in ("PARTS.a", "PARTS.b"):
        assert drawn[part] == PumlNode(
            "rectangle", "#FFDDDD;line:CC0000;text:0000AA", False
        ), part


def test_plantuml_container_takes_a_class_shape_that_holds_a_block(
    cells: Build,
) -> None:
    assert puml(cells, "cells/plantuml")["PARTS"] == PumlNode(
        "database", "#FFDDDD;line:CC0000;text:0000AA", True
    )


def test_plantuml_container_whose_shape_cannot_hold_a_block_is_a_rectangle(
    cells: Build,
) -> None:
    drawn = puml(cells, "cells/plantuml")
    assert drawn["NOBLOCK"] == PumlNode("rectangle", "#BFD8D2", True)
    assert drawn["DIABLOCK"] == PumlNode("rectangle", "#BFD8D2", True)
    # the same class on a plain node keeps its keyword
    assert drawn["S_CIRCLE"].keyword == "usecase"


def test_plantuml_container_of_child_needs_whose_shape_cannot_hold_a_block(
    cells: Build,
) -> None:
    """A need holding a child need, and no part, opens a block too."""
    drawn = puml(cells, "cells/plantuml")
    assert drawn["CHILDBLOCK"] == PumlNode("rectangle", "#BFD8D2", True)
    assert drawn["CHILDBLOCK_KID"] == PumlNode("rectangle", "", False)


@pytest.mark.parametrize("shape", SHAPES)
def test_plantuml_container_of_each_shape(cells: Build, shape: str) -> None:
    """The keyword written for a need of each class shape drawn with a part inside it
    (the table's container column)."""
    assert puml(cells, "cells/plantuml")[f"C_{shape.upper()}"] == PumlNode(
        CONTAINER[shape], "#BFD8D2", True
    )


# --- Graphviz needflow ---------------------------------------------------------------


def test_graphviz_fill(cells: Build) -> None:
    assert dot(cells, "cells/graphviz")["F"] == {
        "shape": "rectangle",
        "style": "filled",
        "fillcolor": "#FFDDDD",
    }


def test_graphviz_text(cells: Build) -> None:
    assert dot(cells, "cells/graphviz")["T"] == {
        "shape": "rectangle",
        "fontcolor": "#0000AA",
    }


def test_graphviz_border(cells: Build) -> None:
    assert dot(cells, "cells/graphviz")["B"] == {
        "shape": "rectangle",
        "color": "#CC0000",
    }


def test_graphviz_fill_text_and_border_together(cells: Build) -> None:
    assert dot(cells, "cells/graphviz")["FTB"] == {
        "shape": "rectangle",
        "style": "filled",
        "fillcolor": "#FFDDDD",
        "fontcolor": "#0000AA",
        "color": "#CC0000",
    }


@pytest.mark.parametrize("shape", SHAPES)
def test_graphviz_shape(cells: Build, shape: str) -> None:
    expected = {
        "shape": SHAPES[shape][1],
        "style": "rounded,filled" if shape == "rounded" else "filled",
        "fillcolor": "#BFD8D2",
    }
    assert dot(cells, "cells/graphviz")[f"S_{shape.upper()}"] == expected


def test_graphviz_cluster_takes_fill_text_and_border(cells: Build) -> None:
    assert dot(cells, "cells/graphviz")["cluster_PARTS"] == {
        "shape": "agent",
        "style": "filled",
        "fillcolor": "#FFDDDD",
        "fontcolor": "#0000AA",
        "color": "#CC0000",
    }


def test_graphviz_cluster_ignores_the_class_shape(cells: Build) -> None:
    drawn = dot(cells, "cells/graphviz")
    assert drawn["cluster_NOBLOCK"] == {
        "shape": "agent",
        "style": "filled",
        "fillcolor": "#BFD8D2",
    }
    assert drawn["cluster_PARTS"]["shape"] == "agent"


def test_graphviz_part_takes_its_needs_fill_text_and_border_not_its_shape(
    cells: Build,
) -> None:
    drawn = dot(cells, "cells/graphviz")
    for part in ("PARTS.a", "PARTS.b"):
        assert drawn[part] == {
            "shape": "rectangle",
            "style": "filled",
            "fillcolor": "#FFDDDD",
            "fontcolor": "#0000AA",
            "color": "#CC0000",
        }, part


def test_graphviz_a_configured_node_style_is_kept_beside_the_shapes_and_the_fill(
    cells: Build,
) -> None:
    """A style on a node replaces the configured one, so it is merged with it."""
    drawn = dot(cells, "dashed/graphviz")
    assert drawn["S_ROUNDED"]["style"] == "dashed,rounded,filled"
    assert drawn["F"]["style"] == "dashed,filled"
    # no fill and no rounded shape: no style on the node, the configured one applies
    assert "style" not in drawn["T"]
    assert "style" not in drawn["B"]


# --- the order -----------------------------------------------------------------------


def test_order_the_class_fill_is_above_the_types_colour(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["TYPE_FILL"] == PumlNode(
        "agent", "#FFDDDD", False
    )
    assert dot(cells, "cells/graphviz")["TYPE_FILL"]["fillcolor"] == "#FFDDDD"


def test_order_a_class_text_keeps_the_types_colour(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["TYPE_TEXT"] == PumlNode(
        "agent", "#BFD8D2;text:0000AA", False
    )
    assert dot(cells, "cells/graphviz")["TYPE_TEXT"] == {
        "shape": "box",
        "style": "filled",
        "fillcolor": "#BFD8D2",
        "fontcolor": "#0000AA",
    }


def test_order_the_class_shape_is_above_the_types_style(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["S_CYLINDER"].keyword == "database"
    assert puml(cells, "cells/plantuml")["PLAIN"].keyword == "agent"
    assert dot(cells, "cells/graphviz")["S_CYLINDER"]["shape"] == "cylinder"
    assert dot(cells, "cells/graphviz")["PLAIN"]["shape"] == "box"


def test_order_a_class_border_is_below_border_color(cells: Build) -> None:
    drawn = puml(cells, "bordered/plantuml")
    assert drawn["B"] == PumlNode("rectangle", "#line:00FF00", False)
    assert drawn["FTB"] == PumlNode(
        "rectangle", "#FFDDDD;line:00FF00;text:0000AA", False
    )
    assert dot(cells, "bordered/graphviz")["FTB"]["color"] == "#00FF00"
    # and on a cluster: PARTS has a class border
    assert dot(cells, "bordered/graphviz")["cluster_PARTS"]["color"] == "#00FF00"


def test_order_border_color_is_below_highlight(cells: Build) -> None:
    drawn = puml(cells, "highlighted/plantuml")
    assert drawn["FTB"] == PumlNode(
        "rectangle", "#FFDDDD;line:FF0000;text:0000AA", False
    )
    assert drawn["B"] == PumlNode("rectangle", "#line:00FF00", False)
    assert dot(cells, "highlighted/graphviz")["FTB"] == {
        "shape": "rectangle",
        "style": "filled",
        "fillcolor": "#FFDDDD",
        "fontcolor": "#0000AA",
        "color": "red",
    }
    # and on a cluster: PARTS has a class border, and is highlighted too
    assert dot(cells, "highlighted/graphviz")["cluster_PARTS"]["color"] == "red"


def test_order_the_last_class_wins(cells: Build) -> None:
    drawn = puml(cells, "cells/plantuml")
    assert drawn["LAST1"].colours == "#DDEEFF"
    assert drawn["LAST2"].colours == "#FFDDDD"
    assert dot(cells, "cells/graphviz")["LAST1"]["fillcolor"] == "#DDEEFF"


def test_order_a_repeated_class_counts_once(cells: Build) -> None:
    assert puml(cells, "cells/plantuml")["REPEAT"].colours == "#DDEEFF"
    assert dot(cells, "cells/graphviz")["REPEAT"]["fillcolor"] == "#DDEEFF"


def test_a_builtin_class_without_an_entry_draws_as_before(cells: Build) -> None:
    drawn = puml(cells, "cells/plantuml")
    assert drawn["BUILTIN"] == drawn["PLAIN"] == PumlNode("agent", "#BFD8D2", False)
    graph = dot(cells, "cells/graphviz")
    assert graph["BUILTIN"] == graph["PLAIN"]


# --- flow() in needuml and needarch --------------------------------------------------


@pytest.mark.parametrize("where", ["needuml", "needarch"])
@pytest.mark.parametrize(
    "need_id,expected",
    [
        ("UF", PumlNode("rectangle", "#FFDDDD", False)),
        ("UT", PumlNode("rectangle", "#text:0000AA", False)),
        ("UB", PumlNode("rectangle", "#line:CC0000", False)),
        ("US", PumlNode("database", "#BFD8D2", False)),
        ("UTYPE", PumlNode("agent", "#BFD8D2", False)),
        # the class fill above the type's colour, then the border, then the text
        ("UFTB", PumlNode("agent", "#FFDDDD;line:CC0000;text:0000AA", False)),
        # a class that sets a border alone keeps the type's colour as the fill
        ("UBC", PumlNode("agent", "#BFD8D2;line:CC0000", False)),
    ],
    ids=[
        "fill",
        "text",
        "border",
        "shape",
        "type",
        "fill-border-text-on-a-colour",
        "border-on-a-colour",
    ],
)
def test_flow(cells: Build, where: str, need_id: str, expected: PumlNode) -> None:
    assert puml(cells, f"uml/{where}")[need_id] == expected


@pytest.mark.parametrize("where", ["needuml", "needarch"])
@pytest.mark.parametrize("shape", SHAPES)
def test_flow_draws_a_class_shape_as_a_need_that_may_hold_a_block(
    cells: Build, where: str, shape: str
) -> None:
    """``flow()`` cannot know whether its template writes a block after it, so a
    ``circle`` or ``ellipse`` is a ``rectangle`` there, as the container column says."""
    assert puml(cells, f"uml/{where}")[f"U_{shape.upper()}"] == PumlNode(
        CONTAINER[shape], "#BFD8D2", False
    )


# --- the routes by which ``style`` gets its value -------------------------------------

ROUTE_CLASSES = {
    "r_opt": "#000001",
    "r_default": "#000002",
    "r_type": "#000003",
    "r_pred": "#000004",
    "r_ext": "#000005",
    "r_var": "#000006",
    "r_imp": "#000007",
    "ext_cls": "#000008",
    "rec_cls": "#000009",
}

ROUTES_TOML = """\
[needs]
id_regex = ".*"
variant_options = ["style"]
diagram_template = "{{id}}"

[needs.fields.style]
default = "r_default"
predicates = [['status == "pred"', "r_pred"]]

[[needs.types]]
directive = "req"
title = "Req"
prefix = "R_"
color = ""
style = "rectangle"

[[needs.types]]
directive = "spec"
title = "Spec"
prefix = "S_"
color = ""
style = "rectangle"
[needs.types.fields.style]
default = "r_type"

[[needs.external_needs]]
json_path = "ext.json"
base_url = "http://example.org"
""" + "".join(
    f'\n[needs.styles.{name}]\nnode = {{ fill = "{fill}" }}\n'
    for name, fill in ROUTE_CLASSES.items()
)


def _record(need_id: str, style: str) -> str:
    return json.dumps(
        {
            "current_version": "1.0",
            "versions": {
                "1.0": {
                    "needs": {
                        need_id: {
                            "id": need_id,
                            "type": "req",
                            "title": need_id,
                            "style": style,
                            "status": "open",
                        }
                    }
                }
            },
        }
    )


ROUTES = {
    "conf.py": 'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
    'needs_from_toml = "ubproject.toml"\n',
    "ubproject.toml": ROUTES_TOML,
    "ext.json": _record("EXT_1", "ext_cls"),
    "imp.json": _record("IMP_1", "rec_cls"),
    "index.rst": "Routes\n======\n\n"
    ".. req:: option\n   :id: RT_OPT\n   :style: r_opt\n\n"
    ".. req:: field default\n   :id: RT_DEFAULT\n\n"
    ".. spec:: type default\n   :id: RT_TYPE\n\n"
    ".. req:: predicate\n   :id: RT_PRED\n   :status: pred\n\n"
    ".. req:: needextend\n   :id: RT_EXT\n   :style: before\n\n"
    ".. needextend:: RT_EXT\n   :style: r_ext\n\n"
    ".. req:: variant\n   :id: RT_VAR\n   :status: open\n"
    '   :style: <<[status == "open"]: r_var, r_else>>\n\n'
    ".. needimport:: imp.json\n   :style: r_imp\n   :id_prefix: I_\n\n"
    ".. container:: plantuml\n\n   .. needflow::\n\n",
}


@pytest.fixture(scope="session")  # session-scoped for the reason given above `cells`
def routes(tmp_path_factory: pytest.TempPathFactory) -> Build:
    files = [(Path(name), text) for name, text in ROUTES.items()]
    return build(create_src_files_in_tmpdir(files, tmp_path_factory.mktemp("routes")))


@pytest.mark.parametrize(
    "need_id,fill",
    [
        ("RT_OPT", "000001"),
        ("RT_DEFAULT", "000002"),
        ("RT_TYPE", "000003"),
        ("RT_PRED", "000004"),
        ("RT_EXT", "000005"),
        ("RT_VAR", "000006"),
        ("I_IMP_1", "000007"),
    ],
    ids=[
        "option",
        "field-default",
        "type-default",
        "predicate",
        "needextend",
        "variant",
        "needimport",
    ],
)
def test_route(routes: Build, need_id: str, fill: str) -> None:
    assert puml(routes, "index/plantuml")[need_id] == PumlNode(
        "rectangle", f"#{fill}", False
    )


def test_route_an_external_need_as_it_is_today(routes: Build) -> None:
    """An external need's ``style`` is not read from its record (``ext_cls`` is
    dropped), so it takes the field default, as every need without one does."""
    assert puml(routes, "index/plantuml")["EXT_1"] == PumlNode(
        "rectangle", "#000002", False
    )


# --- nothing moves without an entry --------------------------------------------------

#: Existing projects of the suite that draw needflows, needumls and needarchs.
EXISTING = [
    "doc_needflow",
    "doc_needflow_incl_child_needs",
    "doc_needs_external_needs",
    "doc_needarch",
    "doc_needarch_jinja_func_need",
    "doc_needuml",
    "doc_needuml_jinja_func_flow",
    "doc_github_issue_1664",
    "doc_filter_this_doc_diagrams",
    "arch_doc",
]

#: The arms: no stylesheet, an empty one, and one whose classes no need names.
ARMS = {
    "none": None,
    "empty": {},
    "unmatched": {
        "zz_never_named": {
            "node": {
                "fill": "#123456",
                "text": "#654321",
                "border": "#ABCDEF",
                "shape": "cylinder",
            }
        }
    },
}


def _sources(srcdir: Path, overrides: dict[str, Any]) -> tuple[list[str], list[str]]:
    app = SphinxTestApp(
        "html",
        srcdir=srcdir,
        freshenv=True,
        confoverrides=overrides,
        status=io.StringIO(),
        warning=io.StringIO(),
    )
    try:
        if getattr(app.config, "plantuml", None) == "plantuml":
            make_plantuml_inert(app)
        sources = every_source(app)
        app.build()
        return sources, build_warnings(app)
    finally:
        app.cleanup()


@pytest.mark.parametrize("engine", ["plantuml", "graphviz"])
@pytest.mark.parametrize("project", EXISTING)
def test_the_equation_an_unmatched_stylesheet_draws_what_none_does(
    tmp_path: Path, project: str, engine: str
) -> None:
    """Every diagram source of the project is the same with no stylesheet, an empty
    one and one naming classes no need carries, and so are the warnings."""
    results = {}
    for arm, styles in ARMS.items():
        srcdir = copy_srcdir_to_tmpdir(
            Path("doc_test") / project, tmp_path / arm, relative_to=TESTS
        )
        overrides: dict[str, Any] = {"needs_flow_engine": engine}
        if styles is not None:
            overrides["needs_styles"] = styles
        results[arm] = _sources(srcdir, overrides)
    sources, warnings = results["none"]
    assert sources, f"{project} draws no diagram"
    for arm in ("empty", "unmatched"):
        assert results[arm][0] == sources, arm
        assert results[arm][1] == warnings, arm


# --- a stylesheet-only edit ----------------------------------------------------------

EDIT_CONF = """\
extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]
needs_id_regex = ".*"
needs_diagram_template = "{{{{id}}}}"
needs_styles = {{"alert": {{"node": {{"fill": "{fill}"}}}}}}
"""
EDIT_INDEX = """\
Edit
====

.. req:: A
   :id: A
   :style: alert

.. container:: plantuml

   .. needflow::

.. container:: needuml

   .. needuml::

      {{flow("A")}}
"""


def test_a_stylesheet_edit_redraws_without_reading_a_source(tmp_path: Path) -> None:
    srcdir = create_src_files_in_tmpdir(
        [
            (Path("conf.py"), EDIT_CONF.format(fill="#FFDDDD")),
            (Path("index.rst"), EDIT_INDEX),
        ],
        tmp_path,
    )
    first = build(srcdir)
    assert first.read == ["index"]
    assert puml(first, "index/plantuml")["A"].colours == "#FFDDDD"
    (srcdir / "conf.py").write_text(EDIT_CONF.format(fill="#FFEEDD"), encoding="utf-8")
    second = build(srcdir, freshenv=False)
    assert second.read == []
    assert puml(second, "index/plantuml")["A"].colours == "#FFEEDD"
    assert puml(second, "index/needuml")["A"].colours == "#FFEEDD"
