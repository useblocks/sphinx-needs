"""A mounted page's source name is its LOGICAL one, ``docname + suffix``.

sphinx-mounts stores a mounted document's absolute path in
``Project._docname_to_path``, because that is how Sphinx reads it in place, so
``env.doc2path(docname, base=False)`` returns the absolute path rather than the
srcdir-relative one its docstring promises. Every consumer that SLICES that value
by the docname's length went wrong (sphinx-needs#1974):

* the HTML builder derives ``page_source_suffix`` as ``path[len(docname):]``, so a
  theme building an edit URL from ``pagename + page_source_suffix`` (pydata's
  edit button) produced ``external/indexs/<the rest of the absolute path>``;
* ``sourcename`` was built from that suffix, so the "show source" copy landed in a
  junk directory chain under ``_sources/`` named after the build machine's path;
* the search index recorded the absolute path as the page's file name, publishing
  the build machine's directory layout in ``searchindex.js``.

The stored path stays absolute, on purpose: ``relfn2path`` (images,
``literalinclude``) and sphinx-needs' PlantUML working directory need the physical
location. So these tests pin the logical names where Sphinx and themes READ them
— the page context, ``_sources/``, the search index — and that a physical consumer
still resolves.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from sphinx_needs_testkit import warning_count
from tests.conftest import write_ubproject_toml

#: A probe extension, at the priority eager theme handlers use (pydata and
#: sphinx-book-theme compute their edit URL inside their own ``html-page-context``
#: handler at the default 500), recording what it sees for every page.
PROBE = """
def _probe(app, pagename, templatename, context, doctree):
    if "page_source_suffix" in context:
        app._probe_seen[pagename] = (
            context["page_source_suffix"],
            context.get("sourcename"),
        )


def setup(app):
    app._probe_seen = {}
    app.connect("html-page-context", _probe, priority=500)
"""


def _host(tmp_path: Path, bundle: Path, conf_extra: str = "") -> Path:
    """A host whose index toctrees the mounted bundle, mounted at ``ext``."""
    host = tmp_path / "host"
    host.mkdir()
    (host / "conf.py").write_text(
        'project = "host"\nextensions = ["sphinx_mounts"]\n'
        + textwrap.dedent(conf_extra)
        + PROBE,
        encoding="utf-8",
    )
    (host / "index.rst").write_text(
        "Host\n====\n\n.. toctree::\n\n   ext/index\n   hostpage\n", encoding="utf-8"
    )
    (host / "hostpage.rst").write_text("Host page\n=========\n", encoding="utf-8")
    write_ubproject_toml(host, [{"dir": str(bundle), "mount_at": "ext"}])
    return host


def _sources(outdir: Path) -> set[str]:
    root = outdir / "_sources"
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("builder", ["html", "dirhtml", "json", "pickle"])
def test_mounted_pages_get_logical_source_names(
    make_app, tmp_path, bundle_nested, builder
):
    """The suffix, the sourcename and the ``_sources/`` copy, as for a host page.

    ``json`` and ``pickle`` are the serialising builders: they emit the same
    event before they copy the source, so the same rewrite covers them.
    """
    host = _host(tmp_path, bundle_nested)
    app = make_app(buildername=builder, srcdir=host, freshenv=True)
    app.build()
    assert warning_count(app) == 0, app._warning.getvalue()
    outdir = Path(app.outdir)

    seen = app._probe_seen
    assert seen["ext/index"] == (".rst", "ext/index.rst.txt")
    assert seen["ext/subdir/page_a"] == (".rst", "ext/subdir/page_a.rst.txt")
    assert seen["hostpage"] == (".rst", "hostpage.rst.txt")
    # Exactly the logical copies: no junk directory chain named after the
    # bundle's absolute path.
    assert _sources(outdir) == {
        "index.rst.txt",
        "hostpage.rst.txt",
        "ext/index.rst.txt",
        "ext/subdir/page_a.rst.txt",
        "ext/subdir/page_b.rst.txt",
    }
    copied = (outdir / "_sources/ext/index.rst.txt").read_text(encoding="utf-8")
    assert copied == (bundle_nested / "index.rst").read_text(encoding="utf-8")


def test_mounted_page_links_its_logical_source(make_app, tmp_path, bundle_nested):
    """The "show source" link a theme renders from ``sourcename``."""
    host = _host(tmp_path, bundle_nested)
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    html = (Path(app.outdir) / "ext/subdir/page_a.html").read_text(encoding="utf-8")
    assert 'href="../../_sources/ext/subdir/page_a.rst.txt"' in html
    assert str(bundle_nested) not in html


@pytest.mark.parametrize(
    ("conf_extra", "expected"),
    [
        ("html_copy_source = False\n", ""),
        ('html_sourcelink_suffix = ".rst"\n', "ext/index.rst"),
        ('html_sourcelink_suffix = ".src"\n', "ext/index.rst.src"),
    ],
    ids=["no-copy", "suffix-equal", "suffix-other"],
)
def test_mounted_sourcename_honours_the_html_options(
    make_app, tmp_path, bundle_nested, conf_extra, expected
):
    """Computed exactly as Sphinx computes it for a host page."""
    host = _host(tmp_path, bundle_nested, conf_extra)
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    assert app._probe_seen["ext/index"] == (".rst", expected)
    host_expected = expected.replace("ext/index", "hostpage")
    assert app._probe_seen["hostpage"] == (".rst", host_expected)


def test_a_multi_dot_suffix_gets_the_link_suffix_appended(make_app, tmp_path):
    """``.rst.txt`` is not ``.txt``: Sphinx compares the suffixes for EQUALITY.

    So with the default ``html_sourcelink_suffix = ".txt"`` the source link of a
    ``page.rst.txt`` page is ``page.rst.txt.txt``, for a host page as for a
    mounted one. Testing that the suffix merely ends with the link suffix
    would name it ``page.rst.txt``.
    """
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "index.rst.txt").write_text("Bundle\n======\n", encoding="utf-8")
    host = _host(tmp_path, bundle, 'source_suffix = {".rst.txt": "restructuredtext"}\n')
    (host / "index.rst").rename(host / "index.rst.txt")
    (host / "hostpage.rst").rename(host / "hostpage.rst.txt")
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    assert app._probe_seen["hostpage"] == (".rst.txt", "hostpage.rst.txt.txt")
    assert app._probe_seen["ext/index"] == (".rst.txt", "ext/index.rst.txt.txt")


@pytest.mark.parametrize(
    ("builder", "index_file"),
    [("html", "searchindex.js"), ("json", "searchindex.json")],
)
def test_search_index_does_not_publish_the_machine_path(
    make_app, tmp_path, bundle_nested, builder, index_file
):
    """The search index names a mounted page by its logical file name.

    It used to carry the bundle's absolute path — the build machine's directory
    layout, published with the site.
    """
    host = _host(tmp_path, bundle_nested)
    app = make_app(buildername=builder, srcdir=host, freshenv=True)
    app.build()
    text = (Path(app.outdir) / index_file).read_text(encoding="utf-8")
    assert str(tmp_path) not in text
    assert str(bundle_nested) not in text
    payload = text
    if builder == "html":
        payload = text[text.index("(") + 1 : text.rindex(")")]
    filenames = json.loads(payload)["filenames"]
    assert sorted(filenames) == [
        "ext/index.rst",
        "ext/subdir/page_a.rst",
        "ext/subdir/page_b.rst",
        "hostpage.rst",
        "index.rst",
    ]


def test_the_physical_path_still_reaches_physical_consumers(
    make_app, tmp_path, bundle_nested
):
    """Only the names Sphinx and themes READ change; the stored path does not.

    ``relfn2path`` — every image, ``literalinclude`` and download in a mounted
    page — resolves against ``doc2path(docname, base=False)``, and sphinx-needs'
    PlantUML working directory relies on it being the physical file.
    """
    host = _host(tmp_path, bundle_nested)
    app = make_app(srcdir=host, freshenv=True)
    app.build()
    env = app.env
    assert Path(env.doc2path("ext/index", False)) == bundle_nested / "index.rst"
    _rel, absolute = env.relfn2path("subdir/page_a.rst", "ext/index")
    assert Path(absolute) == bundle_nested / "subdir" / "page_a.rst"
