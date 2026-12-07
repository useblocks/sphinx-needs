from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx

from sphinx_needs._hidden_needs import collapsed as hidden_needs_collapsed
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import NeedsListType, SphinxNeedsData
from sphinx_needs.directives.utils import (
    no_needs_found_paragraph,
    report_max_items,
    used_filter_paragraph,
)
from sphinx_needs.filter_common import (
    FilterBase,
    _report_parts_in_view,
    apply_max_items,
    process_filters,
)
from sphinx_needs.utils import (
    add_doc,
    check_and_calc_base_url_rel_path,
    relative_uri,
    remove_node_from_tree,
)

if TYPE_CHECKING:
    from typing_extensions import Unpack


class Needlist(nodes.General, nodes.Element):
    if TYPE_CHECKING:

        def __init__(
            self,
            rawsource: str,
            /,
            **kwargs: Unpack[NeedsListType],
        ) -> None: ...

        attributes: NeedsListType  # ty: ignore[incompatible-attribute-override]


class NeedlistDirective(FilterBase):
    """
    Directive to filter needs and present them inside a list
    """

    option_spec = {
        "show_status": directives.flag,
        "show_tags": directives.flag,
        "show_filters": directives.flag,
        "max_items": directives.nonnegative_int,
        # ubCode compatibility: accepted and ignored by Sphinx-Needs.
        "cypher": directives.unchanged,
    }

    # Update the options_spec with values defined in the FilterBase class
    option_spec.update(FilterBase.base_option_spec)

    def run(self) -> Sequence[nodes.Node]:
        env = self.env

        targetid = "needlist-{docname}-{id}".format(
            docname=env.docname, id=env.new_serialno("needlist")
        )
        targetnode = nodes.target("", "", ids=[targetid])

        attributes: NeedsListType = {
            "docname": env.docname,
            "lineno": self.lineno,
            "target_id": targetid,
            "show_tags": "show_tags" in self.options,
            "show_status": "show_status" in self.options,
            "show_filters": "show_filters" in self.options,
            "max_items": self.options.get("max_items"),
            **self.collect_filter_attributes(),
        }
        list_node = Needlist("", **attributes)
        self.set_source_info(list_node)

        add_doc(env, env.docname, "needlist")

        return [targetnode, list_node]


def process_needlist(
    app: Sphinx,
    doctree: nodes.document,
    fromdocname: str,
    found_nodes: list[nodes.Element],
) -> None:
    """
    Replace all needlist nodes with a list of the collected needs.
    Augment each need with a backlink to the original location.
    """
    builder = app.builder
    env = app.env

    needs_config = NeedsSphinxConfig(env.config)
    include_needs = needs_config.include_needs
    # a hidden need has an anchor to link to only when it is read and drawn collapsed
    link_hidden = hidden_needs_collapsed(needs_config)
    # for node in doctree.findall(Needlist):
    for node in found_nodes:
        assert isinstance(node, Needlist)
        if not include_needs:
            remove_node_from_tree(node)
            continue

        current_needfilter: NeedsListType = node.attributes
        content: list[nodes.Node] = []
        found_needs = process_filters(
            app,
            SphinxNeedsData(env).get_needs_view(),
            current_needfilter,
            origin="needlist",
            location=node,
        )
        _report_parts_in_view(needs_config, found_needs, "needlist", node)
        found_needs, total_needs = apply_max_items(
            found_needs, current_needfilter.get("max_items"), needs_config
        )

        if len(found_needs) > 0:
            line_block = nodes.line_block()

            # Add lineno to node
            line_block.line = current_needfilter["lineno"]
            for need_info in found_needs:
                para = nodes.line()
                description = "{}: {}".format(need_info["id"], need_info["title"])

                if current_needfilter["show_status"] and need_info["status"]:
                    description += " ({})".format(need_info["status"])

                if current_needfilter["show_tags"] and need_info["tags"]:
                    description += " [{}]".format("; ".join(need_info["tags"]))

                title = nodes.Text(description)

                # Create a reference
                if need_info["hide"] and not link_hidden:
                    para += title
                elif need_info["is_external"]:
                    assert need_info["external_url"] is not None, (
                        "External need without URL"
                    )
                    ref = nodes.reference("", "")

                    ref["refuri"] = check_and_calc_base_url_rel_path(
                        need_info["external_url"], fromdocname
                    )

                    ref["classes"].append(need_info["external_css"])
                    ref.append(title)
                    para += ref
                elif _docname := need_info["docname"]:
                    uri = relative_uri(builder, fromdocname, _docname)
                    if uri is None:
                        # the builder leaves the need's page out: the text alone
                        para += title
                    else:
                        target_id = need_info["id_parent"]
                        ref = nodes.reference("", "")
                        ref["refdocname"] = _docname
                        ref["refuri"] = uri + "#" + target_id
                        ref.append(title)
                        para += ref
                line_block.append(para)
            content.append(line_block)

        if len(content) == 0:
            content.append(
                no_needs_found_paragraph(current_needfilter.get("filter_warning"))
            )
        if len(found_needs) < total_needs:
            content.append(
                report_max_items(
                    len(found_needs),
                    total_needs,
                    origin="needlist",
                    location=node,
                )
            )
        if current_needfilter["show_filters"]:
            content.append(used_filter_paragraph(current_needfilter))

        node.replace_self(content)
