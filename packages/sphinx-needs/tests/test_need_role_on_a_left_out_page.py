"""A need role naming a need on a page the builder leaves out: ``:need:``,
``:need_outgoing:`` and ``:need_incoming:`` (#2672).

The ``latex`` and ``texinfo`` builders write only the pages they include (a start
document, what its toctree reaches, and its appendices), so an ``:orphan:`` page is not
written, and asking them for its URI raises :class:`sphinx.errors.NoUri`. A ``:need:``
naming a need on such a page was drawn as a link to the anchor ``Unknown need``, which no
page has, with the target as written for its text; ``:need_outgoing:`` and
``:need_incoming:`` dropped such an entry from their list without a word. Each is now the
text the ``html`` builder links, with no link, as Sphinx writes a cross-reference whose
target the builder leaves out.

The controls: a need on a written page is still linked, a role that does not resolve is
still drawn and reported as before (#2650), and the ``html`` builder, which writes the
orphan page, links every one of them as before.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sphinx.application import Sphinx

from sphinx_needs_testkit import build_warnings

CONF = """\
extensions = ["sphinx_needs"]
latex_documents = [("index", "project.tex", "T", "A", "manual")]
texinfo_documents = [("index", "project", "T", "A", "project", "D", "M")]
"""

#: the start document: the only page the latex and texinfo documents include
INDEX = """\
Roles
=====

.. req:: All one
   :id: ALL_1
   :links: AWAY_1, HERE_2, AWAY_1.p1

.. req:: Here two
   :id: HERE_2

Need: :need:`AWAY_1`

Text: :need:`its text <AWAY_1>`

Part: :need:`AWAY_1.p1`

Linked: :need:`HERE_2`

Dead: :need:`NOPE`

Out: :need_outgoing:`ALL_1`

In: :need_incoming:`HERE_2`

Only: :need_incoming:`AWAY_2`
"""

#: the page no toctree reaches: html writes it, latex and texinfo leave it out
OTHER = """\
:orphan:

Other
=====

.. req:: Away one
   :id: AWAY_1
   :links: HERE_2, AWAY_2

   With :np:`(p1) the part`.

.. req:: Away two
   :id: AWAY_2
   :links: HERE_2
"""

#: the line of the ``Dead:`` paragraph of :data:`INDEX`
DEAD_LINE = INDEX.splitlines().index("Dead: :need:`NOPE`") + 1

LABELS = ("Need", "Text", "Part", "Linked", "Dead", "Out", "In", "Only")

#: what each paragraph is drawn as, by builder. A need on the left-out page is its text
#: with no link: for ``:need:`` the text html links (``needs_role_need_template``, or
#: the role's own text), for a list entry its id; the list keeps every entry and the
#: separators between them.
DRAWN = {
    "latex": {
        "Need": r"\sphinxstyleemphasis{Away one (AWAY\_1)}",
        "Text": r"\sphinxstyleemphasis{its text (AWAY\_1)}",
        "Part": r"\sphinxstyleemphasis{the part (AWAY\_1.p1)}",
        # a need on the written page: a \hyperref to its own anchor, as before
        "Linked": r"{\hyperref[\detokenize{index:HERE_2}]{\sphinxcrossref"
        r"{\sphinxstyleemphasis{Here two (HERE\_2)}}}}",
        # a role that does not resolve: the dead-link class, as before (#2650)
        "Dead": r"\DUrole{needs_dead_link}{\sphinxstyleemphasis{NOPE}}",
        "Out": r"AWAY\_1, AWAY\_1.p1, "
        r"{\hyperref[\detokenize{index:HERE_2}]{\sphinxcrossref{HERE\_2}}}",
        "In": r"{\hyperref[\detokenize{index:ALL_1}]{\sphinxcrossref{ALL\_1}}}, "
        r"AWAY\_1, AWAY\_2",
        "Only": r"AWAY\_1",
    },
    "texinfo": {
        "Need": "`Away one (AWAY_1)'",
        "Text": "`its text (AWAY_1)'",
        "Part": "`the part (AWAY_1.p1)'",
        "Linked": "@ref{2,,Here two (HERE_2)}",
        "Dead": "`NOPE'",
        "Out": "AWAY_1, AWAY_1.p1, @ref{2,,HERE_2}",
        "In": "@ref{1,,ALL_1}, AWAY_1, AWAY_2",
        "Only": "AWAY_1",
    },
    # html writes the orphan page, and links every need on it, as before
    "html": {
        "Need": '<a class="reference internal" href="other.html#AWAY_1" title="AWAY_1">'
        '<em class="xref need">Away one (AWAY_1)</em></a>',
        "Text": '<a class="reference internal" href="other.html#AWAY_1" title="AWAY_1">'
        '<em class="xref need">its text (AWAY_1)</em></a>',
        "Part": '<a class="reference internal" href="other.html#AWAY_1.p1" '
        'title="AWAY_1.p1"><em class="xref need">the part (AWAY_1.p1)</em></a>',
        "Linked": '<a class="reference internal" href="#HERE_2" title="HERE_2">'
        '<em class="xref need">Here two (HERE_2)</em></a>',
        "Dead": '<span class="needs_dead_link"><em class="xref need">NOPE</em></span>',
        "Out": '<span><a class="reference internal" href="other.html#AWAY_1" '
        'title="ALL_1">AWAY_1</a>, <a class="reference internal" '
        'href="other.html#AWAY_1.p1" title="ALL_1">AWAY_1.p1</a>, '
        '<a class="reference internal" href="#HERE_2" title="ALL_1">HERE_2</a></span>',
        "In": '<span><a class="reference internal" href="#ALL_1" title="HERE_2">ALL_1'
        '</a>, <a class="reference internal" href="other.html#AWAY_1" title="HERE_2">'
        'AWAY_1</a>, <a class="reference internal" href="other.html#AWAY_2" '
        'title="HERE_2">AWAY_2</a></span>',
        "Only": '<span><a class="reference internal" href="other.html#AWAY_1" '
        'title="AWAY_2">AWAY_1</a></span>',
    },
}


def _drawn(app: Sphinx) -> dict[str, str]:
    """Each labelled paragraph of the start document, as the builder wrote it."""
    if app.builder.name == "html":
        html = Path(app.outdir, "index.html").read_text(encoding="utf8")
        found = re.findall(r"<p>(\w+): (.*?)</p>", html, re.S)
    else:
        suffix = ".tex" if app.builder.name == "latex" else ".texi"
        written = Path(app.outdir, f"project{suffix}").read_text(encoding="utf8")
        found = [
            (label, line[len(label) + 2 :])
            for line in written.splitlines()
            for label in LABELS
            if line.startswith(f"{label}: ")
        ]
    return {label: text for label, text in found if label in LABELS}


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            {
                "buildername": builder,
                "files": [
                    (Path("conf.py"), CONF),
                    (Path("index.rst"), INDEX),
                    (Path("other.rst"), OTHER),
                ],
            },
            id=builder,
        )
        for builder in DRAWN
    ],
    indirect=True,
)
def test_need_roles_naming_a_need_on_a_left_out_page(test_app: Sphinx):
    """Every paragraph, compared whole, per builder. The one warning is the role that
    does not resolve: a need the builder leaves out is not reported, as it exists."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        f"<srcdir>/index.rst:{DEAD_LINE}: WARNING: linked need NOPE not found "
        "[needs.link_ref]"
    ]
    assert _drawn(app) == DRAWN[app.builder.name]


#: a need's own link lines, in its layout, are the same roles: ``links outgoing:``,
#: ``links incoming:``, and one line per further link type
META_CONF = """\
extensions = ["sphinx_needs"]
latex_documents = [("index", "project.tex", "T", "A", "manual")]
texinfo_documents = [("index", "project", "T", "A", "project", "D", "M")]
needs_links = {"verifies": {"incoming": "verified by", "outgoing": "verifies"}}
"""

META_INDEX = """\
Index
=====

.. req:: Here one
   :id: HERE_1
   :links: AWAY_1, AWAY_2, HERE_2
   :verifies: AWAY_2

.. req:: Here two
   :id: HERE_2
"""

META_OTHER = """\
:orphan:

Other
=====

.. req:: Away one
   :id: AWAY_1
   :links: HERE_1

.. req:: Away two
   :id: AWAY_2
"""

META_LINE = re.compile(r"(links outgoing|links incoming|verifies): (.*)")

#: the link lines of ``HERE_1``, by builder and by how a link is shown
#: (``needs_show_link_title``, ``needs_show_link_id``)
META_DRAWN = {
    ("latex", "id"): {
        "links outgoing": r"\DUrole{links}{AWAY\_1, AWAY\_2, "
        r"{\hyperref[\detokenize{index:HERE_2}]{\sphinxcrossref{HERE\_2}}}}",
        "links incoming": r"\DUrole{links}{AWAY\_1}",
        "verifies": r"\DUrole{verifies}{AWAY\_2}",
    },
    ("latex", "title-and-id"): {
        "links outgoing": r"\DUrole{links}{Away one (AWAY\_1), Away two (AWAY\_2), "
        r"{\hyperref[\detokenize{index:HERE_2}]{\sphinxcrossref{Here two (HERE\_2)}}}}",
        "links incoming": r"\DUrole{links}{Away one (AWAY\_1)}",
        "verifies": r"\DUrole{verifies}{Away two (AWAY\_2)}",
    },
    ("texinfo", "id"): {
        "links outgoing": "AWAY_1, AWAY_2, @ref{2,,HERE_2}@w{ }",
        "links incoming": "AWAY_1@w{ }",
        "verifies": "AWAY_2@w{ }",
    },
    ("texinfo", "title-and-id"): {
        "links outgoing": "Away one (AWAY_1), Away two (AWAY_2), "
        "@ref{2,,Here two (HERE_2)}@w{ }",
        "links incoming": "Away one (AWAY_1)@w{ }",
        "verifies": "Away two (AWAY_2)@w{ }",
    },
}

SHOW_LINK = {
    "id": "",
    "title-and-id": "needs_show_link_title = True\nneeds_show_link_id = True\n",
}


@pytest.mark.parametrize(
    "test_app",
    [
        pytest.param(
            {
                "buildername": builder,
                "files": [
                    (Path("conf.py"), META_CONF + SHOW_LINK[shown]),
                    (Path("index.rst"), META_INDEX),
                    (Path("other.rst"), META_OTHER),
                ],
            },
            id=f"{builder}-{shown}",
        )
        for builder, shown in META_DRAWN
    ],
    indirect=True,
)
def test_link_lines_of_a_need_list_a_need_on_a_left_out_page(test_app: Sphinx):
    """A need's own link lines in latex and texinfo list a linked need on the left-out
    page as the text the html builder links, with every separator; they read ``None``,
    or only separators, before (#2672)."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    suffix = ".tex" if app.builder.name == "latex" else ".texi"
    written = Path(app.outdir, f"project{suffix}").read_text(encoding="utf8")
    # the first need's lines: ``HERE_1`` is written before ``HERE_2``
    drawn: dict[str, str] = {}
    for line in written.splitlines():
        if match := META_LINE.search(line):
            drawn.setdefault(match[1], match[2])
    shown = "title-and-id" if app.config.needs_show_link_title else "id"
    assert drawn == META_DRAWN[app.builder.name, shown]
