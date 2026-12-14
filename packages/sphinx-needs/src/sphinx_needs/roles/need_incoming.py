from __future__ import annotations

from docutils import nodes
from sphinx.application import Sphinx
from sphinx.util.nodes import make_refnode

from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.errors import NoUri
from sphinx_needs.logging import log_warning
from sphinx_needs.need_item import NeedItem, NeedPartItem
from sphinx_needs.roles.need_outgoing import role_target_need
from sphinx_needs.utils import check_and_calc_base_url_rel_path, logger


class NeedIncoming(nodes.Inline, nodes.Element):
    pass


def process_need_incoming(
    app: Sphinx,
    doctree: nodes.document,
    fromdocname: str,
    found_nodes: list[nodes.Element],
) -> None:
    builder = app.builder
    env = app.env
    needs_config = NeedsSphinxConfig(env.config)
    all_needs = SphinxNeedsData(env).get_needs_view()

    # for node_need_backref in doctree.findall(NeedIncoming):
    for node_need_backref in found_nodes:
        node_link_container = nodes.inline()
        target = role_target_need(app, all_needs, node_need_backref, fromdocname)
        if target is None:
            continue
        ref_need = target.need
        # a part has back links of its own, the links naming it: a part address lists
        # those, a link to the need or to another of its parts left out
        back_links_of: NeedItem | NeedPartItem = (
            ref_need if target.part is None else NeedPartItem(ref_need, target.part.id)
        )

        # Let's check if NeedIncoming shall follow a specific link type
        if "link_type" in node_need_backref.attributes:
            links_back = back_links_of[node_need_backref.attributes["link_type"]]
        # if not, follow back to default links
        else:
            links_back = back_links_of["links_back"]

        for index, back_link in enumerate(links_back):
            # If need back_link target exists, let's create the reference
            if back_link in all_needs:
                target_need = all_needs[back_link]
                if needs_config.show_link_title:
                    link_text = f"{target_need['title']}"

                    if needs_config.show_link_id:
                        link_text += f" ({target_need['id']})"
                else:
                    link_text = target_need["id"]

                if needs_config.show_link_type:
                    link_text += " [{type}]".format(type=target_need["type_name"])

                # if index + 1 < len(ref_need["links_back"]):
                #     link_text += ", "
                node_need_backref[0] = nodes.Text(link_text)

                if not target_need["is_external"] and (
                    _docname := target_need["docname"]
                ):
                    try:
                        new_node_ref = make_refnode(
                            builder,
                            fromdocname,
                            _docname,
                            target_need["id_parent"],
                            node_need_backref[0].deepcopy(),
                            ref_need["id"],
                        )
                    except NoUri:
                        # the builder leaves the need's page out (a latex or texinfo
                        # document that does not include it): the text alone, as
                        # `:need:` writes it (#2672)
                        new_node_ref = node_need_backref[0].deepcopy()
                elif target_need["is_external"]:
                    assert target_need["external_url"] is not None, (
                        "External URL must be set"
                    )
                    new_node_ref = nodes.reference(target_need["id"], target_need["id"])
                    new_node_ref["refuri"] = check_and_calc_base_url_rel_path(
                        target_need["external_url"], fromdocname
                    )
                    new_node_ref["classes"].append(target_need["external_css"])
                else:
                    # in no document and not external (``add_need(docname=None)``):
                    # nothing to link to, so the text alone (#2244)
                    new_node_ref = node_need_backref[0].deepcopy()

                node_link_container += new_node_ref

                # If we have several links, we add an empty text between them
                if index + 1 < len(links_back):
                    node_link_container += nodes.Text(", ")

            else:
                log_warning(
                    logger,
                    f"need {node_need_backref['reftarget']} not found",
                    "link_ref",
                    location=node_need_backref,
                )

        if len(node_link_container.children) == 0:
            node_link_container += nodes.Text("None")

        node_need_backref.replace_self(node_link_container)
