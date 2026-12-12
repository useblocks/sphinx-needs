"""Each application accepts exactly its own ``tr_extra_options`` (#2643).

The extra options used to be written into the ``option_spec`` of the three directives
that take them -- ``test-file``, ``test-suite`` and ``test-case`` -- which are class
attributes shared by every application in the process, and nothing took them out again.
An application that configured none kept whatever an earlier one had registered, so a
second build in one process (a test suite, a tool running several builds) accepted an
option its own configuration does not have. ``test-report``, ``test-results`` and
``test-env`` take no extra options, so they are not pinned here.

Every pin builds two projects one after the other in ONE process, the way a test suite
does. Between the two, docutils' directive registry is either cleaned up as
``SphinxTestApp.cleanup`` does at a fixture's teardown (and ``sphinx-build`` through
``docutils_namespace``), or left as the first build left it, as two bare
``Sphinx(...)`` calls leave it.

A refused option is docutils' own directive error, ``Error in "test-file" directive:
unknown option: "foo".``, and the directive then creates no need.
"""

import io
import re

import pytest

from sphinx_needs.data import SphinxNeedsData
from sphinx_test_reports.directives.test_case import TestCaseDirective
from sphinx_test_reports.directives.test_file import TestFileDirective
from sphinx_test_reports.directives.test_suite import TestSuiteDirective

REPORT = (
    b'<testsuites><testsuite name="s1" tests="1">'
    b'<testcase classname="c1" name="t1" time="0.5"/>'
    b"</testsuite></testsuites>"
)

#: every directive that takes extra options, with the id prefix of its need
KINDS = (("test-file", "TF"), ("test-suite", "TS"), ("test-case", "TC"))


def _page(options):
    """One test-file, test-suite and test-case per option, each setting it to ``x``; the
    ids are ``TF_FOO``, ``TS_FOO``, ``TC_FOO`` for ``foo``."""
    body = []
    for option in options:
        upper = option.upper()
        body.append(
            f".. test-file:: F {option}\n   :id: TF_{upper}\n   :file: r.xml\n"
            f"   :{option}: x\n\n"
            f".. test-suite:: S {option}\n   :id: TS_{upper}\n   :file: r.xml\n"
            f"   :suite: s1\n   :{option}: x\n\n"
            f".. test-case:: C {option}\n   :id: TC_{upper}\n   :file: r.xml\n"
            f"   :suite: s1\n   :case: t1\n   :{option}: x\n\n"
        )
    return "Probe\n=====\n\n" + "".join(body)


@pytest.fixture(params=["cleanup", "nothing"])
def build(request, make_app, tmp_path, clean_docutils_registry):
    """Build a project with ``extras`` as its ``tr_extra_options`` and a page setting each
    of ``options``; return ``(needs, warnings)``. After the build, the registry is
    cleaned up or not, by the parameter."""
    count = 0

    def build(extras, options):
        nonlocal count
        count += 1
        src = tmp_path / f"src{count}"
        src.mkdir()
        conf = 'extensions = ["sphinx_needs", "sphinx_test_reports"]\n'
        if extras is not None:
            conf += f"tr_extra_options = {extras!r}\n"
        (src / "conf.py").write_text(conf, encoding="utf-8")
        (src / "r.xml").write_bytes(REPORT)
        (src / "index.rst").write_text(_page(options), encoding="utf-8")
        warning = io.StringIO()
        app = make_app("html", srcdir=src, warning=warning, freshenv=True)
        app.build()
        needs = dict(SphinxNeedsData(app.env).get_needs_view())
        if request.param == "cleanup":
            app.cleanup()
        return needs, warning.getvalue()

    return build


def _unknown(warnings, kind, option):
    return re.search(
        rf'Error in "{kind}" directive:\s+unknown option: "{option}"', warnings
    )


def assert_refused(needs, warnings, option):
    for kind, prefix in KINDS:
        assert _unknown(warnings, kind, option), (kind, warnings)
        assert f"{prefix}_{option.upper()}" not in needs, kind


def assert_accepted(needs, warnings, option):
    for kind, prefix in KINDS:
        assert not _unknown(warnings, kind, option), (kind, warnings)
        assert needs[f"{prefix}_{option.upper()}"][option] == "x", kind


def test_an_application_without_extra_options_refuses_one_an_earlier_build_had(build):
    needs, warnings = build(["foo"], ["foo"])
    assert_accepted(needs, warnings, "foo")
    needs, warnings = build(None, ["foo"])
    assert_refused(needs, warnings, "foo")


def test_an_application_accepts_its_extra_option_after_a_build_without_it(build):
    needs, warnings = build(None, ["foo"])
    assert_refused(needs, warnings, "foo")
    needs, warnings = build(["foo"], ["foo"])
    assert_accepted(needs, warnings, "foo")


def test_an_application_accepts_its_own_extra_options_and_no_earlier_ones(build):
    needs, warnings = build(["foo"], ["foo"])
    assert_accepted(needs, warnings, "foo")
    needs, warnings = build(["bar"], ["foo", "bar"])
    assert_refused(needs, warnings, "foo")
    assert_accepted(needs, warnings, "bar")


def test_the_directive_classes_keep_their_own_options(build):
    """Nothing of an application's configuration is written into the directive classes
    themselves, which outlive it."""
    own = {
        cls: dict(cls.option_spec or {})
        for cls in (TestFileDirective, TestSuiteDirective, TestCaseDirective)
    }
    build(["foo"], ["foo"])
    for cls, spec in own.items():
        assert cls.option_spec == spec, cls
        assert type(cls.option_spec) is dict, cls
