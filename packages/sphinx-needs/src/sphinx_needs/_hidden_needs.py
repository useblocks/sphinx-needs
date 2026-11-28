"""How a need with ``hide`` set is read and drawn: :ref:`needs_hidden_needs`.

Unset, a need hidden when it is created is not read: ``_create_need_node`` returns a
placeholder node, which ``analyse_need_locations`` removes once the need is located, and
``format_need_nodes`` removes the node of a need hidden later (by a ``needextend``).
``"collapsed"`` reads every need in full, keeps its node, and decides at write time, from
the need's resolved ``hide``, what is drawn: :func:`draw_collapsed`.
"""

from __future__ import annotations

from html import escape
from typing import Final

from docutils import nodes
from sphinx.application import Sphinx

from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem

LOGGER = get_logger(__name__)

#: the values ``needs_hidden_needs`` accepts besides unset
VALUES: Final = ("collapsed",)

#: the stylesheet drawing a collapsed need, installed only where the value is set
STYLESHEET: Final = "needs_hidden.css"


def collapsed(config: NeedsSphinxConfig) -> bool:
    """Whether hidden needs are read in full and drawn collapsed.

    A value the setting does not accept is read as unset (it is reported once, by
    :func:`check_config`).
    """
    return config.hidden_needs == "collapsed"


def check_config(config: NeedsSphinxConfig) -> None:
    """Report a value of ``needs_hidden_needs`` that is not accepted, once."""
    value = config.hidden_needs
    if value is not None and value not in VALUES:
        accepted = " or ".join(repr(v) for v in VALUES)
        log_warning(
            LOGGER,
            f"needs_hidden_needs must be {accepted} or unset, got {value!r}; "
            "hidden needs are read and drawn as when it is unset.",
            "config",
            None,
        )


def draw_collapsed(
    app: Sphinx, node_need: nodes.Element, need: NeedItem
) -> nodes.Element:
    """What a hidden need is drawn as, under ``"collapsed"``, in place of its node.

    In an HTML-format builder, the card in a closed disclosure: the need's id is on an
    element outside the ``<details>``, so a link to the need lands with nothing to open,
    and the summary is the card's header (its type, title and id). In every other builder
    there is no disclosure, and the need is its header line alone, with a target holding
    the need's id and every id its body's nodes carry (a part's anchor, a nested need's
    id, a label), so that a reference into the body lands on the header line. Both are
    plain doctree nodes: no writer has to know them.

    :param node_need: the need's node, its content formatted (for the header line) or
        the card ``build_need_repr`` made of it (for the disclosure).
    """
    if app.builder.format == "html":
        return _disclosure(node_need, need)
    return _header_line(node_need, need)


def _header(need: NeedItem) -> tuple[str, str, str]:
    return (need["type_name"] or need["type"], need["title"], need["id"])


def _disclosure(card: nodes.Element, need: NeedItem) -> nodes.container:
    need_id = need["id"]
    # the card's table carries the need's id: the anchor moves outside the disclosure
    for table in card.findall(nodes.table):
        if need_id in table["ids"]:
            table["ids"] = [i for i in table["ids"] if i != need_id]
            break
    type_name, title, _ = _header(need)
    summary = (
        '<details class="needs_hidden_details">'
        '<summary class="needs_hidden_summary">'
        f'<span class="needs_type_name">{escape(type_name)}</span>: '
        f'<strong class="needs_title">{escape(title)}</strong> '
        f'<span class="needs-id">{escape(need_id)}</span>'
        "</summary>"
    )
    wrapper = nodes.container(
        ids=[need_id], classes=["needs_hidden", f"needs_type_{need['type']}"]
    )
    wrapper += nodes.raw("", summary, format="html")
    wrapper += card
    wrapper += nodes.raw("", "</details>", format="html")
    return wrapper


def _header_line(node_need: nodes.Element, need: NeedItem) -> nodes.paragraph:
    type_name, title, need_id = _header(need)
    ids = [need_id]
    for element in node_need.findall(nodes.Element, include_self=False):
        ids.extend(i for i in element["ids"] if i not in ids)
    line = nodes.paragraph(classes=["needs_hidden_header"])
    # first in the paragraph: the texinfo writer anchors a target only before a sibling
    line += nodes.target("", "", ids=ids)
    line += nodes.Text(f"{type_name}: ")
    line += nodes.strong(title, title)
    line += nodes.Text(f" {need_id}")
    return line
