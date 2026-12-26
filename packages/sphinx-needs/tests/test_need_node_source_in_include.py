"""The node of a need written in an included file names that file (#2122).

The same holds for any text docutils attributes to another source, such as a docstring
autodoc reads, named as Sphinx names its own warnings there.

A ``Need`` node pairs its ``source`` and its ``line`` into one location, which docutils
and Sphinx read for anything located at the node (a warning ``location=node``, the
location a descendant without its own inherits). The line has always been the line in
the file the need is written in; the source was the including page, so for a need in an
included file the pair named a line of the wrong file. Now the source is the file
docutils gives for the need's directive line, made absolute, and the line is unchanged.

What does not move: the need's own record (``docname`` and ``lineno`` in ``needs.json``
pair the including page with the line in the file by design), and a need an extension
creates with ``add_need`` at a line of its own counting, which names no file.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from docutils import nodes
from sphinx.application import Sphinx
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.nodes import Need
from sphinx_needs_testkit import build_warnings

_CONF = """\
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

extensions = ["sphinx.ext.autodoc", "myst_parser", "sphinx_needs"]
exclude_patterns = ["_build", "frag*", "sub/*", "mdfrag*"]
needs_build_json = True

from docutils.parsers.rst import Directive


class ExtNeed(Directive):
    def run(self):
        from sphinx_needs.api import add_need

        env = self.state.document.settings.env
        return add_need(
            env.app, self.state, env.docname, self.lineno, "req", "Ext need",
            id="REQ_EXT",
        )


def setup(app):
    app.add_directive("extneed", ExtNeed)
"""

_FILES = {
    "index.rst": """\
Index
=====

para one

.. include:: frag1.rst

.. include:: frag_slice.rst
   :start-line: 4

.. req:: In host
   :id: REQ_HOST

.. toctree::

   page

.. autofunction:: include_source_mod.func
""",
    "include_source_mod.py": '''\
def func():
    """Docstring.

    .. req:: In a docstring
       :id: REQ_DOC
    """
''',
    "frag1.rst": """\
frag1 para

.. req:: In the fragment
   :id: REQ_FRAG1

.. include:: sub/frag2.rst

.. needimport:: imp.json

.. list2need::
   :types: req

   * (REQ_L2N) list item need

.. req:: Outer frag
   :id: REQ_OUTER

   .. req:: Inner frag
      :id: REQ_INNER

.. extneed::
""",
    "sub/frag2.rst": """\



frag2 para

.. req:: Nested fragment
   :id: REQ_FRAG2
""",
    "frag_slice.rst": """\
skip1

skip3

fragS para

.. req:: Slice fragment
   :id: REQ_SLICE
""",
    "page.md": """\
# Page

para

```{include} mdfrag.md
```
""",
    "mdfrag.md": """\
fragM para

```{req} MyST fragment
:id: REQ_MDFRAG
```
""",
    "imp.json": json.dumps(
        {
            "current_version": "1.0",
            "versions": {
                "1.0": {
                    "needs": {
                        "IMP_1": {
                            "id": "IMP_1",
                            "type": "req",
                            "title": "Imported",
                            "content": "",
                        }
                    }
                }
            },
        }
    ),
}


def _write(srcdir: Path, files: dict[str, str], conf: str) -> None:
    srcdir.mkdir(parents=True)
    srcdir.joinpath("conf.py").write_text(conf, encoding="utf-8")
    for name, text in files.items():
        path = srcdir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


_BUILT: dict[str, object] = {}
"""The project built once per process (a session's worker), shared by the tests."""


@pytest.fixture
def built(
    make_app: Callable[..., SphinxTestApp],
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, object]]:
    """The project, built from its parent directory: docutils names an included file
    relative to the working directory (``src/frag1.rst``), so a node source that is
    not made absolute shows up as relative."""
    if not _BUILT:
        root = tmp_path_factory.mktemp("include_source")
        srcdir = root / "src"
        _write(srcdir, _FILES, _CONF)
        monkeypatch.chdir(root)
        found: dict[str, tuple[str | None, int | None]] = {}

        def collect(app: Sphinx, doctree: nodes.document) -> None:
            for node in doctree.findall(Need):
                found[node["ids"][0]] = (node.source, node.line)

        app = make_app("html", srcdir=srcdir, freshenv=True)
        app.connect("doctree-read", collect)
        app.build()
        _BUILT.update(
            srcdir=srcdir,
            nodes=found,
            warnings=build_warnings(app),
            needs_json=json.loads(
                Path(app.outdir, "needs.json").read_text(encoding="utf-8")
            ),
        )
        app.cleanup()
    yield _BUILT


def _needs(built: dict[str, object]) -> dict[str, dict[str, object]]:
    data = built["needs_json"]
    assert isinstance(data, dict)
    return data["versions"][data["current_version"]]["needs"]


def test_project_builds_without_warnings(built: dict[str, object]) -> None:
    """The project itself is sound, so the locations below are of a clean build."""
    assert built["warnings"] == []


@pytest.mark.parametrize(
    ("need_id", "file", "line"),
    [
        pytest.param("REQ_FRAG1", "frag1.rst", 3, id="rst-include"),
        pytest.param("REQ_FRAG2", "sub/frag2.rst", 6, id="nested-include"),
        pytest.param("REQ_SLICE", "frag_slice.rst", 7, id="sliced-include"),
        pytest.param("IMP_1", "frag1.rst", 8, id="needimport-in-fragment"),
        pytest.param("REQ_L2N", "frag1.rst", 13, id="list2need-in-fragment"),
        pytest.param("REQ_OUTER", "frag1.rst", 15, id="outer-need-in-fragment"),
        pytest.param("REQ_INNER", "frag1.rst", 18, id="nested-need-in-fragment"),
        pytest.param("REQ_MDFRAG", "mdfrag.md", None, id="myst-include"),
        pytest.param(
            "REQ_DOC",
            "include_source_mod.py:docstring of include_source_mod.func",
            3,
            id="autodoc-docstring",
        ),
    ],
)
def test_need_node_source_in_include(
    built: dict[str, object], need_id: str, file: str, line: int | None
) -> None:
    """The node names the file docutils gives for the need (an included file, a docstring),
    as an absolute path, with the need's line in it."""
    srcdir = built["srcdir"]
    assert isinstance(srcdir, Path)
    found = built["nodes"]
    assert isinstance(found, dict)
    source, node_line = found[need_id]
    assert source is not None
    assert os.path.isabs(source), source
    assert source == str(srcdir / file)
    # the line is the need's recorded ``lineno``, as before; for MyST that number
    # differs between myst-parser releases, which is not this test's concern
    assert node_line == _needs(built)[need_id]["lineno"]
    if line is not None:
        assert node_line == line


# Guards: what does not move.


def test_need_node_source_on_host_page(built: dict[str, object]) -> None:
    """A need written on the page itself keeps that page as its node's source."""
    srcdir = built["srcdir"]
    assert isinstance(srcdir, Path)
    found = built["nodes"]
    assert isinstance(found, dict)
    assert found["REQ_HOST"] == (str(srcdir / "index.rst"), 11)


def test_add_need_with_own_line_keeps_host_page(built: dict[str, object]) -> None:
    """``add_need`` with a line of the caller's own counting names no file: its node
    keeps the page it is created on, with that line, as before."""
    srcdir = built["srcdir"]
    assert isinstance(srcdir, Path)
    found = built["nodes"]
    assert isinstance(found, dict)
    source, line = found["REQ_EXT"]
    assert source == str(srcdir / "index.rst")
    assert line == _needs(built)["REQ_EXT"]["lineno"]


def test_needs_json_location_of_fragment_need(built: dict[str, object]) -> None:
    """The need's own record is unchanged: the including page's document, with the
    need's line in the included file."""
    needs = _needs(built)
    assert (needs["REQ_FRAG1"]["docname"], needs["REQ_FRAG1"]["lineno"]) == (
        "index",
        3,
    )
    assert (needs["REQ_FRAG2"]["docname"], needs["REQ_FRAG2"]["lineno"]) == (
        "index",
        6,
    )


_ICON_LAYOUT = """
needs_layouts = {
    "iconbad": {
        "grid": "simple",
        "layout": {
            "head": [
                '<<meta_id()>> <<collapse_button("meta", collapsed="icon:nope-icon", '
                'visible="icon:nope-icon", initial=False)>>'
            ],
            "meta": ["<<meta_id()>>"],
        },
    }
}
"""


def test_layout_icon_warning_in_include(
    make_app: Callable[..., SphinxTestApp],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A warning located at the need's node, a layout's missing icon, names the
    included file and the need's line in it, not the including page."""
    srcdir = tmp_path / "src"
    files = {
        "index.rst": "Index\n=====\n\npara one\n\n.. include:: frag1.rst\n",
        "frag1.rst": (
            "frag1 para\n\n"
            ".. req:: In the fragment\n"
            "   :id: REQ_FRAG1\n"
            "   :layout: iconbad\n"
        ),
    }
    conf = 'extensions = ["sphinx_needs"]\nexclude_patterns = ["_build", "frag*"]\n'
    _write(srcdir, files, conf + _ICON_LAYOUT)
    monkeypatch.chdir(tmp_path)
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    warnings = build_warnings(app)
    assert len(warnings) == 2, warnings
    for warning in warnings:
        assert warning.startswith(
            "<srcdir>/frag1.rst:3: WARNING: Icon 'nope-icon' not found."
        ), warning


def test_layout_icon_warning_on_host_page(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """The same warning for a need on the page itself still names the page."""
    srcdir = tmp_path / "src"
    files = {
        "index.rst": (
            "Index\n=====\n\n"
            ".. req:: On the page\n"
            "   :id: REQ_HOST\n"
            "   :layout: iconbad\n"
        ),
    }
    _write(srcdir, files, 'extensions = ["sphinx_needs"]\n' + _ICON_LAYOUT)
    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.build()
    warnings = build_warnings(app)
    assert len(warnings) == 2, warnings
    for warning in warnings:
        assert warning.startswith(
            "<srcdir>/index.rst:4: WARNING: Icon 'nope-icon' not found."
        ), warning


def test_template_text_location_unchanged(
    make_app: Callable[..., SphinxTestApp], tmp_path: Path
) -> None:
    """Only the need's node moves: the text a ``pre_template`` renders for a need in an
    included file is in no file, and is still parsed as the including page's text, as
    it was before (what is located in it is located there)."""
    srcdir = tmp_path / "src"
    files = {
        "index.rst": "Index\n=====\n\npara one\n\n.. include:: frag1.rst\n",
        "frag1.rst": (
            "frag1 para\n\n"
            ".. req:: In the fragment\n"
            "   :id: REQ_FRAG1\n"
            "   :pre_template: pre\n"
        ),
        "needs_templates/pre.need": "Template text.\n",
    }
    conf = 'extensions = ["sphinx_needs"]\nexclude_patterns = ["_build", "frag*"]\n'
    _write(srcdir, files, conf)
    found: dict[str, str | None] = {}

    def collect(app: Sphinx, doctree: nodes.document) -> None:
        for node in doctree.findall(nodes.paragraph):
            found[node.astext()] = node.source
        for node in doctree.findall(Need):
            found[node["ids"][0]] = node.source

    app = make_app("html", srcdir=srcdir, freshenv=True)
    app.connect("doctree-read", collect)
    app.build()
    assert build_warnings(app) == []
    assert found["Template text."] == str(srcdir / "index.rst")
    assert found["REQ_FRAG1"] == str(srcdir / "frag1.rst")
