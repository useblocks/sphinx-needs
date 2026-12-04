"""Each need takes a link type's default as a list of its own.

A link default is stored once, on the link type's schema, and handed to every need
that does not set the link type. The need's literal links are then a list it may
change: creating the need extends ``links`` in place with the links of the link types
that copy into it. So each need takes a NEW list of the default's links -- the links
themselves are frozen and are shared -- and one need's copied links never become the
default the next need is given.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from sphinx_needs.api.need import _get_links_default
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.need_item import NeedLink
from sphinx_needs.needs_schema import LinkDisplayConfig, LinkSchema, LinksLiteralValue
from sphinx_needs_testkit import build_warnings


def test_each_call_gives_a_new_list_of_the_same_links() -> None:
    """Two needs given the same default do not share a list: changing the one leaves
    the other, and the stored default, as they were."""
    stored = LinksLiteralValue([NeedLink(id="A"), NeedLink(id="B", part="p")])
    scheme = LinkSchema(
        name="blocks",
        schema={"type": "array", "items": {"type": "string"}},
        display=LinkDisplayConfig(incoming="is blocked by", outgoing="blocks"),
        default=stored,
    )
    context: dict[str, Any] = {
        "config": None,  # read by a predicate alone, and the link type has none
        "core": None,
        "extras": {},
        "links": {},
        "location": None,
    }
    one = _get_links_default(scheme, **context)
    other = _get_links_default(scheme, **context)
    assert isinstance(one, LinksLiteralValue)
    assert isinstance(other, LinksLiteralValue)
    assert one.value is not other.value
    assert one.value is not stored.value
    one.value.append(NeedLink(id="C"))
    assert other.value == [NeedLink(id="A"), NeedLink(id="B", part="p")]
    assert stored.value == [NeedLink(id="A"), NeedLink(id="B", part="p")]


CONF = """\
extensions = ["sphinx_needs"]
needs_from_toml = "ubproject.toml"
"""

TOML = """\
[needs.links.blocks]
copy = true

[needs.links.links]
{default}
"""

INDEX = """\
Defaults
========

.. req:: The target
   :id: TARGET

.. req:: Copies a link into its links
   :id: NEED_A
   :blocks: TARGET

.. req:: Sets no link
   :id: NEED_B
"""


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            {
                "buildername": "html",
                "files": [
                    (Path("conf.py"), CONF),
                    (Path("ubproject.toml"), TOML.format(default=default)),
                    (Path("index.rst"), INDEX),
                ],
            },
            id=name,
        )
        for name, default in (
            ("default", "default = []"),
            ("predicate", "predicates = [[\"type == 'req'\", []]]"),
        )
    ],
    indirect=True,
)
def test_a_copied_link_is_not_the_next_needs_default(test_app: Any) -> None:
    """``NEED_A`` copies its ``blocks`` link into the ``links`` it took from the
    default (or from a predicate's default); ``NEED_B``, created after it, still takes
    the empty default. (``copy`` is deprecated, and said so; it is the one route that
    extends a need's literal links in place.)"""
    test_app.build()
    [warning] = build_warnings(test_app)
    assert "sets 'copy = true', which is deprecated" in warning
    needs = SphinxNeedsData(test_app.env).get_needs_view()
    assert needs["NEED_A"]["links"] == ["TARGET"]
    assert needs["NEED_B"]["links"] == []
    assert needs["TARGET"]["links"] == []
