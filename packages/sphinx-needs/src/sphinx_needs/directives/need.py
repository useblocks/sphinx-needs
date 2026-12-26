from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Final

from docutils import nodes
from docutils.transforms import Transform
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment
from sphinx.util.docutils import SphinxDirective

from sphinx_needs._directive_name import need_type_of
from sphinx_needs._hidden_needs import collapsed as hidden_needs_collapsed
from sphinx_needs._hidden_needs import draw_collapsed
from sphinx_needs._imported_content import (
    ImportedContent,
    refusing_in_imported_content,
    report_need_not_created,
)
from sphinx_needs._namespaced_ids import LocalIdHints, reset_local_id_hints
from sphinx_needs._need_source import (
    IMPORTED_PARENT_NEEDS,
    STATED_PARENT_NEEDS,
    enclosing_need,
    placement_semantic,
    project_legacy,
)
from sphinx_needs._parent_needs import settle_read_parent
from sphinx_needs._wording import joined
from sphinx_needs.api import InvalidNeedException, create_need
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsMutable, SphinxNeedsData
from sphinx_needs.debug import measure_time
from sphinx_needs.directives.needextend import Needextend, extend_needs_data
from sphinx_needs.filter_common import filter_single_need
from sphinx_needs.functions.functions import (
    check_and_get_content,
    find_and_replace_node_content,
    resolve_functions,
)
from sphinx_needs.layout import build_need_repr, check_layout_names
from sphinx_needs.logging import WarningSubTypes, get_logger, log_warning
from sphinx_needs.need_constraints import process_constraints
from sphinx_needs.need_item import NeedItem, NeedItemSource, NeedLink
from sphinx_needs.needs_schema import FieldsSchema, LinkTargetTypes, TypeFieldsSchema
from sphinx_needs.nodes import Need
from sphinx_needs.utils import (
    DummyOptionSpec,
    add_doc,
    coerce_to_boolean,
    match_option_names,
    profile,
    remove_node_from_tree,
    repeated_option_message,
)
from sphinx_needs.views import NeedsView

LOGGER = get_logger(__name__)

#: The options of a need directive that are no declared field or link type: the core
#: fields it sets, and what it reads itself. Its other options are the need type's fields
#: and link types.
NEED_DIRECTIVE_OPTIONS: Final = frozenset(
    {
        "id",
        "jinja_content",
        "status",
        "tags",
        "collapse",
        "hide",
        "style",
        "layout",
        "template",
        "pre_template",
        "post_template",
        "constraints",
        "delete",
        "title_from_content",
    }
)


def _need_option_names(type_schema: TypeFieldsSchema) -> frozenset[str]:
    """The option names a need directive of one need type takes, as declared: its own
    (:data:`NEED_DIRECTIVE_OPTIONS`), and the type's fields and link types
    (``schema.for_type(need_type)``). An option written matches one of them under
    :func:`~sphinx_needs.utils.match_option_names`.

    The one set :meth:`NeedDirective.run` and :func:`~sphinx_needs.api.resolve_need_option`
    both match against, so the two cannot differ."""
    return (
        NEED_DIRECTIVE_OPTIONS
        | set(type_schema.iter_extra_field_names())
        | set(type_schema.iter_link_field_names())
    )


def _refused(directive: NeedDirective, context: ImportedContent) -> list[nodes.Node]:
    """A need directive written in an imported need's content: the record is the need,
    and the directive creates none and draws nothing (#1320); reported when its id is
    no record of the file."""
    report_need_not_created(directive, _written_id(directive.options), context)
    return []


# generative: never run in an imported need's content, drawn or hidden (#1320, #2658)
@refusing_in_imported_content(_refused)
class NeedDirective(SphinxDirective):
    """Collect the specification for a requirement, validate it and store it."""

    required_arguments = 0
    optional_arguments = 1
    final_argument_whitespace = True
    option_spec: Final[DummyOptionSpec] = DummyOptionSpec()
    has_content = True

    options: dict[str, str | None]

    def _log_warning(
        self, message: str, code: WarningSubTypes = "directive", /
    ) -> None:
        """Log a warning with the given message and code."""
        log_warning(
            LOGGER,
            message,
            code,
            location=self.get_location(),
        )

    @measure_time("need")
    def run(self) -> Sequence[nodes.Node]:
        needs_schema = SphinxNeedsData(self.env).get_schema()
        # the options of a need of this type (the directive's name, ``need:``-qualified
        # or bare: the qualified one keeps its name, which locates a MyST fence)
        need_type = need_type_of(self.name)
        type_schema = needs_schema.for_type(need_type)
        link_keys = set(type_schema.iter_link_field_names())
        extra_keys = set(type_schema.iter_extra_field_names())

        # each option by the name it matches ignoring case, as declared: docutils
        # lowercases a reStructuredText option's name, myst-parser keeps it
        options, repeated = match_option_names(
            self.options, _need_option_names(type_schema)
        )
        for repeat in repeated:
            self._log_warning(repeated_option_message(repeat))
        # throughout this function, we gradually pop values from options
        # so that we can warn about unknown options at the end

        try:
            delete = (
                coerce_to_boolean(options.pop("delete"))
                if "delete" in options
                else False
            )
        except ValueError as err:
            self._log_warning(f"Invalid value for 'delete' option: {err}")
            return []
        if delete:
            return []

        needs_config = NeedsSphinxConfig(self.env.config)

        try:
            # override global title_from_content if user set it in the directive
            title_from_content = (
                coerce_to_boolean(options.pop("title_from_content"))
                if "title_from_content" in options
                else needs_config.title_from_content
            )
        except ValueError as err:
            self._log_warning(f"Invalid value for 'title_from_content' option: {err}")
            return []

        title, full_title = _get_title(
            self.arguments,
            self.content,
            title_optional=needs_config.title_optional,
            title_from_content=title_from_content,
            max_title_length=needs_config.max_title_length,
            warn=self._log_warning,
        )

        id: str | None = None
        collapse: str | bool | None = None
        hide: str | bool | None = None
        jinja_content: bool | None = None
        status: str | None = None
        tags: str | None = None
        style: str | None = None
        layout: str | None = None
        template: str | None = None
        pre_template: str | None = None
        post_template: str | None = None
        constraints: str | None = None
        extras: dict[str, str] = {}
        links: dict[str, str] = {}

        while options:
            key, value = options.popitem()
            try:
                match key:
                    case "id":
                        assert value, "'id' must not be empty"
                        id = value
                    case "jinja_content":
                        jinja_content = coerce_to_boolean(value)
                    case "status":
                        status = value or ""
                    case "tags":
                        tags = value or ""
                    case "collapse":
                        collapse = value or ""
                    case "hide":
                        hide = value or ""
                    case "style":
                        style = value or ""
                    case "layout":
                        layout = value or ""
                    case "template":
                        template = value or ""
                    case "pre_template":
                        pre_template = value or ""
                    case "post_template":
                        post_template = value or ""
                    case "constraints":
                        constraints = value or ""
                    case key if key in extra_keys:
                        extras[key] = value or ""
                    case key if key in link_keys:
                        links[key] = value or ""
                    case _:
                        self._log_warning(f"Unknown option '{key}'")
            except (AssertionError, ValueError) as err:
                self._log_warning(f"Invalid value for '{key}' option: {err}")
                return []

        # ``self.lineno`` counts the lines of what the parser was handed, which anything
        # putting text into the document shifts for everything after it -- Sphinx's
        # ``rst_prolog``, and the ``insert_input`` of ``.. include::`` and
        # ``.. list2need::``. ``from_directive`` resolves it back to the line the
        # directive is actually written on (see #1349), through the state machine's
        # ``get_source_and_line``, which ``get_source_info`` -- and so ``get_location``
        # and every warning this directive itself emits -- is built on, so the two
        # agree, except inside an include's slice (``:start-line:``, ``:start-after:``):
        # the state machine counts from the slice's first line, and ``from_directive``
        # recovers the line in the file (#2428) where the warnings keep docutils'
        # count. Where the state machine cannot map the line, ``self.lineno`` stays.
        # The unresolved number is kept as ``parser_lineno``, and ``lineno_content``
        # stays on the parser's counter as well: both are handed to ``nested_parse`` in
        # ``_create_need_node`` as offsets into that counter's space, not read as source
        # lines. The hops record the file the directive is written in (an included
        # file's own, in an include) with its true lines only.
        source = NeedItemSource.from_directive(self)

        try:
            need_item, need_nodes = create_need(
                self.env.app,
                self.state,
                source,
                need_type,
                title,
                full_title=full_title,
                id=id,
                content=self.content,
                jinja_content=jinja_content,
                fields={
                    "status": status,
                    "tags": tags,
                    "template": template,
                    "pre_template": pre_template,
                    "post_template": post_template,
                    "hide": hide,
                    "collapse": collapse,
                    "style": style,
                    "layout": layout,
                    "constraints": constraints,
                    **extras,
                },
                links=links,
            )
        except InvalidNeedException as err:
            self._log_warning(
                f"Need could not be created: {err.message}", "create_need"
            )
            return []
        if "parent_needs" in links:
            # the parent it states is decided where its place is known
            for node in need_nodes:
                if isinstance(node, Need) and node["refid"] == need_item.id:
                    node[STATED_PARENT_NEEDS] = True
        add_doc(self.env, self.env.docname)
        return need_nodes


def _written_id(options: dict[str, str | None]) -> str | None:
    """The ``:id:`` a need directive is written with, its name matched ignoring case
    (as :func:`~sphinx_needs.utils.match_option_names` matches it), stripped."""
    for name, value in options.items():
        if name.lower() == "id" and value and value.strip():
            return value.strip()
    return None


def _get_title(
    args: list[str],
    content: Iterable[str],
    *,
    title_optional: bool,
    title_from_content: bool,
    max_title_length: int,
    warn: Callable[[str], None],
) -> tuple[str, str | None]:
    """Determines the title for the need in order of precedence:
    directive argument, first sentence of requirement
    (if `:title_from_content:` was set, and '' if no title is to be derived).

    :return: The title and the full title (if title was trimmed)
    """
    if len(args) > 0:  # a title was passed
        if title_from_content:
            warn("title_from_content set to True, but a title was provided.")
        return args[0], None
    elif title_from_content:
        first_sentence = re.split(r"[.\n]", "\n".join(content))[0]
        if not first_sentence:
            warn("title_from_content set to True, but no content provided.")
        title = first_sentence or ""
        # Trim title if it is too long
        if max_title_length == -1 or len(title) <= max_title_length:
            return title, None
        elif max_title_length <= 3:
            return title[:max_title_length], title
        else:
            return title[: max_title_length - 3] + "...", title
    else:
        if not title_optional:
            warn("No title given, but title is required by configuration.")
        return "", None


class NeedLabels(Transform):
    """A label written directly before a need is an anchor on the need (#2126).

    docutils' ``PropagateTargets`` (priority 260) moves a label's ids and names onto the
    element that follows it, and before a need that is the need's own target, which
    points at the need's id (``refid``). Sphinx's ``std`` domain then reads the label as
    an indirect target and looks the need's id up among the document's ids, where no
    node of a need is registered, and the build ends. This moves what the label gave
    the target on to the ``Need`` node, after the need's id (``format_need_nodes``
    reads ``ids[0]`` as the need's id and writes the others as anchors on the card), so
    the label is an anchor on the need, as a label before a note or a paragraph is.

    Only a target that received a name and an id other than the need's is touched: an
    anonymous target before a need (``.. __:``) gives it an id alone, and a label whose
    id is the need's own gives it nothing new; both built before, and their references
    keep linking to the need's own id.
    """

    default_priority = 261

    def apply(self, **kwargs: Any) -> None:
        for need in self.document.findall(Need):
            parent = need.parent
            if parent is None or not need["ids"]:
                continue
            index = parent.index(need)
            if index == 0:
                continue
            need_id = need["ids"][0]
            target = parent[index - 1]
            if not (
                isinstance(target, nodes.target)
                and target.get("refid") == need_id
                and target["names"]
            ):
                continue
            moved = [i for i in target["ids"] if i != need_id]
            if not moved:
                # a label whose id is the need's own (an id pattern can admit
                # docutils' ids): Sphinx resolves it to the target itself, which
                # holds its name, and the need's anchor is the label's
                continue
            need["ids"].extend(i for i in moved if i not in need["ids"])
            need["names"].extend(target["names"])
            target["ids"] = [need_id]
            target["names"] = []
            for label_id in moved:
                self.document.ids[label_id] = need
            # such a label stacked with another: docutils registered the need's id
            # at the target, which holds no name any more
            if self.document.ids.get(need_id) is target:
                self.document.ids[need_id] = need
            # the names and what marks the label referenced move with its ids, to
            # keep the doctree consistent: no output depends on them
            for attr in ("expect_referenced_by_name", "expect_referenced_by_id"):
                if expected := getattr(target, attr, None):
                    setattr(need, attr, {**getattr(need, attr, {}), **expected})
                    setattr(target, attr, {})


def purge_needs(app: Sphinx, env: BuildEnvironment, docname: str) -> None:
    """
    Gets executed, if a doc file needs to be purged/ read in again.
    So this code delete all found needs for the given docname.
    """
    SphinxNeedsData(env).remove_doc(docname)


def analyse_need_locations(app: Sphinx, doctree: nodes.document) -> None:
    """Determine the location of each need in the doctree,
    relative to its parent section(s) and need(s).

    This data is added to the need's data stored in the Sphinx environment,
    so that it can be used in tables and filters.

    Once this data is determined, the placeholder node of every need that was not read
    (one hidden when it was created, with ``needs_hidden_needs`` unset) is removed from
    the doctree. Under ``"collapsed"`` a hidden need is read and keeps its node, which
    ``format_need_nodes`` draws.
    """
    env = app.env

    needs = SphinxNeedsData(env).get_needs_mutable()

    hidden_needs: list[Need] = []
    for need_node in doctree.findall(Need):
        need_id = need_node["refid"]
        need_info = needs[need_id]

        # one walk up from the node: its semantic location goes on its placement hop
        # (the second phase of the need's source), and the legacy ``sections`` and
        # ``signature`` are its projection
        semantic = placement_semantic(need_node)
        need_info._set_placement_semantic(semantic)
        sections, signature = project_legacy(semantic)
        need_info["sections"] = sections
        need_info["signature"] = signature
        # an imported need keeps the parent its record names when the same import created
        # it (``needimport`` marks the node); every other need is the child of the need
        # its node stands in, and a need in no need's content keeps the parent its
        # directive states (#2661)
        nesting = enclosing_need(need_node)
        settle_read_parent(
            need_info,
            nested_in=nesting[0] if nesting else None,
            stated=bool(need_node.get(STATED_PARENT_NEEDS)),
            record=need_node.get(IMPORTED_PARENT_NEEDS),
        )

        if need_node.get("hidden"):
            hidden_needs.append(need_node)

    # now we have gathered all the information we need,
    # we can remove the hidden needs from the doctree
    for need_node in hidden_needs:
        if need_node.parent is not None:
            need_node.parent.remove(need_node)


@profile("NEEDS_POST_PROCESS")
@measure_time("need_post_process")
def post_process_needs_data(app: Sphinx) -> None:
    """Post-process this build's working copy of the needs, and make the view of it.

    This should be called after all needs (and extend) data has been collected.

    The stored needs are the needs as read, which Sphinx pickles: every need is
    copied (:meth:`.NeedItem._working_copy`), and every step below writes into the
    copy, so a step that is not idempotent (a ``needextend``'s ``+`` option, the
    modification count, a failed constraint's style) is applied once per build, however
    many times the application builds. Both ``needs-before-*`` events are given the
    copy, and while this runs every read and write of the needs through
    :class:`~sphinx_needs.data.SphinxNeedsData` (a callback's ``add_external_need``,
    ``create_need`` or ``del_need``) reaches it too, until it ends, also by an
    exception; a ``del_need`` removes the need's node from the environment itself
    (:meth:`~sphinx_needs.data.SphinxNeedsData.remove_need`). A callback asking for
    the view meanwhile post-processes once more inside this, and the writes after that
    reach this copy again.

    It runs when the build has no view yet: once per build (``get_needs_view`` calls
    it), and once more when, after the build, a need was created or removed or the
    stored needs were handed out to write (``get_needs_mutable``).
    After it, the needs data is finalised, and should be treated as read-only.
    """
    needs_data = SphinxNeedsData(app.env)
    state = needs_data._build_state()
    if state.view is not None:
        return
    needs_config = NeedsSphinxConfig(app.config)
    needs_schema = needs_data.get_schema()
    needs = NeedsMutable(
        {
            # checked against this build's fields: a need kept from an earlier build
            # holds that build's
            need_id: need._working_copy(fields=needs_schema.for_type(need["type"]))
            for need_id, need in needs_data._stored_needs.items()
        }
    )
    # a callback asking for the view meanwhile post-processes inside this one
    previous = state.processing
    state.processing = needs
    try:
        order_needs_by_document(needs)
        app.emit("needs-before-post-processing", needs)
        appended_parts = extend_needs_data(
            needs,
            needs_data.get_or_create_extends(),
            needs_config,
            schema=needs_schema,
        )
        # the link fields, then the back links (build_backlinks), then the other fields
        resolve_functions(app, needs, needs_config, appended_parts)
        check_links(
            needs,
            needs_config,
            needs_schema,
            hints=reset_local_id_hints(app, needs),
        )
        # last, so the dynamic functions read the links in the order written
        for need in needs.values():
            need.sort_links()
        process_constraints(needs, needs_config)
        app.emit("needs-before-sealing", needs)
        # once every value is final: each need's layout name is checked once
        check_layout_names(app, needs)
        # run a last check to ensure all needs are of the correct type
        # this is done as a back-compatibility check,
        # in case users are using sphinx-needs in an unexpected way that may previously work.
        for need in needs.values():
            if not isinstance(need, NeedItem):
                raise AssertionError(
                    f"Found at least one need item that is not a NeedItem instance: {type(need)}\n"
                    "If you are adding needs manually, consider using the create_need API."
                )
    finally:
        # a write after this is to the stored needs again (or, after a post-processing
        # inside another, to the outer one's copy), also after a failure
        state.processing = previous
    state.view = NeedsView._from_needs(needs)


def order_needs_by_document(needs: NeedsMutable) -> None:
    """Order the needs as a serial fresh build reads them, in place.

    The needs with no document (external ones, ``add_need`` without one) first, then
    by document name, each document's in the order it gave them. The order is what a
    view without a sort shows (a needlist, a needflow): without it, the needs of the
    documents an incremental build re-reads come last, and those of a parallel build in
    the order its readers finish.
    """
    ordered = sorted(
        needs.items(),
        key=lambda item: (item[1]["docname"] is not None, item[1]["docname"] or ""),
    )
    if list(needs) != [need_id for need_id, _ in ordered]:
        needs.clear()
        needs.update(ordered)


def process_need_nodes(app: Sphinx, doctree: nodes.document, fromdocname: str) -> None:
    """
    Event handler to add title meta data (status, tags, links, ...) information to the Need node. Also processes
    constraints.
    """
    # first, before either early return: no writer has a visitor for a needextend's
    # node, which has done its work by now (#2296). The other directive nodes are
    # processed by ``process_creator``, which neither return skips.
    for extend_node in list(doctree.findall(Needextend)):
        remove_node_from_tree(extend_node)

    needs_config = NeedsSphinxConfig(app.config)
    if not needs_config.include_needs:
        for node in doctree.findall(Need):
            if node.parent is not None:
                node.parent.remove(node)
        return

    needs_data = SphinxNeedsData(app.env)

    # If no needs were defined, we do not need to do anything
    if not needs_data.get_needs_view():
        return

    format_need_nodes(app, doctree, fromdocname, list(doctree.findall(Need)))


@profile("NEED_FORMAT")
def format_need_nodes(
    app: Sphinx,
    doctree: nodes.document,
    fromdocname: str,
    found_needs_nodes: list[Need],
) -> None:
    """Replace need nodes in the document with node trees suitable for output"""
    env = app.env
    needs = SphinxNeedsData(env).get_needs_view()
    collapsed = hidden_needs_collapsed(NeedsSphinxConfig(app.config))
    html = app.builder.format == "html"

    # We try to avoid findall as much as possibles. so we reuse the already found need nodes in the current document.
    # for node_need in doctree.findall(Need):
    for node_need in found_needs_nodes:
        need_id = node_need.attributes["ids"][0]
        need_data = needs[need_id]

        if (
            "docname" in node_need.attributes
            and node_need["docname"] != need_data["docname"]
        ):
            # Under ``-j N``, documents read by different workers each created a need
            # with this id; the merge kept the other one, and warned
            # ``needs.duplicate_id`` about this one, so this node is not the need's.
            # The tag alone decides: a need's own node carries that need's docname,
            # so it always matches. A tag of ``None`` is a tag too: it is the node of
            # a need ``add_need`` created with ``docname=None``, which is the kept
            # need's own node when the kept need has no docname either (or the node
            # of another need created without a docname, which this rule cannot tell
            # from it: both are rendered), and the node of a dropped duplicate when
            # the kept need has one. Only a node without the tag, from a doctree
            # pickled before nodes carried it, is rendered whatever the kept need's
            # docname.
            LOGGER.debug(
                f"Not rendering need {need_id!r} in {node_need['docname']!r}: "
                f"the need is recorded on {need_data['docname']!r}"
            )
            remove_node_from_tree(node_need)
            continue

        # the RESOLVED ``hide``: a needextend may have set it on a need read as visible
        if need_data["hide"] and not collapsed:
            remove_node_from_tree(node_need)
            continue

        find_and_replace_node_content(node_need, env, need_data)
        for index, attribute in enumerate(node_need.attributes["classes"]):
            node_need.attributes["classes"][index] = check_and_get_content(
                attribute, need_data, env, node_need
            )

        rendered_node = build_need_repr(node_need, need_data, app, docname=fromdocname)
        if need_data["hide"] and html:
            # only where the output has a disclosure: every other builder draws the
            # card as it draws a visible need's, so nothing Sphinx moved into or out
            # of the body (a toctree's documents, a footnote, a citation) is lost
            rendered_node = draw_collapsed(rendered_node, need_data)
        # the ids of the labels written directly before the need (``NeedLabels``):
        # anchors on the outermost node, so outside a collapsed need's disclosure
        rendered_node["ids"].extend(node_need["ids"][1:])
        node_need.parent.replace(node_need, rendered_node)


def resolve_links(
    needs: NeedsMutable, config: NeedsSphinxConfig, schema: FieldsSchema
) -> None:
    """Resolve links between needs: generate back-links and assess link conditions.

    For each need A that links to need B, a back-link from B to A is created.
    If a link specifies a condition (via ``NeedLink.condition``), the condition
    is evaluated as standard filter syntax against the targeted need.
    Warnings are emitted for links with failing or invalid conditions.
    Then every link list is sorted.

    The post-processing calls the three steps apart, with the dynamic functions
    between them: :func:`build_backlinks` once the link fields are computed,
    :func:`check_links` once every other field is.
    """
    build_backlinks(needs, schema)
    check_links(needs, config, schema)
    for need in needs.values():
        need.sort_links()


def _unions(
    schema: FieldsSchema, need: NeedItem, cache: dict[str, frozenset[str]]
) -> frozenset[str]:
    """The link types a ``union`` computed on ``need``
    (:meth:`~sphinx_needs.needs_schema.LinkSchema.union_on`), or a ``copy`` or
    ``collect`` (:meth:`~sphinx_needs.needs_schema.LinkSchema.path_on`), read once per
    need type: their links are other link types', which alone report dead links and
    conditions. None on a need from a needs.json, whose links no rule computed."""
    if need["is_import"] or need["is_external"]:
        return frozenset()
    if (unions := cache.get(need["type"])) is None:
        unions = cache[need["type"]] = frozenset(
            link.name
            for link in schema.iter_link_fields()
            if link.union_on(need) or link.path_on(need)
        )
    return unions


def _dead_links(
    need: NeedItem, needs: NeedsMutable, unions: frozenset[str] = frozenset()
) -> list[tuple[str, NeedLink]]:
    """The links of ``need`` to an unknown need, or to an unknown part of a known one;
    never those of the link types ``unions``, a union's, which are its members'."""
    dead_links: list[tuple[str, NeedLink]] = []
    for link_type, references in need.iter_links_items(as_str=False):
        if link_type in unions:
            continue
        for need_link in references:
            linked_need = needs.get(need_link.id)
            if linked_need is None or (
                need_link.part is not None
                and linked_need.get_part(need_link.part) is None
            ):
                dead_links.append((link_type, need_link))
    return dead_links


def build_backlinks(
    needs: NeedsMutable, schema: FieldsSchema, *, reset: bool = True
) -> None:
    """Build every back link from the links, and flag the needs with dead links.

    Each back list (of a need and of a part) is in need-id order, comparing ids as
    strings, so a dynamic function that reads it does not see the order the needs were
    read in. ``has_dead_links`` and ``has_forbidden_dead_links`` depend only on which
    targets exist, so they are final here too.

    :param reset: Empty every back list first; ``resolve_functions`` empties them at
        the start of its pass already, before the link fields are computed.
    """
    if reset:
        for need in needs.values():
            need.reset_backlinks()

    for key, need in needs.items():
        for link_type, references in need.iter_links_items(as_str=False):
            for need_link in references:
                if linked_need := needs.get(need_link.id):
                    linked_need.add_backlink(link_type, NeedLink(id=key))
                    if need_link.part is not None and (
                        linked_part := linked_need.get_part(need_link.part)
                    ):
                        if link_type not in linked_part.backlinks:
                            linked_part.backlinks[link_type] = []
                        linked_part.backlinks[link_type].append(NeedLink(id=key))

    allow_dead_links = {
        link.name: link.allow_dead_links for link in schema.iter_link_fields()
    }
    unions_by_type: dict[str, frozenset[str]] = {}
    for need in needs.values():
        need.sort_backlinks()
        # every dead link, a union's too (its members' on the same need); a union's
        # computed links do not decide which are forbidden: its members do. A copy's
        # or collect's are written on other needs, which they flag: counting them here
        # would flag every need below a dead link
        dead_links = _dead_links(need, needs)
        unions = _unions(schema, need, unions_by_type)
        paths = frozenset(
            link.name for link in schema.iter_link_fields() if link.path_on(need)
        )
        need["has_dead_links"] = any(lt not in paths for lt, _ in dead_links)
        need["has_forbidden_dead_links"] = bool(
            any(
                not allow_dead_links.get(lt, False)
                for lt, _ in dead_links
                if lt not in unions
            )
        )


def check_links(
    needs: NeedsMutable,
    config: NeedsSphinxConfig,
    schema: FieldsSchema,
    *,
    hints: LocalIdHints | None = None,
) -> None:
    """Assess the target types and the link conditions, and report the links to
    unknown needs.

    Called once every value is computed, so a condition reads the target's computed
    fields and its complete back links, and every link checked is final. The needs are
    checked in the order they were read in, each need's target types, then its
    conditions, then its dead links. The target types are checked whether or not the
    schema validation runs; a link failing both its target types and its condition is
    reported for each. A union's links are its members': it reports neither a condition
    nor a dead link of its own. A dead link to a bare id that exactly one need has as
    its local id, in a namespace, says which (``hints``; made here when not given).
    """
    if hints is None:
        hints = LocalIdHints(needs)
    #: need type -> link type -> its target types, as the type declares them: read
    #: once per need type, not per link
    target_types: dict[str, dict[str, LinkTargetTypes]] = {}
    unions_by_type: dict[str, frozenset[str]] = {}
    for need in needs.values():
        unions = _unions(schema, need, unions_by_type)
        if (declared := target_types.get(need_type := need["type"])) is None:
            declared = target_types[need_type] = {
                link.name: link.target_types
                for link in schema.for_type(need_type).iter_link_fields()
                if link.target_types is not None
            }
        if declared:
            _check_target_types(need, needs, declared)
        for link_type, references in need.iter_links_items(as_str=False):
            if link_type in unions:
                continue
            for need_link in references:
                if need_link.condition is None:
                    continue
                if (linked_need := needs.get(need_link.id)) is None:
                    continue
                try:
                    if not filter_single_need(
                        linked_need,
                        config,
                        need_link.condition,
                        # where the link is written, as its other findings are
                        location=_link_location(need),
                        append_warning=_link_origin(need),
                    ):
                        _emit_link_warning(
                            need,
                            f"Need '{need.id}' link '{need_link.to_filter_string()}' "
                            f"in field '{link_type}': "
                            f"condition {need_link.condition!r} "
                            f"not satisfied by target need '{need_link.id}'",
                            "link_condition_failed",
                        )
                except Exception as e:
                    _emit_link_warning(
                        need,
                        f"Need '{need.id}' link '{need_link.to_filter_string()}' "
                        f"in field '{link_type}': "
                        f"invalid condition syntax {need_link.condition!r}: {e}",
                        "link_condition_invalid",
                    )

        if need["has_forbidden_dead_links"] and config.report_dead_links:
            for link_type, need_link in _dead_links(need, needs, unions):
                message = (
                    f"Need '{need.id}' has unknown outgoing link "
                    f"'{need_link.to_filter_string()}' in field '{link_type}'"
                    f"{hints.hint(need_link.id, need_link.part)}"
                )
                _emit_link_warning(need, message, "link_outgoing")


def _check_target_types(
    need: NeedItem,
    needs: NeedsMutable,
    declared: dict[str, LinkTargetTypes],
) -> None:
    """Report each resolved link of ``need`` to a need whose type its link type's
    target types, as the need's type declares them, do not accept: one
    ``needs.link_target_type`` warning per link.

    A dead link is left to the dead-link check, whether or not dead links are allowed;
    a link to a part is checked by the type of the need owning it. ``links`` takes no
    target types beside a link type that copies into it (refused where the schema is
    built), so a copy is never checked against them.

    :param declared: Each link type with target types on the need's type.
    """
    for link_type, references in need.iter_links_items(as_str=False):
        if (allowed := declared.get(link_type)) is None:
            continue
        # one finding per distinct link, as needs.json writes the links
        for need_link in dict.fromkeys(references):
            target = needs.get(need_link.id)
            if target is None or (
                need_link.part is not None and target.get_part(need_link.part) is None
            ):
                continue  # a dead link has no type: the dead-link check reports it
            if target["type"] in allowed.types:
                continue
            _emit_link_warning(
                need,
                f"Need '{need.id}' link '{need_link.to_link_string()}' "
                f"in field '{link_type}': target need type '{target['type']}' "
                f"{_not_one_of(allowed)}",
                "link_target_type",
            )


def _not_one_of(allowed: LinkTargetTypes) -> str:
    """What a refused target's type is not, as a ``needs.link_target_type`` warning
    says it: the declared names (not their expansion), and the need type declaring
    them, where a need type does."""
    names = [repr(name) for name in allowed.names]
    listed = joined(names, "or")
    declared_by = (
        ""
        if allowed.declared_by is None
        else f", as need type {allowed.declared_by!r} declares it"
    )
    return (
        f"is not one of {listed} (or a type inheriting from "
        f"{'it' if len(names) == 1 else 'them'}){declared_by}"
    )


#: the subtype of a link warning about an external need, where it has its own
_EXTERNAL_SUBTYPES: Final[dict[WarningSubTypes, WarningSubTypes]] = {
    "link_outgoing": "external_link_outgoing",
    "link_target_type": "external_link_target_type",
}


def _link_location(need: NeedItem) -> tuple[str, int | None] | None:
    """Where a warning for a link of *need* is located: the need, or none for an
    external need (whose warnings name its URL instead)."""
    if need["is_external"] or (docname := need["docname"]) is None:
        return None
    return (docname, need["lineno"])


def _link_origin(need: NeedItem) -> str:
    """What a warning for a link of an external need names it by (it has no location
    here); nothing for any other need."""
    if need["is_external"]:
        return f"(from the external need {need['id']!r}: {need['external_url']})"
    return ""


def _emit_link_warning(need: NeedItem, message: str, subtype: WarningSubTypes) -> None:
    """Emit a warning for a link issue, using the appropriate location."""
    if need["is_external"]:
        log_warning(
            LOGGER,
            f"{need['external_url']}: {message}",
            _EXTERNAL_SUBTYPES.get(subtype, subtype),
            None,
        )
    else:
        log_warning(
            LOGGER,
            message,
            subtype,
            location=(need["docname"], need["lineno"]),
        )


#####################
# Visitor functions #
#####################
# Used for builders like html or latex to tell them, what do, if they stumble on a Need-Node in the doctree.
# Normally nothing needs to be done, as all needed output-configuration is done in the child-nodes of the detected
# Need-Node.


def html_visit(self: Any, node: nodes.Node) -> None:
    """
    Visitor method for Need-node of builder 'html'.
    Does only wrap the Need-content into an extra <div> with class=need
    """
    self.body.append(self.starttag(node, "div", "", CLASS="need"))


def html_depart(self: Any, node: nodes.Node) -> None:
    """Visitor method for departing Need-node of builder 'html' (closes extra div)"""
    self.body.append("</div>")


def latex_visit(self: Any, node: nodes.Node) -> None:
    """Visitor method for entering Need-node of builder 'latex' (no-op)"""


def latex_depart(self: Any, node: nodes.Node) -> None:
    """Visitor method for departing Need-node of builder 'latex' (no-op)"""
