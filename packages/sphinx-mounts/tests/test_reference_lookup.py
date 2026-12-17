"""A relative reference from a mounted page is resolved lexically (sphinx-needs#2716).

sphinx-mounts records a mounted page's path lexically: anchored, ``..`` collapsed by
string, symlinks kept (``design/mapping-contract.md`` §3). From Sphinx 8.2,
``BuildEnvironment.relfn2path`` ``resolve()``s the join of a reference to that path, so a
``..`` below a directory link meant the link TARGET's parent; Sphinx 7.4 to 8.1
``normpath`` it, so it meant the link's own parent. sphinx-mounts now answers
``relfn2path`` itself for a mounted page and a reference of the contract's closed table
(§3.1), lexically on every version, and leaves everything else to Sphinx.

Every test here builds the shape the issue names as its second: a page walked through a
followed directory link (``bundle/linked -> ../sibling``), so it is recorded at
``bundle/linked/page.*``, with a file of one name in ``bundle/`` (what the lexical reading
names, the link's own parent) and another at the case root (what resolving names, the
target's parent). On Sphinx 7.4 to 8.1 the two readings agree with what Sphinx already
does, so an assertion that a caller is NOT answered by sphinx-mounts can only fail on 8.2
and later: those are written against Sphinx's own answer for the running version.
"""

from __future__ import annotations

import functools
import json
import os
import pickle
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import pytest
from docutils import nodes
from docutils.parsers.rst import Directive
from sphinx import version_info
from sphinx.directives.code import LiteralInclude
from sphinx.environment import BuildEnvironment
from sphinx.environment.collectors.asset import ImageCollector
from sphinx.errors import ExtensionError

from sphinx_mounts import reference_lookup
from sphinx_needs_testkit import build_warnings
from tests.test_path_directives import _tiny_png

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="symlink creation needs elevated rights on Windows"
)

#: Whether the running Sphinx resolves the join (follows links before ``..``).
RESOLVES = version_info >= (8, 2)

LEX = "LEXICAL_TOKEN"
PHY = "PHYSICAL_TOKEN"
DOC = "api/linked/page"
UNREACHABLE = "[mounts.reference_lookup_unreachable]"
PNG = _tiny_png()


def _needs_json(need_id: str, title: str) -> str:
    return json.dumps(
        {
            "project": "upstream",
            "current_version": "1.0",
            "versions": {
                "1.0": {
                    "needs": {
                        need_id: {
                            "id": need_id,
                            "type": "req",
                            "title": title,
                            "docname": "index",
                        }
                    }
                }
            },
        }
    )


class Row(NamedTuple):
    """One row of the closed table (contract §3.1), as a page that uses it."""

    id: str
    page: str
    text: str
    lexical: dict[str, str | bytes]
    physical: dict[str, str | bytes]
    extensions: tuple[str, ...] = ()
    conf: tuple[str, ...] = ()
    beside: dict[str, str] = {}
    #: The file in ``bundle/`` the document must depend on; ``None``: any file there,
    #: or the lexical token in the doctree.
    dependency: str | None = None


_MYST = ("myst_parser",)

ROWS = [
    Row(
        "include",
        "page.rst",
        ".. include:: ../snip.inc\n",
        {"snip.inc": f"{LEX}\n"},
        {"snip.inc": f"{PHY}\n"},
    ),
    Row(
        "literalinclude",
        "page.rst",
        ".. literalinclude:: ../data.txt\n",
        {"data.txt": f"{LEX}\n"},
        {"data.txt": f"{PHY}\n"},
    ),
    Row(
        "literalinclude-diff",
        "page.rst",
        ".. literalinclude:: here.txt\n   :diff: ../old.txt\n",
        {"old.txt": f"{LEX}\n"},
        {"old.txt": f"{PHY}\n"},
        beside={"here.txt": "here\n"},
    ),
    Row(
        "image",
        "page.rst",
        ".. image:: ../logo.png\n",
        {"logo.png": PNG},
        {"logo.png": PNG},
    ),
    Row(
        "figure",
        "page.rst",
        ".. figure:: ../logo.png\n",
        {"logo.png": PNG},
        {"logo.png": PNG},
    ),
    # the translated name exists only beside the link, so only a lexical probe finds it
    Row(
        "image-language-probe",
        "page.rst",
        ".. image:: ../logo.png\n",
        {"logo.png": PNG, "logo.de.png": PNG},
        {"logo.png": PNG},
        conf=("language = 'de'",),
        dependency="logo.de.png",
    ),
    Row(
        "download",
        "page.rst",
        ":download:`../file.txt`\n",
        {"file.txt": f"{LEX}\n"},
        {"file.txt": f"{PHY}\n"},
    ),
    Row(
        "graphviz",
        "page.rst",
        ".. graphviz:: ../g.dot\n",
        {"g.dot": f"digraph {{ {LEX} }}\n"},
        {"g.dot": f"digraph {{ {PHY} }}\n"},
        extensions=("sphinx.ext.graphviz",),
    ),
    Row(
        "graphviz-language-probe",
        "page.rst",
        ".. graphviz:: ../g.dot\n",
        {"g.dot": "digraph { base }\n", "g.de.dot": f"digraph {{ {LEX} }}\n"},
        {"g.dot": f"digraph {{ {PHY} }}\n"},
        extensions=("sphinx.ext.graphviz",),
        conf=("language = 'de'",),
        dependency="g.de.dot",
    ),
    Row(
        "uml",
        "page.rst",
        ".. uml:: ../d.puml\n",
        {"d.puml": f"@startuml\n{LEX} -> B\n@enduml\n"},
        {"d.puml": f"@startuml\n{PHY} -> B\n@enduml\n"},
        extensions=("sphinxcontrib.plantuml",),
    ),
    Row(
        "mermaid",
        "page.rst",
        ".. mermaid:: ../m.mmd\n",
        {"m.mmd": f"graph TD\n  A[{LEX}]\n"},
        {"m.mmd": f"graph TD\n  A[{PHY}]\n"},
        extensions=("sphinxcontrib.mermaid",),
        conf=("mermaid_output_format = 'raw'",),
    ),
    Row(
        "needimport",
        "page.rst",
        ".. needimport:: ../needs.json\n",
        {"needs.json": _needs_json("LEX_1", LEX)},
        {"needs.json": _needs_json("PHY_1", PHY)},
        extensions=("sphinx_needs",),
    ),
    Row(
        "needreport-template",
        "page.rst",
        ".. needreport::\n   :types:\n   :template: ../report.txt\n",
        {"report.txt": f"{LEX}\n"},
        {"report.txt": f"{PHY}\n"},
        extensions=("sphinx_needs",),
    ),
    Row(
        "myst-include",
        "page.md",
        "```{include} ../snip.inc\n```\n",
        {"snip.inc": f"{LEX}\n"},
        {"snip.inc": f"{PHY}\n"},
        extensions=_MYST,
    ),
    Row(
        "myst-literalinclude",
        "page.md",
        "```{literalinclude} ../data.txt\n```\n",
        {"data.txt": f"{LEX}\n"},
        {"data.txt": f"{PHY}\n"},
        extensions=_MYST,
    ),
    Row(
        "myst-image",
        "page.md",
        "```{image} ../logo.png\n```\n",
        {"logo.png": PNG},
        {"logo.png": PNG},
        extensions=_MYST,
    ),
    Row(
        "myst-inline-image",
        "page.md",
        "![alt](../logo.png)\n",
        {"logo.png": PNG},
        {"logo.png": PNG},
        extensions=_MYST,
    ),
    Row(
        "myst-download",
        "page.md",
        "{download}`../file.txt`\n",
        {"file.txt": f"{LEX}\n"},
        {"file.txt": f"{PHY}\n"},
        extensions=_MYST,
    ),
    Row(
        "myst-path-link",
        "page.md",
        "[the file](path:../file.txt)\n",
        {"file.txt": f"{LEX}\n"},
        {"file.txt": f"{PHY}\n"},
        extensions=_MYST,
    ),
]


def _write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")


def _project(
    root: Path,
    make_host_project: Callable[..., Path],
    *,
    page: str = "page.rst",
    text: str = "",
    lexical: dict[str, str | bytes] | None = None,
    physical: dict[str, str | bytes] | None = None,
    beside: dict[str, str] | None = None,
    extensions: tuple[str, ...] = (),
    conf: tuple[str, ...] = (),
    extra_pages: int = 0,
) -> Path:
    """The issue's second shape: ``bundle/linked -> ../sibling``, followed, the page in
    ``sibling/``, the lexical files in ``bundle/`` and the physical ones at the root."""
    host = make_host_project()
    bundle = root / "bundle"
    sibling = root / "sibling"
    bundle.mkdir()
    sibling.mkdir()
    body = text if page.endswith(".md") else f"Page\n====\n\n{text}"
    if page.endswith(".md"):
        body = f"# Page\n\n{text}"
    _write(sibling / page, body)
    for index in range(extra_pages):
        _write(sibling / f"extra{index}.rst", f"Extra\n=====\n\n{text}")
    for name, data in (beside or {}).items():
        _write(sibling / name, data)
    for name, data in (lexical or {}).items():
        _write(bundle / name, data)
    for name, data in (physical or {}).items():
        _write(root / name, data)
    (bundle / "linked").symlink_to(sibling, target_is_directory=True)
    (host / "ubproject.toml").write_text(
        "[source]\nfollow_links = true\n\n"
        '[[source.mounts]]\ndir = "../bundle"\nmount_at = "api"\n',
        encoding="utf-8",
    )
    lines = [
        f"extensions = {['sphinx_mounts', *extensions]!r}",
        "source_suffix = {'.rst': 'restructuredtext', '.md': 'markdown'}"
        if "myst_parser" in extensions
        else "",
        *conf,
    ]
    with (host / "conf.py").open("a", encoding="utf-8") as fp:
        fp.write("\n" + "\n".join(lines) + "\n")
    return host


def _dependencies(app: Any, docname: str = DOC) -> set[Path]:
    srcdir = Path(app.srcdir)
    return {(srcdir / dep).resolve() for dep in app.env.dependencies.get(docname, ())}


def _readings(app: Any, root: Path, docname: str = DOC) -> tuple[bool, bool]:
    """Whether the document read the lexical file, and whether the physical one."""
    text = app.env.get_doctree(docname).pformat()
    deps = _dependencies(app, docname)
    lexical = LEX in text or any(d.parent == (root / "bundle").resolve() for d in deps)
    physical = PHY in text or any(d.parent == root.resolve() for d in deps)
    return lexical, physical


def _unreachable(app: Any) -> list[str]:
    return [w for w in build_warnings(app) if UNREACHABLE in w]


def _assert_reported(app: Any, *names: str) -> None:
    """One report naming each of *names* on Sphinx 8.2 and later; none below, where
    the answer the references fall back to is the lexical one anyway."""
    reports = _unreachable(app)
    if not RESOLVES:
        assert reports == []
        return
    assert len(reports) == 1, reports
    for name in names:
        assert name in reports[0], (name, reports[0])


def _sphinxs_own(root: Path, lexical: str, physical: str) -> Path:
    """The file Sphinx itself names for the issue's shape on the running version."""
    return (root / (physical if RESOLVES else lexical)).resolve()


# --- every row of the closed table ------------------------------------------------------


@pytest.mark.parametrize("row", [pytest.param(r, id=r.id) for r in ROWS])
def test_each_table_reference_is_resolved_lexically(
    row: Row, make_app, make_host_project, tmp_path
):
    """Each row of §3.1, from a page below a followed directory link, names the file
    beside the link (``..`` its own parent), never the one beside its target, on every
    Sphinx -- so a row that stops being answered turns red on 8.2 and later."""
    for module in row.extensions:
        pytest.importorskip(module)
    host = _project(
        tmp_path,
        make_host_project,
        page=row.page,
        text=row.text,
        lexical=row.lexical,
        physical=row.physical,
        beside=row.beside,
        extensions=row.extensions,
        conf=row.conf,
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.build()
    lexical, physical = _readings(app, tmp_path)
    assert (lexical, physical) == (True, False), build_warnings(app)
    if row.dependency is not None:
        assert (tmp_path / "bundle" / row.dependency).resolve() in _dependencies(app)
    assert _unreachable(app) == []


# --- what is not answered ---------------------------------------------------------------


def test_a_host_pages_reference_keeps_sphinxs_answer(
    make_app, make_host_project, tmp_path
):
    """A host page below a directory link in the source directory gets Sphinx's own
    answer -- resolved through the link from 8.2 -- although a mount is live."""
    host = _project(tmp_path, make_host_project, text="text\n")
    elsewhere = tmp_path / "elsewhere"
    _write(elsewhere / "page.rst", "Host\n====\n\n.. literalinclude:: ../beside.txt\n")
    (host / "linked").symlink_to(elsewhere, target_is_directory=True)
    _write(host / "beside.txt", f"{LEX}\n")
    _write(tmp_path / "beside.txt", f"{PHY}\n")
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.build()
    expected = (tmp_path / "beside.txt") if RESOLVES else (host / "beside.txt")
    assert _dependencies(app, "linked/page") == {expected.resolve()}


def test_a_rooted_reference_keeps_sphinxs_answer(make_app, make_host_project, tmp_path):
    """A reference with a leading ``/`` from a mounted page keeps Sphinx's own answer:
    the host source directory, resolved from 8.2, here through a link in it."""
    host = _project(
        tmp_path,
        make_host_project,
        text=".. literalinclude:: /lnk/../x.txt\n",
    )
    (tmp_path / "cache").mkdir()
    (host / "lnk").symlink_to(tmp_path / "cache", target_is_directory=True)
    _write(host / "x.txt", f"{LEX}\n")
    _write(tmp_path / "x.txt", f"{PHY}\n")
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.build()
    expected = (tmp_path / "x.txt") if RESOLVES else (host / "x.txt")
    assert _dependencies(app) == {expected.resolve()}


def _probe_directive(calls: list[tuple[str, str]]) -> type[Directive]:
    """A directive outside the table that resolves its argument through Sphinx."""

    class ProbeFile(Directive):
        required_arguments = 1

        def run(self) -> list[nodes.Node]:
            env = self.state.document.settings.env
            calls.append(env.relfn2path(self.arguments[0]))
            return []

    return ProbeFile


def test_a_caller_outside_the_table_keeps_sphinxs_answer(
    make_app, make_host_project, tmp_path
):
    """A directive the table does not name gets Sphinx's own answer, on the page, inside
    a MyST ``{include}``d snippet (nested content of a table entry), and an
    ``include-read`` listener under ``include`` does too (an event a table entry emits);
    a table entry inside that snippet is still answered."""
    pytest.importorskip("myst_parser")
    host = _project(
        tmp_path,
        make_host_project,
        page="page.md",
        text=(
            "```{probefile} ../data.txt\n```\n\n"
            "```{include} ../snip.mdinc\n```\n\n"
            "```{eval-rst}\n.. include:: ../plain.inc\n```\n"
        ),
        lexical={
            "data.txt": f"{LEX}\n",
            "snip.mdinc": "```{probefile} ../data.txt\n```\n\n"
            "```{literalinclude} ../inner.txt\n```\n",
            "inner.txt": f"{LEX}\n",
            "plain.inc": "plain\n",
        },
        physical={
            "data.txt": f"{PHY}\n",
            "snip.mdinc": "```{probefile} ../data.txt\n```\n",
            "inner.txt": f"{PHY}\n",
            "plain.inc": "plain\n",
        },
        extensions=_MYST,
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    calls: list[tuple[str, str]] = []
    app.add_directive("probefile", _probe_directive(calls))
    heard: list[tuple[str, str]] = []

    def on_include_read(app: Any, *_args: Any) -> None:
        heard.append(app.env.relfn2path("../data.txt"))

    app.connect("include-read", on_include_read)
    app.build()
    own = _sphinxs_own(tmp_path, "bundle/data.txt", "data.txt")
    if RESOLVES:
        # the snippet itself is the lexical one: the {include} is a table entry
        assert len(calls) == 2, calls
    assert [Path(answer).resolve() for _, answer in calls] == [own] * len(calls)
    assert heard, "include-read was not emitted"
    assert [Path(answer).resolve() for _, answer in heard] == [own] * len(heard)
    lexical, physical = _readings(app, tmp_path)
    assert lexical and not physical


def test_a_raising_table_entry_resets_its_flag(make_app, make_host_project, tmp_path):
    """A table entry that raises (an ``include`` of a missing file) leaves nothing
    behind: an unlisted directive after it on the page gets Sphinx's own answer."""
    host = _project(
        tmp_path,
        make_host_project,
        text=".. include:: missing.inc\n\n.. probefile:: ../data.txt\n",
        lexical={"data.txt": f"{LEX}\n"},
        physical={"data.txt": f"{PHY}\n"},
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    calls: list[tuple[str, str]] = []
    app.add_directive("probefile", _probe_directive(calls))
    app.build()
    assert any("missing.inc" in w for w in build_warnings(app))
    assert [Path(a).resolve() for _, a in calls] == [
        _sphinxs_own(tmp_path, "bundle/data.txt", "data.txt")
    ]


def test_a_table_function_that_raises_resets_its_flag(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """A table function whose call raises out of every wrapper below ours (here a
    ``literalinclude`` replaced at setup, before ours, by one that resolves its argument
    and then raises) leaves no flag behind: the unlisted directive after it on the page
    gets Sphinx's own answer, while its own call was answered."""
    answered: list[tuple[str, str]] = []

    def raising_run(self: LiteralInclude) -> list[nodes.Node]:
        answered.append(self.env.relfn2path(self.arguments[0]))
        raise self.severe("refused by the test")

    monkeypatch.setattr(LiteralInclude, "run", raising_run)
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    calls: list[tuple[str, str]] = []
    app.add_directive("probefile", _probe_directive(calls))
    app.build()
    assert any("refused by the test" in w for w in build_warnings(app))
    assert [Path(a).resolve() for _, a in answered] == [
        (tmp_path / "bundle" / "data.txt").resolve()
    ]
    assert [Path(a).resolve() for _, a in calls] == [
        _sphinxs_own(tmp_path, "bundle/data.txt", "data.txt")
    ]


def _probe_role(calls: list[tuple[str, str]]) -> Callable[..., Any]:
    """A role outside the table that resolves its text through Sphinx."""

    def proberole(
        _name: str,
        _rawtext: str,
        text: str,
        _lineno: int,
        inliner: Any,
        _options: Any = None,
        _content: Any = None,
    ) -> tuple[list[nodes.Node], list[nodes.Node]]:
        calls.append(inliner.document.settings.env.relfn2path(text))
        return [], []

    return proberole


def test_content_a_table_entry_parses_is_not_answered(
    make_app, make_host_project, tmp_path
):
    """An unlisted directive in content a table entry parses with ``nested_parse``
    (an imported need's description) gets Sphinx's own answer, while the import itself
    is answered."""
    pytest.importorskip("sphinx_needs")
    needs = json.loads(_needs_json("LEX_1", LEX))
    needs["versions"]["1.0"]["needs"]["LEX_1"]["description"] = (
        ".. probefile:: ../data.txt"
    )
    host = _project(
        tmp_path,
        make_host_project,
        text=".. needimport:: ../needs.json\n",
        lexical={"needs.json": json.dumps(needs), "data.txt": f"{LEX}\n"},
        physical={"data.txt": f"{PHY}\n"},
        extensions=("sphinx_needs",),
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    calls: list[tuple[str, str]] = []
    app.add_directive("probefile", _probe_directive(calls))
    app.build()
    assert (tmp_path / "bundle" / "needs.json").resolve() in _dependencies(app)
    assert [Path(a).resolve() for _, a in calls] == [
        _sphinxs_own(tmp_path, "bundle/data.txt", "data.txt")
    ]


def test_inline_text_a_table_entry_parses_is_not_answered(
    make_app, make_host_project, tmp_path
):
    """An unlisted role in inline text a table entry parses itself (a ``graphviz``
    caption, through ``Inliner.parse``) gets Sphinx's own answer, while the diagram
    file is answered."""
    host = _project(
        tmp_path,
        make_host_project,
        text=".. graphviz:: ../g.dot\n   :caption: :proberole:`../data.txt`\n",
        lexical={"g.dot": f"digraph {{ {LEX} }}\n", "data.txt": f"{LEX}\n"},
        physical={"g.dot": f"digraph {{ {PHY} }}\n", "data.txt": f"{PHY}\n"},
        extensions=("sphinx.ext.graphviz",),
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    calls: list[tuple[str, str]] = []
    app.add_role("proberole", _probe_role(calls))
    app.build()
    assert LEX in app.env.get_doctree(DOC).pformat()
    assert [Path(a).resolve() for _, a in calls] == [
        _sphinxs_own(tmp_path, "bundle/data.txt", "data.txt")
    ]


def test_a_file_include_parses_itself_is_not_answered(
    make_app, make_host_project, tmp_path
):
    """An unlisted directive in a file ``include`` parses into a document of its own
    (``:parser:``, inside docutils' ``Include.run``) gets Sphinx's own answer."""
    host = _project(
        tmp_path,
        make_host_project,
        text=".. include:: ../snip.inc\n   :parser: rst\n",
        lexical={"snip.inc": ".. probefile:: ../data.txt\n", "data.txt": f"{LEX}\n"},
        physical={"snip.inc": "\n", "data.txt": f"{PHY}\n"},
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    calls: list[tuple[str, str]] = []
    app.add_directive("probefile", _probe_directive(calls))
    app.build()
    assert [Path(a).resolve() for _, a in calls] == [
        _sphinxs_own(tmp_path, "bundle/data.txt", "data.txt")
    ]


# --- chaining, removal and the report ---------------------------------------------------


def _earlier(env: Any, calls: list[str], filename: Any, docname: Any = None) -> Any:
    calls.append(os.fspath(filename))
    return BuildEnvironment.relfn2path(env, filename, docname)


def _later(env: Any, previous: Any, filename: Any, docname: Any = None) -> Any:
    return previous(filename, docname)


def _displacing(env: Any, filename: Any, docname: Any = None) -> Any:
    return BuildEnvironment.relfn2path(env, filename, docname)


def _literalinclude_project(root: Path, make_host_project: Callable[..., Path]) -> Path:
    return _project(
        root,
        make_host_project,
        text=".. literalinclude:: ../data.txt\n\n.. probefile:: ../data.txt\n",
        lexical={"data.txt": f"{LEX}\n"},
        physical={"data.txt": f"{PHY}\n"},
    )


def test_an_earlier_override_is_chained_and_put_back(
    make_app, make_host_project, tmp_path
):
    """An instance override another extension installed before ours is what every
    call we do not answer reaches, and it is what the environment holds afterwards."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    calls: list[tuple[str, str]] = []
    app.add_directive("probefile", _probe_directive(calls))
    seen: list[str] = []

    def install(_app: Any, env: Any, _docnames: Any) -> None:
        env.relfn2path = functools.partial(_earlier, env, seen)

    app.connect("env-before-read-docs", install, priority=100)
    app.build()
    # the unlisted directive reached it; the literalinclude was answered by us
    assert seen == ["../data.txt"]
    lexical, _ = _readings(app, tmp_path)
    assert lexical
    held = app.env.__dict__.get("relfn2path")
    assert isinstance(held, functools.partial) and held.func is _earlier


def test_a_later_delegating_override_is_left_alone(
    make_app, make_host_project, tmp_path
):
    """An override installed after ours that delegates keeps every row answered,
    is reported by nothing, and survives our removal; built again in the same
    process, with that override still holding our first build's partial, the
    answers are the same and still nothing is reported."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))

    def install(_app: Any, env: Any, _docnames: Any) -> None:
        env.relfn2path = functools.partial(_later, env, env.relfn2path)

    app.connect("env-before-read-docs", install, priority=900)
    app.build()
    assert _readings(app, tmp_path) == (True, False)
    assert _unreachable(app) == []
    held = app.env.__dict__.get("relfn2path")
    assert isinstance(held, functools.partial) and held.func is _later
    app.build(force_all=True)
    assert _readings(app, tmp_path) == (True, False)
    assert _unreachable(app) == []


def test_a_displacing_override_is_reported_once(make_app, make_host_project, tmp_path):
    """An override installed after ours that does not delegate is named once per
    build, although both ``env-updated`` and ``build-finished`` look, and it is left
    in place."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))

    def install(_app: Any, env: Any, _docnames: Any) -> None:
        env.relfn2path = functools.partial(_displacing, env)

    app.connect("env-before-read-docs", install, priority=900)
    app.build()
    _assert_reported(app, "_displacing")
    assert app.env.__dict__["relfn2path"].func is _displacing
    if RESOLVES:
        assert _readings(app, tmp_path) == (False, True)


def test_every_cause_of_a_build_is_one_report(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """Causes found at the install (a loaded plugin's missing function) and at the end
    (a displacing override) make ONE report per build: the first, which names every
    cause it found."""
    mermaid = pytest.importorskip("sphinxcontrib.mermaid")
    monkeypatch.delattr(mermaid.Mermaid, "get_mm_code")
    host = _project(
        tmp_path,
        make_host_project,
        text="text\n",
        extensions=("sphinxcontrib.mermaid",),
    )
    app = make_app("dummy", srcdir=host, freshenv=True)

    def install(_app: Any, env: Any, _docnames: Any) -> None:
        env.relfn2path = functools.partial(_displacing, env)

    app.connect("env-before-read-docs", install, priority=900)
    app.build()
    _assert_reported(app, "get_mm_code")


def test_a_stale_override_of_ours_is_not_chained(make_app, make_host_project, tmp_path):
    """An override of ours already bound when the build starts (one a build in this
    process failed to remove) is not chained to: the build's own goes straight to what
    that one chained to, and nothing of ours is left afterwards."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))
    held: list[Any] = []

    def leave_stale(_app: Any, env: Any, _docnames: Any) -> None:
        env.relfn2path = functools.partial(reference_lookup._relfn2path, env, None)

    app.connect("env-before-read-docs", leave_stale, priority=100)
    app.connect(
        "doctree-read",
        lambda app, _doctree: held.append(app.env.__dict__.get("relfn2path")),
    )
    app.build()
    assert held
    assert all(h.func is reference_lookup._relfn2path for h in held)
    assert all(h.args[1] is None for h in held)
    assert "relfn2path" not in app.env.__dict__


def test_a_missing_table_function_is_reported(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """A loaded plugin that lacks the function the table names is reported, naming
    it; a project with no live mount reports nothing."""
    mermaid = pytest.importorskip("sphinxcontrib.mermaid")
    monkeypatch.delattr(mermaid.Mermaid, "get_mm_code")
    host = _project(
        tmp_path,
        make_host_project,
        text="text\n",
        extensions=("sphinxcontrib.mermaid",),
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.build()
    _assert_reported(app, "sphinxcontrib.mermaid.Mermaid.get_mm_code")

    (host / "ubproject.toml").write_text("", encoding="utf-8")
    again = make_app("dummy", srcdir=host, freshenv=True)
    again.build()
    assert _unreachable(again) == []


class _OwnLiteralInclude(Directive):
    """A class of its own registered as ``literalinclude``: it never reaches ours."""

    required_arguments = 1

    def run(self) -> list[nodes.Node]:
        return []


class _InheritingLiteralInclude(LiteralInclude):
    """A subclass that inherits ``run``."""


class _ExtendingLiteralInclude(LiteralInclude):
    """A subclass that overrides ``run`` and calls the table's own."""

    option_spec = dict(LiteralInclude.option_spec, extra=str)

    def run(self) -> list[nodes.Node]:
        return super().run()


class _ReplacingLiteralInclude(LiteralInclude):
    """A subclass that overrides ``run`` without calling the table's own."""

    def run(self) -> list[nodes.Node]:
        return []


def test_a_reregistered_table_directive_is_reported(
    make_app, make_host_project, tmp_path
):
    """``literalinclude`` registered again with a class of its own, unrelated to
    Sphinx's, is named (on Sphinx 8.2 and later, where it changes an answer)."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))
    app.add_directive("literalinclude", _OwnLiteralInclude, override=True)
    app.build()
    _assert_reported(app, "_OwnLiteralInclude")


@pytest.mark.parametrize(
    "registered",
    [_InheritingLiteralInclude, _ExtendingLiteralInclude],
    ids=["inherits-run", "calls-super"],
)
def test_a_subclass_reaching_the_table_function_is_not_reported(
    registered: type, make_app, make_host_project, tmp_path
):
    """A subclass of the table's class that inherits ``run``, or overrides it and
    calls ``super().run()``, reaches the wrapped function: answered, and not named."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))
    app.add_directive("literalinclude", registered, override=True)
    app.build()
    assert _unreachable(app) == []
    assert _readings(app, tmp_path) == (True, False)


def test_a_subclass_replacing_the_table_function_is_not_reported(
    make_app, make_host_project, tmp_path
):
    """The accepted false negative: a subclass that overrides ``run`` without calling
    the table's own reads nothing through us and is not named either, because telling
    it from one that does call it needs running it, and a false report would fail a
    ``-W`` build that is answered correctly."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))
    app.add_directive("literalinclude", _ReplacingLiteralInclude, override=True)
    app.build()
    assert _unreachable(app) == []
    assert LEX not in app.env.get_doctree(DOC).pformat()


def test_a_disconnected_collector_is_reported(make_app, make_host_project, tmp_path):
    """The image collector's listener disconnected is named."""
    host = _project(
        tmp_path,
        make_host_project,
        text=".. image:: ../logo.png\n",
        lexical={"logo.png": PNG},
    )
    app = make_app("dummy", srcdir=host, freshenv=True)
    for listener in list(app.events.listeners["doctree-read"]):
        if isinstance(getattr(listener.handler, "__self__", None), ImageCollector):
            app.disconnect(listener.id)
    app.build()
    _assert_reported(app, "ImageCollector")


def test_an_unloaded_plugin_is_neither_imported_nor_reported(
    make_app, make_host_project, tmp_path, monkeypatch
):
    """A plugin installed but not loaded by the project is never imported, so never
    wrapped, and its missing function is never reported."""
    mermaid = pytest.importorskip("sphinxcontrib.mermaid")
    monkeypatch.delattr(mermaid.Mermaid, "get_mm_code")
    monkeypatch.delitem(sys.modules, "sphinxcontrib.mermaid")
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))
    app.build()
    assert "sphinxcontrib.mermaid" not in sys.modules
    assert _unreachable(app) == []


@pytest.mark.parametrize("parallel", [1, 2], ids=["serial", "parallel"])
def test_the_override_is_gone_after_the_build(
    parallel: int, make_app, make_host_project, tmp_path
):
    """After the build the environment holds no override and its pickle names
    nothing of this module, serially and with ``-j 2`` (whose readers pickle the
    environment with the override in it); the references were answered either way.
    A second application without mounts, in the same process, reads with Sphinx's
    own method."""
    host = _project(
        tmp_path,
        make_host_project,
        text=".. literalinclude:: ../data.txt\n",
        lexical={"data.txt": f"{LEX}\n"},
        physical={"data.txt": f"{PHY}\n"},
        extra_pages=6,
    )
    app = make_app("dummy", srcdir=host, freshenv=True, parallel=parallel)
    app.build()
    assert _readings(app, tmp_path) == (True, False)
    for index in range(6):
        assert _readings(app, tmp_path, f"api/linked/extra{index}") == (True, False)
    assert "relfn2path" not in app.env.__dict__
    pickled = (Path(app.doctreedir) / "environment.pickle").read_bytes()
    assert reference_lookup.__name__.encode() not in pickled
    pickle.loads(pickled)

    other = tmp_path / "other"
    other.mkdir()
    _write(other / "conf.py", "extensions = ['sphinx_mounts']\n")
    _write(other / "index.rst", "Other\n=====\n")
    held: list[Any] = []
    plain = make_app("dummy", srcdir=other, freshenv=True)
    plain.connect(
        "doctree-read",
        lambda app, _doctree: held.append(app.env.__dict__.get("relfn2path")),
    )
    plain.build()
    assert held == [None]


def test_a_failed_build_leaves_no_override(make_app, make_host_project, tmp_path):
    """A build that stops between the install and ``env-updated`` (a listener raising
    while documents are read) still ends with no override of ours in the
    environment: ``build-finished`` removes it."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))

    def fail(_app: Any, _doctree: Any) -> None:
        raise ExtensionError("stopped by the test")

    app.connect("doctree-read", fail)
    with pytest.raises(ExtensionError, match="stopped by the test"):
        app.build()
    assert "relfn2path" not in app.env.__dict__


def test_an_override_deleted_under_us_is_not_reported(
    make_app, make_host_project, tmp_path
):
    """An extension that removes "its" override with a plain ``del`` while ours is on
    top removes ours too: there is nothing left to remove, nothing displaced ours,
    and nothing is reported."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))

    def delete(_app: Any, env: Any) -> None:
        env.__dict__.pop("relfn2path", None)

    app.connect("env-updated", delete, priority=100)
    app.build()
    assert _readings(app, tmp_path) == (True, False)
    assert _unreachable(app) == []
    assert "relfn2path" not in app.env.__dict__


def test_no_live_mount_installs_nothing(make_app, make_host_project, tmp_path):
    """A project whose mounts contribute no document reads with Sphinx's own method."""
    host = make_host_project()
    (host / "ubproject.toml").write_text(
        '[[source.mounts]]\ndir = "../absent"\nmount_at = "api"\n', encoding="utf-8"
    )
    held: list[Any] = []
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.connect(
        "doctree-read",
        lambda app, _doctree: held.append(app.env.__dict__.get("relfn2path")),
    )
    app.build()
    assert held and all(h is None for h in held)


def test_two_builds_hold_one_override_of_ours(make_app, make_host_project, tmp_path):
    """Built twice in one process, the environment holds exactly one override of
    ours while documents are read, chained to Sphinx's own method."""
    host = _literalinclude_project(tmp_path, make_host_project)
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.add_directive("probefile", _probe_directive([]))
    held: list[Any] = []
    app.connect(
        "doctree-read",
        lambda app, _doctree: held.append(app.env.__dict__.get("relfn2path")),
    )
    app.build()
    app.build(force_all=True)
    assert held
    for override in held:
        assert isinstance(override, functools.partial)
        assert override.func is reference_lookup._relfn2path
        assert override.args[1] is None
    assert "relfn2path" not in app.env.__dict__


# --- Sphinx 7.4 to 8.1: no change ---------------------------------------------------------


def test_the_answer_is_sphinxs_own_where_sphinx_does_not_resolve(
    make_app, make_host_project, tmp_path
):
    """Below Sphinx 8.2 the lexical answer IS Sphinx's own, pair for pair, so
    answering it changes nothing there; from 8.2 it is the lexical file, resolved, and
    its path relative to the source directory, as Sphinx derives it."""
    host = _project(tmp_path, make_host_project, text="text\n")
    app = make_app("dummy", srcdir=host, freshenv=True)
    app.build()
    env = app.env
    srcdir = Path(env.srcdir)
    document = env.doc2path(DOC)
    for reference in ("../beside.txt", "x/../y.txt", "./z.txt", "deep/er.txt", ".."):
        ours = reference_lookup.lexical_answer(env, reference, DOC)
        lexical = Path(os.path.normpath(Path(document).parent / reference))
        if RESOLVES:
            assert ours[1] == os.fspath(lexical.resolve())
            # srcdir-relative, as 8.2 derives it: never the absolute path
            assert not Path(ours[0]).is_absolute(), ours
            assert ours[0] == os.path.relpath(lexical.resolve(), srcdir).replace(
                os.sep, "/"
            )
        else:
            assert ours == BuildEnvironment.relfn2path(env, reference, DOC)
