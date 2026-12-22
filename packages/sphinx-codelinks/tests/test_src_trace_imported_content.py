"""``src-trace`` written in the content of a need ``needimport`` creates (sphinx-needs#1320).

``src-trace`` creates needs, so it is a generative directive, and sphinx-needs never runs
one in imported content: the record is the need, not the text. Its class is marked with
sphinx-needs' ``generative_directive``, so it draws nothing there, and sphinx-needs
reports it once, as ``needs.import_nested``, whether the imported need is drawn or
hidden (sphinx-needs#2658). The same directive written on the page is the control: it
traces the marker of ``doc_test/minimum_config``.
"""

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.api import get_needs_view
from sphinx_needs_testkit import build_warnings

PROJECT = Path(__file__).parent / "doc_test" / "minimum_config"
SRC_TRACE = ".. src-trace::\n   :project: src"


def _needs_json(content: str) -> str:
    record = {"id": "IMP_1", "type": "spec", "title": "Imported", "content": content}
    return json.dumps(
        {"current_version": "1", "versions": {"1": {"needs": {"IMP_1": record}}}}
    )


@pytest.mark.parametrize("where", ["page", "imported", "imported-hidden"])
def test_src_trace_in_imported_content(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp], where: str
) -> None:
    srcdir = tmp_path / "minimum_config"
    shutil.copytree(PROJECT, srcdir)
    if where == "page":
        (srcdir / "index.rst").write_text(f"Page\n====\n\n{SRC_TRACE}\n")
    else:
        (srcdir / "needs.json").write_text(_needs_json(SRC_TRACE))
        # a hidden import reports what the visible one does (sphinx-needs#2658)
        hide = "\n   :hide:" if where == "imported-hidden" else ""
        (srcdir / "index.rst").write_text(
            f"Page\n====\n\n.. needimport:: needs.json{hide}\n"
        )
    app = make_app(srcdir=srcdir, freshenv=True)
    app.build()

    needs = set(get_needs_view(app))
    nested = [w for w in build_warnings(app) if "needs.import_nested" in w]
    if where == "page":
        assert "IMPL_1" in needs
        assert nested == []
        return
    assert needs == {"IMP_1"}
    assert len(nested) == 1
    assert (
        "Directive 'src-trace' in the content of imported need 'IMP_1' was not run: "
        "a generative directive is never run in imported content"
    ) in nested[0]


def test_src_trace_is_generative() -> None:
    """``src-trace`` is marked generative by sphinx-needs' decorator: the mark a hidden
    import looks for is the one that refuses it in a visible import's content."""
    from sphinx_codelinks.sphinx_extension.directives.src_trace import (
        SourceTracingDirective,
    )
    from sphinx_needs._imported_content import is_generative

    assert is_generative(SourceTracingDirective)
