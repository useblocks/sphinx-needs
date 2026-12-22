"""The engine independent graph model behind a ``needflow``.

Both needflow engines draw the same graph and differ only in the syntax they write it
in.  This module computes that graph exactly once -- which needs are drawn, how they
nest, how each one is presented, and which edges connect them -- so that
:mod:`~sphinx_needs.directives.needflow._plantuml` and
:mod:`~sphinx_needs.directives.needflow._graphviz` are left with nothing but the
emission of their own syntax.

The model holds resolved values, never syntax: a colour is a colour, not ``#FF0000`` or
``line:FF0000``, and the nesting of needs is a tree, not braces or a ``subgraph``.

Frozen accidents
----------------

Several behaviours reproduced here are accidents of the original per-engine
implementations rather than designed semantics.  They are preserved deliberately --
this module exists to make the two engines share one implementation, not to change what
either of them draws -- and are called out at the point where they happen:

- :func:`filter_by_tree` walks depth first, so ``root_depth`` depends on traversal order.
- ``parent_needs`` is dropped from the allowed link types *before* the root walk, so
  ``root_id`` never follows the need hierarchy.
- The root walk runs before the filter, not after it.
- An edge may point at a need that is not drawn as a node (see :class:`GraphEdge`).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Literal

from docutils import nodes
from sphinx.application import Sphinx

from sphinx_needs._link_look import LinkLook, read_link_look
from sphinx_needs._part_address import need_and_part_at, need_at
from sphinx_needs._styles import NodeLook, resolve_node_look
from sphinx_needs.config import NeedsSphinxConfig, NeedType
from sphinx_needs.data import NeedsFlowType, SphinxNeedsData
from sphinx_needs.filter_common import (
    _need_by_need,
    _report_filter_text,
    _report_parts_in_view,
    _views_include_parts,
    apply_max_items,
    process_filters,
)
from sphinx_needs.functions.order import strongly_connected
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem, NeedLink, NeedPartData, NeedPartItem
from sphinx_needs.needs_schema import FieldsSchema, LinkDisplayConfig, LinkShape
from sphinx_needs.variants import match_variants
from sphinx_needs.views import NeedsView

from ._options import (
    FlowDirection,
    LegendSpec,
    LinkLabels,
    compile_legends,
    resolve_direction,
    resolve_legend,
    resolve_link_labels,
)

LOGGER = get_logger(__name__)

#: The location accepted by the warning machinery of the values resolved here.
LocationType = tuple[str, int | None] | nodes.Element


def filter_by_tree(
    needs_view: NeedsView,
    root_id: str,
    link_names: list[str],
    direction: Literal["both", "incoming", "outgoing"],
    depth: int | None,
) -> NeedsView:
    """Filter all needs by the given ``root_id``,
    and all needs that are connected to the root need by the given ``link_types``, in the given ``direction``.

    .. note:: The frontier is a dict popped from the end, i.e. the walk is depth first,
       and the first visit of a need wins.  A need reachable at two different depths can
       therefore be recorded at the deeper one and have its subtree pruned by ``depth``.
       This makes ``root_depth`` dependent on traversal order; it is kept as is.

    A part address reads as its need (:func:`~sphinx_needs._part_address.need_at`): a
    ``root_id`` naming a part starts the walk at its need, and a link to a part the need
    has leads to the need, one hop like any link. A link to a part the need does not
    have is a dead link, and is not followed from the need that holds it; it still
    counts in the target need's back links, so an incoming walk reaches its source.

    The first step from a ``root_id`` naming a part is the part's where the part has an
    answer of its own: incoming, it follows the part's back links, the links naming that
    part alone; outgoing, its need's links, since a part has none. Every later step
    follows the need's links, however the walk arrived at the need.
    """
    if (start := need_and_part_at(needs_view, root_id)) is None:
        return needs_view.filter_ids([])
    root_need, root_part = start
    # where the root's first incoming step reads its back links: the part's, for a part
    root_back_links: NeedItem | NeedPartItem = (
        root_need if root_part is None else NeedPartItem(root_need, root_part.id)
    )
    roots = {root_need["id"]: (0, root_need)}
    link_prefixes = (
        (("_back", True),)
        if direction == "incoming"
        else (("", False),)
        if direction == "outgoing"
        else (("", False), ("_back", True))
    )
    links_to_process = [
        (link + suffix, back) for link in link_names for suffix, back in link_prefixes
    ]

    need_ids: list[str] = []
    while roots:
        root_id, (root_depth, root) = roots.popitem()
        if root_id in need_ids:
            continue
        if depth is not None and root_depth > depth:
            continue
        need_ids.append(root_id)
        for link_type_name, back in links_to_process:
            # the root, alone at depth 0, steps in through its part's back links
            holder = root_back_links if back and root_depth == 0 else root
            for address in holder.get(link_type_name, []):
                if (linked := need_at(needs_view, address)) is not None:
                    roots[linked["id"]] = (root_depth + 1, linked)

    return needs_view.filter_ids(need_ids)


def resolve_color(value: str | int | float | bool | None) -> str | None:
    """Normalise a resolved color option value to an engine neutral form.

    A color may be written with or without a leading ``#``, and each engine adds the
    prefix that its own syntax requires, so any leading ``#`` characters are stripped here.
    An unset or empty value means "no color", rather than a color named after the
    string representation of the value.

    :param value: The resolved value of a color option,
        e.g. the return value of :func:`~sphinx_needs.variants.match_variants`.
    :return: The color without a leading ``#``, or ``None`` if no color was given.
    """
    if value is None:
        return None
    return str(value).strip().lstrip("#") or None


def get_root_needs(found_needs: list[NeedItem | NeedPartItem]) -> list[NeedItem]:
    """Select the needs that start a nesting tree.

    A need is a root if it has no parent need, or if its parent is not part of the
    result.  Need parts are never roots: they are only ever drawn inside their need.

    :param found_needs: The needs and need parts that passed the filter.
    :return: The needs to draw at the top level, in the order they were given.
    """
    return_list = []
    for current_need in found_needs:
        if current_need["is_need"] and isinstance(current_need, NeedItem):
            if "parent_need" not in current_need or current_need["parent_need"] == "":
                # need has no parent, we have to add the need to the root needs
                return_list.append(current_need)
            else:
                parent_found: bool = False
                for elements in found_needs:
                    if elements["id"] == current_need["parent_need"]:
                        parent_found = True
                        break
                if not parent_found:
                    return_list.append(current_need)
    return return_list


@dataclass(frozen=True)
class NodePresentation:
    """The resolved presentation of a single drawn need, free of any engine syntax."""

    type_style: str
    """The style name of the need type, or ``rectangle`` for a need part.

    A need part has no style of its own, and both engines happen to spell their fallback
    for one the same way, so the name is shared here rather than left to each engine.
    """

    type_color: str | None
    """The color of the need type as configured, or ``None`` if it has none.

    This is the raw configured value: it may or may not carry a leading ``#``,
    which each engine handles in the way its own syntax requires.
    """

    highlight: bool
    """Whether the need passed the ``highlight`` filter, and so gets a red outline."""

    border_color: str | None
    """The resolved ``border_color``, without a leading ``#``.

    ``None`` if the option was not given, resolved to nothing, or if ``highlight``
    applies -- a highlight always takes precedence over a border color.
    """

    look: NodeLook = field(default_factory=NodeLook)
    """The look the need's style classes give
    (:func:`~sphinx_needs._styles.resolve_node_look`).

    A need part takes its need's classes but never their ``shape``: it is drawn as
    :attr:`type_style` says. The engines draw, lowest first: the fill from the need
    type's color, then :attr:`NodeLook.fill <sphinx_needs._styles.NodeLook.fill>`; the
    border from :attr:`NodeLook.border <sphinx_needs._styles.NodeLook.border>`, then
    :attr:`border_color`, then :attr:`highlight`; the shape from :attr:`type_style`,
    then :attr:`NodeLook.shape <sphinx_needs._styles.NodeLook.shape>`.
    """

    @property
    def fill(self) -> str | None:
        """The fill to draw: the classes' fill, above the need type's color (which may
        carry a leading ``#`` or not, as :attr:`type_color` says)."""
        return self.look.fill or self.type_color


@dataclass
class GraphNode:
    """A single drawn need or need part, and everything drawn inside it."""

    need: NeedItem | NeedPartItem
    """The need or need part itself."""

    presentation: NodePresentation
    """How the need is to be presented."""

    parts: list[GraphNode] = field(default_factory=list)
    """The parts of the need drawn inside it, in the need's stored order: those of the
    result, or with ``:show_parts:`` every part the need has.

    Empty for a need part: parts cannot have parts.
    """

    children: list[GraphNode] = field(default_factory=list)
    """The child needs that are part of the result, in the order of the parent's back links.

    Empty for a need part, which is never recursed into.
    """


def link_look(display: LinkDisplayConfig) -> LinkLook:
    """The look of a link type's edges, read from its display keys as stored: each key
    it does not write holds its default. A value that is not usable was reported, and
    left out, where the link type was read."""
    keys = {
        key: getattr(display, key)
        for key in ("line", "arrow", "color", "style", "style_start", "style_end")
    }
    return read_link_look(keys)[0]


@dataclass(frozen=True)
class GraphEdge:
    """A single link between two needs of the result."""

    source_id: str
    """The complete id of the need the link starts at."""

    target_id: str
    """The complete id of the need the link points at."""

    link_type: LinkShape
    """The link field the link belongs to, carrying its display configuration."""

    is_part: bool
    """Whether the link names a need part, which is styled differently."""

    source_drawn: bool
    """Whether the source need is drawn as a node.

    A need that is part of the result is not necessarily drawn: a need part whose need
    was filtered out has nowhere to be drawn, but its links are still collected here.
    """

    target_drawn: bool
    """Whether the target need is drawn as a node (see :attr:`source_drawn`)."""

    part_ids: tuple[str, ...] = ()
    """The parts of the target need the edge stands for, in the need's stored order.

    Set where the result holds needs alone: the edge then stands for every link of its
    source, of its link type, naming a part of the target need (:func:`collect_edges`).
    Empty for any other edge.
    """

    @property
    def style(self) -> str:
        """The configured line style to use for this link."""
        return (
            self.link_type.display.style_part
            if self.is_part
            else self.link_type.display.style
        )

    @property
    def look(self) -> LinkLook:
        """The look of the link type's edges (:func:`link_look`); on a part edge its
        ``arrow`` alone applies, its line and colour being :attr:`style`'s."""
        return link_look(self.link_type.display)

    def label(self, labels: LinkLabels) -> str | None:
        """The text to write on this edge: what the diagram labels its edges with, then
        the part ids the edge stands for, ``", "``-joined.

        Both are one label of two lines: the line break is the two characters ``\\n``,
        which PlantUML and dot both read as one. Each backslash of a part id is doubled,
        which both read as one backslash, so a backslash in the id is drawn as written
        (an id ending in one would otherwise escape dot's closing quote). Nothing else of
        an id is escaped here: PlantUML still reads its own markup in one, as it does in
        the link type's name, which is written as it is, as it was before.

        :param labels: What the diagram labels its edges with.
        :return: The label, or ``None`` for an unlabelled edge.
        """
        match labels:
            case "outgoing":
                name: str | None = self.link_type.display.outgoing
            case "incoming":
                name = self.link_type.display.incoming
            case "type":
                name = self.link_type.name
            case _:
                name = None
        if not self.part_ids:
            return name
        parts = ", ".join(part_id.replace("\\", "\\\\") for part_id in self.part_ids)
        return f"{name}\\n{parts}" if name else parts


@dataclass
class NeedflowGraph:
    """The complete graph of one needflow, ready to be emitted by any engine."""

    needs: list[NeedItem | NeedPartItem]
    """All needs and need parts that passed the filter, after the ``max_items`` cap.

    With ``:show_parts:`` the needs alone: the parts drawn are each need's own
    (:attr:`GraphNode.parts`), never the filter's."""

    total_needs: int
    """How many needs passed the filter, before the ``max_items`` cap (with
    ``:show_parts:``, how many needs, its parts left out)."""

    roots: list[GraphNode]
    """The top level nodes, each carrying the nodes nested inside it."""

    nodes: dict[str, GraphNode]
    """Every drawn node, by complete id, in the order the nodes are drawn."""

    edges: list[GraphEdge]
    """Every link between needs of the result, in the order the engines emit them."""

    link_labels: LinkLabels
    """What edges are to be labelled with, if anything."""

    legend: LegendSpec | None
    """The legend to describe the diagram with, or ``None`` for no legend."""

    drawn_types: list[NeedType]
    """The configured need types the diagram actually drew, in configuration order."""

    drawn_link_types: list[LinkShape]
    """The link fields the diagram actually drew edges for, in schema order."""

    direction: FlowDirection
    """The direction the diagram is drawn in, as an intent rather than an engine token.

    Each engine spells this in its own syntax, and degrades it if it must."""

    config_direction: FlowDirection | None
    """The direction the engine configuration already sets, if any.

    An engine needs this to know whether it has to restate a direction in order to
    override the configuration blob it emits first."""


def resolve_link_types(
    attributes: NeedsFlowType,
    /,
    *,
    schema: FieldsSchema,
    config: NeedsSphinxConfig,
    location: nodes.Element,
) -> list[LinkShape]:
    """Resolve which link fields a needflow may draw.

    Unknown names given to the ``link_types`` option are warned about, but otherwise
    ignored.

    .. note:: ``parent_needs`` is always removed, so that a child need is not linked to
       its parent by an edge as well as by nesting.  This happens *before* the list is
       used for the root walk, so :option:`root_id <needflow:root_id>` cannot follow the
       need hierarchy either; it is kept as is.

    :param attributes: The needflow's options.
    :param schema: The schema holding all link fields.
    :param config: The Sphinx-Needs configuration.
    :param location: Where to report unknown link type names.
    :return: The link fields to draw, in schema order.
    """
    link_type_names = [link.name.upper() for link in schema.iter_link_fields()]
    option_link_types = [link.upper() for link in attributes["link_types"]]
    for lt in option_link_types:
        if lt not in link_type_names:
            log_warning(
                LOGGER,
                "Unknown link type {link_type} in needflow {flow}. Allowed values: {link_types}".format(
                    link_type=lt,
                    flow=attributes["target_id"],
                    link_types=",".join(link_type_names),
                ),
                "needflow",
                location=location,
            )

    # the `needs_flow_link_types` fallback is reached only when the directive's
    # default, every link type but the summary ones, is empty (every link type is a
    # summary): it leaves the summaries out too, as the default does
    config_link_types = [link.upper() for link in config.flow_link_types]

    allowed_link_types: list[LinkShape] = []
    for link_field in schema.iter_link_fields():
        # Skip link-type handling, if it is not part of a specified list of allowed link_types or
        # if not part of the overall configuration of needs_flow_link_types
        if (
            attributes["link_types"]
            and link_field.name.upper() not in option_link_types
        ) or (
            not attributes["link_types"]
            and (link_field.name.upper() not in config_link_types or link_field.summary)
        ):
            continue
        # skip creating links from child needs to their own parent need
        if link_field.name == "parent_needs":
            continue
        allowed_link_types.append(link_field)
    return allowed_link_types


def build_graph(
    app: Sphinx,
    attributes: NeedsFlowType,
    allowed_link_types: list[LinkShape],
    /,
    *,
    location: nodes.Element,
    variant_location: LocationType,
) -> NeedflowGraph:
    """Compute the whole graph of a single needflow.

    The needs are collected by walking out from ``root_id`` (if given), filtering the
    result, and capping it to ``max_items``.  They are then arranged into the nesting
    tree that both engines draw, each drawn need gets its presentation resolved, and the
    links between all needs of the result are collected.

    With ``:show_parts:`` the result holds needs alone, whatever
    ``needs_views_include_parts`` says: a part the filter selects is left out before the
    cap, so the cap counts needs, and a result of parts alone is empty. Every need drawn
    is drawn with every part it has (:func:`build_node_tree`), and a link to a part of a
    drawn need ends on the part (:func:`collect_edges`), so what it draws does not depend
    on the value, but where its filter reads ``needs`` itself (a filter string, filter
    code or a ``:filter-func:``): that is handed needs and parts under ``True`` and needs
    alone under ``False``, as in every view, so what it selects, and so draws, can
    differ by value.

    :param app: The Sphinx application.
    :param attributes: The needflow's options.
    :param allowed_link_types: The link fields to draw, from :func:`resolve_link_types`.
    :param location: Where to report filter problems.
    :param variant_location: Where to report ``border_color`` variant problems.
        The two engines pass different values, which is kept as is.
    :return: The graph to be emitted.
    """
    needs_config = NeedsSphinxConfig(app.config)
    needs_view = SphinxNeedsData(app.env).get_needs_view()

    # the root walk runs before the filter, so a need excluded by the filter can still
    # act as a stepping stone to a need that is included; it is kept as is
    need_values = (
        filter_by_tree(
            needs_view,
            root_id,
            [lt.name for lt in allowed_link_types],
            attributes["root_direction"],
            attributes["root_depth"],
        )
        if (root_id := attributes["root_id"])
        else needs_view
    )
    found_needs = process_filters(
        app,
        need_values,
        attributes,
        origin="needflow",
        location=location,
    )
    if show_parts := attributes["show_parts"]:
        # the parts drawn are the needs' own: a part the filter selects is not drawn
        # for it, nor counted by the cap
        needs_alone: list[NeedItem | NeedPartItem] = [
            need for need in found_needs if isinstance(need, NeedItem)
        ]
        found_needs = needs_alone
    if not show_parts:
        # before the cap, as what its filter selects: the parts it lists; and the links
        # it draws to the parts' needs where its result holds needs alone (this
        # result's needs in the same order, where its filter tests each need on its
        # own), those of the needs its cap keeps of them (counted only while the value
        # is unset). With the option what it draws does not depend on the value (but for
        # a filter reading `needs` itself, which the report sees in no view), and
        # nothing is reported
        _report_parts_in_view(
            needs_config,
            found_needs,
            "needflow",
            location,
            part_links=partial(
                count_part_links_to_needs,
                found_needs,
                allowed_link_types,
                attributes.get("max_items"),
                needs_config,
            ),
        )
    # the cap is applied before any of the drawing data is derived,
    # so that dropped needs cannot be referenced by what is drawn
    found_needs, total_needs = apply_max_items(
        found_needs, attributes.get("max_items"), needs_config
    )

    highlighted = None
    if highlight := attributes["highlight"]:
        # read need by need below: what its text shows is reported here as well, so
        # that a highlight no drawn need is tested on is reported too
        _report_filter_text(highlight, needs_config, location)
        highlighted = _need_by_need(
            highlight,
            needs_config,
            location=location,
            needs=needs_view.values(),
            origin_docname=attributes["docname"],
        )
    roots, drawn = build_node_tree(
        found_needs,
        lambda need: resolve_presentation(
            need,
            highlighted=highlighted,
            border_color=attributes["border_color"],
            config=needs_config,
            location=variant_location,
        ),
        show_parts=show_parts,
    )

    edges = collect_edges(
        found_needs,
        allowed_link_types,
        drawn,
        # with the option a link to a part of a drawn need ends on the part, whatever
        # the value: nothing is re-pointed to the need
        part_links_to_needs=not show_parts and not _views_include_parts(needs_config),
        show_parts=show_parts,
    )

    # what the legend describes is what was drawn, so it is derived from the graph and
    # not from the configuration -- a legend listing things the reader cannot find in
    # the picture is worse than no legend at all
    drawn_type_names = {node.need["type"] for node in drawn.values()}
    drawn_link_type_names = {edge.link_type.name for edge in edges}

    return NeedflowGraph(
        needs=found_needs,
        total_needs=total_needs,
        roots=roots,
        nodes=drawn,
        edges=edges,
        drawn_types=[
            need_type
            for need_type in needs_config.types
            if need_type["directive"] in drawn_type_names
        ],
        drawn_link_types=[
            link_type
            for link_type in allowed_link_types
            if link_type.name in drawn_link_type_names
        ],
        legend=resolve_legend(
            attributes["show_legend"],
            attributes["show_legend_key"],
            needs_config.flow_show_legend,
            # `location=None`: the shape of `needs_flow_legends` is a `conf.py` matter,
            # so its warnings belong to the project rather than to whichever diagram
            # was drawn first. `validate_flow_config` has already emitted them at read
            # time with the same text, so Sphinx's `once` filter suppresses these; the
            # call is repeated per diagram because the compiled result is cheap and
            # holding it would mean caching build-scoped state on a module
            compile_legends(needs_config.flow_legends, location=None),
            location=location,
        ),
        link_labels=resolve_link_labels(
            attributes["show_link_names_value"], needs_config.flow_show_links
        ),
        direction=resolve_direction(
            attributes["direction"],
            attributes["config_direction"],
            needs_config.flow_direction,
            location=location,
        ),
        config_direction=attributes["config_direction"],
    )


def resolve_presentation(
    need: NeedItem | NeedPartItem,
    /,
    *,
    highlighted: Callable[[NeedItem | NeedPartItem], bool | None] | None,
    border_color: str | None,
    config: NeedsSphinxConfig,
    location: LocationType,
) -> NodePresentation:
    """Resolve how a single need is to be presented.

    :param need: The need or need part to be drawn.
    :param highlighted: The ``highlight`` filter of the needflow, tested on one need
        (:func:`~sphinx_needs.filter_common._need_by_need`), or ``None`` if the option
        was not given. A highlight that fails on the need does not highlight it.
    :param border_color: The ``border_color`` option, in variant syntax.
    :param config: The Sphinx-Needs configuration.
    :param location: Where to report ``border_color`` variant problems.
    :return: The resolved presentation.
    """
    is_highlighted = highlighted is not None and bool(highlighted(need))
    resolved_border = None
    if not is_highlighted and border_color:
        # a highlight always wins, so the border color is not even resolved
        resolved_border = resolve_color(
            match_variants(
                border_color,
                need.filter_context(),
                config.variants,
                location=location,
            )
        )
    # a part reads its need's style, so it takes its need's classes; never their shape
    look = resolve_node_look(need["style"], config.styles)
    if not need["is_need"] and look.shape is not None:
        look = replace(look, shape=None)
    return NodePresentation(
        # need parts have no style of their own
        type_style=need["type_style"] if need["is_need"] else "rectangle",
        type_color=need["type_color"] or None,
        highlight=is_highlighted,
        border_color=resolved_border,
        look=look,
    )


def build_node_tree(
    found_needs: list[NeedItem | NeedPartItem],
    presentation: Callable[[NeedItem | NeedPartItem], NodePresentation],
    /,
    *,
    show_parts: bool = False,
) -> tuple[list[GraphNode], dict[str, GraphNode]]:
    """Arrange the needs of a result into the tree of nodes that the engines draw.

    A need is drawn inside its parent need, and a need part inside its need, so a need
    whose parent is not part of the result becomes a root, and a need part whose need is
    not part of the result is not drawn at all.

    ``parent_needs`` may form a cycle (a ``needs.json`` or a ``needextend`` can make a
    need its own parent), and the nesting is then drawn as a tree, each need of a cycle
    once (sphinx-needs#2656). A need is on a cycle when it is in a cycle of the nesting
    among the needs of the result. A need of a cycle that is drawn already is not drawn
    again, however it is reached: walking down from the roots, that drops the nesting
    that closes the cycle, or that reaches the need again through another of its
    parents; and a root on a cycle (its first parent left out of the result) is not
    drawn as a root when an earlier root has drawn it. A cycle that no root reaches
    (each of its needs' first parent is a need of the result on the cycle) is headed by
    its need that comes first in the result, placed among the roots by that position,
    its own nesting into the cycle left out. None of these rules changes a result
    without such a cycle: a need with two parents in the result that is on no cycle is
    drawn inside each of them, as before, though a cycle below it is drawn inside the
    first of them alone.

    :param found_needs: The needs and need parts that passed the filter.
    :param presentation: How to resolve the presentation of a single need.
    :param show_parts: Whether each need is drawn with every part it has, in its stored
        order (``:show_parts:``), rather than with the parts of the result.
    :return: The root nodes, and every drawn node by complete id.
    """
    found_by_id = {need["id_complete"]: need for need in found_needs}
    drawn: dict[str, GraphNode] = {}
    on_cycle = _needs_on_a_cycle(found_needs)

    def _build(need: NeedItem | NeedPartItem, *, leaf: bool = False) -> GraphNode:
        node = GraphNode(need=need, presentation=presentation(need))
        drawn[need["id_complete"]] = node
        if leaf:
            # a need part is never recursed into, by either engine
            return node
        if show_parts and isinstance(need, NeedItem):
            for part in need.iter_part_items():
                node.parts.append(_build(part, leaf=True))
        elif need["is_need"]:
            for part_id in need["parts"]:
                if (part := found_by_id.get(f"{need['id']}.{part_id}")) is not None:
                    node.parts.append(_build(part, leaf=True))
        for child_id in need["parent_needs_back"]:
            if child_id in on_cycle and child_id in drawn:
                # a need of a cycle is drawn once: this nesting closes the cycle, or
                # reaches the need again through another of its parents
                continue
            if (child := found_by_id.get(child_id)) is not None:
                node.children.append(_build(child))
        return node

    roots = [
        _build(root)
        for root in get_root_needs(found_needs)
        # a root on a cycle (its first parent left out of the result) may have been
        # drawn already, through the cycle, inside an earlier root
        if not (root["id"] in on_cycle and root["id_complete"] in drawn)
    ]
    if all(
        need["id_complete"] in drawn
        for need in found_needs
        if isinstance(need, NeedItem)
    ):
        return roots, drawn
    return _draw_unreached_cycles(found_needs, roots, drawn, _build), drawn


def _needs_on_a_cycle(found_needs: list[NeedItem | NeedPartItem], /) -> set[str]:
    """The ids of the needs of the result on a cycle of the nesting among them.

    The nesting is the one the tree is drawn by, a need inside each need of the
    result whose ``parent_needs_back`` names it; a need is on a cycle when it is its own
    parent, or in a strongly connected component of more than one need.

    :param found_needs: The needs and need parts that passed the filter.
    :return: The ids, empty for a result without such a cycle.
    """
    needs = [need for need in found_needs if isinstance(need, NeedItem)]
    index = {need["id"]: number for number, need in enumerate(needs)}
    edges = [
        [index[child] for child in need["parent_needs_back"] if child in index]
        for need in needs
    ]
    on_cycle: set[str] = set()
    for component in strongly_connected(edges):
        if len(component) > 1 or component[0] in edges[component[0]]:
            on_cycle.update(needs[number]["id"] for number in component)
    return on_cycle


def _draw_unreached_cycles(
    found_needs: list[NeedItem | NeedPartItem],
    roots: list[GraphNode],
    drawn: Mapping[str, GraphNode],
    build: Callable[[NeedItem], GraphNode],
    /,
) -> list[GraphNode]:
    """Draw each cycle of parents that no root reaches, and the needs nested in it.

    Each need of such a cycle has its first parent (``parent_need``) in the result, on
    the cycle, so none of them is a root, and nothing drawn holds them. The cycle is
    headed by its need that comes first in the result, built as a root (the nesting
    of the head into the cycle is then the one that closes it), and placed among the
    roots by that position. A need left undrawn whose first parents lead out of the
    result, or to a need drawn already, rather than into a cycle stays undrawn, as
    before.

    :param found_needs: The needs and need parts that passed the filter.
    :param roots: The nodes of the roots, in result order.
    :param drawn: The nodes drawn so far, by complete id; ``build`` adds to it.
    :param build: Draw a need as a root, and everything nested in it.
    :return: The root nodes, the heads of the cycles among them.
    """
    position = {need["id_complete"]: index for index, need in enumerate(found_needs)}
    placed = [(position[node.need["id_complete"]], node) for node in roots]
    by_id = {need["id"]: need for need in found_needs if isinstance(need, NeedItem)}
    for need in found_needs:
        if not isinstance(need, NeedItem) or need["id_complete"] in drawn:
            continue
        # follow the first parents up, until a need repeats (a cycle), or one is not
        # in the result or is drawn already (no cycle no root reaches)
        chain: dict[str, None] = {}
        current: NeedItem | None = need
        while (
            current is not None
            and current["id"] not in chain
            and current["id_complete"] not in drawn
        ):
            chain[current["id"]] = None
            current = by_id.get(current["parent_need"] or "")
        if current is None or current["id"] not in chain:
            continue
        walked = list(chain)
        cycle = walked[walked.index(current["id"]) :]
        head = min(cycle, key=lambda need_id: position[need_id])
        placed.append((position[head], build(by_id[head])))
    return [node for _, node in sorted(placed, key=lambda item: item[0])]


def _needs_by_id(
    found_needs: Iterable[NeedItem | NeedPartItem], /
) -> dict[str, NeedItem]:
    """The needs of a result, by id, its parts left out."""
    return {need["id"]: need for need in found_needs if isinstance(need, NeedItem)}


def _part_link(
    needs_by_id: Mapping[str, NeedItem], link: str, /
) -> tuple[NeedItem, NeedPartData] | None:
    """The need a link to one of its parts ends on, and the part, where a needflow's
    result holds needs alone (``needs_views_include_parts`` false), or ``None``.

    *needs_by_id* are the needs of the result (:func:`_needs_by_id`); the link ends on
    one of them only when it names a part that need has. A link naming a need whole, a
    part the need lacks, or a part of a need outside the result ends on none. The one
    test of the re-point: :func:`collect_edges` draws by it, and
    :func:`count_part_links_to_needs` counts by it.
    """
    owner = need_and_part_at(needs_by_id, link)
    if owner is None or owner.part is None:
        return None
    return owner.need, owner.part


def count_part_links_to_needs(
    found_needs: Iterable[NeedItem | NeedPartItem],
    allowed_link_types: Iterable[LinkShape],
    max_items: int | None,
    config: NeedsSphinxConfig,
    /,
) -> int:
    """How many links a needflow draws to the parts' needs where its result holds needs
    alone: the result's needs, its parts left out, cut by the needflow's ``max_items``
    cap as :func:`~sphinx_needs.filter_common.apply_max_items` cuts them; then each link
    of a need of that window naming a part of a need of the window, by the test
    :func:`collect_edges` re-points with (:func:`_part_link`).

    So it is the number of links the needflow draws to the parts' needs under
    ``False`` from the same needs, whether this result holds parts or not: its result
    there is this result's needs, in the same order, where its filter tests each need
    on its own (:meth:`~sphinx_needs.views.NeedsView._to_list_of_needs`). It counts
    LINKS, not edges: the links of one need, of one link type, naming parts of one need
    are drawn as one edge (:func:`collect_edges`). Only the report of the 9.x series
    asks (``needs.views_include_parts``, while the value is unset); it goes with the
    report at 10.0.
    """
    needs: list[NeedItem | NeedPartItem] = [
        need for need in found_needs if isinstance(need, NeedItem)
    ]
    window, _ = apply_max_items(needs, max_items, config)
    needs_by_id = _needs_by_id(window)
    return sum(
        1
        for need in needs_by_id.values()
        for link_type in allowed_link_types
        for link in need[link_type.name]
        if _part_link(needs_by_id, link) is not None
    )


def collect_edges(
    found_needs: list[NeedItem | NeedPartItem],
    allowed_link_types: list[LinkShape],
    drawn: Collection[str],
    /,
    *,
    part_links_to_needs: bool = False,
    show_parts: bool = False,
) -> list[GraphEdge]:
    """Collect every link between the needs of a result.

    A link is collected only if its target is part of the result; whether either of its
    ends is actually *drawn* is recorded rather than acted on, since the engines differ
    in what they do with a link that has an undrawn end.

    :param found_needs: The needs and need parts that passed the filter.
    :param allowed_link_types: The link fields to draw.
    :param drawn: The complete ids of the drawn nodes, from :func:`build_node_tree`.
    :param part_links_to_needs: Whether the result holds needs alone, a view's filter
        not being tested on parts (``needs_views_include_parts`` false): a link naming a
        part of a need of the result then ends on that need, styled as a part edge
        (:func:`_part_link`). The links of one need, of one link type, naming parts of
        one need are then ONE edge, where the first of them is, standing for those parts
        (:attr:`GraphEdge.part_ids`), each once, in the target need's stored order. A
        link naming the need whole stays its own edge.
    :param show_parts: Whether each need is drawn with every part it has
        (:func:`build_node_tree`): a link naming a part drawn then ends on it, as one
        naming a part of the result does. A part not drawn (one the need lacks, or a
        part of a need not drawn) is no edge.
    :return: The edges, in the order the engines emit them.
    """
    # a need and a need part are both identified by their complete id
    found_ids = {need["id_complete"] for need in found_needs}
    if show_parts:
        found_ids.update(drawn)
    found_by_id = _needs_by_id(found_needs) if part_links_to_needs else {}
    edges: list[GraphEdge] = []
    for need in found_needs:
        source_id = need["id_complete"]
        for link_type in allowed_link_types:
            # an edge, or the id of a need the links naming its parts end on: one
            # edge, where the first of them is, for the parts they name
            slots: list[GraphEdge | str] = []
            named: dict[str, set[str]] = {}
            for link in need[link_type.name]:
                if link not in found_ids:
                    # the link target was filtered out, so there is nothing to point
                    # at; with no part in the result, a part of a need of it ends on
                    # that need
                    if (owner := _part_link(found_by_id, link)) is None:
                        continue
                    target, part = owner
                    if (target_id := target["id"]) not in named:
                        named[target_id] = set()
                        slots.append(target_id)
                    named[target_id].add(part.id)
                    continue
                slots.append(
                    GraphEdge(
                        source_id=source_id,
                        target_id=link,
                        link_type=link_type,
                        # a part edge is one whose link names a part, its address read
                        # as a link's is; the id of the need it starts at plays no part
                        # (a part has no links). A link to a need whose id holds a `.`
                        # names a part as it is read: what such a link means is not
                        # settled, and its edge is styled as it was
                        is_part=NeedLink.parse_address(link).part is not None,
                        source_drawn=source_id in drawn,
                        target_drawn=link in drawn,
                    )
                )
            for slot in slots:
                if isinstance(slot, GraphEdge):
                    edges.append(slot)
                    continue
                edges.append(
                    GraphEdge(
                        source_id=source_id,
                        target_id=slot,
                        link_type=link_type,
                        is_part=True,
                        source_drawn=source_id in drawn,
                        target_drawn=slot in drawn,
                        part_ids=tuple(
                            part_id
                            for part_id in found_by_id[slot]["parts"]
                            if part_id in named[slot]
                        ),
                    )
                )
    return edges
