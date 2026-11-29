"""The stylesheet of ``needs_styles``, held to the shared resolution corpus.

``tests/fixtures/stylesheet_conformance.toml`` is the engine-free contract of the
stylesheet: which classes a need's ``style`` names, the look of the need's node they give,
and what reading the stylesheet reports. This repository is its repository of record and
ubCode is to vendor it, so every case is a statement both tools are held to. Each case is
one project, built with the ``needs`` builder, and three things are asserted:

* every case's outcome -- the look of each named need, resolved from its ``style`` as
  ``needs.json`` writes it, and the findings, as a multiset by kind and place, each one
  configuration warning of the build and no other warning made;
* the number of cases, so that a trimmed corpus is a red test rather than quietly reduced
  coverage;
* the shape of every case, so that a case without a complete expectation cannot pass by
  saying nothing.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs._styles import NodeLook, read_stylesheet, resolve_node_look
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs_testkit import build_warnings
from sphinx_needs_testkit.conformance import case_files, params

CORPUS_PATH = Path(__file__).parent / "fixtures" / "stylesheet_conformance.toml"

#: The number of ``[[case]]`` rows the corpus carries.
#:
#: Raising it is the normal consequence of adding a case; lowering it needs a reason in
#: the commit message, and ubCode's vendored copy has to follow either way.
EXPECTED_CASE_COUNT = 32

#: The kinds of finding of the reading.
KINDS = frozenset(
    {
        "styles_type",
        "class_name",
        "entry_type",
        "target_unknown",
        "target_type",
        "property_unknown",
        "value_unusable",
    }
)

#: The configuration the runner gives every case besides its ``ubproject.toml``.
CONF_PY = """\
extensions = ["sphinx_needs"]
needs_from_toml = "ubproject.toml"
needs_build_json = True
"""

#: The title the runner puts above every case's ``source``.
TITLE = "Case\n====\n\n"

#: Sphinx's own warning about a confval of a type other than its default's, which a
#: ``styles`` that is no table also gets: Sphinx's, not a finding of the contract.
SPHINX_TYPE_CHECK = re.compile(r"WARNING: The config value `needs_styles' has type ")

#: The properties of a node look, in the order a look lists them.
PROPERTIES = ("fill", "text", "border", "shape")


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
    """Every case says why, what it builds, the findings (``[]`` for none), and at least
    one look."""
    for case in CASES:
        name = case["name"]
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), name
        assert set(case) <= {"name", "why", "config", "source", "expect"}, name
        assert case["why"] and case["config"] and case["source"], name
        expect = case["expect"]
        assert set(expect) == {"findings", "looks"}, name
        assert expect["looks"], name
        for look in expect["looks"].values():
            assert set(look) <= set(PROPERTIES), name
        for finding in expect["findings"]:
            assert set(finding) <= {"kind", "class", "target", "property"}, name
            assert finding["kind"] in KINDS, name


def test_the_corpus_header_records_where_it_is_canonical() -> None:
    """ubCode's copy names this path; the header must keep saying this one is canonical."""
    header = CORPUS_PATH.read_text(encoding="utf-8")
    assert "packages/sphinx-needs/tests/fixtures/stylesheet_conformance.toml" in header
    assert "THIS copy is CANONICAL" in header


def _files(case: dict[str, Any]) -> list[tuple[Path, str]]:
    """The case's project: its configuration and its document."""
    return case_files(case, conf_py=CONF_PY, title=TITLE)


def look_of(look: NodeLook) -> dict[str, str]:
    """A look as the corpus writes it: the properties set."""
    return {
        name: value for name in PROPERTIES if (value := getattr(look, name)) is not None
    }


def _place(finding: dict[str, Any]) -> tuple[str | None, ...]:
    return tuple(finding.get(key) for key in ("kind", "class", "target", "property"))


@pytest.mark.parametrize(
    "test_app,case", params(CASES, files=_files), indirect=["test_app"]
)
def test_case(test_app: Any, case: dict[str, Any]) -> None:
    app = test_app
    app.build()
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    needs = data["versions"][data["current_version"]]["needs"]
    styles = NeedsSphinxConfig(app.config).styles
    expect = case["expect"]
    problems = []
    for need_id, expected in expect["looks"].items():
        if need_id not in needs:
            problems.append(f"{need_id}: no such need")
            continue
        found = look_of(resolve_node_look(needs[need_id]["style"], styles))
        if found != expected:
            problems.append(f"{need_id}: {found}, expected {expected}")
    # the findings, by kind and place; each must be one warning of the build
    _looks, findings = read_stylesheet(styles)
    found_places = Counter(
        (f.kind, f.class_name, f.target, f.property) for f in findings
    )
    expected_places = Counter(_place(f) for f in expect["findings"])
    if found_places != expected_places:
        problems.append(
            f"findings {sorted(found_places.elements(), key=str)}, expected "
            f"{sorted(expected_places.elements(), key=str)}"
        )
    # Sphinx's own check of a confval's type is Sphinx's, and no finding of the contract
    warnings = [w for w in build_warnings(app) if not SPHINX_TYPE_CHECK.match(w)]
    reported = [f"WARNING: {f.message} [needs.config]" for f in findings]
    if sorted(warnings) != sorted(reported):
        problems.append(f"warnings {warnings}, expected {reported}")
    assert problems == [], case["why"]
