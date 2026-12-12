"""A need role whose target does not resolve: how it is reported and drawn.

``:need:``, ``:need_outgoing:`` and ``:need_incoming:`` take a need id or a part address.
A target that names no need, or a part its need does not have, is reported as a
``needs.link_ref`` warning naming the target as written, and the role is drawn as its
text, not a link, with the class a dead link in a link field has, ``needs_dead_link``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from docutils import nodes
from sphinx.application import Sphinx

from sphinx_needs._namespaced_ids import local_id_hints
from sphinx_needs.logging import get_logger, log_warning
from sphinx_needs.need_item import NeedItem, NeedLink

log = get_logger(__name__)

#: A target that is an id followed by ``[…]``: a link option reads such text as a link
#: with a condition, which a need role does not take. Text may follow the ``]``.
_WITH_CONDITION = re.compile(r"[^\[]+\[.*\]", re.DOTALL)

#: The class of a dead link: of one in a link field (``need_outgoing.py``), and of a
#: role that does not resolve.
DEAD_LINK_CLASS = "needs_dead_link"


def report_unresolved(
    app: Sphinx, needs: Mapping[str, NeedItem], node: nodes.Element
) -> None:
    """Report the need role *node*, whose target did not resolve.

    The target is read as a part address is (at its first ``.``). A target whose
    need exists is reported as a part the need does not have, unless the part
    written is a part id followed by ``[…]``: a condition. A target whose need does
    not exist is reported as an id naming no need when a namespace hint offers one;
    otherwise, when it is an id followed by ``[…]``, unless the brackets are in an id
    that is a need's local id (with namespaced ids), as a condition, which need roles
    do not take, naming the role and the target as written; otherwise as an id naming
    no need. So a condition is named only where no truer report exists, a need whose
    id holds the brackets keeping its own. Called only once the target as written was
    looked up, so such a need is found before this is reached.
    """
    target = node["reftarget"]
    link = NeedLink.parse_address(target)
    if link.id in needs:
        if link.part is not None and _WITH_CONDITION.match(link.part):
            message = _condition_message(node, target)
        else:
            message = f"linked need part {target} not found"
    elif hint := (hints := local_id_hints(app, needs)).hint(link.id, link.part):
        message = f"linked need {target} not found{hint}"
    elif _WITH_CONDITION.match(target) and not (
        "[" in link.id and hints.is_local_id(link.id)
    ):
        message = _condition_message(node, target)
    else:
        message = f"linked need {target} not found"
    log_warning(log, message, "link_ref", location=node)


def _condition_message(node: nodes.Element, target: str) -> str:
    return (
        f":{node['reftype']}:`{target}` is not resolved: need roles take no condition"
    )


def unresolved_node(node: nodes.Element) -> nodes.inline:
    """What the need role *node*, whose target did not resolve, is drawn as: its text
    (the role's inner node), not a link, in the dead-link class."""
    return nodes.inline("", "", node[0].deepcopy(), classes=[DEAD_LINK_CLASS])
