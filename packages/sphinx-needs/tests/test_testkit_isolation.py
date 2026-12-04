"""The testkit plugin's guarantee that a test does not inherit docutils' parser state.

docutils keeps ONE process-wide list of nested state machines
(``RSTState.nested_sm_cache``), and Sphinx's ``include`` directive patches
``insert_input`` on whichever machine parses it when a project connects ``include-read``.
A machine that went back into that list carried the patch, and the earlier project's
handlers, into the next test that parsed with it: on sphinx 8.2,
``test_sliced_include_lines.py``'s ``[prepended]`` case followed on the same worker by
``test_needreport.py::test_a_failed_fallback_render_keeps_the_report`` failed the second,
and ``pytest-xdist``'s ``--dist worksteal`` is what produced that order. The plugin's
autouse ``_docutils_nested_state_machines_per_test`` empties the list around every test;
this file is what holds it there.

The two tests have to run in ONE session, in order, whatever ``-n``/``--dist`` the outer
run uses, so they are an inner session driven through ``pytester``. Plain docutils, no
Sphinx build: the mechanism is docutils', and the fence stays a fraction of a second.

They live in this suite for the reason ``test_testkit_warnings.py`` gives.
"""

from __future__ import annotations

import pytest

# The inner session's tests. A note's content is parsed by a NESTED state machine in
# docutils 0.21 and 0.22 alike (unlike a section's body, which 0.22 parses in place), so
# each parse leaves a machine in the cache -- the one it last pushed, `[-1]`, whatever an
# outer session left there before. The module-level parse is one made
# outside any test, at collection, which only the fixture's clearing at SETUP catches; the
# middle test leaves a machine patched the way Sphinx's `include` patches one, which the
# clearing at either end catches.
INNER_TESTS = """
from docutils.core import publish_doctree
from docutils.parsers.rst.states import RSTState

NESTED = ".. note::\\n\\n   A directive's content is parsed by a nested state machine.\\n"

publish_doctree(NESTED)


def test_starts_without_the_machine_collection_left():
    assert RSTState.nested_sm_cache == []


def test_leaves_a_patched_machine_behind():
    publish_doctree(NESTED)
    machine = RSTState.nested_sm_cache[-1]
    machine.insert_input = lambda lines, source: None


def test_starts_without_the_machine_the_test_before_left():
    assert RSTState.nested_sm_cache == []
"""


@pytest.fixture
def inner(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> pytest.Pytester:
    """A pytester whose in-process session loads only the plugins a test names.

    Without this the inner session also auto-loads every plugin installed in the
    environment, and one of them (pytest-playwright, in the default environment) refuses
    to be nested: its three tests fail before they run.
    """
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    pytester.makepyfile(test_inner=INNER_TESTS)
    return pytester


def test_no_nested_state_machine_crosses_a_test_boundary(
    inner: pytest.Pytester,
) -> None:
    with_plugin = inner.runpytest_inprocess(
        "-p", "sphinx_needs_testkit.fixtures", "-p", "no:cacheprovider"
    )
    with_plugin.assert_outcomes(passed=3)


def test_the_inner_tests_see_the_leak_without_the_plugin(
    inner: pytest.Pytester,
) -> None:
    """The control: without the plugin both boundary tests fail, so the fence above
    is not passing because docutils stopped caching. If this goes red, docutils no
    longer shares machines between parses, and the plugin's fixture can go."""
    without_plugin = inner.runpytest_inprocess("-p", "no:cacheprovider")
    without_plugin.assert_outcomes(passed=1, failed=2)
