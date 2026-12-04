"""A need card shows a reference its labels cannot resolve as it is written.

The need card parses its labels as inline reStructuredText (``LayoutHandler._parse``): the
labels of ``meta_links_all``, the field names of ``meta_all``, the lines of a layout and
the ``prefix`` of ``meta``, ``image`` and ``link``. A word ending in ``_`` there is a
hyperlink reference, ``[1]_`` a footnote reference, ``|sub|`` a substitution reference;
the card is drawn after the transforms that resolve these, and its parse document defines
no target, footnote, citation or substitution, so the HTML writer used to end the build
(sphinx-needs#2613). Each is now shown as written, and the rest of the labels' inline
markup is drawn as before.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs_testkit import build_warnings

INDEX = """\
Probe
=====

.. req:: One
   :id: REQ_001
   :status: open

.. req:: Two
   :id: REQ_002
   :blocks: REQ_001
"""

#: written in a label -> what the docutils inline parse makes of it, unresolved on a card
CONSTRUCTS: dict[str, str] = {
    "see_": "a named hyperlink reference",
    "`a b`_": "a phrase hyperlink reference",
    "a__": "an anonymous hyperlink reference (no refname)",
    "`x <y_>`_": "an embedded alias: a reference and a target, both to a name",
    "[1]_": "a footnote reference",
    "[#]_": "an auto-numbered footnote reference (no refname)",
    "[*]_": "an auto-symbol footnote reference (no refname)",
    "[CIT]_": "a citation reference",
    "|sub|": "a substitution reference",
    "|sub|_": "a reference wrapping a substitution reference",
}


def _html_text(text: str) -> str:
    """The text as Sphinx's HTML writer encodes it."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace('"', "&quot;")
        .replace(">", "&gt;")
    )


def _build(
    make_app: Any, tmp_path: Path, conf: str, index: str = INDEX, **files: str
) -> tuple[Any, str]:
    (tmp_path / "conf.py").write_text(
        'extensions = ["sphinx_needs"]\n' + conf, encoding="utf-8"
    )
    (tmp_path / "index.rst").write_text(index, encoding="utf-8")
    for name, content in files.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    app = make_app("html", srcdir=tmp_path, freshenv=True)
    app.build()
    html = Path(app.outdir, "index.html").read_text(encoding="utf-8")
    return app, html


def _layout(line: str) -> str:
    """A configuration drawing every need with one layout of the single ``line``."""
    return (
        "needs_links = {'blocks': {}}\n"
        "needs_layouts = {'probe': {'grid': 'simple', 'layout': {'head': ["
        + json.dumps(line)
        + "]}}}\n"
        "needs_default_layout = 'probe'\n"
    )


def _escaped(text: str) -> str:
    """``text`` with every markup character backslash-escaped: how a layout line passes
    it to a function's ``prefix`` untouched (the line is parsed itself, first)."""
    return "".join(f"\\{c}" if not (c.isalnum() or c.isspace()) else c for c in text)


# -- the issue's cases ---------------------------------------------------------------


def test_a_link_label_ending_in_an_underscore(make_app: Any, tmp_path: Path) -> None:
    """The issue's first project: ``see_`` as a link type's outgoing and incoming
    label. Before: ``AssertionError: References must have "refuri" or "refid"``."""
    app, html = _build(
        make_app,
        tmp_path,
        "needs_links = {'blocks': {'outgoing': 'see_', 'incoming': 'seen by_'}}\n",
    )
    assert build_warnings(app) == []
    assert "see_:" in html
    assert "seen by_:" in html


def test_a_field_named_with_a_trailing_underscore(
    make_app: Any, tmp_path: Path
) -> None:
    """The issue's second project: a field ``a_`` set by the escaped option ``:a\\_:``;
    ``meta_all`` labels it with its name, ``a_:``."""
    app, html = _build(
        make_app,
        tmp_path,
        "needs_links = {'blocks': {}}\n"
        "needs_fields = {'a_': {'nullable': True}}\n"
        "suppress_warnings = ['needs.option_name_underscore']\n",
        INDEX.replace("   :status: open\n", "   :status: open\n   :a\\_: value\n"),
    )
    assert build_warnings(app) == []
    assert "a_:" in html
    assert "value" in html


def test_a_link_type_named_with_a_trailing_underscore_through_myst(
    make_app: Any, tmp_path: Path
) -> None:
    """A link type ``a_`` set through MyST, which hands the option over as written: its
    labels default to its name, ``a_:`` and ``a_ incoming:``."""
    app, html = _build(
        make_app,
        tmp_path,
        'extensions.append("myst_parser")\n'
        'source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n'
        "needs_links = {'a_': {}}\n"
        "suppress_warnings = ['needs.option_name_underscore']\n",
        "Probe\n=====\n\n.. toctree::\n\n   myst\n\n.. req:: One\n   :id: REQ_001\n",
        **{"myst.md": "# MyST\n\n```{req} Two\n:id: REQ_002\n:a_: REQ_001\n```\n"},
    )
    assert build_warnings(app) == []
    assert "a_ incoming:" in html
    myst = Path(app.outdir, "myst.html").read_text(encoding="utf-8")
    assert "a_:" in myst


# -- every construct, in every caller ------------------------------------------------


@pytest.mark.parametrize("written", CONSTRUCTS)
def test_an_unresolved_reference_in_a_link_label_is_shown_as_written(
    make_app: Any, tmp_path: Path, written: str
) -> None:
    app, html = _build(
        make_app,
        tmp_path,
        "needs_links = {'blocks': {'outgoing': "
        + json.dumps(f"Lbl {written}")
        + ", 'incoming': "
        + json.dumps(f"Back {written}")
        + "}}\n",
    )
    assert build_warnings(app) == []
    assert _html_text(f"Lbl {written}:") in html
    assert _html_text(f"Back {written}:") in html


@pytest.mark.parametrize("written", CONSTRUCTS)
def test_an_unresolved_reference_in_a_layout_line_is_shown_as_written(
    make_app: Any, tmp_path: Path, written: str
) -> None:
    """A layout line's text drops every ``<`` and ``>``, as it always has (the split
    that finds its ``<<function>>`` calls), so the embedded alias shows without them."""
    written_shown = written.replace("<", "").replace(">", "")
    app, html = _build(make_app, tmp_path, _layout(f"Lbl {written} <<meta('status')>>"))
    assert build_warnings(app) == []
    assert _html_text(f"Lbl {written_shown}") in html
    assert '<span class="needs_data">open</span>' in html


@pytest.mark.parametrize(
    "function", ["meta('status', ", "image('icon:bell', ", "link('e.org', 'T', "]
)
@pytest.mark.parametrize("written", [w for w in CONSTRUCTS if "<" not in w])
def test_an_unresolved_reference_in_a_prefix_is_shown_as_written(
    make_app: Any, tmp_path: Path, function: str, written: str
) -> None:
    """The ``prefix`` of ``meta``, ``image`` and ``link``, which the function parses
    again. (``<`` and ``>`` cannot appear in a ``<<function>>`` string.)"""
    line = f'<<{function}prefix="Lbl {_escaped(written)} ")>>'
    app, html = _build(make_app, tmp_path, _layout(line))
    assert build_warnings(app) == []
    assert _html_text(f"Lbl {written} ") in html


def test_a_layout_line_naming_a_field_with_a_trailing_underscore(
    make_app: Any, tmp_path: Path
) -> None:
    """``<<meta("a_")>>``: the line's ``a_`` is shown as written, so the function call
    is read whole and draws the field, as ``<<meta("a\\_")>>`` always did."""
    app, html = _build(
        make_app,
        tmp_path,
        _layout('<<meta("a_")>>') + "needs_fields = {'a_': {'nullable': True}}\n"
        "suppress_warnings = ['needs.option_name_underscore']\n",
        INDEX.replace("   :status: open\n", "   :status: open\n   :a\\_: value\n"),
    )
    assert build_warnings(app) == []
    assert '<span class="needs_a_"><span class="needs_data">value</span>' in html


# -- what keeps working ---------------------------------------------------------------


def test_strong_in_a_label_is_still_strong(make_app: Any, tmp_path: Path) -> None:
    """Inline markup that needs no resolving is drawn as before, beside a reference
    shown as written."""
    app, html = _build(
        make_app,
        tmp_path,
        "needs_links = {'blocks': {'outgoing': '**strong** see_ :emphasis:`em`'}}\n",
    )
    assert build_warnings(app) == []
    assert "<strong>strong</strong> see_ <em>em</em>:" in html


def test_a_resolved_uri_reference_in_a_label_is_still_a_link(
    make_app: Any, tmp_path: Path
) -> None:
    """A reference with an embedded URI is resolved by the parse itself: still a link,
    beside one shown as written."""
    app, html = _build(
        make_app,
        tmp_path,
        "needs_links = {'blocks': {'outgoing': '`docs <https://example.org>`_ see_'}}\n",
    )
    assert build_warnings(app) == []
    assert (
        '<a class="reference external" href="https://example.org">docs</a> see_:'
        in html
    )
