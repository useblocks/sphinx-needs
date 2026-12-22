"""The test directives written in the content of a need ``needimport`` creates
(sphinx-needs#1320).

``test-file``, ``test-suite``, ``test-case`` and ``test-report`` create needs, so they are
generative directives, and sphinx-needs never runs one in imported content: the record is
the need, not the text. Each class is marked with sphinx-needs' ``generative_directive``,
so each draws nothing there, and sphinx-needs reports each once, as
``needs.import_nested``, whether the imported need is drawn or hidden
(sphinx-needs#2658). The same directives written on the page are the control: they
create their needs.
"""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs_testkit import build_warnings

CTEST = (Path(__file__).parent / "doc_test" / "utils" / "ctest.xml").read_text("utf8")

DIRECTIVES = {
    "test-file": ".. test-file:: A file\n   :file: ctest.xml\n   :id: TF_NESTED",
    "test-suite": (
        ".. test-suite:: A suite\n   :file: ctest.xml\n   :suite: Linux-c++\n"
        "   :id: TS_NESTED"
    ),
    "test-case": (
        ".. test-case:: A case\n   :file: ctest.xml\n   :suite: Linux-c++\n"
        "   :case: usage_test\n   :id: TC_NESTED"
    ),
    "test-report": ".. test-report:: A report\n   :file: ctest.xml\n   :id: TR_NESTED",
}
CONF = (
    'extensions = ["sphinx_needs", "sphinx_test_reports"]\nshow_warning_types = True\n'
)


def _needs_json() -> str:
    needs = {
        f"IMP_{n}": {
            "id": f"IMP_{n}",
            "type": "spec",
            "title": name,
            "content": text,
        }
        for n, (name, text) in enumerate(DIRECTIVES.items())
    }
    return json.dumps({"current_version": "1", "versions": {"1": {"needs": needs}}})


def _write_project(srcdir: Path, where: str) -> None:
    if where == "page":
        body = "\n\n".join(DIRECTIVES.values())
    elif where == "imported":
        body = ".. needimport:: needs.json"
    else:
        # a hidden import reports what the visible one does (sphinx-needs#2658)
        body = ".. needimport:: needs.json\n   :hide:"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(CONF)
    (srcdir / "ctest.xml").write_text(CTEST)
    (srcdir / "needs.json").write_text(_needs_json())
    (srcdir / "index.rst").write_text(f"Page\n====\n\n{body}\n")


@pytest.mark.parametrize("where", ["page", "imported", "imported-hidden"])
def test_the_test_directives_in_imported_content(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp], where: str
) -> None:
    srcdir = tmp_path / "proj"
    _write_project(srcdir, where)
    test_app = make_app(srcdir=srcdir, freshenv=True)
    test_app.build()
    needs = set(SphinxNeedsData(test_app.env).get_needs_view())
    nested = [w for w in build_warnings(test_app) if "needs.import_nested" in w]
    if where == "page":
        assert {"TF_NESTED", "TS_NESTED", "TC_NESTED"} <= needs
        assert nested == []
        return
    assert needs == {f"IMP_{n}" for n in range(len(DIRECTIVES))}
    expected = [
        f"Directive {name!r} in the content of imported need 'IMP_{n}' was not run: "
        "a generative directive is never run in imported content"
        for n, name in enumerate(DIRECTIVES)
    ]
    assert len(nested) == len(expected)
    assert all(any(e in w for w in nested) for e in expected), nested


def test_the_test_directives_are_generative() -> None:
    """The four test directives are marked generative by sphinx-needs' decorator (the
    mark a hidden import looks for is the one that refuses them in a visible import's
    content); ``test-results`` and ``test-env``, which create no need, are not."""
    from sphinx_needs._imported_content import is_generative
    from sphinx_test_reports.directives.test_case import TestCaseDirective
    from sphinx_test_reports.directives.test_env import EnvReportDirective
    from sphinx_test_reports.directives.test_file import TestFileDirective
    from sphinx_test_reports.directives.test_report import TestReportDirective
    from sphinx_test_reports.directives.test_results import TestResultsDirective
    from sphinx_test_reports.directives.test_suite import TestSuiteDirective

    assert all(
        is_generative(cls)
        for cls in (
            TestFileDirective,
            TestSuiteDirective,
            TestCaseDirective,
            TestReportDirective,
        )
    )
    assert not is_generative(TestResultsDirective)
    assert not is_generative(EnvReportDirective)
