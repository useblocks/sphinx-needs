"""A heading in a need's pre or post template output opens a section in place.

sphinx-needs parses pre/post output with titles allowed, and documents that a
``pre_template`` can set a section heading before each need. On a reStructuredText page
the section is opened where the output is: a sub-section of the page's section, before
the need. On a MyST page it used to be appended to the page's section of the level
above, so it landed AFTER the need (and its post output), as a sibling of the section
the need is in. Both markups now open it in place.

The conformance corpus pins where a need inside such a section lands
(``pre-template-heading-opens-a-section-in-place``); this pins the ORDER, which
``needs.json`` cannot show.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from docutils import nodes

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.nodes import Need
from sphinx_needs_testkit import assert_no_warnings

CONF = 'extensions = ["sphinx_needs", "myst_parser"]\n'

INDEX = """\
Top
===

.. toctree::

   page

Section A
---------

.. req:: On RST
   :id: REQ_R
   :pre_template: hrst
   :post_template: postrst

   Body.

.. req:: After
   :id: AFTER_R

Section B
---------

.. req:: Later
   :id: LATER_R
"""

PAGE = """\
# MD page

## MD section

```{req} On MyST
:id: REQ_M
:pre_template: hmd
:post_template: postmd

Body.
```

```{req} After
:id: AFTER_M
```

## MD later

```{req} Later
:id: LATER_M
```
"""

FILES = [
    (Path("conf.py"), CONF),
    (Path("index.rst"), INDEX),
    (Path("page.md"), PAGE),
    (Path("needs_templates", "hrst.need"), "Pre {{ id }}\n~~~~~~~~~~~~\n\npre text\n"),
    (Path("needs_templates", "hmd.need"), "### Pre {{ id }}\n\npre text\n"),
    (Path("needs_templates", "postrst.need"), "Post {{ id }}\n~~~~~~~~~~~~~\n"),
    (Path("needs_templates", "postmd.need"), "### Post {{ id }}\n"),
]


def _need(doctree: nodes.document, need_id: str) -> Need:
    return next(n for n in doctree.findall(Need) if need_id in n["ids"])


def _titled(doctree: nodes.document, title: str) -> nodes.section:
    return next(
        s
        for s in doctree.findall(nodes.section)
        if s.next_node(nodes.title).astext() == title
    )


@pytest.mark.parametrize(
    "test_app", [{"buildername": "html", "files": FILES}], indirect=True
)
@pytest.mark.parametrize(
    ("docname", "need_id", "section"),
    [("index", "REQ_R", "Section A"), ("page", "REQ_M", "MD section")],
)
def test_a_pre_template_heading_opens_its_section_before_the_need(
    test_app: Any, docname: str, need_id: str, section: str
) -> None:
    app = test_app
    app.build()
    doctree = app.env.get_doctree(docname)
    need = _need(doctree, need_id)
    pre = _titled(doctree, f"Pre {need_id}")
    post = _titled(doctree, f"Post {need_id}")
    host = _titled(doctree, section)
    # both sections are children of the page's section the need is in, in place
    assert need.parent is host
    assert pre.parent is host
    assert post.parent is host
    order = host.children
    assert order.index(pre) < order.index(need) < order.index(post)
    # the next need follows the post output, as it is written after the first
    after = _need(doctree, "AFTER_R" if docname == "index" else "AFTER_M")
    assert after.parent is host
    assert order.index(post) < order.index(after)


@pytest.mark.parametrize(
    "test_app", [{"buildername": "html", "files": FILES}], indirect=True
)
def test_the_pages_own_headings_after_a_templated_heading_keep_their_sections(
    test_app: Any,
) -> None:
    """A page heading after a need whose template opened a section is the page's: the
    template's sections are parsed apart from the page's, and the page's section state
    is restored after, so the need under the later heading is in it."""
    app = test_app
    app.build()
    needs = SphinxNeedsData(app.env).get_needs_view()
    assert needs["LATER_R"]["section_name"] == "Section B"
    assert needs["LATER_R"]["sections"] == ("Section B", "Top")
    assert needs["LATER_M"]["section_name"] == "MD later"
    assert needs["LATER_M"]["sections"] == ("MD later", "MD page")


@pytest.mark.parametrize(
    ("page", "text"),
    [
        (
            "index.rst",
            "Top\n===\n\n:ref:`before`\n\n.. _before:\n\n"
            ".. req:: Labelled\n   :id: REQ_L\n   :pre_template: hrst\n",
        ),
        (
            "index.md",
            "# Top\n\n{ref}`before`\n\n(before)=\n"
            "```{req} Labelled\n:id: REQ_L\n:pre_template: hmd\n```\n",
        ),
    ],
    ids=["rst", "myst"],
)
def test_a_label_before_a_need_is_the_section_its_pre_template_opens(
    make_app: Any, tmp_path: Path, page: str, text: str
) -> None:
    """A label written directly before a need whose pre template opens a section stands
    before that section, now in place on a MyST page too: it is the section's label, so a
    bare reference shows its title, and the build does not end (#2126)."""
    for name, content in [
        ("conf.py", CONF),
        (page, text),
        ("needs_templates/hrst.need", "Pre {{ id }}\n~~~~~~~~~\n"),
        ("needs_templates/hmd.need", "## Pre {{ id }}\n"),
    ]:
        path = tmp_path / "src" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    app = make_app("html", srcdir=tmp_path / "src", freshenv=True)
    app.build()
    assert_no_warnings(app)
    section = _titled(app.env.get_doctree("index"), "Pre REQ_L")
    assert "before" in section["ids"]
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    assert '<span class="std std-ref">Pre REQ_L</span>' in html
