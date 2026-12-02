from __future__ import annotations

from collections.abc import Iterable, Mapping

from docutils import nodes
from sphinx.application import Sphinx

from sphinx_needs._jinja import render_template_string
from sphinx_needs._link_look import (
    displaced_style,
    ends_line,
    style_line,
    style_tokens,
)
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsFlowType, SphinxNeedsData
from sphinx_needs.debug import measure_time
from sphinx_needs.diagrams_common import (
    calculate_link,
    create_legend,
    set_plantuml_paths,
)
from sphinx_needs.directives.needflow._directive import NeedflowPlantuml
from sphinx_needs.directives.utils import no_needs_found_paragraph, report_max_items
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem, NeedPartItem
from sphinx_needs.utils import remove_node_from_tree

from ._model import (
    GraphNode,
    NeedflowGraph,
    build_graph,
    resolve_link_types,
)
from ._options import plantuml_direction
from ._shared import create_filter_paragraph, create_legend_nodes

logger = get_logger(__name__)


def make_entity_name(name: str) -> str:
    """Creates a valid PlantUML entity name from the given value."""
    invalid_chars = "-=!#$%^&*[](){}/~'`<>:;"
    for char in invalid_chars:
        name = name.replace(char, "_")
    return name


def make_entity_names(ids: Iterable[str]) -> dict[str, str]:
    """Create a stable, injective mapping of need ids to PlantUML entity names.

    :func:`make_entity_name` folds every character PlantUML forbids in an entity name
    to ``_``, so distinct need ids can sanitise to the same name -- ``R-1`` and ``R=1``
    both become ``R_1`` -- and would then be drawn as a single node.
    Any id that would reuse an already taken name is therefore given a numeric suffix.

    The ids are processed in sorted order, so the mapping depends only on the set of
    ids and not on the order in which they happen to be filtered.

    :param ids: The complete ids of all needs to be rendered.
    :return: A mapping of each id to a unique PlantUML entity name.
    """
    entity_names: dict[str, str] = {}
    taken: set[str] = set()
    for id in sorted(set(ids)):
        name = base = make_entity_name(id)
        suffix = 1
        while name in taken:
            suffix += 1
            name = f"{base}_{suffix}"
        taken.add(name)
        entity_names[id] = name
    return entity_names


def get_entity_name(entity_names: Mapping[str, str], id: str) -> str:
    """Look up the PlantUML entity name of a need id.

    Every id that is rendered is mapped up front, so an unmapped id means an emission
    site was not given the mapping of the diagram it is drawing. That would silently
    reintroduce the collisions :func:`make_entity_names` exists to prevent, so it is
    reported; a diagram with plainer names is still better than a failed build, hence
    the direct conversion is returned rather than raising.

    :param entity_names: The mapping created by :func:`make_entity_names`.
    :param id: The complete id of the need.
    :return: The mapped entity name, or a direct conversion for an unmapped id.
    """
    if (name := entity_names.get(id)) is not None:
        return name
    log_warning(
        logger,
        f"Need id {id!r} was not mapped to a plantuml entity name, "
        "so it may collide with another need in the diagram",
        "needflow",
        location=None,
    )
    return make_entity_name(id)


def get_need_node_rep_for_plantuml(
    app: Sphinx,
    fromdocname: str,
    graph_node: GraphNode,
    entity_names: Mapping[str, str],
) -> str:
    """Emit the plantuml representation of a single need or need part.

    :param graph_node: The node to emit, carrying its resolved presentation.
    :param entity_names: The id to entity name mapping of :func:`make_entity_names`.
    """
    needs_config = NeedsSphinxConfig(app.config)
    need_info = graph_node.need
    presentation = graph_node.presentation

    node_text = render_template_string(
        needs_config.diagram_template,
        {**need_info.filter_context(), **needs_config.render_context},
        autoescape=False,
    )

    node_link = calculate_link(app, need_info, fromdocname)

    look = presentation.look
    # the border, lowest first: the classes', the view's border color, its highlight
    if presentation.highlight:
        line: str | None = "FF0000"
    else:
        line = presentation.border_color or look.border
    color_suffix = plantuml_colours(presentation.fill, line, look.text)

    style = presentation.type_style
    if look.shape is not None:
        style = plantuml_shape_keyword(look.shape, container=_opens_block(need_info))

    # node representation for plantuml
    # an empty `[[]]` is a PlantUML syntax error, so a need with no link has none
    need_node_code = '{style} "{node_text}" as {id}{link}{color_suffix}'.format(
        id=get_entity_name(entity_names, need_info["id_complete"]),
        node_text=node_text,
        link=f" [[{node_link}]]" if node_link else "",
        color_suffix=color_suffix,
        style=style,
    )
    return need_node_code


def plantuml_colours(fill: str | None, line: str | None, text: str | None) -> str:
    """The colour list of a PlantUML node, `` #<fill>;line:<line>;text:<text>``, each
    part there when its colour is given, or ``""`` for none.

    Every colour is written as its hex digits alone, the fill first: on the committed jar
    a fill after ``line:``, or a ``#`` inside ``line:`` or ``text:``, loses the whole
    diagram. The needflow nodes and ``flow()`` both write their colours here.
    """
    colours = []
    if fill:
        colours.append(fill.replace("#", ""))
    if line:
        colours.append(f"line:{line.lstrip('#')}")
    if text:
        colours.append(f"text:{text.lstrip('#')}")
    return f" #{';'.join(colours)}" if colours else ""


#: Each shape name of a stylesheet, the PlantUML keyword drawing it, and whether that
#: keyword holds a ``{ ... }`` block (measured on the committed jar: ``usecase`` refuses
#: one, and the whole diagram is lost). ``circle`` is drawn as an ellipse, ``rounded`` as
#: a ``card`` (corners no rounder than a rectangle's), ``document`` as a ``file`` (a page
#: with a folded corner): PlantUML has no nearer keyword that holds a label. ``diamond``
#: has none at all (the keyword loses the diagram).
_PLANTUML_SHAPES: dict[str, tuple[str, bool]] = {
    "rectangle": ("rectangle", True),
    "rounded": ("card", True),
    "circle": ("usecase", False),
    "ellipse": ("usecase", False),
    "diamond": ("rectangle", True),
    "hexagon": ("hexagon", True),
    "cylinder": ("database", True),
    "document": ("file", True),
    "folder": ("folder", True),
    "box3d": ("node", True),
}


def plantuml_shape_keyword(shape: str, /, *, container: bool) -> str:
    """The PlantUML keyword drawing the stylesheet shape *shape*.

    :param container: Whether the need may be drawn with a ``{ ... }`` block (a needflow
        need with parts or child needs; every ``flow()``, whose template may write one);
        a keyword that cannot hold one is drawn as ``rectangle`` instead, silently.
    """
    keyword, holds_block = _PLANTUML_SHAPES[shape]
    if shape == "diamond":
        log_warning(
            logger,
            "the shape 'diamond' of a style class is drawn as a rectangle by "
            "PlantUML, which has no diamond node",
            "needflow",
            location=None,
            once=True,
        )
    return keyword if holds_block or not container else "rectangle"


def _opens_block(need: NeedItem | NeedPartItem) -> bool:
    """Whether :func:`walk_curr_need_tree` draws a ``{ ... }`` block for *need*."""
    return bool(need["is_need"] and (need["parts"] or need["parent_needs_back"]))


def walk_curr_need_tree(
    app: Sphinx,
    fromdocname: str,
    graph_node: GraphNode,
    entity_names: Mapping[str, str],
) -> str:
    """Emit the need parts and child needs of a need, as a nested plantuml block.

    .. note:: Whether a block is opened, and whether each comment is written, is decided
       from the need itself rather than from what is drawn.  A need whose parts and
       children were all filtered out therefore still gets an (empty) block; it is kept
       as is.

    :param graph_node: The node whose nested nodes are to be emitted.
    :param entity_names: The id to entity name mapping of :func:`make_entity_names`.
    """
    need = graph_node.need
    curr_need_tree = ""

    if not need["parts"] and not need["parent_needs_back"]:
        return curr_need_tree

    # We do have embedded needs or need parts, so we will add a open "{"
    curr_need_tree += "{\n"

    if need["is_need"] and need["parts"]:
        # add comment for easy debugging
        curr_need_tree += "'parts:\n"
        for part_node in graph_node.parts:
            curr_need_tree += (
                get_need_node_rep_for_plantuml(
                    app, fromdocname, part_node, entity_names
                )
                + "\n"
            )

    # check if curr need has children
    if need["parent_needs_back"]:
        # add comment for easy debugging
        curr_need_tree += "'child needs:\n"
        # walk through all child needs one by one
        for child_node in graph_node.children:
            curr_need_tree += get_need_node_rep_for_plantuml(
                app, fromdocname, child_node, entity_names
            )
            curr_need_tree += walk_curr_need_tree(
                app, fromdocname, child_node, entity_names
            )
            # add newline for next element
            curr_need_tree += "\n"

    # We processed embedded needs or need parts, so we will close with "}"
    curr_need_tree += "}"

    return curr_need_tree


def cal_needs_node(
    app: Sphinx,
    fromdocname: str,
    graph: NeedflowGraph,
    entity_names: Mapping[str, str],
) -> str:
    """Emit the plantuml node definitions of a whole diagram.

    :param graph: The graph to emit.
    :param entity_names: The id to entity name mapping of :func:`make_entity_names`.
    """
    curr_need_tree = ""
    for root in graph.roots:
        curr_need_tree += (
            get_need_node_rep_for_plantuml(app, fromdocname, root, entity_names)
            + walk_curr_need_tree(app, fromdocname, root, entity_names)
            + "\n"
        )
    return curr_need_tree


@measure_time("needflow_plantuml")
def process_needflow_plantuml(
    app: Sphinx,
    doctree: nodes.document,
    fromdocname: str,
    found_nodes: list[nodes.Element],
) -> None:
    # Replace all needflow nodes with a list of the collected needs.
    # Augment each need with a backlink to the original location.
    env = app.env
    needs_config = NeedsSphinxConfig(app.config)
    env_data = SphinxNeedsData(env)
    needs_schema = env_data.get_schema()

    for node in found_nodes:
        assert isinstance(node, NeedflowPlantuml)
        if not needs_config.include_needs:
            remove_node_from_tree(node)
            continue

        current_needflow: NeedsFlowType = node.attributes

        allowed_link_types = resolve_link_types(
            current_needflow,
            schema=needs_schema,
            config=needs_config,
            location=node,
        )

        try:
            if "sphinxcontrib.plantuml" not in app.extensions:
                raise ImportError
            from sphinxcontrib.plantuml import generate_name, plantuml
        except ImportError:
            error_node = nodes.error()
            para = nodes.paragraph()
            text = nodes.Text("PlantUML is not available!")
            para += text
            error_node.append(para)
            node.replace_self(error_node)
            continue

        content: list[nodes.Element] = []

        graph = build_graph(
            app,
            current_needflow,
            allowed_link_types,
            location=node,
            variant_location=(current_needflow["docname"], current_needflow["lineno"]),
        )
        found_needs = graph.needs
        # the diagram source, for `:debug:`; set only when a diagram is drawn
        uml_source: str | None = None

        if found_needs:
            plantuml_block_text = ".. plantuml::\n\n   @startuml   @enduml"
            puml_node = plantuml(plantuml_block_text)
            # TODO if an alt is not set then sphinxcontrib.plantuml uses the plantuml source code as alt text.
            # I think this is not great, but currently setting a more sensible default breaks some tests
            if current_needflow["alt"]:
                puml_node["alt"] = current_needflow["alt"]

            # Add source origin
            puml_node.line = current_needflow["lineno"]
            puml_node.source = env.doc2path(current_needflow["docname"])

            puml_node["uml"] = "@startuml\n"

            # Adding config
            config = current_needflow["config"]
            if config and len(config) >= 3:
                # Remove all empty lines
                config = "\n".join(
                    [line.strip() for line in config.split("\n") if line.strip()]
                )
                puml_node["uml"] += "\n' Config\n\n"
                puml_node["uml"] += config
                puml_node["uml"] += "\n\n"

            # the config blob is a preamble of defaults, so the direction is written
            # after it and wins; nothing is written for a diagram already drawn that way
            if (
                direction := plantuml_direction(
                    graph.direction, graph.config_direction, location=node
                )
            ) is not None:
                puml_node["uml"] += f"\n' Direction\n\n{direction}\n"

            # the entity names must be assigned for the whole diagram at once,
            # so that ids sanitising to the same name stay distinct nodes; with
            # `:show_parts:` from what is drawn, the parts drawn being the needs' own
            entity_names = make_entity_names(
                graph.nodes
                if current_needflow["show_parts"]
                else (need["id_complete"] for need in found_needs)
            )

            puml_node["uml"] += "\n' Nodes definition \n\n"
            puml_node["uml"] += cal_needs_node(app, fromdocname, graph, entity_names)

            puml_node["uml"] += "\n' Connection definition \n\n"
            puml_node["uml"] += render_connections(graph, entity_names)

            # Create a legend, inside the diagram where that is what was asked for
            # note this lists every configured need type, whereas the graphviz engine
            # lists only the types it actually drew, so the same bare `:show_legend:`
            # gives the two engines different legends; it is kept as is
            if graph.legend is not None and graph.legend.internal:
                puml_node["uml"] += create_legend(needs_config.types)

            puml_node["uml"] += "\n@enduml"
            uml_source = puml_node["uml"]
            set_plantuml_paths(puml_node, env, current_needflow["docname"])

            scale = int(current_needflow["scale"])
            # if scale != 100:
            puml_node["scale"] = scale

            puml_node = nodes.figure("", puml_node)
            # `:class:` is assigned explicitly. docutils already copies the classes of
            # the node being replaced onto its replacement, so this changes nothing today
            # and is not a fix; it states the intent locally, so that returning a legend
            # node alongside the figure cannot come to depend on that copy
            # -- verified: the rendered class attribute is identical with and without it
            puml_node["classes"] += current_needflow["classes"]

            if current_needflow["align"]:
                puml_node["align"] = current_needflow["align"]
            else:
                puml_node["align"] = "center"

            if current_needflow["caption"]:
                # Make the caption to a link to the original file.
                try:
                    if "SVG" in app.config.plantuml_output_format.upper():
                        file_ext = "svg"
                    else:
                        file_ext = "png"
                except Exception:
                    file_ext = "png"

                gen_flow_link = generate_name(app, puml_node.children[0], file_ext)
                current_file_parts = fromdocname.split("/")
                subfolder_amount = len(current_file_parts) - 1
                img_locaton = (
                    "../" * subfolder_amount
                    + "_images/"
                    + gen_flow_link[0].split("/")[-1]
                )
                flow_ref = nodes.reference(
                    "t", current_needflow["caption"], refuri=img_locaton
                )
                puml_node += nodes.caption("", "", flow_ref)

            # Add lineno to node
            puml_node.line = current_needflow["lineno"]

            content.append(puml_node)
            # ...and beside it otherwise, as a document table identical on every engine
            if graph.legend is not None and not graph.legend.internal:
                content.extend(
                    create_legend_nodes(
                        graph.legend.parts, graph.drawn_types, graph.drawn_link_types
                    )
                )
        else:  # no needs found
            content.append(
                no_needs_found_paragraph(current_needflow.get("filter_warning"))
            )

        if len(found_needs) < graph.total_needs:
            content.append(
                report_max_items(
                    len(found_needs),
                    graph.total_needs,
                    origin="needflow",
                    location=node,
                )
            )

        if current_needflow["show_filters"]:
            para = create_filter_paragraph(current_needflow)
            content.append(para)

        # We have to restrustructer the needflow
        # If this block should be organized differently
        if current_needflow["debug"] and uml_source is not None:
            data = uml_source
            # the same shape the graphviz engine uses, so that `:debug:` produces the
            # same kind of block whichever engine drew the diagram; Pygments has no
            # PlantUML lexer, so the source is shown unhighlighted rather than wrongly
            code = nodes.literal_block(
                data, data, language="text", linenos=True, force=True
            )
            code.source = env.doc2path(current_needflow["docname"])
            code.line = current_needflow["lineno"]
            content.append(code)

        node.replace_self(content)


def render_connections(graph: NeedflowGraph, entity_names: Mapping[str, str]) -> str:
    """Emit the plantuml connections between the needs.

    .. note:: An edge is emitted even when one of its ends is not drawn as a node -- a
       need part whose need was filtered out, say -- in which case plantuml creates a
       bare node for it; it is kept as is.

    :param graph: The graph to emit the connections of.
    :param entity_names: The id to entity name mapping of :func:`make_entity_names`.
    """
    puml_connections = ""
    for edge in graph.edges:
        if (label := edge.label(graph.link_labels)) is not None:
            comment = f": {label}\\n"
        else:
            comment = ""

        # a part edge has a style of its own (`style_part`), written as it is but for
        # what the link type's line and color take the place of (an edge to a need
        # alone), `solid`, and a blank around a token or an empty piece, which PlantUML
        # each refuses with the whole diagram; then the line and the colour lowered. An
        # empty style is no brackets at all, `-[]->` being a syntax error
        look = edge.look
        display = edge.link_type.display
        tokens = [
            _as_written(
                _without_refused_blanks(
                    displaced_style(
                        edge.style, look, part=edge.is_part, drop_solid=True
                    )
                )
            )
        ]
        # the line the brackets set: on an edge to a need the key's, else the last
        # line word of `style` (as the look reads it); on an edge to a part, the last
        # line word of `style_part`
        if edge.is_part:
            line = style_line(edge.style)
        else:
            line = look.line if look.line_from in ("key", "style") else None
            if look.line_from == "key":
                tokens.append(_PLANTUML_LINES[str(look.line)])
        # a `.` of the ends draws the line dashed, unless the brackets set a line
        drawn = ends_line(display.style_start, display.style_end)
        # a start or end that is no string is read as empty, as the look reads it
        start, end = (
            value if isinstance(value, str) else ""
            for value in (display.style_start, display.style_end)
        )
        if look.arrow_from == "key":
            # the link type's arrow takes the place of `style_start` and `style_end`,
            # whatever they say (a direction, a length), and the line they drew stays:
            # first in the brackets, as PlantUML resets a `thickness=N` that a later
            # line word follows (it is added where they hold no line word)
            start, end = _PLANTUML_ARROWS[str(look.arrow)]
            if drawn is not None and line is None:
                tokens.insert(0, _PLANTUML_LINES[drawn])
        elif line == "solid":
            # nothing in the brackets makes a dotted arrow solid
            start, end = start.replace(".", "-"), end.replace(".", "-")
        if not edge.is_part and look.color_from == "key":
            tokens.append(str(look.color))
        style = ",".join(token for token in tokens if token)
        link_style = f"[{style}]" if style else ""
        if link_style and "[" in start + end:
            # ends holding a bracket group of their own (`-[hidden]->`, `-[norank]->`,
            # `-[#0000FF]->`): PlantUML keeps only the first of two groups, so brackets
            # moved in front of theirs would draw a hidden link, lose the layout or the
            # colour. Written as before: an empty start takes the end's first line
            # character (`-[dotted][hidden]->`), anything else is left where it is
            if start == "" and end[:1] in ("-", "."):
                start, end = end[:1], end[1:]
        elif link_style and not any(c in _LINE_CHARACTERS for c in start):
            # PlantUML takes the brackets after the line characters an arrow starts
            # with, or after a direction word right after them, and nowhere else:
            # written before them -- right after the source name, a blank or a head
            # (`S [dotted]-> T`, `S <[dotted]-> T`) -- they lose the whole diagram. So
            # where `style_start` holds no line character, they go right after the
            # first one of the whole arrow (`-[dotted]>`, `<-[dotted]>`, ` -[dotted]>`,
            # `=[dotted]>`). A start that holds one is written as it was, its brackets
            # after it: measured on the jar, moving them there instead rewrites arrows
            # it draws (`-up[dotted]->`) and draws others otherwise
            # (`-[hidden][dotted]->`). An arrow with no line character at all is
            # written as it was
            whole = start + end
            first = next(
                (i for i, c in enumerate(whole) if c in _LINE_CHARACTERS), None
            )
            if first is not None:
                start, end = whole[: first + 1], whole[first + 1 :]

        source = get_entity_name(entity_names, edge.source_id)
        target = get_entity_name(entity_names, edge.target_id)
        arrow = start + link_style + end
        puml_connections += f"{source} {arrow} {target}{comment}\n"
    return puml_connections


#: The characters of a PlantUML arrow's line: ``-``, ``.`` (drawn dashed), ``=`` (bold) and
#: ``~`` (dotted), measured on the jar.
_LINE_CHARACTERS = "-.=~"


def _without_refused_blanks(style: object) -> object:
    """A ``style`` value as PlantUML takes it in the brackets: where a token has a
    blank at either end, or a piece is empty (each refused, with the whole diagram),
    its tokens trimmed of the blanks the look reads (:func:`style_tokens`) and the
    empty ones left out; any other value as it is, a value that is no string included.
    """
    if not isinstance(style, str):
        return style
    tokens = style_tokens(style)
    if tokens == style.split(",") and all(tokens):
        return style
    return ",".join(token for token in tokens if token)


def _as_written(style: object) -> str:
    """A ``style`` value as the brackets take it: a value that is no string as it was
    always written, its ``str()``, or nothing where it is falsy."""
    if isinstance(style, str):
        return style
    return str(style) if style else ""


#: Each line of a link type, as PlantUML writes it in the arrow's brackets (its own line
#: is solid, and ``solid`` there loses the diagram).
_PLANTUML_LINES = {"solid": "", "dashed": "dashed", "dotted": "dotted", "thick": "bold"}

#: Each arrow of a link type, as the start and end of a PlantUML arrow: ``-0`` is a
#: hollow circle, ``-o`` a hollow diamond (measured on the jar).
_PLANTUML_ARROWS = {
    "normal": ("-", "->"),
    "none": ("-", "-"),
    "both": ("<-", "->"),
    "circle": ("-", "-0"),
    "diamond": ("-", "-o"),
}
