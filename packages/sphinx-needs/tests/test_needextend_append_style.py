"""``needextend``'s ``:+style:`` appends after a comma.

A need's ``style`` is a comma-separated list of classes, so an append to it joins the
value the need had and each appended text with ``", "``, over the non-empty parts in
order: an empty part adds nothing and no separator, an append onto an unset or empty
``style`` sets it to the appended text, and an appended text is taken as written. A
computed part (a ``[[…]]``) counts by the text it resolves to, on either side of the
append, a text of blanks alone being empty. Every other string field still joins with
one blank.

Each row is pinned three ways: the value ``needs.json`` stores, the classes the need's
card draws, and the look of the need's node in a needflow, which reads each class's
``needs_styles`` entry. The literal rows are also a case of the shared
``fixtures/field_declaration_conformance.toml``.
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

from sphinx_needs_testkit import (
    build_warnings,
    create_src_files_in_tmpdir,
    make_plantuml_inert,
)

#: One look per class, each a property of its own, so a node shows every class it reads.
STYLES = {
    "red": {"node": {"border": "#CC0000"}},
    "green_bar": {"node": {"fill": "#00FF00"}},
    "yellow_border": {"node": {"text": "#AAAA00"}},
    "blue_border": {"node": {"shape": "cylinder"}},
}

CONF = f"""\
extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]
needs_build_json = True
needs_id_regex = "^[A-Z0-9_]+$"
needs_diagram_template = "{{{{id}}}}"
needs_styles = {STYLES!r}
needs_fields = {{"look": {{"schema": {{"type": "string"}}, "nullable": False, "default": ""}}}}


def blanks(app, need, needs):
    return " \t "


def padded(app, need, needs):
    return " green_bar "


def nbsp(app, need, needs):
    return "\\u00a0"


needs_functions = [blanks, padded, nbsp]
# a function is no value Sphinx can pickle with the configuration
suppress_warnings = ["config.cache"]
"""


@dataclass(frozen=True)
class Row:
    """One need, the needextends applied to it, and what it gives."""

    need_id: str
    #: the need's options other than its id, as written
    options: tuple[str, ...]
    #: one ``needextend`` per entry, each its option lines
    extends: tuple[tuple[str, ...], ...]
    #: the stored ``style``
    style: str | None
    #: the classes the card draws from it
    card: tuple[str, ...]
    #: the needflow node: its PlantUML keyword and colours
    node: str


#: The type colour of a ``req``: a node no class gives a fill to is drawn in it.
TYPE = "#BFD8D2"

ROWS = (
    # literal appends, as the conformance case has them
    Row(
        "N1",
        (),
        ((":+style: green_bar",),),
        "green_bar",
        ("green_bar",),
        "node #00FF00",
    ),
    Row(
        "N2",
        (),
        ((":+style: green_bar, yellow_border",),),
        "green_bar, yellow_border",
        ("green_bar", "yellow_border"),
        "node #00FF00;text:AAAA00",
    ),
    Row(
        "N3",
        (),
        ((":+style: , green_bar",),),
        ", green_bar",
        ("", "green_bar"),
        "node #00FF00",
    ),
    Row(
        "N4",
        (),
        ((":+style: green_bar",), (":+style: yellow_border",)),
        "green_bar, yellow_border",
        ("green_bar", "yellow_border"),
        "node #00FF00;text:AAAA00",
    ),
    Row(
        "R1",
        (":style: red",),
        ((":+style: green_bar",),),
        "red, green_bar",
        ("red", "green_bar"),
        "node #00FF00;line:CC0000",
    ),
    Row(
        "R2",
        (":style: red",),
        ((":+style: green_bar, yellow_border",),),
        "red, green_bar, yellow_border",
        ("red", "green_bar", "yellow_border"),
        "node #00FF00;line:CC0000;text:AAAA00",
    ),
    Row(
        "R3",
        (":style: red",),
        ((":+style: , green_bar",),),
        "red, , green_bar",
        ("red", "", "green_bar"),
        "node #00FF00;line:CC0000",
    ),
    Row(
        "R4",
        (":style: red",),
        ((":+style:",),),
        "red",
        ("red",),
        f"node {TYPE};line:CC0000",
    ),
    Row(
        "R5",
        (":style: red",),
        ((":-style:",),),
        None,
        ("none",),
        f"node {TYPE}",
    ),
    Row(
        "R6",
        (":style: red",),
        ((":+style: green_bar",), (":+style: yellow_border",)),
        "red, green_bar, yellow_border",
        ("red", "green_bar", "yellow_border"),
        "node #00FF00;line:CC0000;text:AAAA00",
    ),
    Row(
        "B1",
        (":style: red, blue_border",),
        ((":+style: green_bar",),),
        "red, blue_border, green_bar",
        ("red", "blue_border", "green_bar"),
        "database #00FF00;line:CC0000",
    ),
    Row(
        "B2",
        (":style: red, blue_border",),
        ((":+style:",),),
        "red, blue_border",
        ("red", "blue_border"),
        f"database {TYPE};line:CC0000",
    ),
    Row(
        "C1",
        (":style: red,",),
        ((":+style: green_bar",),),
        "red,, green_bar",
        ("red", "", "green_bar"),
        "node #00FF00;line:CC0000",
    ),
    # computed parts: a call appended to a literal, a literal to a call, a call to a call
    Row(
        "K1",
        (":style: red", ":status: green_bar"),
        ((':+style: [[copy("status")]]',),),
        "red, green_bar",
        ("red", "green_bar"),
        "node #00FF00;line:CC0000",
    ),
    Row(
        "K2",
        (':style: [[copy("status")]]', ":status: green_bar"),
        ((":+style: yellow_border",),),
        "green_bar, yellow_border",
        ("green_bar", "yellow_border"),
        "node #00FF00;text:AAAA00",
    ),
    Row(
        "K3",
        (
            ':style: [[copy("status")]]',
            ":status: green_bar",
            ":look: yellow_border",
        ),
        ((':+style: [[copy("look")]]',),),
        "green_bar, yellow_border",
        ("green_bar", "yellow_border"),
        "node #00FF00;text:AAAA00",
    ),
    Row(
        "K4",
        (":style: red", ":status: green_bar"),
        ((':+style: [[copy("status")]]',), (":+style: yellow_border",)),
        "red, green_bar, yellow_border",
        ("red", "green_bar", "yellow_border"),
        "node #00FF00;line:CC0000;text:AAAA00",
    ),
    # computed parts that resolve to nothing: ``look`` is not nullable, so it is "" when
    # unset, and ``status`` is, so it is None; neither leaves a separator or a blank
    Row(
        "E1",
        (":style: red",),
        ((':+style: [[copy("look")]]',),),
        "red",
        ("red",),
        f"node {TYPE};line:CC0000",
    ),
    Row(
        "E2",
        (":style: red",),
        ((':+style: [[copy("status")]]',),),
        "red",
        ("red",),
        f"node {TYPE};line:CC0000",
    ),
    Row(
        "E3",
        (':style: [[copy("look")]]',),
        ((":+style: yellow_border",),),
        "yellow_border",
        ("yellow_border",),
        f"node {TYPE};text:AAAA00",
    ),
    Row(
        "E4",
        (':style: [[copy("status")]]',),
        ((":+style: yellow_border",),),
        "yellow_border",
        ("yellow_border",),
        f"node {TYPE};text:AAAA00",
    ),
    Row(
        "E5",
        (':style: [[copy("status")]]', ":status: green_bar"),
        ((':+style: [[copy("look")]]',),),
        "green_bar",
        ("green_bar",),
        "node #00FF00",
    ),
    Row(
        "E6",
        (':style: [[copy("status")]]', ":look: yellow_border"),
        ((':+style: [[copy("look")]]',),),
        "yellow_border",
        ("yellow_border",),
        f"node {TYPE};text:AAAA00",
    ),
    # a computed part of blanks alone is empty too: no separator, nothing added
    Row(
        "W1",
        (":style: red",),
        ((':+style: [[copy("look")]] [[copy("look")]]',),),
        "red",
        ("red",),
        f"node {TYPE};line:CC0000",
    ),
    Row(
        "W2",
        (":style: red",),
        ((":+style: [[blanks()]]",),),
        "red",
        ("red",),
        f"node {TYPE};line:CC0000",
    ),
    Row(
        "W3",
        (":style: [[blanks()]]",),
        ((":+style: yellow_border",),),
        "yellow_border",
        ("yellow_border",),
        f"node {TYPE};text:AAAA00",
    ),
    Row(
        "W4",
        (":style: [[blanks()]]", ":status: green_bar"),
        ((':+style: [[copy("status")]]',),),
        "green_bar",
        ("green_bar",),
        "node #00FF00",
    ),
    Row(
        "W5",
        (':style: [[copy("status")]]', ":status: green_bar"),
        ((":+style: [[blanks()]]",),),
        "green_bar",
        ("green_bar",),
        "node #00FF00",
    ),
    # a part that carries text keeps its blanks as written, at its ends too
    Row(
        "W6",
        (":style: red",),
        ((":+style: [[padded()]]",),),
        "red,  green_bar ",
        ("red", "green_bar"),
        "node #00FF00;line:CC0000",
    ),
    # a no-break space is no blank: the part is kept as written, and names no class
    Row(
        "W7",
        (":style: red",),
        ((":+style: [[nbsp()]]",),),
        "red, \u00a0",
        ("red", ""),
        f"node {TYPE};line:CC0000",
    ),
    Row(
        "E7",
        (':style: [[copy("status")]]', ":status: green_bar"),
        ((":+style:",),),
        "green_bar",
        ("green_bar",),
        "node #00FF00",
    ),
)

#: Three needs one filter extends, each as its own row gives.
FILTERED = (
    Row("F1", (":status: grouped",), (), "green_bar", ("green_bar",), "node #00FF00"),
    Row(
        "F2",
        (":style: red", ":status: grouped"),
        (),
        "red, green_bar",
        ("red", "green_bar"),
        "node #00FF00;line:CC0000",
    ),
    Row(
        "F3",
        (":style: red, blue_border", ":status: grouped"),
        (),
        "red, blue_border, green_bar",
        ("red", "blue_border", "green_bar"),
        "database #00FF00;line:CC0000",
    ),
)

#: Every other string field joins with one blank, an empty append leaving it.
OTHER_FIELDS = """\
.. req:: Other string fields
   :id: O1
   :look: me

.. needextend:: O1
   :+look: and me

.. req:: An empty append to another field
   :id: O2
   :look: me

.. needextend:: O2
   :+look:

.. req:: A core string field
   :id: O3
   :status: me

.. needextend:: O3
   :+status: and me

.. req:: A computed part on another field
   :id: O4
   :look: me
   :status: open

.. needextend:: O4
   :+look: [[copy("status")]]

.. req:: A literal onto a computed part on another field
   :id: O5
   :look: [[copy("status")]]
   :status: open

.. needextend:: O5
   :+look: and me
"""


def _row_source(row: Row) -> str:
    lines = [f".. req:: {row.need_id}", f"   :id: {row.need_id}"]
    lines += [f"   {option}" for option in row.options]
    out = "\n".join(lines) + "\n\n"
    for extend in row.extends:
        out += f".. needextend:: {row.need_id}\n"
        out += "".join(f"   {line}\n" for line in extend) + "\n"
    return out


INDEX = (
    "Index\n=====\n\n"
    + "".join(_row_source(row) for row in (*ROWS, *FILTERED))
    + '.. needextend:: status == "grouped"\n   :+style: green_bar\n\n'
    + OTHER_FIELDS
    + "\n.. needflow::\n   :engine: plantuml\n"
)


@dataclass
class Built:
    needs: dict[str, dict[str, Any]]
    #: the classes of each need's card, as the HTML gives them
    cards: dict[str, list[str]]
    #: each need's needflow node, as its PlantUML keyword and colours
    nodes: dict[str, str]
    warnings: list[str]


_CARD = re.compile(r'<table class="(?P<classes>[^"]*)" id="(?P<id>[^"]+)"')
_NODE = re.compile(
    r'^(?P<keyword>\S+) "[^"]*" as (?P<id>\S+)(?: \[\[[^\]]*\]\])?(?: (?P<colours>\S+))?$'
)


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Built:
    srcdir = create_src_files_in_tmpdir(
        [(Path("conf.py"), CONF), (Path("index.rst"), INDEX)],
        tmp_path_factory.mktemp("append_style"),
    )
    app = SphinxTestApp(
        "html",
        srcdir=srcdir,
        freshenv=True,
        status=io.StringIO(),
        warning=io.StringIO(),
    )
    try:
        make_plantuml_inert(app)
        sources: list[str] = []

        def collect(_app: Any, doctree: nodes.document, _docname: str) -> None:
            sources.extend(node["uml"] for node in doctree.findall(plantuml))

        app.connect("doctree-resolved", collect, priority=900)
        app.build()
        data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf8"))
        html = Path(app.outdir, "index.html").read_text(encoding="utf8")
        warnings = build_warnings(app)
    finally:
        app.cleanup()
    (source,) = sources
    found_nodes = {
        match["id"]: f"{match['keyword']} {match['colours']}"
        for line in source.splitlines()
        if (match := _NODE.match(line.strip()))
    }
    return Built(
        data["versions"][data["current_version"]]["needs"],
        {match["id"]: match["classes"].split() for match in _CARD.finditer(html)},
        found_nodes,
        warnings,
    )


def _style_classes(classes: list[str]) -> list[str]:
    """The classes a card draws from the need's ``style``, each without its prefix."""
    return [c[len("needs_style_") :] for c in classes if c.startswith("needs_style_")]


ALL_ROWS = (*ROWS, *FILTERED)


def test_the_build_reports_nothing(built: Built) -> None:
    """No row is reported: not an empty token, not a class without an entry."""
    assert built.warnings == []


@pytest.mark.parametrize("row", ALL_ROWS, ids=[row.need_id for row in ALL_ROWS])
def test_the_stored_style(built: Built, row: Row) -> None:
    assert built.needs[row.need_id]["style"] == row.style


@pytest.mark.parametrize("row", ALL_ROWS, ids=[row.need_id for row in ALL_ROWS])
def test_the_classes_the_card_draws(built: Built, row: Row) -> None:
    """Each class of the stored list is one ``needs_style_<class>`` class of the card,
    and nothing else of the card comes from the ``style``: no bare appended class."""
    classes = built.cards[row.need_id]
    assert _style_classes(classes) == list(row.card)
    assert [c for c in classes if c in {"green_bar", "yellow_border"}] == []


@pytest.mark.parametrize("row", ALL_ROWS, ids=[row.need_id for row in ALL_ROWS])
def test_the_look_the_diagram_draws(built: Built, row: Row) -> None:
    """The needflow reads each class's ``needs_styles`` entry: every class of the
    stored list, the need's own and each appended, gives its look."""
    assert built.nodes[row.need_id] == row.node


def test_an_empty_token_keeps_every_other_look(built: Built) -> None:
    """``:+style: , green_bar`` on ``red`` stores an empty token, taken as written: the
    card keeps both classes beside a bare ``needs_style_``, the diagram both looks,
    and nothing is reported."""
    assert built.needs["R3"]["style"] == "red, , green_bar"
    assert _style_classes(built.cards["R3"]) == ["red", "", "green_bar"]
    assert built.nodes["R3"] == built.nodes["R1"] == "node #00FF00;line:CC0000"
    assert built.warnings == []


def test_every_other_string_field_still_joins_with_a_blank(built: Built) -> None:
    """Only ``style`` moved: another string field, a core one included, joins an
    append with one blank, a literal or a computed part, and an empty append leaves
    its trailing blank."""
    needs = built.needs
    assert needs["O1"]["look"] == "me and me"
    assert needs["O2"]["look"] == "me "
    assert needs["O3"]["status"] == "me and me"
    assert needs["O4"]["look"] == "me open"
    assert needs["O5"]["look"] == "open and me"
