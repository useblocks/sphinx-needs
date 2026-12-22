"""Sphinx extension: AI documentation index builder.

Generates ``ai_docs_index.json`` in the HTML output directory during every
HTML build. The file contains a structured listing of all documentation pages
with their titles, top-level section headings, and optional page summaries.

The optional ``.. page-summary::`` directive can be placed in any RST page to
attach a short prose description that is included in the index. Pages without
the directive still receive a full index entry (with an empty summary field).

Generated file format::

    {
      "version": "1.0",
      "pages": [
        {
          "rst_source_path": "_sources/basics/installation.rst.txt",
          "html_path": "basics/installation.html",
          "title": "Installation",
          "sections": ["System Requirements", "Installing via pip"],
          "summary": "Covers installation of ubCode on all platforms."
        }
      ]
    }
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from docutils import nodes
from docutils.parsers.rst import Directive
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment

__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# State Management
# ---------------------------------------------------------------------------


def _get_index_data(env: BuildEnvironment) -> dict[str, Any]:
    """Retrieve or initialize the index string structure from the build environment."""
    if not hasattr(env, "ai_docs_index_data"):
        env.ai_docs_index_data = {}  # ty: ignore[invalid-assignment]
    return env.ai_docs_index_data  # ty: ignore[missing-attribute]


# ---------------------------------------------------------------------------
# Custom node
# ---------------------------------------------------------------------------


class PageSummaryNode(nodes.General, nodes.Element):
    """Docutils node carrying the content of a ``.. page-summary::`` directive."""


# ---------------------------------------------------------------------------
# Directive
# ---------------------------------------------------------------------------


class PageSummaryDirective(Directive):
    """RST directive for providing an AI-oriented page description.

    Usage::

        .. page-summary::

            This page covers the installation of ubCode on all major platforms,
            including system requirements and VS Code extension setup.
    """

    has_content = True
    required_arguments = 0
    optional_arguments = 0

    def run(self) -> list[nodes.Node]:
        node = PageSummaryNode()
        self.state.nested_parse(self.content, self.content_offset, node)
        return [node]


# ---------------------------------------------------------------------------
# HTML visitors — suppress rendering of page-summary nodes
# ---------------------------------------------------------------------------


def visit_page_summary_node_html(_self: Any, _node: PageSummaryNode) -> None:
    raise nodes.SkipNode


def depart_page_summary_node_html(_self: Any, _node: PageSummaryNode) -> None:
    pass


# ---------------------------------------------------------------------------
# Data extraction helpers
# ---------------------------------------------------------------------------


def _top_level_sections(doctree: nodes.document) -> list[str]:
    """Return titles of direct subsections within the page's root section.

    :param doctree: The fully-resolved doctree for a page.
    :returns: List of section title strings, in document order.
    """
    root_section = next(
        (child for child in doctree.children if isinstance(child, nodes.section)),
        None,
    )
    if root_section is None:
        return []
    return [
        child[0].astext()
        for child in root_section.children
        if isinstance(child, nodes.section) and child.children
    ]


def _page_summary(doctree: nodes.document) -> str:
    """Return the text of the first ``.. page-summary::`` in the doctree.

    :param doctree: The fully-resolved doctree for a page.
    :returns: Summary text, or empty string if the directive is absent.
    """
    found = list(doctree.findall(PageSummaryNode))
    if not found:
        return ""
    return found[0].astext().strip()


def _copied_source_name(
    env: BuildEnvironment, docname: str, sourcelink_suffix: str
) -> str:
    """The name the HTML builder copies ``docname``'s source to, under ``_sources/``.

    The builder's own rule, verbatim (``StandaloneHTMLBuilder.get_doc_context``, Sphinx
    7.4 through 9.x): the source suffix is whatever ``doc2path(docname, base=False)``
    holds past the docname, and the link suffix is appended unless the source suffix
    IS it. Mirroring the rule rather than joining the source path is what keeps the
    index naming the file the site serves: for a document whose source lives outside
    ``srcdir`` -- a page sphinx-mounts reads in place -- ``doc2path(base=False)`` is
    absolute, and joining it gave ``_sources//abs/path.rst.txt``, which no site serves;
    and a source path that merely ENDS in the link suffix (``x.rst.txt`` with
    ``.txt``) still gets it appended by Sphinx.

    :param env: The build environment.
    :param docname: The document.
    :param sourcelink_suffix: ``html_sourcelink_suffix``.
    :returns: The copied source's path relative to ``_sources/``.
    """
    source_suffix = os.fspath(env.doc2path(docname, False))[len(docname) :]
    name = docname + source_suffix
    if source_suffix != sourcelink_suffix:
        name += sourcelink_suffix
    return name


def _served_source_name(
    env: BuildEnvironment, docname: str, sourcelink_suffix: str, sources_dir: Path
) -> str:
    """The name ``docname``'s source was actually copied to, under ``sources_dir``.

    :func:`_copied_source_name` is the builder's own rule, but the builder copies the
    source to whatever ``sourcename`` the page context holds AFTER ``html-page-context``
    (``StandaloneHTMLBuilder.handle_page``), and an extension may rename it there:
    sphinx-mounts gives a page it reads from outside ``srcdir`` the LOGICAL name
    ``docname + suffix`` -- the name a page at that docname in ``srcdir`` would have --
    where the rule slices an absolute path. That rename cannot be observed here: the
    event fires while pages are written (in worker processes, for a parallel write) and
    the environment is pickled before writing, so it is not on it for a page an
    incremental build does not rewrite.

    So the logical name is used when that file was copied, and the rule's otherwise.
    The two are the same for every page in ``srcdir``; for one outside it they differ,
    and only the one the builder wrote is on disk, unless a stale copy under the other
    name survives from an earlier build -- which is why the logical name is checked
    first: it is the one a renaming extension writes from now on.

    :param env: The build environment.
    :param docname: The document.
    :param sourcelink_suffix: ``html_sourcelink_suffix``.
    :param sources_dir: The builder's ``_sources`` directory in the output.
    :returns: The copied source's path relative to ``_sources/``.
    """
    rule = _copied_source_name(env, docname, sourcelink_suffix)
    filename = os.path.basename(os.fspath(env.doc2path(docname, False)))
    suffix = next(
        (s for s in getattr(env.project, "source_suffix", ()) if filename.endswith(s)),
        None,
    )
    if suffix is None:
        return rule
    logical = docname + suffix
    if suffix != sourcelink_suffix:
        logical += sourcelink_suffix
    if logical != rule and (sources_dir / logical).is_file():
        return logical
    return rule


# ---------------------------------------------------------------------------
# Sphinx event handlers
# ---------------------------------------------------------------------------


def on_env_purge_doc(_app: Sphinx, env: BuildEnvironment, docname: str) -> None:
    """Remove a document from the accumulated data when it is purged."""
    data = _get_index_data(env)
    data.pop(docname, None)


def on_env_merge_info(
    _app: Sphinx,
    env: BuildEnvironment,
    docnames: list[str],
    other: BuildEnvironment,
) -> None:
    """Merge environment data from parallel workers into the main environment."""
    data = _get_index_data(env)
    other_data = _get_index_data(other)
    for docname in docnames:
        if docname in other_data:
            data[docname] = other_data[docname]


def on_doctree_read(app: Sphinx, doctree: nodes.document) -> None:
    """Collect AI index data for a single page during the read phase.

    :param app: The Sphinx application object.
    :param doctree: The parsed document tree.
    """
    docname = app.env.docname
    data = _get_index_data(app.env)

    data[docname] = {
        "sections": _top_level_sections(doctree),
        "summary": _page_summary(doctree),
    }


def on_build_finished(app: Sphinx, exception: Exception | None) -> None:
    """Write ``ai_docs_index.json`` to the HTML output directory.

    Skipped when the build errored or this is not an HTML builder.

    :param app: The Sphinx application object.
    :param exception: The exception that caused the build to fail, or None.
    """
    if exception is not None or getattr(app.builder, "format", "") != "html":
        return

    data = _get_index_data(app.env)
    if not data:
        return

    pages = []
    html_copy_source = getattr(app.config, "html_copy_source", True)
    sourcelink_suffix = getattr(app.config, "html_sourcelink_suffix", ".txt")
    sourcename = getattr(app.builder, "sourcename", "_sources")

    for docname, doc_info in data.items():
        title_node = app.env.titles.get(docname)
        title = title_node.astext() if title_node else ""

        if html_copy_source:
            copied = _served_source_name(
                app.env, docname, sourcelink_suffix, Path(app.outdir) / sourcename
            )
            rst_source_path = f"{sourcename}/{copied}"
        else:
            rst_source_path = ""

        html_path = getattr(app.builder, "get_target_uri", lambda doc: f"{doc}.html")(
            docname
        )

        pages.append(
            {
                "rst_source_path": rst_source_path,
                "html_path": html_path,
                "title": title,
                "sections": doc_info["sections"],
                "summary": doc_info["summary"],
            }
        )

    output: dict[str, Any] = {"version": "1.0", "pages": pages}
    out_path = Path(app.outdir) / "ai_docs_index.json"
    out_path.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Extension entry point
# ---------------------------------------------------------------------------


def setup(app: Sphinx) -> dict[str, Any]:
    """Register the extension with Sphinx.

    :param app: The Sphinx application object.
    :returns: Extension metadata dict.
    """
    # Register a skip visitor for every standard Sphinx builder so that
    # PageSummaryNode is silently ignored in all non-HTML outputs.
    _skip = (visit_page_summary_node_html, depart_page_summary_node_html)
    app.add_node(
        PageSummaryNode,
        html=_skip,
        latex=_skip,
        text=_skip,
        man=_skip,
        texinfo=_skip,
        xml=_skip,
        pseudoxml=_skip,
    )
    app.add_directive("page-summary", PageSummaryDirective)
    app.connect("env-purge-doc", on_env_purge_doc)
    app.connect("env-merge-info", on_env_merge_info)
    app.connect("doctree-read", on_doctree_read)
    app.connect("build-finished", on_build_finished)
    return {
        "version": __version__,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
