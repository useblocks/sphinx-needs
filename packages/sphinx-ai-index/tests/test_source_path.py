"""``rst_source_path`` names the file Sphinx actually copied under ``_sources/``.

ubCode fetches every page body from ``{base}/{rst_source_path}``, so the field is only
useful if the site serves that path (``design/json-contract.md``). The extension used to
build it from ``doc2path(docname, base=False)``, which is the source path relative to
``srcdir`` for an ordinary page -- but ABSOLUTE for a page whose source lives outside
``srcdir`` (sphinx-mounts reads such pages in place), giving ``_sources//abs/path.rst.txt``:
a path no site serves and that ubCode refuses as unsafe. It now derives the name exactly as
Sphinx's HTML builder derives the ``sourcename`` it copies the source to, so the two cannot
disagree.

No sphinx-mounts here: a page outside ``srcdir`` is simulated by a few-line ``Project``
subclass in the test project's own ``conf.py``.
"""

import io
import json
from pathlib import Path
from typing import Any

import pytest
from sphinx.application import Sphinx

#: An extension whose project registers one document, ``ext/page``, at an absolute path
#: outside ``srcdir`` -- the shape a mounted page has. ``{external}`` is substituted. It
#: is a module of its own rather than code in ``conf.py``, because the project is pickled
#: with the environment and its class has to be importable by name.
_EXTERNAL_PAGE_EXTENSION = """\
from pathlib import Path

import sphinx
from sphinx.project import Project

_EXTERNAL = {external!r}
_KEY = str if sphinx.version_info < (8, 0) else Path


class ExternalProject(Project):
    def discover(self, exclude_paths=(), include_paths=("**",)):
        docs = super().discover(exclude_paths, include_paths)
        key = _KEY(_EXTERNAL)
        self.docnames.add("ext/page")
        self._docname_to_path["ext/page"] = key
        self._path_to_docname[key] = "ext/page"
        docs.add("ext/page")
        return docs


def _install(app):
    project = ExternalProject(app.srcdir, app.config.source_suffix)
    app.project = project
    app.env.project = project


def setup(app):
    app.connect("builder-inited", _install)
"""

#: Unique, because ``sys.modules`` outlives a ``Sphinx`` application.
_EXTENSION_MODULE = "ai_index_test_external_page"


def _build(srcdir: Path, tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    outdir = tmp_path / "_build" / "html"
    app = Sphinx(
        srcdir=str(srcdir),
        confdir=str(srcdir),
        outdir=str(outdir),
        doctreedir=str(tmp_path / "_build" / ".doctrees"),
        buildername="html",
        status=io.StringIO(),
        warning=io.StringIO(),
    )
    app.build()
    index = json.loads((outdir / "ai_docs_index.json").read_text(encoding="utf-8"))
    return outdir, {page["html_path"]: page for page in index["pages"]}


def _assert_served(outdir: Path, rst_source_path: str) -> None:
    """The consumer's two requirements: a safe site-relative path, and one served."""
    assert rst_source_path.startswith("_sources/"), rst_source_path
    assert "//" not in rst_source_path, rst_source_path
    assert ".." not in rst_source_path.split("/"), rst_source_path
    assert (outdir / rst_source_path).is_file(), (
        f"{rst_source_path} is not a file Sphinx copied; it copied "
        f"{sorted(p.relative_to(outdir).as_posix() for p in (outdir / '_sources').rglob('*') if p.is_file())}"
    )


def test_a_page_outside_srcdir_names_the_source_sphinx_serves(tmp_path: Path) -> None:
    external = tmp_path / "elsewhere" / "page.rst"
    external.parent.mkdir()
    external.write_text("External\n========\n\nEXTERNAL_MARKER\n", encoding="utf-8")
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / f"{_EXTENSION_MODULE}.py").write_text(
        _EXTERNAL_PAGE_EXTENSION.format(external=str(external)), encoding="utf-8"
    )
    (srcdir / "conf.py").write_text(
        "import os, sys\n"
        "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
        "project = 'external'\n"
        f"extensions = ['sphinx_ai_index', {_EXTENSION_MODULE!r}]\n"
        "html_theme = 'alabaster'\n",
        encoding="utf-8",
    )
    (srcdir / "index.rst").write_text(
        "Host\n====\n\n.. toctree::\n\n   ext/page\n", encoding="utf-8"
    )

    outdir, pages = _build(srcdir, tmp_path)

    page = pages["ext/page.html"]
    _assert_served(outdir, page["rst_source_path"])
    assert "EXTERNAL_MARKER" in (outdir / page["rst_source_path"]).read_text(
        encoding="utf-8"
    )
    _assert_served(outdir, pages["index.html"]["rst_source_path"])
    assert pages["index.html"]["rst_source_path"] == "_sources/index.rst.txt"


#: What sphinx-mounts adds for such a page (its ``_on_html_page_context``): the page's
#: source suffix and ``sourcename`` are rewritten to the LOGICAL name, ``docname +
#: suffix``, before the builder copies the source, so Sphinx copies it to
#: ``_sources/ext/page.rst.txt`` -- not to the name its own rule slices out of the
#: absolute path.
_LOGICAL_SOURCENAME_HANDLER = """

def _logical(app, pagename, templatename, context, doctree):
    if pagename == "ext/page" and "page_source_suffix" in context:
        context["page_source_suffix"] = ".rst"
        context["sourcename"] = "ext/page.rst.txt"


def setup(app):
    app.connect("builder-inited", _install)
    app.connect("html-page-context", _logical, priority=100)
"""


def test_a_page_whose_sourcename_an_extension_rewrote(tmp_path: Path) -> None:
    """The index names the file the site serves when the copy was renamed.

    sphinx-mounts gives a mounted page its logical ``sourcename`` in the page context,
    so Sphinx copies the source to ``_sources/ext/page.rst.txt``. Sphinx's rule applied
    to ``doc2path`` would still slice the absolute path and name a file that was never
    written, and ubCode would 404 the page.
    """
    external = tmp_path / "elsewhere" / "page.rst"
    external.parent.mkdir()
    external.write_text("External\n========\n\nEXTERNAL_MARKER\n", encoding="utf-8")
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    module = f"{_EXTENSION_MODULE}_logical"
    extension = _EXTERNAL_PAGE_EXTENSION.format(external=str(external))
    extension = extension.replace(
        'def setup(app):\n    app.connect("builder-inited", _install)\n',
        _LOGICAL_SOURCENAME_HANDLER,
    )
    (srcdir / f"{module}.py").write_text(extension, encoding="utf-8")
    (srcdir / "conf.py").write_text(
        "import os, sys\n"
        "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
        "project = 'external'\n"
        f"extensions = ['sphinx_ai_index', {module!r}]\n"
        "html_theme = 'alabaster'\n",
        encoding="utf-8",
    )
    (srcdir / "index.rst").write_text(
        "Host\n====\n\n.. toctree::\n\n   ext/page\n", encoding="utf-8"
    )

    outdir, pages = _build(srcdir, tmp_path)

    page = pages["ext/page.html"]
    assert page["rst_source_path"] == "_sources/ext/page.rst.txt"
    _assert_served(outdir, page["rst_source_path"])
    assert "EXTERNAL_MARKER" in (outdir / page["rst_source_path"]).read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("source_suffix", "filename", "sourcelink_suffix", "expected"),
    [
        pytest.param(
            ".rst", "index.rst", ".txt", "_sources/index.rst.txt", id="default"
        ),
        pytest.param(
            ".txt",
            "index.txt",
            ".txt",
            "_sources/index.txt",
            id="suffix-is-link-suffix",
        ),
        # The source path ENDS in the link suffix without its suffix BEING it: Sphinx
        # still appends, and the index has to name what Sphinx wrote.
        pytest.param(
            ".rst.txt",
            "index.rst.txt",
            ".txt",
            "_sources/index.rst.txt.txt",
            id="ends-in-link-suffix",
        ),
        pytest.param(
            ".rst", "index.rst", "", "_sources/index.rst", id="empty-link-suffix"
        ),
    ],
)
def test_the_name_follows_sphinx_sourcename_rule(
    tmp_path: Path,
    source_suffix: str,
    filename: str,
    sourcelink_suffix: str,
    expected: str,
) -> None:
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        "project = 'suffixes'\n"
        "extensions = ['sphinx_ai_index']\n"
        "html_theme = 'alabaster'\n"
        f"source_suffix = {{{source_suffix!r}: 'restructuredtext'}}\n"
        f"html_sourcelink_suffix = {sourcelink_suffix!r}\n",
        encoding="utf-8",
    )
    (srcdir / filename).write_text("Page\n====\n\nBody.\n", encoding="utf-8")

    outdir, pages = _build(srcdir, tmp_path)

    assert pages["index.html"]["rst_source_path"] == expected
    _assert_served(outdir, expected)
