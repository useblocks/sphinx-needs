"""A ``style`` token that holds a no-break space is an unknown token, on every engine.

Only the six ASCII blanks of :data:`~sphinx_needs._styles.BLANKS` are trimmed from a
token of a link type's ``style`` (the shared case ``style-tokens-are-trimmed-of-blanks-
alone`` of ``tests/fixtures/link_look_conformance.toml`` pins it for the link look). A
token with a no-break space (U+00A0) at either end, or inside it, is therefore no line
word and no colour, and each engine treats it as it treats any other unknown token,
here ``wobbly`` (#2657):

- **Graphviz** warns ``Unknown link style ... for graphviz engine`` naming the token
  trimmed of the ASCII blanks, and draws the edge solid. It used to trim the token with ``str.strip()``,
  which also strips U+00A0, so ``"\\u00a0dashed"`` was drawn dashed with no warning while
  the link look read it as no line.
- **PlantUML** writes the token in the arrow's brackets as it is, and the jar loses the
  whole diagram, exactly as it loses one for ``wobbly``. That is pinned here as it
  stands: what PlantUML does with an unknown token is not changed by this file.

Each pin is an EQUATION: every no-break-space spelling is written, warned about and drawn
as ``wobbly`` is, with the token's own text in the place of ``wobbly``'s. Each link type
has a document of its own, and the document a needflow of its own. The build renders no
PlantUML (one lost diagram ends a batched render, and every other row's with it): each
row's source is drawn by the committed jar on its own instead.

It needs both tools, ``java`` with the committed jar and graphviz's ``dot``.
"""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp
from sphinxcontrib.plantuml import plantuml

from sphinx_needs.directives.needflow import _graphviz
from sphinx_needs.directives.needflow._directive import NeedflowGraphiz
from sphinx_needs_testkit import build_warnings
from tests.test_link_look_engines import _graphviz_edges, _look_graphviz
from tests.test_needflow_link_look import graphviz_edges, plantuml_edges

#: Each link type, by name, and its ``style``; ``wobbly`` is the unknown ASCII token
#: every other row is compared with.
STYLES: dict[str, str] = {
    "wobbly": "wobbly",
    "nbsp_before": "\N{NO-BREAK SPACE}dashed",
    "nbsp_after": "dashed\N{NO-BREAK SPACE}",
    "nbsp_inside": "da\N{NO-BREAK SPACE}shed",
}

#: The control every row must equal.
CONTROL = "wobbly"

#: What stands in for a row's token, and its document's name, once normalised.
TOKEN = "<token>"
DOC = "<doc>"


def _conf() -> str:
    links = {
        name: {"outgoing": name, "incoming": f"{name} by", "style": style}
        for name, style in STYLES.items()
    }
    return (
        'extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]\n'
        f"needs_links = {links!r}\n"
        'needs_id_regex = ".*"\n'
        'needs_diagram_template = "{{id}}"\n'
        'plantuml_output_format = "svg"\n'
        'graphviz_output_format = "svg"\n'
    )


def _document(name: str, engine: str) -> str:
    return "\n".join(
        [
            # every document has the same lines, so that a warning's line is too
            "Row",
            "===",
            "",
            ".. req:: Source",
            f"   :id: S_{name}",
            f"   :{name}: T_{name}",
            "",
            ".. req:: Target",
            f"   :id: T_{name}",
            "",
            ".. needflow::",
            f"   :engine: {engine}",
            f'   :filter: docname == "{name}"',
            "",
        ]
    )


def _project(engine: str) -> dict[str, Any]:
    toctree = "".join(f"   {name}\n" for name in STYLES)
    return {
        "buildername": "html",
        "files": [
            (Path("conf.py"), _conf()),
            (Path("index.rst"), f"Rows\n====\n\n.. toctree::\n\n{toctree}"),
            *((Path(f"{name}.rst"), _document(name, engine)) for name in STYLES),
        ],
        # nothing rendered by the build: dot draws the Graphviz rows, and the PlantUML
        # rows are drawn by the jar one by one (:func:`_jar_draws`)
    }


def _sources(app: SphinxTestApp) -> dict[str, str]:
    """The text each engine is given, by document; the diagram is still drawn."""
    sources: dict[str, str] = {}

    def collect(_app: Any, doctree: nodes.document, docname: str) -> None:
        for node in doctree.findall(nodes.Element):
            if isinstance(node, plantuml):
                sources[docname] = node["uml"]
            elif isinstance(node, NeedflowGraphiz):
                sources[docname] = node["resolved_content"]

    app.connect("doctree-resolved", collect, priority=900)
    return sources


def _dot_drawn(app: SphinxTestApp) -> dict[str, list[tuple[Any, ...]]]:
    """Each row's edge as dot drew it, by row: read from the SVGs the build wrote,
    whichever needflow drew it (each row's needflow draws its own edge alone).

    Found in the output's ``_images`` directory, never through the HTML: Sphinx writes an
    image's path there with the platform's separator (``_images\\needflow-...svg`` on
    Windows), and the edge is found by its source node, as ``test_dot_draws_every_row``
    finds it."""
    edges: dict[str, str] = {}
    for path in sorted(Path(app.outdir, "_images").glob("needflow*.svg")):
        edges.update(_graphviz_edges(path.read_text(encoding="utf-8")))
    return {
        name: [_look_graphviz(edges[f"S_{name}"])] if f"S_{name}" in edges else []
        for name in STYLES
    }


def _normalised(text: str, name: str) -> str:
    """*text* with the row's token and its document's name in common words: its token as
    written, its token as a warning quotes it (``repr``), and its ids."""
    return (
        text.replace(repr(STYLES[name]), repr(TOKEN))
        .replace(STYLES[name], TOKEN)
        .replace(name, DOC)
    )


def _by_row(warnings: list[str]) -> dict[Any, list[str]]:
    """Each row's warnings (those quoting its token), normalised; a warning that is no
    row's, or more than one's, is under ``None``."""
    rows: dict[Any, list[str]] = {name: [] for name in STYLES}
    for warning in warnings:
        owners = [name for name in STYLES if repr(STYLES[name]) in warning]
        if len(owners) == 1:
            rows[owners[0]].append(_normalised(warning, owners[0]))
        else:
            rows.setdefault(None, []).append(warning)
    return rows


@pytest.mark.parametrize("test_app", [_project("graphviz")], indirect=True)
def test_graphviz_draws_a_no_break_space_token_as_any_unknown_token(
    test_app: SphinxTestApp,
) -> None:
    sources = _sources(test_app)
    # the translation of the older keys is cached, and warns once, per process: a
    # second build in this worker would otherwise make none of its warnings
    _graphviz._style_params.cache_clear()
    _graphviz._arrow_params.cache_clear()
    test_app.build()
    warned = _by_row(build_warnings(test_app))
    written = {
        name: graphviz_edges(sources[name])[(f"S_{name}", f"T_{name}")]
        for name in STYLES
    }
    drawn = _dot_drawn(test_app)
    rows = {name: (warned[name], written[name], drawn[name]) for name in STYLES}
    # the control: one warning naming the token, the edge written and drawn solid
    assert rows[CONTROL] == (
        [f"WARNING: Unknown link style {TOKEN!r} for graphviz engine [needs.needflow]"],
        "arrowhead=vee",
        [("solid", "normal", None)],
    )
    # the equation: every row as the control, and no warning that is no row's
    assert dict.fromkeys(STYLES, rows[CONTROL]) == rows
    assert None not in warned


@pytest.mark.parametrize("test_app", [_project("plantuml")], indirect=True)
def test_plantuml_writes_a_no_break_space_token_as_any_unknown_token(
    test_app: SphinxTestApp, plantuml_command: str
) -> None:
    """As it stands: the jar loses the diagram of every row, the control's included.

    Each row's source, as sphinx-needs gives it to sphinxcontrib-plantuml, is drawn by
    the committed jar on its own, as sphinxcontrib-plantuml draws it."""
    sources = _sources(test_app)
    test_app.build()
    # no warning of sphinx-needs' own, for any row
    assert build_warnings(test_app) == []
    written = {
        name: _normalised(
            plantuml_edges(sources[name])[(f"S_{name}", f"T_{name}")], name
        )
        for name in STYLES
    }
    drawn = {name: _jar_draws(plantuml_command, sources[name], name) for name in STYLES}
    rows = {name: (written[name], drawn[name]) for name in STYLES}
    # the control: the token written in the brackets as it is, and the whole diagram lost
    assert rows[CONTROL] == (
        f"-[{TOKEN}]->",
        {"exit": 1, "edge drawn": False, "jar says Syntax Error?": True},
    )
    assert dict.fromkeys(STYLES, rows[CONTROL]) == rows
    # and the jar run sees an edge it draws: the control's source with a line word
    dashed = sources[CONTROL].replace("-[wobbly]->", "-[dashed]->")
    assert _jar_draws(plantuml_command, dashed, CONTROL) == {
        "exit": 0,
        "edge drawn": True,
        "jar says Syntax Error?": False,
    }


def _jar_draws(command: str, uml: str, name: str) -> dict[str, Any]:
    """What the jar makes of one diagram's source, read as sphinxcontrib-plantuml reads
    it (``-pipe``): its exit status, whether the row's edge is drawn, and whether it
    refuses the source."""
    result = subprocess.run(
        [*shlex.split(command), "-pipe", "-tsvg", "-charset", "utf-8"],
        input=uml.encode("utf-8"),
        capture_output=True,
        check=False,
    )
    said = (result.stdout + result.stderr).decode("utf-8", "replace")
    return {
        "exit": min(result.returncode, 1),
        "edge drawn": f"<!--link S_{name} to T_{name}-->" in said,
        "jar says Syntax Error?": "Syntax Error?" in said,
    }
