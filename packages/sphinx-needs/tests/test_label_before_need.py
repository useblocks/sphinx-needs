"""A label written directly before a need is an anchor on the need's card (#2126).

docutils' ``PropagateTargets`` moves a label's id and name onto the element that follows
it. Before a need, that element is the need's own target, which points at the need's id,
so Sphinx's ``std`` domain read the label as an indirect target, looked the need's id up
in the document and ended the build: a ``KeyError`` on Sphinx 9, a ``TypeError`` on
Sphinx 7 and 8. Now the label is an anchor on the need's card under its own id, exactly
as a label before a note or a paragraph is an anchor on that element: a titled ``:ref:``
and a hyperlink reference link to it, and a bare ``:ref:`` gets Sphinx's own "title or
caption not found" warning, as it does for a note (``:need:`` is the titled reference to
a need).

The guards at the end are inputs that built before the fix; each must build and render
as it did.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.nodes import Need
from sphinx_needs_testkit import assert_no_warnings, build_warnings

_IMPORTED = {
    "current_version": "1.0",
    "versions": {
        "1.0": {
            "needs": {
                "REQ_HOST": {
                    "id": "REQ_HOST",
                    "type": "req",
                    "title": "Host need",
                    "content": "",
                }
            }
        }
    },
}

#: variant -> (reStructuredText body, MyST body, labels, ``needs_hidden_needs``);
#: every need the labels are written before has the id ``REQ_HOST``
_VARIANTS: dict[str, tuple[str, str, tuple[str, ...], str | None]] = {
    "plain": (
        """\
.. _hostlabel:

.. req:: Host need
   :id: REQ_HOST

   body
""",
        """\
(hostlabel)=
```{req} Host need
:id: REQ_HOST

body
```
""",
        ("hostlabel",),
        None,
    ),
    "two-labels": (
        """\
.. _hostlabel:
.. _second-label:

.. req:: Host need
   :id: REQ_HOST
""",
        """\
(hostlabel)=
(second-label)=
```{req} Host need
:id: REQ_HOST
```
""",
        ("hostlabel", "second-label"),
        None,
    ),
    "subsection": (
        """\
Sub
---

.. _hostlabel:

.. req:: Host need
   :id: REQ_HOST
""",
        """\
## Sub

(hostlabel)=
```{req} Host need
:id: REQ_HOST
```
""",
        ("hostlabel",),
        None,
    ),
    "collapse": (
        """\
.. _hostlabel:

.. req:: Host need
   :id: REQ_HOST
   :collapse: true

   body
""",
        """\
(hostlabel)=
```{req} Host need
:id: REQ_HOST
:collapse: true

body
```
""",
        ("hostlabel",),
        None,
    ),
    "nested": (
        """\
.. req:: Outer need
   :id: REQ_OUTER

   .. _hostlabel:

   .. req:: Host need
      :id: REQ_HOST
""",
        """\
````{req} Outer need
:id: REQ_OUTER

(hostlabel)=
```{req} Host need
:id: REQ_HOST
```
````
""",
        ("hostlabel",),
        None,
    ),
    "needimport": (
        """\
.. _hostlabel:

.. needimport:: needs.json
""",
        """\
(hostlabel)=
```{needimport} needs.json
```
""",
        ("hostlabel",),
        None,
    ),
    "list2need": (
        """\
.. _hostlabel:

.. list2need::
   :types: req

   * (REQ_HOST) Host need
""",
        """\
(hostlabel)=
```{list2need}
:types: req

* (REQ_HOST) Host need
```
""",
        ("hostlabel",),
        None,
    ),
    "hidden-collapsed": (
        """\
.. _hostlabel:

.. req:: Host need
   :id: REQ_HOST
   :hide:

   body
""",
        """\
(hostlabel)=
```{req} Host need
:id: REQ_HOST
:hide:

body
```
""",
        ("hostlabel",),
        "collapsed",
    ),
}


def _write(
    srcdir: Path,
    markup: str,
    body: str,
    *,
    refs: str,
    hidden_needs: str | None = None,
    conf_extra: str = "",
) -> None:
    """Write a one-page project: a title, ``body``, then a paragraph of ``refs``."""
    srcdir.mkdir(parents=True)
    extensions = (
        ["myst_parser", "sphinx_needs"] if markup == "myst" else ["sphinx_needs"]
    )
    conf = f"extensions = {extensions!r}\n"
    if hidden_needs is not None:
        conf += f"needs_hidden_needs = {hidden_needs!r}\n"
    conf += conf_extra
    srcdir.joinpath("conf.py").write_text(conf, encoding="utf-8")
    srcdir.joinpath("needs.json").write_text(json.dumps(_IMPORTED), encoding="utf-8")
    if markup == "myst":
        page = f"# T\n\n{body}\nRefs: {refs}\n"
        srcdir.joinpath("index.md").write_text(page, encoding="utf-8")
    else:
        page = f"T\n=\n\n{body}\nRefs: {refs}\n"
        srcdir.joinpath("index.rst").write_text(page, encoding="utf-8")


def _build(make_app: Callable[..., SphinxTestApp], srcdir: Path) -> SphinxTestApp:
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    return app


def _html(app: SphinxTestApp) -> str:
    return Path(app.outdir, "index.html").read_text(encoding="utf-8")


def _assert_anchor_on_card(html: str, label: str, need_id: str) -> None:
    """``id="<label>"`` is written once, as an anchor opening the element that holds the
    need's card: its container, just before the card's table, or the wrapper of a
    collapsed hidden need, just before (outside) the disclosure."""
    assert html.count(f'id="{label}"') == 1, html
    anchors = rf'(?:<span id="[^"]+"></span>)*<span id="{re.escape(label)}"></span>'
    anchors += r'(?:<span id="[^"]+"></span>)*'
    need = re.escape(need_id)
    drawn = (
        rf'<div class="need_container[^"]*" id="SNCB-[0-9a-f]+">\s*{anchors}'
        rf'<table [^>]*\bid="{need}">'
    )
    collapsed = rf'<div class="needs_hidden[^"]*" id="{need}">\s*{anchors}<details '
    assert re.search(drawn, html) or re.search(collapsed, html), html


@pytest.mark.parametrize("variant", list(_VARIANTS))
@pytest.mark.parametrize("markup", ["rst", "myst"])
def test_label_before_need(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, markup: str, variant: str
) -> None:
    """A label before a need builds, is an anchor on the need's card, and a titled
    reference and a hyperlink reference to it link to that anchor."""
    rst, myst, labels, hidden_needs = _VARIANTS[variant]
    if markup == "myst":
        refs = " ".join(
            f"{{ref}}`titled {i} <{label}>` [link {i}](#{label})"
            for i, label in enumerate(labels)
        )
    else:
        refs = " ".join(
            f":ref:`titled {i} <{label}>` {label}_" for i, label in enumerate(labels)
        )
    _write(
        tmp_path / "src",
        markup,
        myst if markup == "myst" else rst,
        refs=refs,
        hidden_needs=hidden_needs,
    )
    app = _build(make_app, tmp_path / "src")
    assert_no_warnings(app)
    html = _html(app)
    for label in labels:
        _assert_anchor_on_card(html, label, "REQ_HOST")
        assert html.count(f'href="#{label}"') == 2, html


@pytest.mark.parametrize("markup", ["rst", "myst"])
def test_label_before_need_bare_ref(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path, markup: str
) -> None:
    """A bare ``:ref:`` to a label before a need gets Sphinx's own warning, as it does
    for a label before a note: the label has no title to show (``:need:`` has)."""
    rst, myst, _, _ = _VARIANTS["plain"]
    refs = "{ref}`hostlabel`" if markup == "myst" else ":ref:`hostlabel`"
    _write(tmp_path / "src", markup, myst if markup == "myst" else rst, refs=refs)
    app = _build(make_app, tmp_path / "src")
    warnings = build_warnings(app)
    assert len(warnings) == 1, warnings
    assert (
        "WARNING: Failed to create a cross reference. "
        "A title or caption not found: 'hostlabel'"
    ) in warnings[0]
    assert warnings[0].startswith(
        f"<srcdir>/index.{'md' if markup == 'myst' else 'rst'}:"
    )


# A label whose id is the need's own: with an id pattern admitting docutils-shaped ids,
# docutils' normalised id of the label can equal the need's id.

_ID_REGEX = 'needs_id_regex = r"^[a-z0-9-]+$"\n'


def test_label_with_the_need_id(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A label whose id is the need's id built before: it is left as it was, and every
    reference to it links to the need's own anchor."""
    body = """\
.. _req-host:

.. req:: Host need
   :id: req-host
"""
    _write(
        tmp_path / "src",
        "rst",
        body,
        refs=":ref:`titled <req-host>` req-host_ :need:`req-host`",
        conf_extra=_ID_REGEX,
    )
    app = _build(make_app, tmp_path / "src")
    assert_no_warnings(app)
    html = _html(app)
    # the three references, and the card's link to its own id
    assert html.count('href="#req-host"') == 4, html
    assert html.count('id="req-host"') == 1, html
    assert re.search(r'<table [^>]*\bid="req-host">', html), html
    # and the doctree as read is docutils' own: the need's target keeps the label
    (need,) = app.env.get_doctree("index").findall(Need)
    target = need.parent[need.parent.index(need) - 1]
    assert (need["ids"], need["names"]) == (["req-host"], [])
    assert target["names"] == ["req-host"]


def test_stacked_label_with_the_need_id(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A label whose id is the need's id, stacked with another label (in either order):
    the build goes through, the first links to the need's own anchor and the other to
    its own anchor on the card."""
    body = """\
.. _req-host:
.. _other-label:

.. req:: Host need
   :id: req-host

.. _other-first:
.. _req-two:

.. req:: Two
   :id: req-two
"""
    refs = (
        ":ref:`a <req-host>` req-host_ :ref:`b <other-label>` other-label_ "
        ":ref:`c <other-first>` other-first_ :ref:`d <req-two>` req-two_"
    )
    _write(tmp_path / "src", "rst", body, refs=refs, conf_extra=_ID_REGEX)
    app = _build(make_app, tmp_path / "src")
    assert_no_warnings(app)
    html = _html(app)
    for need_id, label in (("req-host", "other-label"), ("req-two", "other-first")):
        # the two references, and the card's link to its own id
        assert html.count(f'href="#{need_id}"') == 3, html
        assert re.search(rf'<table [^>]*\bid="{need_id}">', html), html
        _assert_anchor_on_card(html, label, need_id)
        assert html.count(f'href="#{label}"') == 2, html


# Guards: inputs that built before the fix, and must render as they did.


def test_anonymous_target_before_need_links_to_need(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """An anonymous target before a need is no label: its reference links to the need's
    own id, and no anchor of the target's is written."""
    body = """\
.. __:

.. req:: Anonymous
   :id: REQ_ANON
"""
    _write(tmp_path / "src", "rst", body, refs="`to the need`__")
    app = _build(make_app, tmp_path / "src")
    assert_no_warnings(app)
    html = _html(app)
    assert 'href="#REQ_ANON"' in html
    assert '<span id="id1"></span>' not in html


def test_label_before_unread_hidden_need(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """With ``needs_hidden_needs`` unset a hidden need is not drawn: a label before it
    builds, and no anchor is written for it (as before)."""
    body = """\
.. _hostlabel:

.. req:: Hidden
   :id: REQ_HOST
   :hide:
"""
    _write(tmp_path / "src", "rst", body, refs=":ref:`titled <hostlabel>`")
    app = _build(make_app, tmp_path / "src")
    assert_no_warnings(app)
    html = _html(app)
    assert 'id="hostlabel"' not in html
    assert 'id="REQ_HOST"' not in html


def test_label_before_need_with_pre_template(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A need with a ``pre_template`` starts with the template's text: the label is an
    anchor on that text, as before."""
    srcdir = tmp_path / "src"
    body = """\
.. _hostlabel:

.. req:: Templated
   :id: REQ_HOST
   :pre_template: pre
"""
    _write(srcdir, "rst", body, refs=":ref:`titled <hostlabel>` hostlabel_")
    srcdir.joinpath("needs_templates").mkdir()
    srcdir.joinpath("needs_templates", "pre.need").write_text(
        "Before the need.\n", encoding="utf-8"
    )
    app = _build(make_app, srcdir)
    assert_no_warnings(app)
    html = _html(app)
    assert '<p id="hostlabel">Before the need.</p>' in html
    assert html.count('href="#hostlabel"') == 2


def test_label_before_needtable(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """A label before a needtable is an anchor on what the table writes, as before."""
    body = """\
.. req:: A need
   :id: REQ_HOST

.. _hostlabel:

.. needtable::
"""
    _write(tmp_path / "src", "rst", body, refs=":ref:`titled <hostlabel>` hostlabel_")
    app = _build(make_app, tmp_path / "src")
    assert_no_warnings(app)
    html = _html(app)
    assert html.count('id="hostlabel"') == 1
    assert html.count('href="#hostlabel"') == 2
