"""The resolved model, held to the shared conformance corpus.

``tests/fixtures/resolved_model_conformance.toml`` is the record of the resolved model
:func:`~sphinx_needs.api.get_resolved_model` prints. This repository is its repository of
record and ubCode vendors it, so every case is a statement both tools are held to. Each
case is one project, built with the ``needs`` builder, and its model, printed in a
``build-finished`` handler, is compared with the case's ``model`` value for value, an
integer and a float distinct, once the excluded names are taken out of both.

Two more checks are this runner's own code, never the printer's, for every case:

* (i) ``defaults`` is what the rules derive from ``declarations``: for each type, each
  field and link type it has, read from the type's entry, else the project-wide one, that
  has a literal ``default`` and no ``predicates``, ``default_computed`` or ``derive``, and
  whose project-wide declaration writes no ``derive_by_type``;
* (ii) for every need type and every field and link type it has, the type's entry, else
  the project-wide one (its ``derive_by_type`` set aside), read from the printed model,
  equals the printer's serialisation of that ONE entry applied to the effective
  declaration on that type (with the type's typed counts and the rule in force on it).
  This proves that leaving out the entries a type shares with the project loses nothing,
  and only that: the serialisation of one entry is proven by ubCode printing the same
  cases, not here.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs._resolved_model import _Printer, get_resolved_model
from sphinx_needs.config import NeedsSphinxConfig
from sphinx_needs.data import SphinxNeedsData, _model_sources_of_this_build
from sphinx_needs_testkit.conformance import case_files, params, same
from ub_project import loads_toml

CORPUS_PATH = Path(__file__).parent / "fixtures" / "resolved_model_conformance.toml"

#: The number of ``[[case]]`` rows the corpus carries.
#:
#: Raising it is the normal consequence of adding a case; lowering it needs a reason in
#: the commit message, and ubCode's vendored copy has to follow either way.
EXPECTED_CASE_COUNT = 28

#: The configuration the runner gives every case besides its ``ubproject.toml``.
CONF_PY = """\
extensions = ["sphinx_needs"]
needs_from_toml = "ubproject.toml"
"""

#: The title of the one document every case has: a case has no source of its own.
TITLE = "Case\n====\n"

#: The keys of a field's entry, and of a link type's, that are always written (M3).
FIELD_ALWAYS = frozenset({"schema", "nullable"})
LINK_ALWAYS = frozenset(
    {"schema", "summary", "copy", "parse_conditions", "allow_dead_links", "points_to"}
)
#: What keeps a field or link type out of ``defaults`` on a type (M18).
RULED = ("predicates", "default_computed", "derive")


def _corpus() -> dict[str, Any]:
    with CORPUS_PATH.open("rb") as handle:
        return tomllib.load(handle)


CORPUS = _corpus()
CASES: list[dict[str, Any]] = CORPUS["case"]
EXCLUDED: Mapping[str, list[str]] = CORPUS["excluded"]


def test_the_corpus_still_has_every_case() -> None:
    assert len(CASES) == EXPECTED_CASE_COUNT, (
        f"{CORPUS_PATH.name} carries {len(CASES)} cases, expected "
        f"{EXPECTED_CASE_COUNT}. Adding a case means raising EXPECTED_CASE_COUNT; "
        "anything else means cases were lost."
    )


def test_the_corpus_header_records_where_it_is_canonical() -> None:
    """ubCode's copy names this path; the header must keep saying this one is canonical,
    and name every excluded name the runners apply."""
    header = CORPUS_PATH.read_text(encoding="utf-8")
    assert (
        "packages/sphinx-needs/tests/fixtures/resolved_model_conformance.toml" in header
    )
    assert "THIS copy is CANONICAL" in header
    for name in (*EXCLUDED["fields"], *EXCLUDED["link_type_keys"]):
        assert f"`{name}`" in header, name


def test_every_case_name_is_unique() -> None:
    names = Counter(case["name"] for case in CASES)
    assert [name for name, count in names.items() if count > 1] == []


def test_every_case_has_a_complete_expectation() -> None:
    """Every case says why, what it configures and the model it expects, in canonical
    JSON, free of the excluded names; its configuration carries no section that makes one
    tool declare what the other does not; a ``same_as`` or ``differs_from`` names an
    earlier case, whose model it equals, or does not."""
    models: dict[str, Any] = {}
    for case in CASES:
        name = case["name"]
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), name
        assert set(case) <= {
            "name",
            "why",
            "config",
            "files",
            "model",
            "same_as",
            "differs_from",
        }, name
        assert case["why"] and case["config"] and case["model"], name
        config = loads_toml(case["config"], name)
        assert "test_reports" not in config and "codelinks" not in config, name
        model = json.loads(case["model"])
        assert (
            case["model"]
            == json.dumps(model, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
        ), f"{name}: the model is not in its canonical form"
        assert set(model) == {"declarations", "defaults", "presentation"}, name
        assert _excluded_matches(model) == set(), name
        # compared as every case is, type-strictly: ``==`` would make ``1`` and ``1.0``,
        # ``true`` and ``1``, one value
        if (other := case.get("same_as")) is not None:
            assert other in models, (name, other)
            assert differences(model, models[other]) == [], (name, other)
        if (other := case.get("differs_from")) is not None:
            assert other in models, (name, other)
            assert differences(model, models[other]) != [], (name, other)
        models[name] = model


def _files(case: Mapping[str, Any]) -> list[tuple[Path, str]]:
    """The case's project: its configuration, one document, and the file it extends."""
    return case_files({**case, "source": ""}, conf_py=CONF_PY, title=TITLE)


def _excluded_places(model: dict[str, Any]) -> list[tuple[dict[str, Any], str, str]]:
    """Each place an excluded name can be found in *model*: the mapping, the key, and the
    name of the set it stands for."""
    places: list[tuple[dict[str, Any], str, str]] = []
    declarations = model["declarations"]
    types = declarations["types"].values()
    for name in EXCLUDED["fields"]:
        places.append((declarations["fields"], name, name))
        places.extend((t.get("fields", {}), name, name) for t in types)
        places.extend((d["fields"], name, name) for d in model["defaults"].values())
    for path in EXCLUDED["link_type_keys"]:
        link, key = path.split(".")
        places.append((declarations["link_types"].get(link, {}), key, path))
        places.extend((t.get("links", {}).get(link, {}), key, path) for t in types)
    return places


def _excluded_matches(model: dict[str, Any]) -> set[str]:
    """The excluded names *model* holds somewhere."""
    return {name for where, key, name in _excluded_places(model) if key in where}


def _without_excluded(model: dict[str, Any]) -> dict[str, Any]:
    """*model* without the excluded names, a type's ``fields`` left empty by them gone."""
    model = json.loads(json.dumps(model))
    for where, key, _name in _excluded_places(model):
        where.pop(key, None)
    for entry in model["declarations"]["types"].values():
        if "fields" in entry and not entry["fields"]:
            del entry["fields"]
    return model


def differences(actual: Any, expected: Any, path: str = "$") -> list[str]:
    """Where *actual* and *expected* differ, value for value: a mapping key by key, a
    list item by item, a number with its type (``3`` is not ``3.0``)."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return [f"{path}: {actual!r}, expected a mapping"]
        problems = [f"{path}.{key}: missing" for key in expected if key not in actual]
        problems += [
            f"{path}.{key}: unexpected" for key in actual if key not in expected
        ]
        for key in expected:
            if key in actual:
                problems += differences(actual[key], expected[key], f"{path}.{key}")
        return problems
    if isinstance(expected, list) and isinstance(actual, list):
        if len(actual) != len(expected):
            return [f"{path}: {actual!r}, expected {expected!r}"]
        problems = []
        for index, (a, e) in enumerate(zip(actual, expected, strict=True)):
            problems += differences(a, e, f"{path}[{index}]")
        return problems
    if not same(actual, expected):
        return [f"{path}: {actual!r}, expected {expected!r}"]
    return []


@pytest.mark.parametrize(
    ("actual", "expected"),
    [(3, 3.0), (3.0, 3), (True, 1), (1, True), (False, 0), ([1], [1.0])],
)
def test_the_comparison_tells_numbers_of_two_types_apart(
    actual: Any, expected: Any
) -> None:
    """The runner's comparison is the corpus's (M2): an integer is not a float, nor a
    boolean an integer, wherever they sit."""
    assert differences(actual, expected) != []
    assert differences({"k": [actual]}, {"k": [expected]}) != []


def check_defaults(model: Mapping[str, Any]) -> list[str]:
    """(i): ``defaults`` against what M17 and M18 derive from ``declarations``."""
    declarations = model["declarations"]
    derived: dict[str, Any] = {}
    for need_type, entry in declarations["types"].items():
        derived[need_type] = {}
        for table, wide_table in (("fields", "fields"), ("links", "link_types")):
            values: dict[str, Any] = {}
            wide = declarations[wide_table]
            own = entry.get(table, {})
            for name in sorted({*wide, *own}):
                read = own.get(name, wide.get(name))
                if any(k in read for k in RULED) or "derive_by_type" in wide.get(
                    name, {}
                ):
                    continue
                if "default" in read:
                    values[name] = read["default"]
            derived[need_type][table] = values
    return [
        f"(i) defaults{problem.removeprefix('$')}"
        for problem in differences(model["defaults"], derived)
    ]


def check_entries(
    model: Mapping[str, Any], expected: Mapping[str, Mapping[str, Any]]
) -> list[str]:
    """(ii): per need type, each field's and link type's entry read from the model (the
    type's, else the project-wide one without ``derive_by_type``) against *expected*, the
    printer's serialisation of that one entry on that type."""
    declarations = model["declarations"]
    problems = []
    for need_type, entries in expected.items():
        type_entry = declarations["types"].get(need_type, {})
        for name, entry in entries.items():
            kind = entry["kind"]
            table, wide_table = (
                ("links", "link_types") if kind == "link" else ("fields", "fields")
            )
            read = type_entry.get(table, {}).get(name)
            if (
                read is None
                and (wide := declarations[wide_table].get(name)) is not None
            ):
                read = {k: v for k, v in wide.items() if k != "derive_by_type"}
            if read is None:
                problems.append(f"(ii) {need_type}.{name}: no entry to read")
                continue
            problems += [
                f"(ii) {need_type}.{table}.{name}{problem.removeprefix('$')}"
                for problem in differences(read, entry["entry"])
            ]
        for table in ("fields", "links"):
            for name in type_entry.get(table, {}):
                if name not in entries:
                    problems.append(
                        f"(ii) {need_type}.{table}.{name}: the type has none"
                    )
    return problems


def check_shape(model: Mapping[str, Any]) -> list[str]:
    """The always-written keys of every entry (M3), and no ``null`` anywhere."""
    problems = []

    def nulls(node: Any, path: str) -> None:
        if node is None:
            problems.append(f"{path}: null")
        elif isinstance(node, dict):
            for key, value in node.items():
                nulls(value, f"{path}.{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                nulls(value, f"{path}[{index}]")

    nulls(model, "$")
    declarations = model["declarations"]
    entries = [
        (f"fields.{n}", e, FIELD_ALWAYS) for n, e in declarations["fields"].items()
    ] + [
        (f"link_types.{n}", e, LINK_ALWAYS)
        for n, e in declarations["link_types"].items()
    ]
    for need_type, entry in declarations["types"].items():
        entries += [
            (f"types.{need_type}.fields.{n}", e, FIELD_ALWAYS)
            for n, e in entry.get("fields", {}).items()
        ]
        entries += [
            (f"types.{need_type}.links.{n}", e, LINK_ALWAYS)
            for n, e in entry.get("links", {}).items()
        ]
    for where, entry, always in entries:
        if missing := sorted(always - set(entry)):
            problems.append(f"{where}: missing {missing}")
        if always is LINK_ALWAYS and not (
            "derive" in entry or "default" in entry or "default_computed" in entry
        ):
            problems.append(f"{where}: neither a default nor a rule")
        if entry.get("description") == "":
            problems.append(f"{where}: an empty description")
    return problems


def _observe(app: Any) -> dict[str, Any]:
    """The printed model, and per need type the printer's serialisation of each entry
    the type has, from the effective declaration on it (for (ii))."""
    schema = SphinxNeedsData(app.env).get_schema()
    sources = _model_sources_of_this_build(app)
    assert sources is not None
    printer = _Printer(schema, NeedsSphinxConfig(app.config), sources)
    entries: dict[str, dict[str, Any]] = {}
    for need_type in NeedsSphinxConfig(app.config).types:
        name_of_type = need_type["directive"]
        view = schema.for_type(name_of_type)
        entries[name_of_type] = {
            field.name: {
                "kind": field.kind,
                "entry": printer.entry(name_of_type, field.name),
            }
            for field in view.iter_all_fields()
            if view.declares(field.name)
        }
    return {"model": get_resolved_model(app), "entries": entries}


@pytest.mark.parametrize(
    "test_app,case", params(CASES, files=_files), indirect=["test_app"]
)
def test_case(test_app: Any, case: dict[str, Any]) -> None:
    app = test_app
    seen: dict[str, Any] = {}

    def observe(app: Any, exception: Exception | None) -> None:
        if exception is None:
            seen.update(_observe(app))

    # before sphinx-needs forgets this build's schema (build-finished, priority 10000)
    app.connect("build-finished", observe, priority=500)
    app.build()
    model = seen["model"]
    problems = [
        f"the excluded name {name!r} matches nothing in the printed model"
        for name in (*EXCLUDED["fields"], *EXCLUDED["link_type_keys"])
        if name not in _excluded_matches(model)
    ]
    problems += differences(_without_excluded(model), json.loads(case["model"]))
    problems += check_defaults(model)
    problems += check_entries(model, seen["entries"])
    problems += check_shape(model)
    assert problems == [], case["why"]
