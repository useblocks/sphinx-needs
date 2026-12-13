"""A needflow over needs whose ``parent_needs`` form a cycle is drawn (sphinx-needs#2656).

A need's ``parent_needs`` is a link list like any other, so a ``needs.json`` read by
``needimport`` or ``needs_external_needs``, or a ``needextend``, can make a need its own
parent, or two needs each other's. A needflow nests each need inside its parents, and
walked that nesting with no record of where it had been: a cycle reached from a need
outside it recursed until Python's recursion limit and failed the build, and a cycle no
need outside it reaches was drawn nowhere (PlantUML then reports the empty diagram).

Each need of such a cycle is now drawn once: the first need of the cycle the walk from
the diagram's roots reaches holds the others, nested as their parents say, and the edge
that would close the cycle is left out; a cycle no root reaches is headed by its need
that comes first in the diagram. The needflow gives no warning: it is a view of the
needs, not where their data is checked.

Where the needs come from this project (``needimport``, ``needextend``), a need has at
most one parent (sphinx-needs#2661): a need given two keeps the first, so a rooted cycle
becomes a chain below its root, drawn as before, and each need left on a cycle is one
``needs.parent_needs`` warning (:func:`_rule_findings`). A need of
``needs_external_needs`` keeps every parent its record states, with no warning, so on
that route the cycles stay whole.

Every walker of ``parent_needs`` and its back links that terminated on a cycle already
is pinned here too, on the same needs, so that it keeps terminating.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from lxml import html as html_parser
from sphinx.testing.util import SphinxTestApp
from sphinxcontrib.plantuml import plantuml

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs_testkit import build_warnings

CONF_PY = """\
extensions = ["sphinx_needs", "sphinxcontrib.plantuml"]
plantuml_output_format = "svg"
needs_id_regex = "^[A-Z0-9_]+$"
"""

EXTERNAL_CONF = """\
needs_external_needs = [{"base_url": "http://example.org", "json_path": "needs.json"}]
"""

Shape = list[tuple[str, "Shape"]]

#: Each cycle: every need's ``parent_needs``, in the order the needs are written, and
#: the nesting the needflow draws. Each need is written in this order on every route,
#: so it is the order of the diagram's result, too.
CYCLES: dict[str, tuple[dict[str, list[str]], Shape]] = {
    # a need that is its own only parent: no need outside the cycle holds it
    "bare-self": ({"S1": ["S1"]}, [("S1", [])]),
    # the issue's file: a need that is its own parent, and also nested in a root
    "rooted-self": (
        {"SR": [], "SELF2": ["SR", "SELF2"]},
        [("SR", [("SELF2", [])])],
    ),
    "bare-two": ({"A": ["B"], "B": ["A"]}, [("A", [("B", [])])]),
    # written B first: B, first in the result, heads the cycle, not the smaller id
    "bare-two-reversed": ({"B": ["A"], "A": ["B"]}, [("B", [("A", [])])]),
    "rooted-two": (
        {"R": [], "A": ["R", "B"], "B": ["A"]},
        [("R", [("A", [("B", [])])])],
    ),
    # a need below a bare cycle, written first, entering the cycle at its need written
    # last: the cycle is headed by its need written first, not where it is entered
    "below-a-bare-cycle-entered-late": (
        {"E": ["D"], "D": ["B"], "A": ["B"], "B": ["A"]},
        [("A", [("B", [("D", [("E", [])])])])],
    ),
    "bare-three": (
        {"X1": ["X3"], "X2": ["X1"], "X3": ["X2"]},
        [("X1", [("X2", [("X3", [])])])],
    ),
}

ROUTES = ("needimport", "needs_external_needs", "needextend")

#: What the parent rule (sphinx-needs#2661) decides of each cycle where the needs come
#: from this project: each need given more than one parent (the first written kept),
#: and each need left on a cycle, with the cycle its warning names. The nesting drawn
#: is the same: a rooted cycle's second parent closed the cycle the needflow leaves out.
RULE: dict[str, tuple[dict[str, list[str]], dict[str, str]]] = {
    "bare-self": ({}, {"S1": "S1 -> S1"}),
    "rooted-self": ({"SELF2": ["SR", "SELF2"]}, {}),
    "bare-two": ({}, {"A": "A -> B -> A", "B": "B -> A -> B"}),
    "bare-two-reversed": ({}, {"B": "B -> A -> B", "A": "A -> B -> A"}),
    "rooted-two": ({"A": ["R", "B"]}, {}),
    # one parent each: the cycle stays, the needs below it are not on it
    "below-a-bare-cycle-entered-late": ({}, {"A": "A -> B -> A", "B": "B -> A -> B"}),
    "bare-three": (
        {},
        {
            "X1": "X1 -> X3 -> X2 -> X1",
            "X2": "X2 -> X1 -> X3 -> X2",
            "X3": "X3 -> X2 -> X1 -> X3",
        },
    ),
}


def _line(text: str, start: str) -> int:
    """The 1-based line of ``text`` that is ``start``."""
    (number,) = [i + 1 for i, line in enumerate(text.splitlines()) if line == start]
    return number


def _rule_findings(
    route: str, cycle: str, text: str | None = None, rule: tuple[Any, Any] | None = None
) -> list[str]:
    """The ``needs.parent_needs`` warnings of a build of ``cycle`` given by ``route``
    (``text``: the page, if not :func:`_index`'s), sorted: none for
    ``needs_external_needs``, whose needs keep what their records state (P6)."""
    if route == "needs_external_needs":
        return []
    several, cycles = rule or RULE[cycle]
    if text is None:
        text = _index(route, CYCLES[cycle][0], "")

    def at(need_id: str, message: str) -> str:
        # an imported need is located at the needimport, any other at its directive
        line = (
            _line(text, ".. needimport:: needs.json")
            if route == "needimport"
            else _line(text, f".. req:: {need_id}")
        )
        return f"<srcdir>/index.rst:{line}: WARNING: {message} [needs.parent_needs]"

    found = []
    for need_id, parents in several.items():
        listed = ", ".join(f"'{p}'" for p in parents)
        given = (
            "is imported with more than one parent"
            if route == "needimport"
            else "is given more than one parent"
        )
        by = (
            ""
            if route == "needimport"
            else f" by a needextend (index:{_line(text, f'.. needextend:: {need_id}')})"
        )
        found.append(
            at(
                need_id,
                f"Need '{need_id}' {given} ({listed}){by}: it keeps the first, "
                f"'{parents[0]}'",
            )
        )
    for need_id, path in cycles.items():
        found.append(
            at(
                need_id,
                f"Need '{need_id}' is its own ancestor ({path}): it keeps its parent "
                f"'{path.split(' -> ')[1]}'",
            )
        )
    return sorted(found)


ENGINES = ("plantuml", "graphviz")


def _needs_json(parents: dict[str, list[str]]) -> str:
    """A needs.json holding a ``req`` per need, with the ``parent_needs`` given."""
    needs: dict[str, dict[str, Any]] = {}
    for need_id, need_parents in parents.items():
        record: dict[str, Any] = {"id": need_id, "type": "req", "title": need_id}
        if need_parents:
            record["parent_needs"] = need_parents
        needs[need_id] = record
    return json.dumps(
        {"current_version": "1.0", "versions": {"1.0": {"needs": needs}}}, indent=2
    )


def _index(route: str, parents: dict[str, list[str]], body: str) -> str:
    """The page: the needs, as the route gives them, then ``body``."""
    text = "Parents\n=======\n\n"
    if route == "needimport":
        text += ".. needimport:: needs.json\n\n"
    elif route == "needextend":
        for need_id in parents:
            text += f".. req:: {need_id}\n   :id: {need_id}\n\n"
        for need_id, need_parents in parents.items():
            if need_parents:
                text += (
                    f".. needextend:: {need_id}\n"
                    f"   :parent_needs: {', '.join(need_parents)}\n\n"
                )
    return text + body


def _files(
    route: str, parents: dict[str, list[str]], body: str, conf: str = ""
) -> list[tuple[Path, str]]:
    """The files of a one-page project giving the needs through ``route``."""
    if route == "needs_external_needs":
        conf += EXTERNAL_CONF
    return [
        (Path("conf.py"), CONF_PY + conf),
        (Path("index.rst"), _index(route, parents, body)),
        (Path("needs.json"), _needs_json(parents)),
    ]


FLOW = ".. needflow::\n   :debug:\n"


def _flow_params(
    route: str, cycle: str, engine: str, *, render: bool = False
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "buildername": "html",
        "files": _files(route, CYCLES[cycle][0], FLOW),
        "confoverrides": {"needs_flow_engine": engine},
    }
    if render:
        params["plantuml"] = True
    return params


def _debug_source(outdir: Path) -> str:
    """The diagram source the ``:debug:`` option writes into the built page."""
    pre = html_parser.parse(outdir / "index.html").xpath("//pre")
    assert len(pre) == 1
    # graphviz's source is highlighted with line numbers
    for number in pre[0].xpath(".//span[@class='linenos']"):
        number.drop_tree()
    return str(pre[0].text_content())


#: a PlantUML element: its alias, and whether it opens a block of nested needs
_PLANTUML_NODE = re.compile(r'^\w+ ".*" as (\w+) .*?(\{)?$')
#: a graphviz cluster, holding the needs nested in a need
_GRAPHVIZ_CLUSTER = re.compile(r'^subgraph "cluster_(\w+)" \{$')
#: a graphviz node of a need with nothing nested in it
_GRAPHVIZ_LEAF = re.compile(r'^"(\w+)" \[label=')


def _nesting(source: str, engine: str) -> Shape:
    """The nesting of the needs a diagram source draws: each need's id, with the shape
    of the needs drawn inside it, in the order the source draws them."""
    top: Shape = []
    stack: list[Shape] = [top]
    for raw in source.splitlines():
        line = raw.strip()
        if engine == "plantuml":
            if match := _PLANTUML_NODE.match(line):
                inner: Shape = []
                stack[-1].append((match.group(1), inner))
                if match.group(2):
                    stack.append(inner)
            elif line == "}":
                stack.pop()
        elif match := _GRAPHVIZ_CLUSTER.match(line):
            inner = []
            stack[-1].append((match.group(1), inner))
            stack.append(inner)
        elif match := _GRAPHVIZ_LEAF.match(line):
            stack[-1].append((match.group(1), []))
        elif line == "};" and len(stack) > 1:
            stack.pop()
    assert stack == [top], "the diagram source closes every block it opens"
    return top


def _times_drawn(shape: Shape) -> Counter[str]:
    counts: Counter[str] = Counter()
    for need_id, inner in shape:
        counts[need_id] += 1
        counts += _times_drawn(inner)
    return counts


@pytest.mark.parametrize(
    ("test_app", "route", "cycle"),
    [
        pytest.param(
            _flow_params(route, cycle, engine),
            route,
            cycle,
            id=f"{route}-{cycle}-{engine}",
        )
        for route in ROUTES
        for cycle in CYCLES
        for engine in ENGINES
    ],
    indirect=["test_app"],
)
def test_needflow_draws_each_need_of_a_cycle_of_parents_once(
    test_app: SphinxTestApp, route: str, cycle: str
):
    """The build finishes with no warning but the parent rule's, each need of the
    cycle is drawn exactly once, and the nesting is the one the module docstring
    names."""
    app = test_app
    app.build()
    assert sorted(build_warnings(app)) == _rule_findings(route, cycle)

    parents, expected = CYCLES[cycle]
    drawn = _nesting(_debug_source(Path(app.outdir)), app.config.needs_flow_engine)
    assert drawn == expected
    assert _times_drawn(drawn) == Counter(parents.keys())


@pytest.mark.parametrize(
    "test_app",
    [_flow_params("needimport", "bare-two", "plantuml", render=True)],
    indirect=True,
)
def test_plantuml_renders_a_cycle_no_need_outside_it_holds(test_app: SphinxTestApp):
    """PlantUML used to be handed a diagram with no element, and reported it as an error
    ("Empty description"): the cycle's needs are drawn, so it renders."""
    app = test_app
    app.build()
    assert sorted(build_warnings(app)) == _rule_findings("needimport", "bare-two")
    assert len(list(Path(app.outdir).glob("_images/plantuml-*.svg"))) == 1


#: a cycle (A, Z) one of whose needs (A) has its first parent (P) left out by the
#: filter, so it is a root, while the root R reaches it through the cycle
ROOT_ON_A_CYCLE = {"R": [], "P": [], "A": ["P", "Z"], "Z": ["A", "R"]}

#: Where the needs come from this project (sphinx-needs#2661), A keeps P and Z keeps A:
#: no cycle is left, A (its parent P left out) is a root holding Z, and R holds nothing.
ROOT_ON_A_CYCLE_RULE = ({"A": ["P", "Z"], "Z": ["A", "R"]}, {})


@pytest.mark.parametrize(
    ("test_app", "route"),
    [
        pytest.param(
            {
                "buildername": "html",
                "files": _files(
                    route,
                    ROOT_ON_A_CYCLE,
                    '.. needflow::\n   :debug:\n   :filter: id != "P"\n',
                ),
                "confoverrides": {"needs_flow_engine": engine},
            },
            route,
            id=f"{route}-{engine}",
        )
        for route in ROUTES
        for engine in ENGINES
    ],
    indirect=["test_app"],
)
def test_needflow_draws_a_root_on_a_cycle_once(test_app: SphinxTestApp, route: str):
    """A need of a cycle whose first parent the filter leaves out is a root of the
    diagram; when an earlier root reaches it through the cycle, it is drawn there
    alone, not a second time as a root. Where the parent rule applies, the needs
    keep their first parents, and each is drawn once below them."""
    app = test_app
    app.build()
    assert sorted(build_warnings(app)) == _rule_findings(
        route, "", _index(route, ROOT_ON_A_CYCLE, ""), ROOT_ON_A_CYCLE_RULE
    )
    drawn = _nesting(_debug_source(Path(app.outdir)), app.config.needs_flow_engine)
    if route == "needs_external_needs":
        assert drawn == [("R", [("Z", [("A", [])])])]
    else:
        assert drawn == [("R", []), ("A", [("Z", [])])]


#: nine needs, each a parent of every other: the densest cycle of parents
DENSE = {
    f"N{index}": [f"N{other}" for other in range(1, 10) if other != index]
    for index in range(1, 10)
}

#: Imported (sphinx-needs#2661), each need keeps its first parent: N1 keeps N2, every
#: other need N1, so N1 and N2 are the one cycle left.
DENSE_RULE = (DENSE, {"N1": "N1 -> N2 -> N1", "N2": "N2 -> N1 -> N2"})


@pytest.mark.parametrize(
    ("test_app", "route"),
    [
        pytest.param(
            {
                "buildername": "html",
                "files": _files(route, DENSE, FLOW),
                "confoverrides": {"needs_flow_engine": engine},
            },
            route,
            id=f"{route}-{engine}",
        )
        for route in ("needimport", "needs_external_needs")
        for engine in ENGINES
    ],
    indirect=["test_app"],
)
def test_needflow_draws_a_dense_cycle_of_parents_once(
    test_app: SphinxTestApp, route: str
):
    """However many of its parents are in the diagram, a need of a cycle is drawn once:
    with every need a parent of every other, a node was drawn per simple path into it
    (for these nine needs a page of hundreds of megabytes). The nodes drawn are as
    many as the needs."""
    app = test_app
    app.build()
    assert sorted(build_warnings(app)) == _rule_findings(
        route, "", _index(route, DENSE, ""), DENSE_RULE
    )
    drawn = _nesting(_debug_source(Path(app.outdir)), app.config.needs_flow_engine)
    assert _times_drawn(drawn) == Counter(DENSE.keys())


# --- the other walkers of parent_needs and parent_needs_back, on the same cycles --------


def capture_sequences(app: SphinxTestApp) -> list[str]:
    """Collect the PlantUML source of every diagram on the resolved pages."""
    sources: list[str] = []

    def collect(app_, doctree, docname):
        for node in doctree.findall(plantuml):
            sources.append(node["uml"])

    app.connect("doctree-resolved", collect, priority=900)
    return sources


SEQUENCE = """\
.. needsequence:: From A
   :start: A
   :link_types: parent_needs

.. needsequence:: From B
   :start: B
   :link_types: parent_needs

.. needsequence:: From A, down
   :start: A
   :link_types: parent_needs_back

.. needsequence:: From B, down
   :start: B
   :link_types: parent_needs_back
"""


#: per cycle, the messages each sequence draws, as ``sender -> receiver: message``
SEQUENCE_MESSAGES = {
    "bare-two": [["A -> A: B"], ["B -> B: A"], ["A -> A: B"], ["B -> B: A"]],
    "rooted-two": [
        ["A -> A: B"],
        ["B -> B: A", "B -> R: A"],
        ["A -> A: B"],
        ["B -> B: A"],
    ],
}

#: Imported, the rooted cycle is a chain (sphinx-needs#2661): ``A`` keeps ``R`` alone,
#: so the sequence up from ``A`` has nothing to send (no diagram, its "no needs" text),
#: and the one up from ``B`` reaches ``R`` through ``A``; down, ``A``'s one child ``B``
#: has none, so the sequence from ``A`` has nothing to send either, and ``B``, with no
#: child, draws a diagram with no message (needsequence's own drawing of a start need
#: with no link, its participant left out).
SEQUENCE_MESSAGES_IMPORTED = {
    **SEQUENCE_MESSAGES,
    "rooted-two": [["B -> R: A"], []],
}


@pytest.mark.parametrize(
    ("test_app", "route", "cycle"),
    [
        pytest.param(
            {"buildername": "html", "files": _files(route, CYCLES[cycle][0], SEQUENCE)},
            route,
            cycle,
            id=f"{route}-{cycle}",
        )
        for route in ("needimport", "needs_external_needs")
        for cycle in SEQUENCE_MESSAGES
    ],
    indirect=["test_app"],
)
def test_needsequence_over_parents_from_a_need_of_a_cycle(
    test_app: SphinxTestApp, route: str, cycle: str
):
    """``needsequence`` walks the link types it is given from its start need, and
    does not walk again from a need it has already drawn: over ``parent_needs``, and
    over ``parent_needs_back`` (which it warns is an unknown link type, and walks as
    written, as the back links), from either need of a cycle, the walk ends. The
    messages are those of a build before the needflow fix."""
    app = test_app
    sources = capture_sequences(app)
    app.build()
    warnings = build_warnings(app)
    sequence = [w for w in warnings if w.endswith("[needs.needsequence]")]
    assert len(sequence) == 2
    assert all(
        "Unknown link type PARENT_NEEDS_BACK in needsequence" in warning
        for warning in sequence
    )
    assert sorted(set(warnings) - set(sequence)) == _rule_findings(route, cycle)
    assert [re.findall(r"^\w+ -> \w+: .*$", source, re.M) for source in sources] == (
        SEQUENCE_MESSAGES_IMPORTED if route == "needimport" else SEQUENCE_MESSAGES
    )[cycle]


@pytest.mark.parametrize(
    ("test_app", "route"),
    [
        pytest.param(
            {
                "buildername": "html",
                "files": _files(
                    route,
                    CYCLES["rooted-two"][0],
                    ".. needflow::\n   :debug:\n   :root_id: A\n"
                    "   :root_direction: both\n",
                ),
                "confoverrides": {"needs_flow_engine": engine},
            },
            route,
            id=f"{route}-{engine}",
        )
        for route in ("needimport", "needs_external_needs")
        for engine in ENGINES
    ],
    indirect=["test_app"],
)
def test_needflow_root_walk_from_a_need_of_a_cycle(test_app: SphinxTestApp, route: str):
    """``:root_id:`` walks the drawn link types from its need, never ``parent_needs``:
    from a need of a cycle, with no other link, only that need is drawn."""
    app = test_app
    app.build()
    assert sorted(build_warnings(app)) == _rule_findings(route, "rooted-two")
    assert _nesting(_debug_source(Path(app.outdir)), app.config.needs_flow_engine) == [
        ("A", [])
    ]


DERIVE_CONF = """\
needs_fields = {
    "level": {"schema": {"type": "integer"}},
    "top": {
        "schema": {"type": "integer"},
        "derive": {"kind": "max", "field": "level", "over": "parent_needs",
                   "transitive": True, "include_self": True},
    },
    "bottom": {
        "schema": {"type": "integer"},
        "derive": {"kind": "max", "field": "level", "over": "parent_needs_back",
                   "transitive": True},
    },
    "parent_level": {
        "schema": {"type": "integer"},
        "derive": {"kind": "copy", "field": "level", "over": "parent_needs"},
    },
    "nested": {
        "schema": {"type": "integer"},
        "derive": {"kind": "count", "over": "parent_needs_back"},
    },
}
"""

#: the rooted two-cycle, its levels R 1, A 2, B 3, given by ``needextend``
DERIVE_INDEX = """\
Derived
=======

.. req:: R
   :id: R
   :level: 1

.. req:: A
   :id: A
   :level: 2

.. req:: B
   :id: B
   :level: 3

.. needextend:: A
   :parent_needs: R, B

.. needextend:: B
   :parent_needs: A

.. req:: C
   :id: C
   :level: 4

.. req:: D
   :id: D
   :level: 5

.. needextend:: C
   :parent_needs: D

.. needextend:: D
   :parent_needs: C
"""

#: What the parent rule (sphinx-needs#2661) decides of ``DERIVE_INDEX``: ``A``, given
#: ``R`` and ``B``, keeps ``R``, so ``R``, ``A`` and ``B`` are a chain; ``C`` and ``D``
#: stay a cycle, which the transitive rules walk.
DERIVE_RULE = (
    {"A": ["R", "B"]},
    {"C": "C -> D -> C", "D": "D -> C -> D"},
)


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": [
                (Path("conf.py"), CONF_PY + DERIVE_CONF),
                (Path("index.rst"), DERIVE_INDEX),
            ],
        }
    ],
    indirect=True,
)
def test_derived_fields_over_a_cycle_of_parents(test_app: SphinxTestApp):
    """A transitive ``max`` over ``parent_needs`` and over its back links reads each need
    of the cycle once (the cycle is one strongly connected component); a ``copy`` and a
    ``count`` read one hop. Under the parent rule (sphinx-needs#2661) the rooted cycle
    ``R``, ``A``, ``B`` is a chain, and ``C``, ``D`` is the cycle."""
    app = test_app
    app.build()
    assert sorted(build_warnings(app)) == _rule_findings(
        "needextend", "", DERIVE_INDEX, DERIVE_RULE
    )
    assert _derived(app) == DERIVED[0]


SCHEMA_CONF = """\
needs_schema_definitions = {
    "schemas": [
        {
            "select": {"properties": {"type": {"const": "req"}}},
            "validate": {
                "network": {
                    "parent_needs": {
                        "items": {
                            "local": {"properties": {"type": {"const": "req"}}},
                            "network": {
                                "parent_needs": {
                                    "items": {
                                        "local": {
                                            "properties": {"type": {"const": "req"}}
                                        }
                                    }
                                }
                            },
                        }
                    }
                }
            },
        }
    ]
}
"""


@pytest.mark.parametrize(
    "test_app",
    [
        {
            "buildername": "html",
            "files": _files(
                "needimport", CYCLES["rooted-two"][0], "Text.\n", SCHEMA_CONF
            ),
        }
    ],
    indirect=True,
)
def test_schema_network_over_a_cycle_of_parents(test_app: SphinxTestApp):
    """A schema's ``network`` follows ``parent_needs`` one hop per level it nests, so a
    cycle is walked no deeper than the schema is; every need of it passes. Imported,
    the rooted cycle keeps its first parent (sphinx-needs#2661): the rule's one
    warning, and no schema warning."""
    app = test_app
    app.build()
    assert sorted(build_warnings(app)) == _rule_findings("needimport", "rooted-two")


#: The derived values of ``DERIVE_INDEX``, then with ``R``'s level 5:
#: ``top``, ``bottom``, ``parent_level``, ``nested``.
DERIVED = [
    {
        "R": (1, 3, None, 1),
        "A": (2, 3, 1, 1),
        "B": (3, None, 2, 0),
        "C": (5, 5, 5, 1),
        "D": (5, 5, 4, 1),
    },
    {
        "R": (5, 3, None, 1),
        "A": (5, 3, 5, 1),
        "B": (5, None, 2, 0),
        "C": (5, 5, 5, 1),
        "D": (5, 5, 4, 1),
    },
]


def _derived(app: SphinxTestApp) -> dict[str, tuple[Any, ...]]:
    """Per need, its derived values: ``top``, ``bottom``, ``parent_level``, ``nested``."""
    return {
        need_id: (need["top"], need["bottom"], need["parent_level"], need["nested"])
        for need_id, need in SphinxNeedsData(app.env).get_needs_view().items()
    }


def test_incremental_build_over_a_cycle_of_parents(make_app, tmp_path: Path):
    """A second build, after a need of the page changed, works out which needs compute
    a value from it over the links and back links of every type, ``parent_needs``
    among them, until no more do: over a cycle of parents, that ends, and every value
    read through the cycle follows the edit."""
    (tmp_path / "conf.py").write_text(CONF_PY + DERIVE_CONF, encoding="utf-8")
    page = tmp_path / "index.rst"
    page.write_text(DERIVE_INDEX, encoding="utf-8")

    values = []
    for fresh in (True, False):
        if not fresh:
            page.write_text(
                DERIVE_INDEX.replace(":level: 1", ":level: 5"), encoding="utf-8"
            )
        app = make_app("html", srcdir=tmp_path, freshenv=fresh)
        try:
            app.build()
            assert sorted(build_warnings(app)) == _rule_findings(
                "needextend", "", DERIVE_INDEX, DERIVE_RULE
            )
            values.append(_derived(app))
        finally:
            app.cleanup()
    assert values == DERIVED
