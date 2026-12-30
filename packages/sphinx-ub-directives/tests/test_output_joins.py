"""How output joins a reStructuredText page (contract §7.8): as if it had been written there.

A page with a use is built beside the page with its output written out, and the two must
have one doctree and one list of problems. The constructs are those whose directive, or
docutils itself, looks at the PARENT the text is parsed into, or at whether titles may stand
there; and the places where output and the page are, on purpose, not one text.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import docutils
import pytest
from docutils import nodes
from sphinx.testing.util import SphinxTestApp

from sphinx_needs_testkit import build_warnings

from .corpus import CONF_PY

MakeApp = Callable[..., SphinxTestApp]

#: Whether docutils looks at the node before it allows titles in a nested parse.
TITLES_ASK = docutils.__version_info__ >= (0, 22)

TOML = "[needs]\n\n[parse]\nub_template_enabled = true\n"


def _build(make_app: MakeApp, root: Path, page: str) -> SphinxTestApp:
    root.mkdir()
    for name, text in {
        "conf.py": CONF_PY,
        "ubproject.toml": TOML,
        "index.rst": f"Case\n====\n\n{page}",
    }.items():
        (root / name).write_text(text, encoding="utf-8", newline="")
    app = make_app("html", srcdir=root, freshenv=True)
    app.build()
    return app


def _indented(text: str, by: str) -> str:
    return "".join(
        f"{by}{line}" if line.strip() else line for line in text.splitlines(True)
    )


def _pages(page: str, output: str) -> tuple[str, str]:
    """``page`` with a use at ``OUT``, and with ``output`` written there."""
    found = re.search(r"^( *)OUT$", page, re.MULTILINE)
    assert found
    use = f".. ub-template::\n\n{_indented(output, '   ')}"
    return tuple(  # type: ignore[return-value]
        page.replace(found[0], _indented(text, found[1]).rstrip("\n"))
        for text in (use, output)
    )


def _problems(app: SphinxTestApp) -> list[str]:
    """The problems without their places (a use reports all at its own line, §1.2)."""
    return [
        re.sub(r"^\S+?:\d+: ", "", record)
        for record in build_warnings(app)
        # the second application of a test finds the first one's registrations
        if "[app.add_" not in record
    ]


def _doctree(app: SphinxTestApp) -> str:
    return app.env.get_doctree("index").pformat().replace(str(app.srcdir), "<srcdir>")


GRID = ".. grid:: 2\n\n   OUT\n"
SAME = {
    "transition": ("Before.\n\nOUT\n\nAfter.\n", "One.\n\n----------\n\nTwo.\n"),
    "transition-in-a-section": (
        "Section\n-------\n\nBefore.\n\nOUT\n\nAfter.\n",
        "One.\n\n**********\n\nTwo.\n",
    ),
    "topic": ("OUT\n\nAfter.\n", ".. topic:: Title\n\n   Body.\n"),
    "sidebar": ("OUT\n\nAfter.\n", ".. sidebar:: Title\n\n   Body.\n"),
    "contents": (
        "OUT\n\nSection\n-------\n\nText.\n",
        ".. contents:: Here\n   :local:\n",
    ),
    "topic-in-a-sidebar": (
        ".. sidebar:: Side\n\n   OUT\n",
        ".. topic:: Title\n\n   Body.\n",
    ),
    "grid-item": (GRID, ".. grid-item::\n\n   One.\n\n.. grid-item::\n\n   Two.\n"),
    "grid-item-card": (GRID, ".. grid-item-card:: One\n\n   Text.\n"),
    "tab-item": (
        ".. tab-set::\n\n   .. tab-item:: Own\n\n      Text.\n\n   OUT\n",
        ".. tab-item:: One\n\n   Text.\n",
    ),
    "need": (
        ".. req:: Outer\n   :id: REQ_OUT\n\n   OUT\n",
        ".. spec:: Inner\n   :id: SPEC_IN\n\n   Text.\n",
    ),
    "target-before-the-pages-text": (
        "OUT\n\nAfter.\n\nSee x_.\n",
        "One.\n\n.. _x:\n",
    ),
    "class-before-the-pages-text": ("OUT\n\nAfter.\n", "One.\n\n.. class:: big\n"),
    "footnotes": (
        "See [1]_ and [#n]_.\n\nOUT\n",
        "One.\n\n.. [1] First.\n.. [#n] Second.\n",
    ),
    "substitution": ("Use |s|.\n\nOUT\n\nAnd |s|.\n", ".. |s| replace:: *text*\n"),
}
REFUSED = {
    "transition-in-a-note": (
        ".. note::\n\n   OUT\n",
        "One.\n\n----------\n\nTwo.\n",
    ),
    "sidebar-in-a-sidebar": (
        ".. sidebar:: Side\n\n   OUT\n",
        ".. sidebar:: Title\n\n   Body.\n",
    ),
    "topic-in-a-note": (".. note::\n\n   OUT\n", ".. topic:: Title\n\n   Body.\n"),
    "grid-item-in-a-note": (".. note::\n\n   OUT\n", ".. grid-item::\n\n   Text.\n"),
}


@pytest.mark.parametrize(
    ("host", "output"), [pytest.param(*row, id=name) for name, row in SAME.items()]
)
def test_output_is_what_the_page_would_hold(
    make_app: MakeApp, tmp_path: Path, host: str, output: str
) -> None:
    use, written = _pages(host, output)
    one = _build(make_app, tmp_path / "use", use)
    two = _build(make_app, tmp_path / "written", written)
    assert _problems(two) == []
    assert _problems(one) == []
    assert _doctree(one) == _doctree(two)


@pytest.mark.parametrize(
    ("host", "output"), [pytest.param(*row, id=name) for name, row in REFUSED.items()]
)
def test_output_is_refused_where_the_page_would_be(
    make_app: MakeApp, tmp_path: Path, host: str, output: str
) -> None:
    """What a directive says of the parent it stands in, it says in output too."""
    use, written = _pages(host, output)
    one = _build(make_app, tmp_path / "use", use)
    two = _build(make_app, tmp_path / "written", written)
    assert _problems(two) != []
    assert _problems(one) == _problems(two)


@pytest.mark.parametrize(
    ("output", "own"),
    [
        ("- one\n", "- two\n"),
        ("1. one\n", "#. two\n"),
        ("one\n   Text.\n", "two\n   Text.\n"),
        (":one: Text.\n", ":two: Text.\n"),
    ],
    ids=["bullet", "enumerated", "definition", "field"],
)
def test_a_list_of_the_output_ends_with_the_output(
    make_app: MakeApp, tmp_path: Path, output: str, own: str
) -> None:
    """The page's own list after a use is another list, as on a Markdown page and in ubCode."""
    use, _ = _pages(f"Before.\n\nOUT\n\n{own}", output)
    app = _build(make_app, tmp_path / "use", use)
    assert _problems(app) == []
    lists = re.findall(r"^ {8}<(\w+_list)", _doctree(app), re.MULTILINE)
    assert len(lists) == 2, _doctree(app)
    assert len(set(lists)) == 1


def test_output_that_ends_in_a_double_colon_takes_nothing_of_the_page(
    make_app: MakeApp, tmp_path: Path
) -> None:
    use, _ = _pages("OUT\n\n> quoted\n> more\n", "Code::\n")
    app = _build(make_app, tmp_path / "use", use)
    assert "literal_block" not in _doctree(app)
    assert "> quoted" in app.env.get_doctree("index").astext()
    assert [p for p in _problems(app) if "Literal block expected; none found" in p]


def test_a_transition_of_the_output_inside_only(
    make_app: MakeApp, tmp_path: Path
) -> None:
    """``only`` takes titles, but is no section: docutils from 0.22 on parses into such a
    node without them, and a transition is then no more allowed than in a note."""
    use, _ = _pages(".. only:: html\n\n   OUT\n", "One.\n\n----------\n\nTwo.\n")
    app = _build(make_app, tmp_path / "use", use)
    refused = [p for p in _problems(app) if "Unexpected section title or" in p]
    kept = "<transition" in _doctree(app)
    assert (bool(refused), kept) == ((True, False) if TITLES_ASK else (False, True))
    text = app.env.get_doctree("index").astext()
    assert "One." in text
    assert "Two." in text


@pytest.mark.parametrize("before", ["", "Text.\n\n", "- item\n\n"])
def test_a_role_in_output_reports_at_the_use(
    make_app: MakeApp, tmp_path: Path, before: str
) -> None:
    page = f"{before}OUT\n"
    use, _ = _pages(page, "One.\n\nTwo with :nosuch:`role`.\n")
    app = _build(make_app, tmp_path / "use", use)
    line = 4 + before.count("\n")
    found = [w for w in build_warnings(app) if "nosuch" in w]
    assert found
    assert all(f"index.rst:{line}: " in w for w in found), found


def test_the_debug_text_follows_the_output(make_app: MakeApp, tmp_path: Path) -> None:
    page = ".. ub-template::\n   :debug:\n\n   - {{ 1 + 1 }}\n\n- two\n"
    app = _build(make_app, tmp_path / "use", page)
    assert _problems(app) == []
    section = app.env.get_doctree("index")[0]
    assert isinstance(section, nodes.section)
    assert [type(child) for child in section.children[1:]] == [
        nodes.bullet_list,
        nodes.literal_block,
        nodes.bullet_list,
    ]
    assert section[2].astext() == "- 2"
