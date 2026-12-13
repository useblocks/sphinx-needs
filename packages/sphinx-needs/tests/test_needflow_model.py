"""Unit tests for the engine independent needflow graph model.

The model is what both needflow engines draw from, so the rules tested here -- which
needs the root walk reaches, which link types may be drawn, how a need is presented, and
which links become edges -- decide what *every* engine renders.  They are exercised
directly, without building a documentation project, so that a change in one of them is
reported as a rule that changed rather than as a diagram that moved.
"""

from __future__ import annotations

import logging
import random
from collections import Counter
from typing import Any
from unittest.mock import Mock

import pytest
from docutils import nodes

from sphinx_needs import filter_common
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsFlowType
from sphinx_needs.directives.needflow._model import (
    GraphNode,
    NodePresentation,
    build_node_tree,
    collect_edges,
    filter_by_tree,
    get_root_needs,
    resolve_color,
    resolve_link_types,
    resolve_presentation,
)
from sphinx_needs.filter_common import _need_by_need
from sphinx_needs.need_item import (
    NeedItem,
    NeedItemSourceDirective,
    NeedLink,
    NeedPartData,
    NeedsContent,
)
from sphinx_needs.needs_schema import FieldsSchema, LinkDisplayConfig, LinkSchema
from sphinx_needs.views import NeedsView

CORE_BASE: dict[str, Any] = {
    "id": "",
    "type": "story",
    "type_name": "User Story",
    "type_prefix": "US_",
    "type_color": "#BFD8D2",
    "type_style": "node",
    "status": None,
    "tags": [],
    "constraints": (),
    "title": "title",
    "collapse": False,
    "arch": {},
    "style": None,
    "layout": None,
    "hide": False,
    "external_css": "external_link",
    "has_dead_links": False,
    "has_forbidden_dead_links": False,
    "sections": (),
    "signature": None,
}


def need(
    id: str,
    *,
    links: list[str] | None = None,
    blocks: list[str] | None = None,
    parent: str | list[str] | None = None,
    children: list[str] | None = None,
    incoming: list[str] | None = None,
    blocked_by: list[str] | None = None,
    parts: tuple[str, ...] = (),
    part_incoming: dict[str, list[str]] | None = None,
    part_blocked_by: dict[str, list[str]] | None = None,
    docname: str | None = None,
    **core: Any,
) -> NeedItem:
    """Create a need item, with only the fields the graph model looks at.

    :param links: The ids the need links to.
    :param blocks: The ids the need blocks, a second link type.
    :param parent: The id of the need this one is nested in, or the ids of its parents,
        the one a build stores first (its ``parent_need``) first.
    :param children: The ids of the needs nested in this one.
    :param incoming: The ids of the needs linking to this one.
    :param blocked_by: The ids of the needs blocking this one.
    :param parts: The ids of the parts of the need.
    :param part_incoming: Per part id, the ids of the needs linking to that part, which
        ``incoming`` lists too, as a build lists them.
    :param part_blocked_by: Per part id, the ids of the needs blocking that part, which
        ``blocked_by`` lists too.
    :param docname: The document the need is defined in, if it matters.
    """
    return NeedItem(
        core={**CORE_BASE, "id": id, **core},
        content=NeedsContent(content="content", doctype=".rst"),
        extras={},
        links={
            "links": links or [],
            "blocks": blocks or [],
            "parent_needs": [parent] if isinstance(parent, str) else parent or [],
        },
        backlinks={
            "links": incoming or [],
            "blocks": blocked_by or [],
            "parent_needs": children or [],
        },
        parts=tuple(
            NeedPartData(
                id=part,
                content=f"part {part}",
                backlinks={
                    "links": [
                        NeedLink.from_string(source)
                        for source in (part_incoming or {}).get(part, [])
                    ],
                    "blocks": [
                        NeedLink.from_string(source)
                        for source in (part_blocked_by or {}).get(part, [])
                    ],
                },
            )
            for part in parts
        ),
        source=(
            NeedItemSourceDirective(docname=docname, lineno=1, lineno_content=1)
            if docname is not None
            else None
        ),
    )


def view(*needs: NeedItem) -> NeedsView:
    """Create a needs view of the given needs."""
    return NeedsView._from_needs({n["id"]: n for n in needs})


def link_schema(name: str = "links", **display: Any) -> LinkSchema:
    """Create a link field schema with the given display configuration."""
    return LinkSchema(
        name=name,
        schema={"type": "array", "items": {"type": "string"}},
        display=LinkDisplayConfig(outgoing=name, incoming=f"{name} back", **display),
    )


def flow(**options: Any) -> NeedsFlowType:
    """Create the needflow options that the model reads."""
    return {  # type: ignore[typeddict-item]
        "target_id": "needflow-index-0",
        "link_types": [],
        "highlight": "",
        "border_color": None,
        "show_link_names": False,
        **options,
    }


# --- the root walk -------------------------------------------------------------------


def test_walk_returns_only_the_root_when_it_is_unconnected():
    needs = view(need("A"), need("B"))
    assert set(filter_by_tree(needs, "A", ["links"], "both", None)) == {"A"}


def test_walk_of_an_unknown_root_returns_nothing():
    """A root that is not a need cannot select anything, rather than everything."""
    needs = view(need("A"), need("B"))
    assert set(filter_by_tree(needs, "MISSING", ["links"], "both", None)) == set()


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        ("outgoing", {"B", "C"}),
        ("incoming", {"B", "A"}),
        ("both", {"A", "B", "C"}),
    ],
)
def test_walk_follows_the_given_direction(direction, expected):
    """``outgoing`` follows links, ``incoming`` follows back links, ``both`` follows both."""
    a = need("A", links=["B"])
    b = need("B", links=["C"], incoming=["A"])
    c = need("C", incoming=["B"])
    assert (
        set(filter_by_tree(view(a, b, c), "B", ["links"], direction, None)) == expected
    )


@pytest.mark.parametrize(
    ("depth", "expected"),
    [(0, {"A"}), (1, {"A", "B"}), (2, {"A", "B", "C"}), (None, {"A", "B", "C", "D"})],
)
def test_walk_stops_at_the_given_depth(depth, expected):
    chain = [
        need("A", links=["B"]),
        need("B", links=["C"], incoming=["A"]),
        need("C", links=["D"], incoming=["B"]),
        need("D", incoming=["C"]),
    ]
    assert (
        set(filter_by_tree(view(*chain), "A", ["links"], "outgoing", depth)) == expected
    )


def test_walk_terminates_on_a_cycle():
    """A need already reached is not walked again, so a cycle cannot loop forever."""
    a = need("A", links=["B"], incoming=["C"])
    b = need("B", links=["C"], incoming=["A"])
    c = need("C", links=["A"], incoming=["B"])
    assert set(filter_by_tree(view(a, b, c), "A", ["links"], "outgoing", None)) == {
        "A",
        "B",
        "C",
    }


def test_walk_ignores_link_types_it_was_not_given():
    a = need("A", links=["B"], blocks=["C"])
    assert set(
        filter_by_tree(view(a, need("B"), need("C")), "A", ["links"], "outgoing", None)
    ) == {"A", "B"}


def test_walk_ignores_links_to_needs_outside_the_view():
    """A link to a need that no longer exists is a dead link, not a graph node."""
    a = need("A", links=["GONE"])
    assert set(filter_by_tree(view(a), "A", ["links"], "outgoing", None)) == {"A"}


# A part address reads as its need: a ``root_id`` naming a part starts the walk at the
# need, and a link to a part the need has leads to the need. The root's first step is
# the part's where the part has an answer of its own: incoming, it follows only the links
# naming that part; outgoing, the need's links, since a part has none. Every later step
# reads the need. A link to a part the need does not have is a dead link, and is not
# followed. A need id holding a ``.`` is read whole, as it was.


def _parts_and_links() -> list[NeedItem]:
    """``REQ_1``, with the parts ``p1``, ``p2`` and ``p3``, linked by ``A`` whole, by
    ``B`` at ``p1`` and by ``C`` at ``p2``, nothing linking ``p3``; ``REQ_1`` links
    ``UP_1``."""
    return [
        need(
            "REQ_1",
            parts=("p1", "p2", "p3"),
            links=["UP_1"],
            incoming=["A", "B", "C"],
            part_incoming={"p1": ["B"], "p2": ["C"]},
        ),
        need("A", links=["REQ_1"]),
        need("B", links=["REQ_1.p1"]),
        need("C", links=["REQ_1.p2"]),
        need("UP_1", incoming=["REQ_1"]),
    ]


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        ("incoming", {"REQ_1", "B"}),
        ("outgoing", {"REQ_1", "UP_1"}),
        ("both", {"REQ_1", "B", "UP_1"}),
    ],
)
def test_walk_from_a_part_steps_first_through_the_part(direction, expected):
    """The root ``REQ_1.p1`` is ``REQ_1``, at depth 0; its first incoming step follows the
    links naming ``p1`` alone, its first outgoing step ``REQ_1``'s links."""
    walked = filter_by_tree(
        view(*_parts_and_links()), "REQ_1.p1", ["links"], direction, None
    )
    assert set(walked) == expected


@pytest.mark.parametrize(
    ("direction", "expected"),
    [("incoming", {"REQ_1"}), ("both", {"REQ_1", "UP_1"})],
)
def test_walk_from_a_part_nothing_links_steps_in_nowhere(direction, expected):
    """``p3``'s back links are empty, however many ``REQ_1`` has: the first incoming
    step follows nothing."""
    walked = filter_by_tree(
        view(*_parts_and_links()), "REQ_1.p3", ["links"], direction, None
    )
    assert set(walked) == expected


@pytest.mark.parametrize(
    ("depth", "expected"), [(0, {"REQ_1"}), (1, {"REQ_1", "B", "UP_1"})]
)
def test_walk_from_a_part_counts_depth_from_its_need(depth, expected):
    """The part's need is the root, at depth 0: the part is no hop of its own."""
    walked = filter_by_tree(
        view(*_parts_and_links()), "REQ_1.p1", ["links"], "both", depth
    )
    assert set(walked) == expected


@pytest.mark.parametrize(
    ("root", "direction", "extra"),
    [
        # REQ_1 links X: X's back links lead to REQ_1, whose own are all followed
        ("X", "incoming", []),
        # Y links REQ_1.p1: the hop arrives at REQ_1 through a part, and REQ_1's
        # back links are still all followed, not p1's alone
        ("Y", "both", ["Y"]),
    ],
    ids=["incoming-into-the-need", "a-hop-through-a-part"],
)
def test_walk_narrows_the_roots_first_step_alone(root, direction, extra):
    """The narrow rule is the root's alone: a need the walk reaches later steps on with
    its own links, however the walk arrived at it."""
    _, a, b, c, _ = _parts_and_links()
    req_1 = need(
        "REQ_1",
        parts=("p1", "p2"),
        links=["X"],
        incoming=["A", "B", "C", *extra],
        part_incoming={"p1": ["B", *extra], "p2": ["C"]},
    )
    x = need("X", incoming=["REQ_1"])
    y = need("Y", links=["REQ_1.p1"])
    walked = filter_by_tree(
        view(req_1, a, b, c, x, y), root, ["links"], direction, None
    )
    assert set(walked) == {"X", "REQ_1", "A", "B", "C", *extra}


def test_walk_from_a_part_narrows_the_first_step_of_every_link_type():
    """Over ``links`` and ``blocks``, the first incoming step from ``REQ_1.p1`` reads
    the part's back links of each type: ``K``, blocking ``p1``, is reached; ``Y``,
    blocking ``REQ_1`` whole, is not."""
    req_1 = need(
        "REQ_1",
        parts=("p1",),
        incoming=["B"],
        blocked_by=["Y", "K"],
        part_incoming={"p1": ["B"]},
        part_blocked_by={"p1": ["K"]},
    )
    b = need("B", links=["REQ_1.p1"])
    y = need("Y", blocks=["REQ_1"])
    k = need("K", blocks=["REQ_1.p1"])
    needs = view(req_1, b, y, k)
    walked = filter_by_tree(needs, "REQ_1.p1", ["links", "blocks"], "incoming", None)
    assert set(walked) == {"REQ_1", "B", "K"}
    # the need whole steps in through both
    walked = filter_by_tree(needs, "REQ_1", ["links", "blocks"], "incoming", None)
    assert set(walked) == {"REQ_1", "B", "K", "Y"}


@pytest.mark.parametrize(
    "root", ["P.p9", "GONE.p1"], ids=["part-missing", "part-of-a-missing-need"]
)
def test_walk_from_a_part_that_does_not_resolve_returns_nothing(root):
    needs = view(need("P", parts=("p1",)), need("A"))
    assert set(filter_by_tree(needs, root, ["links"], "both", None)) == set()


def test_walk_follows_a_link_to_a_part_to_its_need():
    p = need("P", parts=("p1",), links=["Q"])
    q = need("Q")
    a = need("A", links=["P.p1"])
    walked = filter_by_tree(view(a, p, q), "A", ["links"], "outgoing", None)
    assert set(walked) == {"A", "P", "Q"}


def test_walk_through_a_part_is_one_hop():
    p = need("P", parts=("p1",), links=["Q"])
    a = need("A", links=["P.p1"])
    walked = filter_by_tree(view(a, p, need("Q")), "A", ["links"], "outgoing", 1)
    assert set(walked) == {"A", "P"}


def test_walk_reaches_a_need_once_through_two_of_its_parts(monkeypatch):
    """The walk lists each need it reaches once, P included, which A reaches through
    two of its parts: asserted on the ids the walk hands to the view, since a view, keyed
    by id, could not hold P twice."""
    handed: list[list[str]] = []
    filter_ids = NeedsView.filter_ids

    def spy(self: NeedsView, values):
        handed.append(list(values))
        return filter_ids(self, handed[-1])

    monkeypatch.setattr(NeedsView, "filter_ids", spy)
    p = need("P", parts=("p1", "p2"))
    a = need("A", links=["P.p1", "P.p2"])
    walked = filter_by_tree(view(a, p), "A", ["links"], "outgoing", None)
    assert handed == [["A", "P"]]
    assert sorted(walked) == ["A", "P"]


@pytest.mark.parametrize(
    "link", ["P.p9", "GONE.p1"], ids=["part-missing", "part-of-a-missing-need"]
)
def test_walk_does_not_follow_a_dead_part_link(link):
    a = need("A", links=[link])
    walked = filter_by_tree(
        view(a, need("P", parts=("p1",))), "A", ["links"], "outgoing", None
    )
    assert set(walked) == {"A"}


def test_walk_reads_a_need_id_holding_a_dot_whole():
    """``R.x`` is a need, and there is no need ``R``: the walk reaches it and starts at
    it, as in 9.3.0, which takes no side on what such an id should mean."""
    dotted = need("R.x", links=["B"], incoming=["A"])
    a = need("A", links=["R.x"])
    needs = view(a, dotted, need("B", incoming=["R.x"]))
    assert set(filter_by_tree(needs, "A", ["links"], "outgoing", None)) == {
        "A",
        "R.x",
        "B",
    }
    assert set(filter_by_tree(needs, "R.x", ["links"], "outgoing", None)) == {
        "R.x",
        "B",
    }


# --- the allowed link types ----------------------------------------------------------


def _schema(*names: str) -> FieldsSchema:
    schema = FieldsSchema()
    for name in names:
        schema.add_link_field(link_schema(name))
    return schema


def _config(**values: Any) -> NeedsSphinxConfig:
    config = Mock(spec=NeedsSphinxConfig)
    config.flow_link_types = ["links"]
    config.filter_data = {}
    config.variant_data_proxy = None
    config.variants = {}
    config.styles = {}
    for key, value in values.items():
        setattr(config, key, value)
    return config


def test_allowed_link_types_defaults_to_every_type_the_option_lists():
    allowed = resolve_link_types(
        flow(link_types=["links", "blocks"]),
        schema=_schema("links", "blocks", "checks"),
        config=_config(),
        location=nodes.paragraph(),
    )
    assert [link.name for link in allowed] == ["links", "blocks"]


def test_allowed_link_types_matches_names_case_insensitively():
    allowed = resolve_link_types(
        flow(link_types=["LINKS"]),
        schema=_schema("links", "blocks"),
        config=_config(),
        location=nodes.paragraph(),
    )
    assert [link.name for link in allowed] == ["links"]


def test_allowed_link_types_never_includes_parent_needs():
    """Nesting already shows the hierarchy, so a parent link is never drawn as an edge."""
    allowed = resolve_link_types(
        flow(link_types=["links", "parent_needs"]),
        schema=_schema("links", "parent_needs"),
        config=_config(),
        location=nodes.paragraph(),
    )
    assert [link.name for link in allowed] == ["links"]


def test_allowed_link_types_warns_about_an_unknown_name():
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    module_logger = logging.getLogger("sphinx.sphinx_needs.directives.needflow._model")
    handler = _Capture(level=logging.WARNING)
    module_logger.addHandler(handler)
    old_level = module_logger.level
    module_logger.setLevel(logging.WARNING)
    try:
        allowed = resolve_link_types(
            flow(link_types=["links", "BOGUS"]),
            schema=_schema("links"),
            config=_config(),
            location=nodes.paragraph(),
        )
    finally:
        module_logger.removeHandler(handler)
        module_logger.setLevel(old_level)

    assert [link.name for link in allowed] == ["links"]
    assert any(
        "Unknown link type BOGUS in needflow needflow-index-0" in record.getMessage()
        for record in records
    )


def test_allowed_link_types_falls_back_to_the_configuration():
    """Without the option, the (unreachable) ``needs_flow_link_types`` fallback applies."""
    allowed = resolve_link_types(
        flow(link_types=[]),
        schema=_schema("links", "blocks"),
        config=_config(flow_link_types=["blocks"]),
        location=nodes.paragraph(),
    )
    assert [link.name for link in allowed] == ["blocks"]


# --- the presentation of a need ------------------------------------------------------


def _presentation(item, **options: Any) -> NodePresentation:
    highlight = options.pop("highlight", "")
    origin_docname = options.pop("origin_docname", None)
    border_color = options.pop("border_color", None)
    config = _config(**options)
    return resolve_presentation(
        item,
        highlighted=_need_by_need(
            highlight, config, needs=[item], origin_docname=origin_docname
        )
        if highlight
        else None,
        border_color=border_color,
        config=config,
        location=nodes.paragraph(),
    )


def test_presentation_takes_the_style_and_color_of_the_need_type():
    presentation = _presentation(need("A", type_style="card", type_color="#FEDCD2"))
    assert presentation.type_style == "card"
    assert presentation.type_color == "#FEDCD2"


def test_presentation_of_a_type_without_a_color_has_no_color():
    """An empty color is no color, not a color named after the empty string."""
    assert _presentation(need("A", type_color="")).type_color is None


def test_presentation_of_a_need_part_is_always_a_rectangle():
    item = need("A", parts=("p1",)).get_part_item("p1")
    presentation = _presentation(item)
    assert presentation.type_style == "rectangle"


def test_presentation_highlights_a_need_that_passes_the_filter():
    presentation = _presentation(need("A", type="story"), highlight="type == 'story'")
    assert presentation.highlight is True


def test_presentation_does_not_highlight_a_need_that_fails_the_filter():
    presentation = _presentation(need("A", type="story"), highlight="type == 'spec'")
    assert presentation.highlight is False


def test_presentation_highlights_a_need_of_the_origin_document():
    """``c.this_doc()`` resolves against the document the needflow is written in."""
    presentation = _presentation(
        need("A", docname="index"), highlight="c.this_doc()", origin_docname="index"
    )
    assert presentation.highlight is True


def test_presentation_does_not_highlight_a_need_of_another_document():
    presentation = _presentation(
        need("A", docname="page"), highlight="c.this_doc()", origin_docname="index"
    )
    assert presentation.highlight is False


def test_presentation_highlight_without_an_origin_document_is_invalid(monkeypatch):
    """Without an origin document ``c.this_doc()`` has nothing to compare against.

    Every caller in the code base passes one, but the parameter is optional, so this
    pins that the failure is the explicit one rather than a silent False: a highlight
    failing on a need is reported (as ``needs.filter``) and does not highlight it.
    """
    reports: list[tuple[str, str]] = []
    monkeypatch.setattr(
        filter_common,
        "log_warning",
        lambda _log, message, subtype, **_: reports.append((message, subtype)),
    )
    presentation = _presentation(need("A", docname="index"), highlight="c.this_doc()")
    assert presentation.highlight is False
    assert len(reports) == 1
    assert "this_doc" in reports[0][0]
    assert reports[0][1] == "filter"


def test_presentation_resolves_the_border_color():
    assert _presentation(need("A"), border_color="FF0000").border_color == "FF0000"


def test_presentation_strips_a_leading_hash_from_the_border_color():
    """Each engine adds the prefix its own syntax needs, so the model holds neither."""
    assert _presentation(need("A"), border_color="#FF0000").border_color == "FF0000"


def test_presentation_border_color_of_an_unmatched_variant_is_none():
    item = need("A", type="story")
    assert (
        _presentation(item, border_color="[type == 'spec']:FF0000").border_color is None
    )


@pytest.mark.parametrize("border_color", ["v1:FF0000", "v1 :FF0000"])
def test_presentation_border_color_names_a_variant_before_a_blank(border_color):
    """``v1 :FF0000`` names the variant ``v1``, as ``v1:FF0000`` does."""
    item = need("A", type="story")
    presentation = _presentation(
        item, border_color=border_color, variants={"v1": "type == 'story'"}
    )
    assert presentation.border_color == "FF0000"


def test_presentation_highlight_wins_over_the_border_color():
    """A highlighted need gets no border color at all, rather than both."""
    presentation = _presentation(
        need("A", type="story"), highlight="type == 'story'", border_color="FF0000"
    )
    assert presentation.highlight is True
    assert presentation.border_color is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("#", None),
        ("FF0000", "FF0000"),
        ("#FF0000", "FF0000"),
        ("  #FF0000  ", "FF0000"),
        (False, "False"),
    ],
)
def test_resolve_color(value, expected):
    assert resolve_color(value) == expected


# --- the node tree -------------------------------------------------------------------


def _tree(*needs) -> tuple[list[GraphNode], dict[str, GraphNode]]:
    return build_node_tree(
        list(needs),
        lambda n: NodePresentation(
            type_style="node", type_color=None, highlight=False, border_color=None
        ),
    )


def test_root_needs_are_the_needs_without_a_parent_in_the_result():
    parent = need("P", children=["C"])
    child = need("C", parent="P")
    assert [n["id"] for n in get_root_needs([parent, child])] == ["P"]
    assert [n["id"] for n in get_root_needs([child])] == ["C"]


def test_root_needs_never_include_a_need_part():
    parent = need("P", parts=("p1",))
    part = parent.get_part_item("p1")
    assert [n["id"] for n in get_root_needs([parent, part])] == ["P"]


def test_tree_nests_children_and_parts_of_the_result():
    parent = need("P", children=["C"], parts=("p1", "p2"))
    child = need("C", parent="P")
    roots, drawn = _tree(parent, parent.get_part_item("p1"), child)

    assert [root.need["id"] for root in roots] == ["P"]
    assert [part.need["id_complete"] for part in roots[0].parts] == ["P.p1"]
    assert [c.need["id"] for c in roots[0].children] == ["C"]
    assert set(drawn) == {"P", "P.p1", "C"}


def test_tree_omits_children_and_parts_that_were_filtered_out():
    """What is drawn follows the result, even though the *nesting block* does not."""
    parent = need("P", children=["C"], parts=("p1",))
    roots, drawn = _tree(parent)
    assert roots[0].parts == []
    assert roots[0].children == []
    assert set(drawn) == {"P"}


def test_tree_does_not_draw_a_part_whose_need_was_filtered_out():
    parent = need("P", parts=("p1",))
    roots, drawn = _tree(parent.get_part_item("p1"))
    assert roots == []
    assert drawn == {}


def test_tree_nests_grandchildren():
    parent = need("P", children=["C"])
    child = need("C", parent="P", children=["G"])
    grandchild = need("G", parent="C")
    roots, drawn = _tree(parent, child, grandchild)
    assert [g.need["id"] for g in roots[0].children[0].children] == ["G"]
    assert set(drawn) == {"P", "C", "G"}


# --- the node tree over a cycle of parents (sphinx-needs#2656) --------------------------


Shape = list[tuple[str, "Shape"]]


def _shape(nodes: list[GraphNode]) -> Shape:
    """The nesting of a drawn tree: each node's id, with the shape of its children."""
    return [(node.need["id"], _shape(node.children)) for node in nodes]


def _times_drawn(nodes: list[GraphNode]) -> Counter[str]:
    """How often each id is drawn as a node of the tree."""
    counts: Counter[str] = Counter()
    for node in nodes:
        counts[node.need["id"]] += 1
        counts += _times_drawn(node.children)
    return counts


#: Each case: the needs of the result, in result order, as a build stores them (the
#: ``parent_needs`` sorted, so ``parent_need`` is the first), and the nesting drawn.
PARENT_CYCLES: dict[str, tuple[list[NeedItem], Shape]] = {
    # the issue's file: a need that is its own parent, and also nested in a root
    "issue": (
        [
            need("SR", children=["SELF2"]),
            need("SELF2", parent=["SELF2", "SR"], children=["SELF2"]),
        ],
        [("SR", [("SELF2", [])])],
    ),
    # a need that is its own only parent: no root reaches it
    "bare-self": (
        [need("S1", parent="S1", children=["S1"])],
        [("S1", [])],
    ),
    # two needs nested in each other, and in nothing else
    "bare-two": (
        [
            need("A", parent="B", children=["B"]),
            need("B", parent="A", children=["A"]),
        ],
        [("A", [("B", [])])],
    ),
    # the same cycle, one of its needs also nested in a root
    "rooted-two": (
        [
            need("R", children=["A"]),
            need("A", parent=["B", "R"], children=["B"]),
            need("B", parent="A", children=["A"]),
        ],
        [("R", [("A", [("B", [])])])],
    ),
    # the need first in the result heads a cycle no root reaches, not the smallest id
    "bare-two-reversed": (
        [
            need("B", parent="A", children=["A"]),
            need("A", parent="B", children=["B"]),
        ],
        [("B", [("A", [])])],
    ),
    "bare-three": (
        [
            need("X1", parent="X3", children=["X2"]),
            need("X2", parent="X1", children=["X3"]),
            need("X3", parent="X2", children=["X1"]),
        ],
        [("X1", [("X2", [("X3", [])])])],
    ),
    "bare-three-from-the-middle": (
        [
            need("X2", parent="X1", children=["X3"]),
            need("X3", parent="X2", children=["X1"]),
            need("X1", parent="X3", children=["X2"]),
        ],
        [("X2", [("X3", [("X1", [])])])],
    ),
    # a need nested in a cycle no root reaches, first in the result: the cycle is
    # headed by its own need first in the result, and the need is drawn inside it
    "below-a-bare-cycle": (
        [
            need("C", parent="B"),
            need("B", parent="A", children=["A", "C"]),
            need("A", parent="B", children=["B"]),
        ],
        [("B", [("A", []), ("C", [])])],
    ),
    # the same, the need first in the result entering the cycle at its later need: the
    # cycle is still headed by its own need first in the result, not where it is entered
    "below-a-bare-cycle-entered-late": (
        [
            need("C", parent="A"),
            need("B", parent="A", children=["A"]),
            need("A", parent="B", children=["B", "C"]),
        ],
        [("B", [("A", [("C", [])])])],
    ),
    # a need of a cycle whose first parent was left out of the result (P) is a root, and
    # an earlier root reaches it through the cycle: it is drawn there, and not again
    "a-root-on-a-cycle-reached-before": (
        [
            need("R", children=["Z"]),
            need("A", parent=["P", "Z"], children=["Z"]),
            need("Z", parent=["A", "R"], children=["A"]),
        ],
        [("R", [("Z", [("A", [])])])],
    ),
    # a cycle no root reaches is drawn among the roots, where its head is in the result
    "two-bare-cycles-and-a-root": (
        [
            need("C", parent="D", children=["D"]),
            need("R"),
            need("A", parent="B", children=["B"]),
            need("B", parent="A", children=["A"]),
            need("D", parent="C", children=["C"]),
        ],
        [("C", [("D", [])]), ("R", []), ("A", [("B", [])])],
    ),
}


@pytest.mark.parametrize("case", list(PARENT_CYCLES))
def test_tree_draws_each_need_of_a_cycle_of_parents_once(case: str):
    """A cycle of parents is drawn as a tree, each of its needs once (sphinx-needs#2656).

    Walking down from the roots, an edge into the need itself or into a need above it
    on the path is the edge that closes the cycle, and is not drawn: the walk used to
    recurse until Python's recursion limit. A cycle that no root reaches used to be
    drawn nowhere; it is drawn headed by its need that comes first in the result, the
    edge nesting that need into the cycle left out.
    """
    found, expected = PARENT_CYCLES[case]
    roots, drawn = _tree(*found)
    assert _shape(roots) == expected
    assert _times_drawn(roots) == Counter(n["id"] for n in found)
    assert set(drawn) == {n["id"] for n in found}


def test_tree_draws_a_need_with_two_drawn_parents_inside_each():
    """The fix for cycles keeps how a need with two parents in the result is drawn:
    inside each of them, as before (a need is drawn once per path it is reached by)."""
    first = need("P1", children=["C"])
    second = need("P2", children=["C"])
    child = need("C", parent=["P1", "P2"])
    roots, drawn = _tree(first, second, child)
    assert _shape(roots) == [("P1", [("C", [])]), ("P2", [("C", [])])]
    assert set(drawn) == {"P1", "P2", "C"}


def test_tree_draws_a_cycle_reached_from_two_parents_once():
    """A need of a cycle that has another parent in the result is reached by two
    paths, and drawn on the first alone: a need of a cycle is drawn once, unlike a need
    with two parents that is on no cycle."""
    root = need("R", children=["A", "B"])
    a = need("A", parent=["B", "R"], children=["B"])
    b = need("B", parent=["A", "R"], children=["A"])
    roots, _ = _tree(root, a, b)
    assert _shape(roots) == [("R", [("A", [("B", [])])])]


def _all_to_all(count: int) -> list[NeedItem]:
    """``count`` needs, each a parent of every other: the densest cycle of parents."""
    ids = [f"N{index}" for index in range(1, count + 1)]
    return [
        need(
            need_id,
            parent=[other for other in ids if other != need_id],
            children=[other for other in ids if other != need_id],
        )
        for need_id in ids
    ]


@pytest.mark.parametrize("count", [4, 10])
def test_tree_draws_a_dense_cycle_of_parents_once(count: int):
    """Each need of a cycle is drawn once, however many of its parents are in the
    result: with every need a parent of every other, the walk used to draw a node per
    simple path (about e * (n - 1)! of them: 13700 for 8 needs, and 10 needs did not
    finish in minutes), so the number of nodes is bounded by the number of needs."""
    found = _all_to_all(count)
    roots, drawn = _tree(*found)
    assert _times_drawn(roots) == Counter(n["id"] for n in found)
    if count == 4:
        assert _shape(roots) == [("N1", [("N2", [("N3", [("N4", [])])])])]
    assert set(drawn) == {n["id"] for n in found}


def _old_tree(found: list[NeedItem]) -> Shape:
    """The tree as ``build_node_tree`` drew it before cycles were handled: every
    need inside each need of the result whose back links name it, from the roots."""
    by_id = {n["id"]: n for n in found}

    def shape(n: NeedItem) -> tuple[str, Shape]:
        return (
            n["id"],
            [shape(by_id[c]) for c in n["parent_needs_back"] if c in by_id],
        )

    return [shape(root) for root in get_root_needs(list(found))]


def _on_a_cycle(found: list[NeedItem]) -> set[str]:
    """The ids of the needs of ``found`` that reach themselves through the nesting
    among them, worked out by brute force."""
    ids = {n["id"] for n in found}
    children = {n["id"]: [c for c in n["parent_needs_back"] if c in ids] for n in found}
    on_cycle = set()
    for start in ids:
        seen: set[str] = set()
        todo = list(children[start])
        while todo:
            current = todo.pop()
            if current == start:
                on_cycle.add(start)
                break
            if current not in seen:
                seen.add(current)
                todo.extend(children[current])
    return on_cycle


def _random_result(seed: int) -> list[NeedItem]:
    """A small random project of needs, each with up to three parents among all its
    needs (itself included), stored as a build stores them, and a random part of it
    as the result, in a random order."""
    rng = random.Random(seed)
    ids = [f"N{index}" for index in range(rng.randint(1, 9))]
    parents = {i: sorted(set(rng.choices(ids, k=rng.randint(0, 3)))) for i in ids}
    children = {i: sorted(c for c in ids if i in parents[c]) for i in ids}
    result = [i for i in ids if rng.random() < 0.85]
    rng.shuffle(result)
    return [need(i, parent=parents[i], children=children[i]) for i in result]


@pytest.mark.parametrize("seed", range(300))
def test_tree_over_random_parents(seed: int):
    """Over random parents (cycles, self-parents, parents left out of the result), the
    tree is built, every need of the result is drawn, a need on a cycle is drawn at
    most once, and without a cycle the tree is the one drawn before."""
    found = _random_result(seed)
    roots, drawn = _tree(*found)
    times = _times_drawn(roots)
    assert set(times) == set(drawn) == {n["id"] for n in found}
    on_cycle = _on_a_cycle(found)
    assert {i: times[i] for i in on_cycle if times[i] != 1} == {}
    if not on_cycle:
        assert _shape(roots) == _old_tree(found)


# --- the edges -----------------------------------------------------------------------


def test_edges_are_collected_per_need_and_link_type():
    a = need("A", links=["B"], blocks=["B"])
    b = need("B")
    edges = collect_edges(
        [a, b], [link_schema("links"), link_schema("blocks")], {"A", "B"}
    )
    assert [(e.source_id, e.target_id, e.link_type.name) for e in edges] == [
        ("A", "B", "links"),
        ("A", "B", "blocks"),
    ]


def test_edges_to_a_need_outside_the_result_are_dropped():
    """A link whose target was filtered out has nothing to point at."""
    a = need("A", links=["B", "C"])
    edges = collect_edges([a, need("B")], [link_schema()], {"A", "B"})
    assert [e.target_id for e in edges] == ["B"]


def test_edges_of_a_link_type_that_is_not_allowed_are_not_collected():
    a = need("A", links=["B"], blocks=["B"])
    edges = collect_edges([a, need("B")], [link_schema("blocks")], {"A", "B"})
    assert [e.link_type.name for e in edges] == ["blocks"]


def test_edges_record_whether_their_ends_are_drawn():
    """A need part of a filtered out need is in the result, but is not drawn."""
    parent = need("P", parts=("p1",))
    part = parent.get_part_item("p1")
    a = need("A", links=["P.p1"])
    edges = collect_edges([a, part], [link_schema()], {"A"})
    assert len(edges) == 1
    assert edges[0].source_drawn is True
    assert edges[0].target_drawn is False


def test_edges_of_a_need_part_are_marked_as_part_edges():
    parent = need("P", parts=("p1",))
    part = parent.get_part_item("p1")
    a = need("A", links=["P.p1"])
    edges = collect_edges([a, part], [link_schema()], {"A", "P.p1"})
    assert edges[0].is_part is True


def test_edges_between_needs_are_not_part_edges():
    a = need("A", links=["B"])
    edges = collect_edges([a, need("B")], [link_schema()], {"A", "B"})
    assert edges[0].is_part is False


def test_edge_style_is_the_part_style_for_a_part_edge():
    """A part edge takes ``style_part``, a need edge takes ``style``."""
    parent = need("P", parts=("p1",))
    part = parent.get_part_item("p1")
    a = need("A", links=["P.p1", "B"])
    schema = link_schema(style="dashed", style_part="dotted")
    edges = collect_edges([a, part, need("B")], [schema], {"A", "B", "P.p1"})
    styles = {e.target_id: e.style for e in edges}
    assert styles == {"P.p1": "dotted", "B": "dashed"}


def test_an_edge_from_a_need_whose_id_holds_a_dot_is_not_a_part_edge():
    """A need's own id does not make its links part edges: ``R.x`` is a need (there is
    no need ``R``), and its link to the need ``B`` is a link between two needs."""
    dotted = need("R.x", links=["B"])
    edges = collect_edges([dotted, need("B")], [link_schema()], {"R.x", "B"})
    assert [(e.source_id, e.target_id, e.is_part) for e in edges] == [
        ("R.x", "B", False)
    ]


def test_an_edge_to_a_need_whose_id_holds_a_dot_is_styled_as_before():
    """A link to the need ``R.x`` (there is no need ``R``) names the part ``x`` of
    ``R`` as a link is read, and is styled as a part edge, as in 9.3.0: what a link to a
    need whose id holds a ``.`` means is not settled, so its style is not changed."""
    a = need("A", links=["R.x"])
    edges = collect_edges([a, need("R.x")], [link_schema()], {"A", "R.x"})
    assert [(e.target_id, e.is_part) for e in edges] == [("R.x", True)]


def test_an_edge_to_a_part_of_a_namespaced_need_is_a_part_edge():
    parent = need("nc::P", parts=("p1",))
    part = parent.get_part_item("p1")
    a = need("A", links=["nc::P.p1"])
    edges = collect_edges([a, part], [link_schema()], {"A", "nc::P.p1"})
    assert [(e.target_id, e.is_part) for e in edges] == [("nc::P.p1", True)]
