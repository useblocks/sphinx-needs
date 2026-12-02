"""The diagram source every needflow of the fixture projects writes, pinned as it was.

A link type's look -- ``color`` drawn, the keys ``line`` and ``arrow`` -- changes what a
needflow writes only for a link type that sets one of them, or a legacy ``style`` /
``style_part`` that holds ``solid``. Every project under ``tests/doc_test/`` whose pages
hold a ``needflow`` is built here with the ``html`` builder, and the exact source each
engine is given -- a ``plantuml`` node's ``uml``, a graphviz needflow's
``resolved_content`` -- is compared with the snapshot. The snapshot was written on the
code BEFORE the change (the commit that adds this module), so it is the fence: a project
that sets none of the keys, or sets only legacy keys outside the repaired spelling, must
write the same bytes on both engines. None of these projects sets ``line``, ``arrow`` or a
link type ``color``; ``doc_links`` and ``filter_doc`` set legacy keys (``style``,
``style_part``), and neither draws a ``solid``.

The population is asserted: the projects whose pages name a needflow, and among them the
ones whose build draws a diagram (the others name it in a text or load no PlantUML, and
their empty snapshot fences nothing). It is thin on Graphviz: almost every diagram here is
PlantUML's, and the Graphviz edges are of the default link type alone. The Graphviz
translation of the older keys is held byte for byte by the rows of
``test_needflow_link_look.py`` that set none of the three keys instead.

Nothing is rendered: the sources are taken at ``doctree-resolved`` after every needflow is
resolved, and the nodes replaced, so no renderer runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp
from sphinxcontrib.plantuml import plantuml

from sphinx_needs.directives.needflow._directive import NeedflowGraphiz

DOC_TEST = Path(__file__).parent / "doc_test"

#: The suffixes of a page that may hold a needflow.
_PAGES = (".rst", ".md", ".txt")


def _projects() -> list[str]:
    """Every fixture project whose pages name a needflow, by name."""
    found = []
    for project in sorted(DOC_TEST.iterdir()):
        if not project.is_dir():
            continue
        if any(
            "needflow" in path.read_text(encoding="utf-8", errors="replace")
            for path in sorted(project.rglob("*"))
            if path.suffix in _PAGES and path.is_file()
        ):
            found.append(project.name)
    return found


PROJECTS = _projects()

#: The projects whose pages name a needflow and whose build draws no diagram.
DRAWS_NOTHING = frozenset(
    {"plantuml_unconfigured", "title_from_content", "title_optional", "unicode_support"}
)


def test_the_population_is_the_one_measured() -> None:
    """The projects this module builds, and the ones of them that draw: a project added
    or removed is a decision."""
    assert len(PROJECTS) == 22, PROJECTS
    assert set(PROJECTS) >= DRAWS_NOTHING
    assert len(set(PROJECTS) - DRAWS_NOTHING) == 18


def _collector(sources: dict[str, list[str]]) -> Any:
    def collect(_app: Any, doctree: nodes.document, docname: str) -> None:
        for node in list(doctree.findall(nodes.Element)):
            if isinstance(node, plantuml):
                sources.setdefault(docname, []).append("PLANTUML\n" + node["uml"])
                node.replace_self(nodes.paragraph(text="(plantuml)"))
            elif isinstance(node, NeedflowGraphiz) and "resolved_content" in (
                node.attributes
            ):
                sources.setdefault(docname, []).append(
                    "GRAPHVIZ\n" + node["resolved_content"]
                )
                node.replace_self(nodes.paragraph(text="(needflow graphviz)"))

    return collect


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            {"buildername": "html", "srcdir": f"doc_test/{name}"},
            id=name,
        )
        for name in PROJECTS
    ],
    indirect=True,
)
def test_every_needflow_writes_the_source_it_wrote(
    test_app: SphinxTestApp, snapshot: Any, request: pytest.FixtureRequest
) -> None:
    sources: dict[str, list[str]] = {}
    test_app.connect("doctree-resolved", _collector(sources), priority=999)
    test_app.build()
    assert bool(sources) == (request.node.callspec.id not in DRAWS_NOTHING)
    assert {doc: sources[doc] for doc in sorted(sources)} == snapshot
