"""A link type's look, held to the shared corpus.

``tests/fixtures/link_look_conformance.toml`` is the engine-free contract of how a
diagram draws the edges of a link type: the three properties ``line``, ``arrow`` and
``color``, read from the keys of those names and from the older keys ``style``,
``style_start`` and ``style_end``. This repository is its repository of record and ubCode
is to vendor it, so every case is a statement both tools are held to. Each case is one
project, built with the ``needs`` builder. Asserted are:

* every case's outcome -- the look of each named link type, resolved by
  :func:`~sphinx_needs._link_look.read_link_look` from the link type's keys as the build
  stores them, and the findings, as a multiset by kind and place, each one configuration
  warning of the build and no other warning made;
* the number of cases, so that a trimmed corpus is a red test rather than quietly reduced
  coverage;
* the shape of every case, so that a case without a complete expectation cannot pass by
  saying nothing;
* that the header still names this copy canonical, at its path;
* that the header defines a blank in the stylesheet corpus's own words.
"""

from __future__ import annotations

import re
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs_testkit import build_warnings
from sphinx_needs_testkit.conformance import case_files, params

CORPUS_PATH = Path(__file__).parent / "fixtures" / "link_look_conformance.toml"

#: The number of ``[[case]]`` rows the corpus carries.
#:
#: Raising it is the normal consequence of adding a case; lowering it needs a reason in
#: the commit message, and ubCode's vendored copy has to follow either way.
EXPECTED_CASE_COUNT = 36

#: The kinds of finding of the reading.
KINDS = frozenset({"value_unusable"})

#: The configuration the runner gives every case besides its ``ubproject.toml``.
CONF_PY = """\
extensions = ["sphinx_needs"]
needs_from_toml = "ubproject.toml"
"""

#: The title the runner writes as every case's document.
TITLE = "Case\n====\n\n"

#: The keys of a link type the reading is given: the three of a look, and the older four.
KEYS = ("line", "arrow", "color", "style", "style_part", "style_start", "style_end")

LINES = ("solid", "dashed", "dotted", "thick")
ARROWS = ("normal", "none", "both", "circle", "diamond")

#: A finding of the reading, as the build reports it.
FINDING = re.compile(
    r"^WARNING: the value .* of key '(?P<key>line|arrow|color)' of link type "
    r"'(?P<link>[^']*)' in '(?:needs_links|needs_extra_links|needs_types)' is not "
    r"usable \(accepted: [^)]*\); the key is unset \[needs\.config\]$",
    re.DOTALL,
)


#: Sphinx-Needs' own deprecation of ``needs_extra_links``, which ``[[needs.extra_links]]``
#: is read as: the host's, and no finding of the contract.
HOST_DEPRECATION = (
    'WARNING: Config option "needs_extra_links" is deprecated. Please use "needs_links" '
    "instead. [needs.deprecated]"
)

#: Sphinx-Needs' own word on a value of an older key that is no string: a warning about
#: the form of the configuration, which the header leaves to the host ("no other warning
#: is made by a case (but a host's own warning about the form of its configuration, such
#: as the deprecation of `[[needs.extra_links]]` in Sphinx-Needs, which is no finding of
#: this contract). A value of the older keys is never a finding"), so it is let through
#: as the deprecation is; the look it leaves is still the case's.
HOST_FORM = re.compile(
    r"^WARNING: the value .* of key '(?:"
    r"(?:style|style_part|style_start|style_end)' of link type '[^']*' in "
    r"'(?:needs_links|needs_extra_links)' is not a string \(got \w+\); it is read as "
    r"an empty string"
    r"|(?:style|style_part)' of link type '[^']*' in "
    r"'(?:needs_links|needs_extra_links)' is not a string \(got \w+\); it gives no "
    r"line and no colour, and a PlantUML needflow is given its text in the arrow's "
    r"brackets, as before"
    r") \[needs\.config\]$",
    re.DOTALL,
)


def _corpus() -> list[dict[str, Any]]:
    with CORPUS_PATH.open("rb") as handle:
        return tomllib.load(handle)["case"]


CASES = _corpus()


def test_the_corpus_still_has_every_case() -> None:
    assert len(CASES) == EXPECTED_CASE_COUNT, (
        f"{CORPUS_PATH.name} carries {len(CASES)} cases, expected "
        f"{EXPECTED_CASE_COUNT}. Adding a case means raising EXPECTED_CASE_COUNT; "
        "anything else means cases were lost."
    )


def test_every_case_name_is_unique() -> None:
    names = Counter(case["name"] for case in CASES)
    assert [name for name, count in names.items() if count > 1] == []


def test_every_case_has_a_complete_expectation() -> None:
    """Every case says why, what it builds, the findings (``[]`` for none), and the
    look of at least one link type, both edges of it."""
    for case in CASES:
        name = case["name"]
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), name
        assert set(case) <= {"name", "why", "config", "expect"}, name
        assert case["why"] and case["config"], name
        expect = case["expect"]
        assert set(expect) == {"findings", "looks"}, name
        assert expect["looks"], name
        for look in expect["looks"].values():
            assert set(look) == {"edge", "part"}, name
            assert set(look["edge"]) <= {"line", "arrow", "color"}, name
            assert set(look["part"]) <= {"arrow"}, name
            assert look["edge"].get("line", "solid") in LINES, name
            assert look["edge"].get("arrow", "none") in ARROWS, name
            assert look["part"].get("arrow", "none") in ARROWS, name
        for finding in expect["findings"]:
            assert set(finding) == {"kind", "link", "key"}, name
            assert finding["kind"] in KINDS, name
            assert finding["key"] in ("line", "arrow", "color"), name


def test_the_corpus_header_records_where_it_is_canonical() -> None:
    """ubCode's copy names this path; the header must keep saying this one is canonical."""
    header = CORPUS_PATH.read_text(encoding="utf-8")
    assert "packages/sphinx-needs/tests/fixtures/link_look_conformance.toml" in header
    assert "THIS copy is CANONICAL" in header


def test_the_blank_rule_is_the_stylesheet_corpus_rule() -> None:
    """The two corpora define a blank in the same words, so a reader of both cannot read
    them differently."""
    rule = re.compile(
        r"#   - a BLANK is one of six characters:.*?Trimming removes.*?\n", re.S
    )
    mine = rule.search(CORPUS_PATH.read_text(encoding="utf-8"))
    theirs = rule.search(
        (CORPUS_PATH.parent / "stylesheet_conformance.toml").read_text(encoding="utf-8")
    )
    assert mine is not None and theirs is not None
    assert mine.group(0) == theirs.group(0)


def _files(case: dict[str, Any]) -> list[tuple[Path, str]]:
    """The case's project: its configuration and its (empty) document."""
    return case_files({**case, "source": ""}, conf_py=CONF_PY, title=TITLE)


def _place(finding: dict[str, Any]) -> tuple[str, str, str]:
    return (finding["kind"], finding["link"], finding["key"])


@pytest.mark.parametrize(
    "test_app,case", params(CASES, files=_files), indirect=["test_app"]
)
def test_case(test_app: Any, case: dict[str, Any]) -> None:
    from sphinx_needs._link_look import read_link_look

    app = test_app
    app.build()
    schema = SphinxNeedsData(app.env).get_schema()
    expect = case["expect"]
    problems = []
    for name, expected in expect["looks"].items():
        link = schema.get_link_field(name)
        if link is None:
            problems.append(f"{name}: no such link type")
            continue
        keys = {key: getattr(link.display, key) for key in KEYS}
        look, _ = read_link_look(keys)
        edge = {
            prop: value
            for prop in ("line", "arrow", "color")
            if (value := getattr(look, prop)) is not None
        }
        part = {"arrow": look.arrow} if look.arrow is not None else {}
        if {"edge": edge, "part": part} != expected:
            problems.append(f"{name}: edge {edge}, part {part}, expected {expected}")
    # the findings, by kind and place; each one warning of the build, and no other
    warnings = build_warnings(app)
    found: Counter[tuple[str, str, str]] = Counter()
    other = []
    for warning in warnings:
        if match := FINDING.match(warning):
            found[("value_unusable", match["link"], match["key"])] += 1
        elif warning != HOST_DEPRECATION and not HOST_FORM.match(warning):
            other.append(warning)
    expected_places = Counter(_place(f) for f in expect["findings"])
    if found != expected_places:
        problems.append(
            f"findings {sorted(found.elements())}, expected "
            f"{sorted(expected_places.elements())}"
        )
    if other:
        problems.append(f"other warnings {other}")
    assert problems == [], case["why"]
