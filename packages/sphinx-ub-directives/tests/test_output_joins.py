"""How output joins a reStructuredText page (contract §7.8): as if it had been written there.

A page with a use is built beside the page with its output written out, and the two must
have one doctree and one list of problems. The constructs are those whose directive, or
docutils itself, looks at the PARENT the text is parsed into, or at whether titles may stand
there; and the places where output and the page are, on purpose, not one text.
"""

from __future__ import annotations

import contextlib
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import docutils
import pytest
from docutils import nodes
from docutils.parsers.rst import Directive, directives
from docutils.parsers.rst.states import RSTState
from sphinx.testing.util import SphinxTestApp

from sphinx_needs_testkit import build_warnings
from sphinx_ub_directives import _templates

from .corpus import CONF_PY

MakeApp = Callable[..., SphinxTestApp]

#: Whether docutils looks at the node before it allows titles in a nested parse.
TITLES_ASK = docutils.__version_info__ >= (0, 22)

TOML = "[needs]\nvariant_data = { on = true }\n\n[parse]\nub_template_enabled = true\n"


def _files(root: Path, page: str) -> None:
    root.mkdir()
    for name, text in {
        "conf.py": CONF_PY,
        "ubproject.toml": TOML,
        "index.rst": f"Case\n====\n\n{page}",
    }.items():
        (root / name).write_text(text, encoding="utf-8", newline="")


def _build(
    make_app: MakeApp, root: Path, page: str, builder: str = "html"
) -> SphinxTestApp:
    _files(root, page)
    app = make_app(builder, srcdir=root, freshenv=True)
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


# --- a use where titles may stand ------------------------------------------------------

IN_ONLY = ".. only:: html\n\n   Inner\n   -----\n\n"
OUTER = "Outer\n-----\n\nz\n"
LAYOUTS = {
    "only-last": f"{IN_ONLY}   a\n\n   OUT\n",
    "only-then-text": f"{IN_ONLY}   OUT\n\nText.\n",
    "only-then-a-section": f"{IN_ONLY}   OUT\n\n{OUTER}",
    "only-with-text-after": f"{IN_ONLY}   OUT\n\n   more\n\nzz\n",
    "only-with-two-sections": f"{IN_ONLY}   OUT\n\n   Inner2\n   ------\n\n   t\n",
    "only-without-a-section": f".. only:: html\n\n   OUT\n\nText.\n\n{OUTER}",
    "only-in-an-only": f"{IN_ONLY}   .. only:: html\n\n      Deep\n      ~~~~\n\n"
    f"      OUT\n\n   x\n\n{OUTER}",
    "section": f"Inner\n-----\n\nOUT\n\n{OUTER}",
}
#: What the use may stand in, there.
AROUND = {
    "itself": "OUT\n",
    "if": ".. if:: True\n\n   OUT\n",
    "need": ".. req:: T\n   :id: REQ_AROUND\n\n   OUT\n",
    "if-with-a-section": ".. if:: True\n\n   Under\n   ~~~~~\n\n   OUT\n",
}


def _layouts() -> list[Any]:
    rows = [
        pytest.param(_put(page, inner), id=f"{name}-{around}")
        for name, page in LAYOUTS.items()
        for around, inner in AROUND.items()
        # its heading would skip a level, or repeat the inner one's style
        if around != "if-with-a-section" or name in ("only-then-a-section", "section")
    ]
    need = ".. req:: T\n   :id: REQ_AROUND\n\n   Inner\n   -----\n\n   OUT\n\n"
    return [*rows, pytest.param(need + OUTER, id="section-in-a-need")]


def _put(page: str, text: str) -> str:
    """``page`` with ``text`` at its ``OUT``."""
    found = re.search(r"^( *)OUT$", page, re.MULTILINE)
    assert found
    return page.replace(found[0], _indented(text, found[1]).rstrip("\n"))


@pytest.mark.parametrize("host", _layouts())
def test_a_use_where_titles_may_stand_leaves_the_page_whole(
    make_app: MakeApp, tmp_path: Path, host: str
) -> None:
    """docutils 0.22 gives the node a titled nested parse ends in to every machine above.
    Under ``only`` that node hangs from nothing yet: the page's own text went into it and was
    gone, or became a loop. So the build is a process of its own, with a time limit."""
    use, written = _pages(host, "One.\n\n- two\n")
    twin = _build(make_app, tmp_path / "written", written, "pseudoxml")
    expected = Path(twin.outdir, "index.pseudoxml").read_text(encoding="utf-8")
    root = tmp_path / "use"
    _files(root, use)
    command = [sys.executable, "-m", "sphinx", "-q", "-b", "pseudoxml", str(root)]
    done = subprocess.run(
        [*command, str(tmp_path / "out")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr.count("index.rst:") == len(_problems(twin)), done.stderr
    page = (tmp_path / "out" / "index.pseudoxml").read_text(encoding="utf-8")
    assert _shape(page) == _shape(expected)


def _shape(doctree: str) -> list[str]:
    """The lines of a doctree below the document's own, without the ids made at random."""
    return re.sub(r"SNCB-\w+", "SNCB", doctree).rstrip().splitlines()[1:]


STANDING_OUTPUT = {
    "text": "One.\n\n- two\n",
    "transition": "One.\n\n----------\n\nTwo.\n",
    "nested": '.. note::\n\n   .. csv-table:: T\n\n      "a"\n',
    "need": ".. req:: T\n   :id: REQ_STATE\n\n   Text.\n",
    "raises": ".. raises::\n\n   Text.\n",
}


class Stop(Exception):
    """Raised by the test's directive, and by the test before a page could loop."""


class Raises(Directive):
    """Parses as ``only`` does, but into the page's node, and fails."""

    has_content = True

    def run(self) -> list[nodes.Node]:
        machine: Any = self.state_machine
        self.state.nested_parse(self.content, 0, machine.node, match_titles=True)
        raise Stop


@pytest.mark.parametrize("output", STANDING_OUTPUT.values(), ids=STANDING_OUTPUT)
@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_parse_of_output_leaves_the_parsers_as_they_were(
    make_app: MakeApp,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    layout: str,
    output: str,
) -> None:
    """All that docutils' parsers of a page share or hold, on 0.21 and on 0.22: the node of
    each, the known title styles, the level, and what a nested one corrects it by."""
    parse = _templates._parse_here
    changed = []

    def checked(directive: Directive, *args: Any) -> list[nodes.Node]:
        # a machine kept from an earlier parse has the parent it had there
        RSTState.nested_sm_cache.clear()
        before = _parsers(directive)
        try:
            return parse(directive, *args)
        finally:
            changed.append(_parsers(directive) != before)
            if changed[-1]:
                raise Stop  # the page could loop

    monkeypatch.setattr(_templates, "_parse_here", checked)
    monkeypatch.setitem(directives._directives, "raises", Raises)  # type: ignore[attr-defined]
    use, _ = _pages(LAYOUTS[layout], output)
    stopped = (
        pytest.raises(Exception) if "raises" in output else contextlib.nullcontext()
    )
    with stopped:
        _build(make_app, tmp_path / "use", use)
    assert changed == [False]


def _parsers(directive: Directive) -> list[Any]:
    memo: Any = directive.state.memo
    found: list[Any] = [
        list(memo.title_styles),
        memo.section_level,
        memo.section_bubble_up_kludge,
        id(directive.state.parent),
        directive.state.document.reporter.get_source_and_line,
    ]
    machine: Any = directive.state_machine
    while machine is not None:
        offset = getattr(machine, "section_level_offset", 0)
        found.append(
            (id(machine.node), machine.match_titles, offset, machine.line_offset)
        )
        machine = getattr(machine, "parent_state_machine", None)
    return found
