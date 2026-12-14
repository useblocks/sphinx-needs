"""Tests for the conformance runners' value comparison (``sphinx_needs_testkit.conformance``).

A corpus pins values as ``needs.json`` writes them, and :func:`same` is what holds a
build's value to a pin in every case-per-project runner here (the derived-field and the
field-declaration corpora). A comparison that is looser than the pin lets a case pass
for the wrong value: ``-0.0 == 0.0`` in Python, so a pin of ``-0.0`` (the corpus case
``fingerprint-defaults-compared-as-text`` holds one) could not tell a build that kept the
sign from one that dropped it. ubCode's runner compares floats bit for bit, so the two
runners must agree on what "the same float" means.

The same runners map a finding of the warning stream to its need by its location
(:func:`read_findings`); where one location holds several needs -- the needs one
``needimport`` imports -- the need is the one the finding names, never the one that
happens to be written last there.

They live in THIS suite for the reason ``test_testkit_warnings.py`` gives.
"""

from __future__ import annotations

import io
import math
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sphinx_needs_testkit.conformance import check_values, read_findings, same


@pytest.mark.parametrize(
    "actual,expected",
    [
        (0.0, -0.0),
        (-0.0, 0.0),
        ([0.0], [-0.0]),
        (1.0, 1.0000000000000002),
        (math.nan, 0.0),
        (math.inf, -math.inf),
    ],
    ids=[
        "zero-for-negative-zero",
        "negative-zero-for-zero",
        "in-a-list",
        "one-ulp-apart",
        "nan-for-zero",
        "infinities",
    ],
)
def test_floats_that_differ_in_their_bits_are_not_the_same(
    actual: Any, expected: Any
) -> None:
    assert not same(actual, expected)


@pytest.mark.parametrize(
    "actual,expected",
    [
        (-0.0, -0.0),
        (0.0, 0.0),
        (1.5, 1.5),
        (math.inf, math.inf),
        (math.nan, math.nan),
        (math.nan, -math.nan),
        ([math.nan, -0.0], [math.nan, -0.0]),
    ],
    ids=[
        "negative-zero",
        "zero",
        "plain",
        "infinity",
        "nan",
        "nan-of-either-sign",
        "in-a-list",
    ],
)
def test_floats_with_the_same_bits_and_every_nan_are_the_same(
    actual: Any, expected: Any
) -> None:
    """Every NaN is one value, as ``needs.json`` has no way to tell two NaNs apart."""
    assert same(actual, expected)


@pytest.mark.parametrize(
    "actual,expected,result",
    [
        (7, 7.0, False),
        (7.0, 7, False),
        (True, 1, False),
        (0, False, False),
        (7, 7, True),
        ("0.0", "-0.0", False),
        (None, None, True),
    ],
)
def test_everything_else_is_compared_as_before(
    actual: Any, expected: Any, result: bool
) -> None:
    """The type stays part of a number's identity, and a non-float compares with ``==``."""
    assert same(actual, expected) is result


def test_a_negative_zero_pin_fails_against_a_zero_value() -> None:
    """The issue's case, through the runner's own entry point: a ``-0.0`` pin read
    against a build that stored ``0.0`` is a problem, not a pass."""
    problems = check_values(
        {"REQ_1": {"zero": 0.0}}, {"needs": {"REQ_1": {"zero": -0.0}}}
    )
    assert problems == ["REQ_1.zero: 0.0, expected -0.0"]


#: three needs one ``needimport`` imports, at one location, modelled on the
#: field-declaration case ``parent-stated-twice-keeps-the-first-written`` but with the
#: need the (synthetic) warning names written FIRST, so that reading the last one
#: written there is wrong
_IMPORTED = {
    need_id: {"docname": "index", "lineno": 29}
    for need_id in ("R_IPAR", "R_IOTH", "R_ITWO")
}


def _stream(*records: str) -> Any:
    """A built application whose warning stream holds *records*, its sources at
    ``/src``."""
    return SimpleNamespace(
        _warning=io.StringIO("".join(f"{record}\n" for record in records)),
        srcdir=Path("/src"),
    )


def _read(app: Any, needs: Any) -> tuple[Counter[Any], list[str]]:
    return read_findings(
        app, needs, shared=frozenset({"parent_needs"}), ubcode_only=frozenset()
    )


def test_a_finding_at_a_location_of_several_needs_is_the_need_it_names() -> None:
    """The need a finding names is read from its message where its location holds more
    than one need: here the first of the three written there."""
    app = _stream(
        "/src/index.rst:29: WARNING: Need 'R_IPAR' is imported with more than one "
        "parent ('R_IOTH', 'R_ITWO'): it keeps the first, 'R_IOTH' "
        "[needs.parent_needs]"
    )
    assert _read(app, _IMPORTED) == (Counter({("parent_needs", "R_IPAR", None): 1}), [])


@pytest.mark.parametrize(
    "message",
    [
        "Something is wrong here",
        "Need 'R_OTHER' is imported with more than one parent",
        "Parent of Need 'R_IPAR' is wrong",
    ],
    ids=["names-no-need", "names-a-need-not-there", "does-not-open-with-it"],
)
def test_a_finding_at_a_location_of_several_needs_naming_none_is_unread(
    message: str,
) -> None:
    """A finding whose location holds several needs, and whose message does not open
    naming one of them, cannot be read: it fails the case rather than take one of
    them by their order."""
    record = f"/src/index.rst:29: WARNING: {message} [needs.parent_needs]"
    found, unread = _read(_stream(record), _IMPORTED)
    assert found == Counter()
    assert unread == [record.replace("/src/", "<srcdir>/")]


def test_a_finding_at_a_location_of_one_need_is_that_need() -> None:
    """A location holding one need is that need, whatever the message names."""
    needs = {"R_ONE": {"docname": "index", "lineno": 4}, **_IMPORTED}
    app = _stream(
        "/src/index.rst:4: WARNING: Something is wrong here [needs.parent_needs]"
    )
    assert _read(app, needs) == (Counter({("parent_needs", "R_ONE", None): 1}), [])
