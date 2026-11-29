"""How a need with ``hide`` set is read and drawn: :ref:`needs_hidden_needs`.

Unset, a need hidden when it is created is not read: ``_create_need_node`` returns a
placeholder node, which ``analyse_need_locations`` removes once the need is located, and
``format_need_nodes`` removes the node of a need hidden later (by a ``needextend``).
``"collapsed"`` reads every need in full and keeps its node, and ``format_need_nodes``
draws a hidden need's card as it draws a visible need's; in a builder writing HTML, and
there alone, that card is then put in a closed disclosure: :func:`draw_collapsed`.
"""

from __future__ import annotations

from html import escape
from typing import Final

from docutils import nodes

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

    A value the setting does not accept is read as unset (it is reported by
    :func:`check_config`).
    """
    return config.hidden_needs == "collapsed"


def check_config(config: NeedsSphinxConfig) -> None:
    """Report a value of ``needs_hidden_needs`` that is not accepted."""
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


def draw_collapsed(card: nodes.Element, need: NeedItem) -> nodes.container:
    """A hidden need's card in a closed disclosure, for a builder writing HTML.

    The need's id moves from the card's table to an element outside the ``<details>``,
    so a link to the need lands with nothing to open, and the summary is the card's
    header (its type, title and id). A builder writing no HTML has no disclosure, and is
    given the card as it is, so this is not called for it.

    :param card: the card ``build_need_repr`` made of the need's node.
    """
    need_id = need["id"]
    # the card's table carries the need's id: the anchor moves outside the disclosure
    for table in card.findall(nodes.table):
        if need_id in table["ids"]:
            table["ids"] = [i for i in table["ids"] if i != need_id]
            break
    type_name = need["type_name"] or need["type"]
    summary = (
        '<details class="needs_hidden_details">'
        '<summary class="needs_hidden_summary">'
        f'<span class="needs_type_name">{escape(type_name)}</span>: '
        f'<strong class="needs_title">{escape(need["title"])}</strong> '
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
