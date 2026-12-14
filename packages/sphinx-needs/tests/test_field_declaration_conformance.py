"""Fields per need type, held to the shared conformance corpus.

``tests/fixtures/field_declaration_conformance.toml`` is the executable half of the
"Fields per need type" documentation. This repository is its repository of record and
ubCode vendors it, so every case is a statement both tools are held to. Each case is one
project, built with the ``needs`` builder, and three things are asserted:

* every case's outcome -- the pinned values, as ``needs.json`` writes them (type
  included), with its schema's defaults merged under each record where the version says
  it left them out (``needs_defaults_removed``), as a reader reads them,
  the fields pinned as unset, the fields pinned as absent, the needs pinned as not
  created, the fields a written record pinned as leaving out, the pinned keys of a
  field's schema, the pinned ``points_to`` of each (need type, link type) pair, read
  through the schema's one resolver (``FieldsSchema.points_to``), and the findings of
  the per-type declaration contract and of the one-parent rule, as a multiset (with the
  severity of a need failing its type's declaration where a pin gives one);
* the number of cases, so that a trimmed corpus is a red test rather than quietly reduced
  coverage;
* the shape of every case, so that a case without a complete expectation cannot pass by
  saying nothing.

The runner half every such corpus shares is ``sphinx_needs_testkit.conformance``; what
is this corpus's own is here: its codes, the need type a finding names, and the reader of
``field_fail`` and ``link_fail``, whose records name neither their need's location nor
their field in a form the warning stream can be read for, and which are read from the
``schema_violations.json`` the validation writes beside ``needs.json`` instead.
"""

from __future__ import annotations

import importlib.util
import json
import re
import tomllib
from collections import Counter
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs.config import DEFAULT_NEED_TYPES, LINK_POINTS_TO_VALUES
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs_testkit.conformance import (
    Finding,
    Reader,
    case_files,
    check_schema,
    check_values,
    check_version_values,
    match_findings,
    params,
    read_findings,
    uninstalled_extension,
)
from ub_project import loads_toml

CORPUS_PATH = Path(__file__).parent / "fixtures" / "field_declaration_conformance.toml"

#: The number of ``[[case]]`` rows the corpus carries.
#:
#: Raising it is the normal consequence of adding a case; lowering it needs a reason in
#: the commit message, and ubCode's vendored copy has to follow either way.
EXPECTED_CASE_COUNT = 171

#: The cases of the section "an entry naming a default type", the only ones whose
#: ``needs_types`` may hold an entry with neither a ``title`` nor a ``prefix``.
BARE_ENTRY_CASES = frozenset(
    {
        "default-type-entry-narrows-it",
        "default-type-entry-beside-a-declared-type",
        "bare-entry-of-no-default-type-is-ignored",
        "default-type-entry-beside-a-declared-type-has-no-other-default",
        "default-type-entry-gives-points-to",
    }
)

#: The codes of the per-type declaration contract, and the one-parent rule's
#: ``parent_needs``, compared as bare subcodes; every other finding (a ``needs.config``
#: warning, a dead link) is each tool's own.
SHARED_CODES = frozenset(
    {
        "type_inherits",
        "type_conflict",
        "type_widening",
        "undeclared_for_type",
        "needextend",
        "derive_authored",
        "derive_invalid",
        "dynamic_function",
        "create_need",
        "field_fail",
        "link_fail",
        "link_target_type",
        "external_link_target_type",
        "id_regex",
        "parent_needs",
    }
)

#: The codes only ubCode reports: ``id_regex``, a need whose id fails an id_regex,
#: which ubCode keeps where sphinx-needs does not create it (``create_need``).
UBCODE_ONLY_CODES: frozenset[str] = frozenset({"id_regex"})

#: The configuration the runner gives every case besides its ``ubproject.toml``: its
#: ``extensions`` are sphinx-needs, then the case's own.
CONF_PY = """\
extensions = {extensions!r}
needs_from_toml = "ubproject.toml"
needs_build_json = True
"""

#: The extensions a case may load besides sphinx-needs (its ``extensions`` key): those
#: whose need types and fields ubCode models from the same ``ubproject.toml`` table, so
#: both tools can run the case; each with the need types it registers, which a bare
#: entry of such a case may name.
EXTENSIONS = {"sphinx_test_reports": frozenset({"testfile", "testsuite", "testcase"})}

#: The title the runner puts above every case's ``source``.
TITLE = "Case\n====\n\n"

#: The positions of a found finding: ``source_type`` and ``target_type`` are the need
#: type at the other end that a typed count's ``link_fail`` names (``from`` and ``to``).
KEYS = ("code", "need", "field", "type", "severity", "source_type", "target_type")

#: The codes whose findings have a severity: a need failing its type's declaration.
SEVERITY_CODES = frozenset({"field_fail", "link_fail", "create_need"})

#: The severities of the contract, from the type the schema validation logs a finding
#: under (``schema_violations.json`` writes it as each finding's ``type``).
SEVERITY_OF_LOG_TYPE = {
    "sn_schema_violation": "violation",
    "sn_schema_warning": "warning",
    "sn_schema_info": "info",
}

#: the entry a finding of the schema's build names, and the field or link type in it
#: (a ``back_links['<l>']`` entry names the back links it counts, ``<l>_back``)
_ENTRY = re.compile(
    r"needs_types\['([^']+)'\](?:\.(fields|links|back_links)\['([^']+)'\])?"
)
#: the first field, option or link type a message names (a needextend's ``+``/``-``
#: of an option stripped)
_FIELD = re.compile(r"(?:[Ff]ield|[Oo]ption|[Ll]ink type) '[+-]?([^']+)'")
#: the field a finding of a code names whatever its message says: every ``parent_needs``
#: finding is about the link type ``parent_needs``, and its messages name no field
_FIELD_OF_CODE = {"parent_needs": "parent_needs"}
#: the need type a finding names that names no entry, per code
_TYPE = {
    "type_inherits": re.compile(r"^Need type '([^']+)'"),
    "undeclared_for_type": re.compile(r" on need type '([^']+)'"),
    "needextend": re.compile(r" on need type '([^']+)'"),
    # the TARGET need's type, not the source's: the type the link may not point to
    "link_target_type": re.compile(r"target need type '([^']+)'"),
    "external_link_target_type": re.compile(r"target need type '([^']+)'"),
}

#: the default id regex, which every need id of a case satisfies
_NEED_ID = re.compile(r"[A-Z0-9_]{5,}")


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
    """Every case says why, what it builds, its own need types, the findings (``[]``
    for none), and at least one pinned value; it runs in at least one tool."""
    for case in CASES:
        name = case["name"]
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), name
        assert set(case) <= {
            "name",
            "why",
            "config",
            "source",
            "files",
            "python_only",
            "ubcode_only",
            "extensions",
            "expect",
        }, name
        assert set(case.get("extensions", [])) <= set(EXTENSIONS), name
        assert case["why"] and case["config"] and case["source"], name
        assert not (case.get("python_only") and case.get("ubcode_only")), name
        # the default need types are replaced by a `needs_types` declaring a type: a
        # case declares every type it uses, each with a title and a prefix, but for a
        # bare entry (neither) in the section "an entry naming a default type", which
        # narrows a default type or is ignored, and names no `need`, a default type of
        # sphinx-needs only
        types = loads_toml(case["config"], name)["needs"]["types"]
        entries = (
            list(types.items())
            if isinstance(types, dict)
            else [(entry.get("directive"), entry) for entry in types]
        )
        assert entries, name
        extension_types = {
            need_type
            for extension in case.get("extensions", [])
            for need_type in EXTENSIONS[extension]
        }
        for directive, entry in entries:
            assert ("title" in entry) == ("prefix" in entry), (name, directive)
            assert (
                "title" in entry
                or (name in BARE_ENTRY_CASES and directive != "need")
                or directive in extension_types
            ), (name, directive)
        expect = case["expect"]
        assert "findings" in expect, name
        assert set(expect) <= {
            "needs",
            "nulls",
            "absent",
            "missing",
            "omitted",
            "schema",
            "points_to",
            "findings",
        }, name
        assert any(
            expect.get(key) for key in ("needs", "nulls", "absent", "missing")
        ), name
        # a pinned points_to names a need type the case has (a default type in the
        # section "an entry naming a default type"), and one of the names
        declared = {directive for directive, _ in entries} | extension_types
        if name in BARE_ENTRY_CASES:
            declared |= {t["directive"] for t in DEFAULT_NEED_TYPES}
        for need_type, links in expect.get("points_to", {}).items():
            assert need_type in declared, (name, need_type)
            assert isinstance(links, dict) and links, (name, need_type)
            for link, value in links.items():
                assert value in LINK_POINTS_TO_VALUES, (name, need_type, link)
        for table in ("needs", "nulls", "absent", "missing", "omitted"):
            for need_id in expect.get(table, {}):
                assert _NEED_ID.fullmatch(need_id), (name, need_id)
        # a need pinned as not created is one the source gives, so a typo cannot pass
        for need_id in expect.get("missing", []):
            assert f":id: {need_id}\n" in case["source"], (name, need_id)
        for finding in expect["findings"]:
            _check_finding_shape(name, finding)
            # a code only ubCode reports is pinned by a case only ubCode runs
            if finding["code"] in UBCODE_ONLY_CODES:
                assert case.get("ubcode_only"), name
            # only a need failing its type's declaration has a severity
            if "severity" in finding:
                assert finding["code"] in SEVERITY_CODES, name
                assert finding["severity"] in SEVERITY_OF_LOG_TYPE.values(), name


def _check_finding_shape(name: str, finding: Mapping[str, Any]) -> None:
    """A pinned finding names only keys this runner reads (:data:`KEYS`), so a key it
    does not know fails the case rather than match anything (``match_findings`` would
    ignore it); its code is one of the contract's, and only a typed count's
    ``link_fail`` names the type at the other end."""
    assert set(finding) <= set(KEYS), (name, sorted(set(finding) - set(KEYS)))
    assert finding["code"] in SHARED_CODES, name
    if "source_type" in finding or "target_type" in finding:
        assert finding["code"] == "link_fail", name
        assert not ("source_type" in finding and "target_type" in finding), name


def test_a_finding_key_the_runner_does_not_know_fails_the_case() -> None:
    """A pin naming a key outside :data:`KEYS` is a red shape check, and a typed
    count's pin is compared on the type it names: a finding naming another type, or
    none, does not match it."""
    pin = {"code": "link_fail", "need": "REQ_1", "source_type": "spec"}
    _check_finding_shape("pin", pin)
    with pytest.raises(AssertionError, match="other_type"):
        _check_finding_shape("pin", {**pin, "other_type": "spec"})
    with pytest.raises(AssertionError):
        _check_finding_shape("pin", {"code": "field_fail", "source_type": "spec"})
    found = ("link_fail", "REQ_1", "satisfies_back", None, "violation")
    assert match_findings(Counter([(*found, "spec", None)]), [pin], keys=KEYS) == []
    assert match_findings(Counter([(*found, "test", None)]), [pin], keys=KEYS)[0] == (
        f"missing {pin}"
    )
    assert match_findings(Counter([(*found, None, None)]), [pin], keys=KEYS)[0] == (
        f"missing {pin}"
    )


def test_the_corpus_header_records_where_it_is_canonical() -> None:
    """ubCode's copy names this path; the header must keep saying this one is canonical."""
    header = CORPUS_PATH.read_text(encoding="utf-8")
    assert (
        "packages/sphinx-needs/tests/fixtures/field_declaration_conformance.toml"
        in header
    )
    assert "THIS copy is CANONICAL" in header


def test_a_case_loading_an_extension_loads_it_beside_sphinx_needs() -> None:
    """A case's ``extensions`` are added to its ``conf.py`` after sphinx-needs; a case
    naming none loads sphinx-needs alone."""
    conf = {str(path): text for path, text in _files(EXTENSION_CASE)}["conf.py"]
    assert conf.startswith("extensions = ['sphinx_needs', 'sphinx_test_reports']\n"), (
        conf
    )
    plain = {"config": "", "source": ""}
    conf = {str(path): text for path, text in _files(plain)}["conf.py"]
    assert conf.startswith("extensions = ['sphinx_needs']\n"), conf


def test_a_case_loading_an_extension_that_is_not_installed_is_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The release's compat cell installs sphinx-needs' own dependencies alone, where
    the extension is absent: its cases are skipped, by name, not failed (#2369).
    Whether it is installed here is decided by ``find_spec``, patched both ways, so
    this test holds in that cell too."""
    assert _skip({"config": "", "source": ""}) is None
    monkeypatch.setattr(importlib.util, "find_spec", lambda _name: object())
    assert _skip(EXTENSION_CASE) is None
    monkeypatch.setattr(importlib.util, "find_spec", lambda _name: None)
    assert _skip(EXTENSION_CASE) == "sphinx_test_reports is not installed"
    assert _skip({"config": "", "source": ""}) is None


#: a case loading sphinx-test-reports
EXTENSION_CASE = {"config": "", "source": "", "extensions": ["sphinx_test_reports"]}


def _files(case: Mapping[str, Any]) -> list[tuple[Path, str]]:
    """The case's project: its configuration, its document, and its other files."""
    return case_files(case, conf_py=CONF_PY, title=TITLE, extensions=EXTENSIONS)


#: Why the case cannot run here: an extension it loads is not installed.
_skip = uninstalled_extension


@pytest.mark.parametrize(
    "relative", ["../x.json", "/x.json", "a/../../x.json", "C:/x.json"]
)
def test_a_case_cannot_write_outside_its_directory(relative: str) -> None:
    with pytest.raises(AssertionError, match="outside the case directory"):
        _files({"config": "", "source": "", "files": {relative: "{}"}})


def test_an_omitted_pin_reads_the_written_record() -> None:
    """An ``omitted`` pin holds only where the record as written lacks the field and a
    schema default restores it; the other pins read the record with the defaults merged."""
    expect = {"omitted": {"REQ_001": ["asil"]}, "needs": {"REQ_001": {"asil": "QM"}}}
    defaults = {"asil": "QM"}
    assert check_values({"REQ_001": {}}, expect, defaults=defaults) == []
    assert check_values({"REQ_001": {"asil": "QM"}}, expect, defaults=defaults) == [
        "REQ_001.asil: written as 'QM', expected left out"
    ]
    assert check_values({"REQ_001": {}}, expect) == [
        "REQ_001.asil: None, expected 'QM'",
        "REQ_001.asil: left out, and no default restores it",
    ]
    assert check_values({}, expect, defaults=defaults) == [
        "REQ_001: no such need",
        "REQ_001: no such need",
    ]


def test_an_omitted_pin_needs_a_version_that_says_it_left_defaults_out() -> None:
    """Defaults are merged only under a version whose ``needs_defaults_removed`` is
    true, and an ``omitted`` pin fails on any other version."""
    schema = {"properties": {"asil": {"default": "QM"}}}
    expect = {"omitted": {"REQ_001": ["asil"]}, "needs": {"REQ_001": {"asil": "QM"}}}
    removed = {"needs_defaults_removed": True, "needs_schema": schema}
    assert check_version_values({**removed, "needs": {"REQ_001": {}}}, expect) == []
    silent = {"needs_schema": schema, "needs": {"REQ_001": {}}}
    assert check_version_values(silent, expect) == [
        "needs_defaults_removed: None, expected true (the case pins fields left out)",
        "REQ_001.asil: None, expected 'QM'",
        "REQ_001.asil: left out, and no default restores it",
    ]
    # only `true` says it: a truthy flag of another JSON type merges nothing
    truthy = {**removed, "needs_defaults_removed": 1, "needs": {"REQ_001": {}}}
    assert check_version_values(truthy, expect)[0] == (
        "needs_defaults_removed: 1, expected true (the case pins fields left out)"
    )
    # without the flag a record leaving a pinned key out fails, as before any merge
    assert check_version_values(silent, {"needs": {"REQ_001": {"asil": "QM"}}}) == [
        "REQ_001.asil: None, expected 'QM'"
    ]


def _describe(
    code: str, message: str
) -> tuple[str | None, str | None, str | None, None, None]:
    """The field and the need type a finding names, and its severity; no finding of the
    warning stream names a ``source_type`` or a ``target_type`` (a typed count's
    ``link_fail`` alone does, read by :func:`_violations`).

    A finding of the schema's build names its entry, ``needs_types['<t>']``, and the
    field or link type in it, ``.fields['<f>']`` or ``.links['<f>']``, or the back links
    it counts, ``.back_links['<l>']``, which are ``<l>_back``; any other names
    its field as ``Field``/``Option``/``Link type '<f>'`` (or a link's ``field '<l>'``),
    or, for a code all of whose findings are about one field, that field
    (:data:`_FIELD_OF_CODE`: ``parent_needs``, whose messages name none),
    and its type as its code says (``Need type '<t>'`` for ``type_inherits``;
    ``on need type '<t>'`` for ``undeclared_for_type`` and ``needextend``; the TARGET's
    ``target need type '<t>'`` for ``link_target_type`` and
    ``external_link_target_type``). Of the codes read from the warning stream, only
    ``create_need`` has a severity: a need not created is a ``violation``.
    """
    field = _FIELD.search(message)
    field_name = _FIELD_OF_CODE.get(code, field[1] if field else None)
    severity = "violation" if code == "create_need" else None
    entry = _ENTRY.search(message)
    if entry is not None:
        if entry[2] == "back_links":
            return f"{entry[3]}_back", entry[1], severity, None, None
        return entry[3] or field_name, entry[1], severity, None, None
    need_type = _TYPE[code].search(message) if code in _TYPE else None
    return field_name, need_type[1] if need_type else None, severity, None, None


def _violations(subtype: str) -> Reader:
    """The reader of the schema validation's findings of *subtype* (``field_fail``,
    ``link_fail``), from the ``schema_violations.json`` the validation writes beside
    ``needs.json`` (``sphinx_needs.schema.process``): its ``validation_warnings`` maps a
    need id to that need's violations, each with its ``subtype`` and the field or link
    type in its ``details``, and the type it is logged under, which is its severity
    (:data:`SEVERITY_OF_LOG_TYPE`); a typed count's ``link_fail`` names the type at the
    other end in its ``details`` too (``source_type``, ``target_type``). The file is written on every build that validates, so its
    absence fails the case; a build whose configuration switches the validation off
    (``schema_validation_enabled = false``) has neither the file nor these findings."""

    def read(app: Any, needs: Mapping[str, Mapping[str, Any]]) -> Iterator[Finding]:
        if not app.config.needs_schema_validation_enabled:
            return
        report = json.loads(
            Path(app.outdir, "schema_violations.json").read_text(encoding="utf-8")
        )
        for need_id, violations in report["validation_warnings"].items():
            for violation in violations:
                if violation["subtype"] == subtype:
                    yield (
                        subtype,
                        need_id,
                        violation["details"].get("field"),
                        None,
                        SEVERITY_OF_LOG_TYPE[violation["type"]],
                        violation["details"].get("source_type"),
                        violation["details"].get("target_type"),
                    )

    return read


@pytest.mark.parametrize(
    "test_app,case", params(CASES, files=_files, skip=_skip), indirect=["test_app"]
)
def test_case(test_app: Any, case: dict[str, Any]) -> None:
    # a pinned finding naming a key this runner does not read fails the case itself,
    # before anything is built: ``match_findings`` would ignore the key
    for finding in case["expect"]["findings"]:
        _check_finding_shape(case["name"], finding)
    app = test_app
    app.build()
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    version = data["versions"][data["current_version"]]
    needs = version["needs"]
    expect = case["expect"]
    problems = check_version_values(version, expect)
    problems += check_schema(version["needs_schema"]["properties"], expect)
    problems += _check_points_to(app, expect.get("points_to", {}))
    found, unread = read_findings(
        app,
        needs,
        shared=SHARED_CODES,
        ubcode_only=UBCODE_ONLY_CODES,
        describe=_describe,
        readers={code: _violations(code) for code in ("field_fail", "link_fail")},
    )
    problems += [f"a record naming a shared code is unreadable: {w!r}" for w in unread]
    problems += match_findings(found, expect["findings"], keys=KEYS)
    assert problems == [], case["why"]


def _check_points_to(app: Any, pinned: Mapping[str, Mapping[str, str]]) -> list[str]:
    """Each pinned (need type, link type) pair's ``points_to``, read through the one
    resolver sphinx-needs' readers call (:meth:`FieldsSchema.points_to`), never
    re-derived here."""
    schema = SphinxNeedsData(app.env).get_schema()
    return [
        f"points_to.{need_type}.{link}: {got!r}, expected {value!r}"
        for need_type, links in pinned.items()
        for link, value in links.items()
        if (got := schema.points_to(need_type, link)) != value
    ]
