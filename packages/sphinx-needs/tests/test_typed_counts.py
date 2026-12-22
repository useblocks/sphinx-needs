"""A need type's typed counts: ``TypedCountSchema``.

A ``[needs.types.<t>.back_links.<l>]`` entry may hold a table ``from``, and a
``[needs.types.<t>.links.<l>]`` entry a table ``to``: each key a need type ``s``, each
value a count (``minItems``, ``maxItems``, a ``severity``) of the links of ``l`` with a
need of ``s`` (or of a type inheriting from it) at the other end. What a count counts and
how the configuration is read is pinned by the fields-per-type conformance corpus
(section "typed counts"); these tests pin what the corpus cannot: the schema object, the
exact texts of the findings (the message, the schema path, the did-you-mean), the
total's finding naming no type, that nothing stored or written changes, and that a
configuration without typed counts reads as before.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import pytest

from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.needs_schema import (
    FieldsSchema,
    LinkDisplayConfig,
    LinkSchema,
    TypedCountSchema,
)
from sphinx_needs_testkit import build_warnings


def _count(**kwargs: Any) -> TypedCountSchema:
    return TypedCountSchema(
        **{
            "link_type": "satisfies",
            "direction": "from",
            "need_type": "spec",
            "types": frozenset({"spec"}),
            "schema": {},
            **kwargs,
        }
    )


def _schema(*need_types: str) -> FieldsSchema:
    schema = FieldsSchema()
    schema.add_link_field(
        LinkSchema(
            name="satisfies",
            schema={"type": "array", "items": {"type": "string"}},
            display=LinkDisplayConfig(incoming="satisfied by", outgoing="satisfies"),
        )
    )
    if need_types:
        schema.set_need_types(need_types)
    return schema


@pytest.mark.parametrize(
    "schema",
    [
        pytest.param({"uniqueItems": True}, id="another-keyword"),
        pytest.param({"minItems": -1}, id="negative"),
        pytest.param({"minItems": True}, id="a-boolean"),
        pytest.param({"maxItems": 1.0}, id="a-float"),
        pytest.param([("minItems", 1)], id="not-a-mapping"),
    ],
)
def test_a_count_is_min_items_and_max_items(schema: Any) -> None:
    """Only ``minItems`` and ``maxItems``, each a non-negative integer, as the total."""
    with pytest.raises(ValueError, match="schema must give only 'minItems'"):
        _count(schema=schema)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        pytest.param({"direction": "back"}, "direction must be", id="direction"),
        pytest.param({"link_type": ""}, "link_type must be", id="no-link-type"),
        pytest.param({"need_type": 3}, "need_type must be", id="need-type"),
        pytest.param(
            {"types": frozenset({"subspec"})}, "types must be", id="types-lack-it"
        ),
        pytest.param({"types": {"spec"}}, "types must be", id="types-not-frozen"),
        pytest.param({"description": 3}, "description must be", id="description"),
        pytest.param({"severity": "loud"}, "severity must be", id="severity"),
    ],
)
def test_a_count_refuses_what_it_does_not_take(
    kwargs: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _count(**kwargs)


def test_a_count_reports_on_the_field_it_counts() -> None:
    """A ``from`` count reports on the back links ``<l>_back``, a ``to`` count on the
    link type ``<l>``; its key is its direction, link type and need type, so a count
    keyed by a subtype is another count than its parent's."""
    back = _count(schema={"minItems": 1}, severity="warning")
    assert (back.field, back.key) == ("satisfies_back", ("from", "satisfies", "spec"))
    assert back.failure_severity == "warning"
    assert back.json_schema() == {
        "type": "array",
        "items": {"type": "string"},
        "minItems": 1,
    }
    out = _count(direction="to", need_type="req", types=frozenset({"req", "sub"}))
    assert (out.field, out.key) == ("satisfies", ("to", "satisfies", "req"))
    assert out.failure_severity == "violation"
    sub = _count(need_type="subspec", types=frozenset({"subspec"}))
    assert sub.key != back.key


def test_a_count_is_registered_for_a_configured_type_and_link_type() -> None:
    schema = _schema("req", "spec")
    with pytest.raises(ValueError, match="'nope' is not a configured need type"):
        schema.add_typed_count("nope", _count())
    with pytest.raises(ValueError, match="'other' is not a configured need type"):
        schema.add_typed_count("req", _count(types=frozenset({"spec", "other"})))
    with pytest.raises(ValueError, match="there is no link type 'verifies'"):
        schema.add_typed_count("req", _count(link_type="verifies"))
    count = _count(schema={"minItems": 1})
    schema.add_typed_count("req", count)
    # a count of the same key replaces the first
    narrower = _count(schema={"minItems": 2})
    schema.add_typed_count("req", narrower)
    schema.freeze()
    assert schema.for_type("req").typed_counts() == (narrower,)
    assert schema.for_type("spec").typed_counts() == ()
    assert schema.for_type(None).typed_counts() == ()
    assert schema.typed_counts() == ()
    # a type with a typed count alone has a schema of its own
    assert schema.for_type("req") is not schema.for_type(None)
    with pytest.raises(TypeError):
        schema.add_typed_count("req", count)


def test_need_types_told_after_a_count_must_hold_its_type() -> None:
    schema = _schema()
    schema.add_typed_count("req", _count())
    with pytest.raises(ValueError, match="'req' is not a configured need type"):
        schema.set_need_types(["spec"])


def _project(files: dict[str, str], buildername: str = "needs") -> dict[str, Any]:
    return {
        "buildername": buildername,
        "files": [(Path(name), text) for name, text in files.items()],
    }


TOML_CONF = 'extensions = ["sphinx_needs"]\nneeds_from_toml = "ubproject.toml"\n'

#: a total and a ``from`` count on req, a ``to`` count on spec, at warning
FINDINGS = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.req.back_links.satisfies]
schema = { minItems = 1 }

[needs.types.req.back_links.satisfies.from.spec]
schema = { minItems = 1 }

[needs.types.spec]
title = "Specification"
prefix = "S_"

[needs.types.spec.links.satisfies.to.req]
schema = { maxItems = 1 }
severity = "warning"

[needs.types.test]
title = "Test"
prefix = "T_"
"""

FINDINGS_INDEX = """\
Case
====

.. req:: Satisfied by a test alone
   :id: REQ_1

.. req:: Also a requirement
   :id: REQ_2

.. req:: A third requirement
   :id: REQ_3

.. test:: Satisfies a req
   :id: TEST_1
   :satisfies: REQ_1

.. spec:: Satisfies two reqs and a test
   :id: SPEC_1
   :satisfies: REQ_3, REQ_2, TEST_1
"""


def _violations(app: Any) -> dict[str, list[dict[str, Any]]]:
    report = json.loads(
        Path(app.outdir, "schema_violations.json").read_text(encoding="utf-8")
    )
    return report["validation_warnings"]


@pytest.mark.parametrize(
    "test_app",
    [
        _project(
            {
                "conf.py": TOML_CONF,
                "ubproject.toml": FINDINGS,
                "index.rst": FINDINGS_INDEX,
            }
        )
    ],
    indirect=True,
)
def test_a_failing_count_names_the_type_it_counts(test_app: Any) -> None:
    """A need failing a typed count is a ``link_fail`` on ``<l>_back`` (``from``) or
    ``<l>`` (``to``), at the count's severity, whose schema path ends
    ``<field> > from|to > <type> > <keyword>`` and whose message is the validator's
    own over the COUNTED links (the test that satisfies REQ_1 is not shown; SPEC_1's
    test is not), followed by the type it counts; ``details`` names that type as
    ``source_type`` or ``target_type``. The total's finding beside it names neither
    (row 5 of the pin list, which the corpus cannot pin: an omitted key matches any)."""
    app = test_app
    app.build()
    assert _violations(app) == {
        "REQ_1": [
            {
                "log_lvl": "error",
                "type": "sn_schema_violation",
                "subtype": "link_fail",
                "details": {
                    "severity": "violation",
                    "field": "satisfies_back",
                    "need_path": "REQ_1",
                    "schema_path": "links > schema > properties > satisfies_back > "
                    "from > spec > minItems",
                    "validation_msg": "[] has less than 1 item from need type 'spec' "
                    "(or a type inheriting from it)",
                    "source_type": "spec",
                },
                "children": [],
            },
        ],
        "SPEC_1": [
            {
                "log_lvl": "warning",
                "type": "sn_schema_warning",
                "subtype": "link_fail",
                "details": {
                    "severity": "warning",
                    "field": "satisfies",
                    "need_path": "SPEC_1",
                    "schema_path": "links > schema > properties > satisfies > to > "
                    "req > maxItems",
                    "validation_msg": '["REQ_2","REQ_3"] has more than 1 item to need '
                    "type 'req' (or a type inheriting from it)",
                    "target_type": "req",
                },
                "children": [],
            },
        ],
    }
    assert build_warnings(app) == [
        "ERROR: Need 'REQ_1' has schema violations:\n"
        "  Severity:       violation\n"
        "  Field:          satisfies_back\n"
        "  Need path:      REQ_1\n"
        "  Schema path:    links > schema > properties > satisfies_back > from > spec > "
        "minItems\n"
        "  Schema message: [] has less than 1 item from need type 'spec' (or a type "
        "inheriting from it) [sn_schema_violation.link_fail]",
        "WARNING: Need 'SPEC_1' has schema warnings:\n"
        "  Severity:       warning\n"
        "  Field:          satisfies\n"
        "  Need path:      SPEC_1\n"
        "  Schema path:    links > schema > properties > satisfies > to > req > "
        "maxItems\n"
        '  Schema message: ["REQ_2","REQ_3"] has more than 1 item to need type \'req\' '
        "(or a type inheriting from it) [sn_schema_warning.link_fail]",
    ]


TOTAL_AND_COUNT_INDEX = """\
Case
====

.. req:: Satisfied by nothing
   :id: REQ_1
"""


@pytest.mark.parametrize(
    "test_app",
    [
        _project(
            {
                "conf.py": TOML_CONF,
                "ubproject.toml": FINDINGS,
                "index.rst": TOTAL_AND_COUNT_INDEX,
            }
        )
    ],
    indirect=True,
)
def test_the_totals_finding_names_no_type(test_app: Any) -> None:
    """A need failing both its total and a ``from`` count of the same link type has two
    findings: the total's names no type, in ``details`` or in its text."""
    app = test_app
    app.build()
    details = [v["details"] for v in _violations(app)["REQ_1"]]
    assert details == [
        {
            "severity": "violation",
            "field": "satisfies_back",
            "need_path": "REQ_1",
            "schema_path": "links > schema > properties > satisfies_back > minItems",
            "validation_msg": "[] has less than 1 item",
        },
        {
            "severity": "violation",
            "field": "satisfies_back",
            "need_path": "REQ_1",
            "schema_path": "links > schema > properties > satisfies_back > from > "
            "spec > minItems",
            "validation_msg": "[] has less than 1 item from need type 'spec' (or a "
            "type inheriting from it)",
            "source_type": "spec",
        },
    ]


MISNAMED = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.req.back_links.satisfies.from.specs]
schema = { minItems = 1 }

[needs.types.req.back_links.satisfies.from.Specification]
schema = { minItems = 1 }

[needs.types.req.back_links.satisfies.from.zzz]
schema = { minItems = 1 }

[needs.types.req.back_links.satisfies.from.spce]
schema = { minItems = 1 }

[needs.types.spec]
title = "Specification"
prefix = "S_"

[needs.types.spec.links.satisfies.to.reqs]
schema = { minItems = 1 }

[needs.types.spec.links.satisfies.to.req]
schema = { minItems = 1, maxItems = 0 }
"""


@pytest.mark.parametrize(
    "test_app",
    [
        _project(
            {
                "conf.py": TOML_CONF,
                "ubproject.toml": MISNAMED,
                "index.rst": "Case\n====\n\n.. req:: A\n   :id: REQ_1\n",
            }
        )
    ],
    indirect=True,
)
def test_a_count_of_no_need_type_names_the_type_meant(test_app: Any) -> None:
    """A key that is no need type is one ``needs.type_conflict`` per count, which names
    the need type whose title it is, else the need type close to it ("did you mean"),
    else nothing (``spce``, two letters swapped, is below the cutoff, where ``specs`` is
    above it); that count alone is ignored. A count the dataclass refuses (a
    ``maxItems`` below the ``minItems`` is no such refusal: both are kept, as the
    total keeps them) is checked as written."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        "WARNING: needs_types['req'].back_links['satisfies'].from['specs'] counts the "
        "links from need type 'specs', which is not a need type; the count is "
        "ignored; did you mean 'spec'? [needs.type_conflict]",
        "WARNING: needs_types['req'].back_links['satisfies'].from['Specification'] "
        "counts the links from need type 'Specification', which is not a need type; "
        "the count is ignored; did you mean 'spec'? [needs.type_conflict]",
        "WARNING: needs_types['req'].back_links['satisfies'].from['zzz'] counts the "
        "links from need type 'zzz', which is not a need type; the count is ignored "
        "[needs.type_conflict]",
        # Two letters swapped is below the did-you-mean cutoff (ratio 0.75 < 0.8).
        "WARNING: needs_types['req'].back_links['satisfies'].from['spce'] counts the "
        "links from need type 'spce', which is not a need type; the count is ignored "
        "[needs.type_conflict]",
        "WARNING: needs_types['spec'].links['satisfies'].to['reqs'] counts the links "
        "to need type 'reqs', which is not a need type; the count is ignored; did you "
        "mean 'req'? [needs.type_conflict]",
    ]
    schema = SphinxNeedsData(app.env).get_schema()
    assert [c.key for c in schema.for_type("spec").typed_counts()] == [
        ("to", "satisfies", "req")
    ]
    assert schema.for_type("req").typed_counts() == ()


WIDENED = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.req.back_links.satisfies.from.spec]
schema = { minItems = 2, maxItems = 4 }
severity = "warning"

[needs.types.sub]
title = "Sub"
prefix = "SU_"
inherits = "req"

[needs.types.sub.back_links.satisfies.from.spec]
schema = { minItems = 1, maxItems = 3 }
severity = "info"

[needs.types.sub.back_links.satisfies.from.subspec]
schema = { minItems = 1 }

[needs.types.spec]
title = "Specification"
prefix = "S_"

[needs.types.subspec]
title = "Sub-specification"
prefix = "SS_"
inherits = "spec"
"""


@pytest.mark.parametrize(
    "test_app",
    [
        _project(
            {
                "conf.py": TOML_CONF,
                "ubproject.toml": WIDENED,
                "index.rst": "Case\n====\n\n.. sub:: A\n   :id: SUB_1\n",
            }
        )
    ],
    indirect=True,
)
def test_a_widened_count_names_each_reason(test_app: Any) -> None:
    """A count widening the one it inherits is one ``needs.type_widening`` per reason,
    naming the type that declared what it widens; that count's declaration is ignored
    (sub keeps req's ``from.spec``), and the entry's other count, keyed by a subtype,
    is a count of its own, which stands."""
    app = test_app
    app.build()
    assert [w for w in build_warnings(app) if "type_widening" in w] == [
        "WARNING: needs_types['sub'].back_links['satisfies'].from['spec'] widens the "
        "count as need type 'req' declares it: Child 'minItems' 1 is less than "
        "parent 'minItems' 2. [needs.type_widening]",
        "WARNING: needs_types['sub'].back_links['satisfies'].from['spec'] widens the "
        "count as need type 'req' declares it: Child 'severity' 'info' is lower than "
        "parent 'severity' 'warning'. [needs.type_widening]",
    ]
    counts = SphinxNeedsData(app.env).get_schema().for_type("sub").typed_counts()
    assert [(c.need_type, dict(c.schema), c.severity, c.types) for c in counts] == [
        ("spec", {"minItems": 2, "maxItems": 4}, "warning", {"spec", "subspec"}),
        ("subspec", {"minItems": 1}, None, {"subspec"}),
    ]


#: the T8 project: totals and typed counts of both directions, every count met or not
WITH_COUNTS = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.req.back_links.satisfies]
schema = { maxItems = 9 }

[needs.types.req.back_links.satisfies.from.spec]
schema = { minItems = 1 }

[needs.types.spec]
title = "Specification"
prefix = "S_"

[needs.types.spec.links.satisfies]
schema = { maxItems = 9 }

[needs.types.spec.links.satisfies.to.req]
schema = { minItems = 2 }
"""

#: the same project, the typed counts removed
WITHOUT_COUNTS = re.sub(
    r"\n\[needs\.types\.[a-z]+\.(?:back_links|links)\.satisfies\.(?:from|to)\.[a-z]+\]"
    r"\nschema = \{ minItems = \d \}\n",
    "",
    WITH_COUNTS,
)

T8_INDEX = """\
Case
====

.. req:: Satisfied by a spec, through its part
   :id: REQ_1

   A part :np:`(p1) here`.

.. req:: Satisfied by nothing
   :id: REQ_2

.. spec:: Satisfies a req, its part and no need
   :id: SPEC_1
   :satisfies: REQ_1, REQ_1.p1, NOPE_1
"""


@pytest.mark.parametrize("version", [1, "2a2"])
def test_nothing_stored_or_written_changes(
    make_app: Any, tmp_path: Path, version: int | str
) -> None:
    """``needs.json`` (format 1 and the draft ``2a2``), its ``needs_schema`` included,
    is byte for byte the same with typed counts as without them (but for the times it
    was written), and so is every link list a need stores: a typed count is checked,
    never stored."""
    assert WITHOUT_COUNTS.count("from.") == WITHOUT_COUNTS.count("to.") == 0
    written: list[tuple[str, dict[str, Any]]] = []
    for name, toml in (("with", WITH_COUNTS), ("without", WITHOUT_COUNTS)):
        src = tmp_path / name
        src.mkdir()
        for file, text in (
            ("conf.py", f"{TOML_CONF}needs_json_format_version = {version!r}\n"),
            ("ubproject.toml", toml),
            ("index.rst", T8_INDEX),
        ):
            (src / file).write_text(text, encoding="utf-8")
        app = make_app("needs", srcdir=src, freshenv=True)
        app.build()
        text = Path(app.outdir, "needs.json").read_text(encoding="utf-8")
        stored = {
            need_id: {
                key: value
                for key, value in need.items()
                if key.startswith("satisfies") or key in ("links", "links_back")
            }
            for need_id, need in SphinxNeedsData(app.env).get_needs_view().items()
        }
        written.append((re.sub(r'"created": "[^"]*"', '"created": ""', text), stored))
    (with_text, with_stored), (without_text, without_stored) = written
    assert with_text == without_text
    assert with_stored == without_stored
    assert with_stored["REQ_1"]["satisfies_back"] == ["SPEC_1"]
    assert with_stored["SPEC_1"]["satisfies"] == ["NOPE_1", "REQ_1", "REQ_1.p1"]


#: a ``needs_types`` as a third party writes it in ``conf.py``: dicts, a total of back
#: links and of links, no ``from`` and no ``to`` anywhere
THIRD_PARTY_CONF = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_links = {"satisfies": {}}
needs_types = [
    {
        "directive": "req",
        "title": "Requirement",
        "prefix": "R_",
        "back_links": {"satisfies": {"schema": {"minItems": 1}, "severity": "warning"}},
    },
    {
        "directive": "spec",
        "title": "Specification",
        "prefix": "S_",
        "links": {"satisfies": {"schema": {"maxItems": 1}, "target_types": ["req"]}},
    },
]
"""

#: what the build reports: as 9.4.0 reports it
THIRD_PARTY_WARNINGS = [
    "WARNING: Need 'REQ_1' has schema warnings:\n"
    "  Severity:       warning\n"
    "  Field:          satisfies_back\n"
    "  Need path:      REQ_1\n"
    "  Schema path:    links > schema > properties > satisfies_back > minItems\n"
    "  Schema message: [] has less than 1 item [sn_schema_warning.link_fail]",
    "ERROR: Need 'SPEC_1' has schema violations:\n"
    "  Severity:       violation\n"
    "  Field:          satisfies\n"
    "  Need path:      SPEC_1\n"
    "  Schema path:    links > schema > properties > satisfies > maxItems\n"
    '  Schema message: ["REQ_2","REQ_3"] has more than 1 item '
    "[sn_schema_violation.link_fail]",
]

THIRD_PARTY_INDEX = """\
Case
====

.. req:: Satisfied by nothing
   :id: REQ_1

.. req:: Satisfied
   :id: REQ_2

.. req:: Satisfied too
   :id: REQ_3

.. spec:: Satisfies two
   :id: SPEC_1
   :satisfies: REQ_3, REQ_2
"""


@pytest.mark.parametrize(
    "test_app",
    [_project({"conf.py": THIRD_PARTY_CONF, "index.rst": THIRD_PARTY_INDEX})],
    indirect=True,
)
def test_a_configuration_without_typed_counts_reads_as_before(test_app: Any) -> None:
    """A ``needs_types`` in ``conf.py`` holding no ``from`` and no ``to`` (the shape a
    third-party extension or a project of 9.4.0 writes) is read, validated and reported
    as it was: no new finding, no typed count, the totals' findings as before (this
    test was run unchanged on 9.4.0)."""
    app = test_app
    app.build()
    assert build_warnings(app) == THIRD_PARTY_WARNINGS
    violations = _violations(app)
    assert {
        need_id: [(v["type"], v["details"]) for v in found]
        for need_id, found in violations.items()
    } == {
        "REQ_1": [
            (
                "sn_schema_warning",
                {
                    "severity": "warning",
                    "field": "satisfies_back",
                    "need_path": "REQ_1",
                    "schema_path": "links > schema > properties > satisfies_back > "
                    "minItems",
                    "validation_msg": "[] has less than 1 item",
                },
            )
        ],
        "SPEC_1": [
            (
                "sn_schema_violation",
                {
                    "severity": "violation",
                    "field": "satisfies",
                    "need_path": "SPEC_1",
                    "schema_path": "links > schema > properties > satisfies > maxItems",
                    "validation_msg": '["REQ_2","REQ_3"] has more than 1 item',
                },
            )
        ],
    }


#: the history of claim 10: the subject's `to` count reads its target's type, which
#: only the target's own document says
HISTORY_TOML = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.test]
title = "Test"
prefix = "T_"

[needs.types.spec]
title = "Specification"
prefix = "S_"

[needs.types.spec.links.satisfies.to.req]
schema = { minItems = 1 }
"""

HISTORY_INDEX = """\
Case
====

.. toctree::

   subject
   target
"""

HISTORY_SUBJECT = """\
Subject
=======

.. spec:: Satisfies the target
   :id: SPEC_1
   :satisfies: TARGET_1
"""


def _target(need_type: str) -> str:
    return f"Target\n======\n\n.. {need_type}:: The target\n   :id: TARGET_1\n"


def _history_files(target_type: str) -> dict[str, str]:
    return {
        "conf.py": TOML_CONF,
        "ubproject.toml": HISTORY_TOML,
        "index.rst": HISTORY_INDEX,
        "subject.rst": HISTORY_SUBJECT,
        "target.rst": _target(target_type),
    }


def _history_build(
    make_app: Any, src: Path, *, fresh: bool
) -> tuple[dict[str, Any], list[str]]:
    """Build ``src`` (incrementally unless *fresh*): the schema findings by need, and
    the documents the build read."""
    app = make_app("needs", srcdir=src, freshenv=fresh)
    read: list[str] = []
    app.connect("source-read", lambda _app, docname, _source: read.append(docname))
    app.build()
    findings = {
        need_id: [v["details"] for v in found]
        for need_id, found in _violations(app).items()
    }
    return findings, sorted(read)


def test_a_count_follows_the_type_of_the_need_at_the_other_end(
    make_app: Any, tmp_path: Path
) -> None:
    """An edit that changes only the type of the need at the other end moves the
    count, in an incremental build where the subject's document is not read again:
    the target of SPEC_1's one link turns from a req into a test in its own document
    (SPEC_1 fails ``to.req``), then back (clean). Each warm result is the cold result
    of the same tree. The schema validation runs over every need on every build, so
    the count is computed afresh; this pins that it stays so."""
    warm = tmp_path / "warm"
    warm.mkdir()
    for name, text in _history_files("req").items():
        (warm / name).write_text(text, encoding="utf-8")
    first, read = _history_build(make_app, warm, fresh=True)
    assert (first, read) == ({}, ["index", "subject", "target"])
    reported = {
        "SPEC_1": [
            {
                "severity": "violation",
                "field": "satisfies",
                "need_path": "SPEC_1",
                "schema_path": "links > schema > properties > satisfies > to > req > "
                "minItems",
                "validation_msg": "[] has less than 1 item to need type 'req' (or a "
                "type inheriting from it)",
                "target_type": "req",
            }
        ]
    }
    for step, (target_type, expected) in enumerate(
        [("test", reported), ("req", {})], start=1
    ):
        target = warm / "target.rst"
        target.write_text(_target(target_type), encoding="utf-8")
        # a modification time Sphinx cannot mistake for the last build's
        stamp = target.stat().st_mtime + 10 * step
        os.utime(target, (stamp, stamp))
        findings, read = _history_build(make_app, warm, fresh=False)
        assert read == ["target"], step
        assert findings == expected, step
        cold = tmp_path / f"cold{step}"
        cold.mkdir()
        for name, text in _history_files(target_type).items():
            (cold / name).write_text(text, encoding="utf-8")
        assert _history_build(make_app, cold, fresh=True)[0] == findings, step


DOCS = Path(__file__).parents[1] / "docs"

#: the findings the "Typed counts" section of ``configuration.rst`` quotes
QUOTED_COUNTS = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.req.back_links.satisfies.from.specs]
schema = { minItems = 1 }

[needs.types.req.back_links.satisfies.from.test]
schema = { minItems = 1 }
severty = "warning"

[needs.types.req.back_links.satisfies.from.spec]
schema = { minItems = 1 }

[needs.types.spec]
title = "Specification"
prefix = "S_"

[needs.types.test]
title = "Test"
prefix = "T_"
"""

#: the entry-level finding the "Incoming links" paragraph quotes
QUOTED_ENTRY = """\
[needs.links.satisfies]

[needs.types.req]
title = "Requirement"
prefix = "R_"

[needs.types.req.back_links.satisfies]
schema = { minItems = 1 }
default = ["S_1"]
"""


QUOTED_KEYWORD = QUOTED_ENTRY.replace(
    'default = ["S_1"]', "schema = { minItems = 1, uniqueItems = true }"
).replace("schema = { minItems = 1 }\n", "", 1)


def _quoted_build(make_app: Any, src: Path, toml: str) -> list[str]:
    src.mkdir()
    for name, text in (
        ("conf.py", TOML_CONF),
        ("ubproject.toml", toml),
        ("index.rst", TOTAL_AND_COUNT_INDEX),
    ):
        (src / name).write_text(text, encoding="utf-8")
    app = make_app("needs", srcdir=src, freshenv=True)
    app.build()
    return build_warnings(app)


def test_the_configuration_page_quotes_what_a_build_reports(
    make_app: Any, tmp_path: Path
) -> None:
    """Every finding the "Typed counts" section of ``configuration.rst`` quotes, and
    the "Incoming links" finding the typed counts changed, is one a build reports,
    word for word: a ``::`` line is a warning without its severity and subtype, the
    ``text`` block a whole schema record."""
    rst = (DOCS / "configuration.rst").read_text(encoding="utf-8")
    start = rst.index("**Incoming links.**")
    section = rst[start : rst.index("A name belongs to one declaration,", start)]
    warnings = [
        *_quoted_build(make_app, tmp_path / "counts", QUOTED_COUNTS),
        *_quoted_build(make_app, tmp_path / "entry", QUOTED_ENTRY),
        *_quoted_build(make_app, tmp_path / "keyword", QUOTED_KEYWORD),
    ]
    bare = {
        re.sub(r" \[needs\.[a-z_]+\]$", "", w.removeprefix("WARNING: "))
        for w in warnings
    }
    quoted = [
        line.removeprefix("   ")
        for line in section.splitlines()
        if line.startswith("   needs_types[")
    ]
    assert len(quoted) == 4
    assert [line for line in quoted if line not in bare] == []
    blocks = re.findall(
        r"\.\. code-block:: text\n\n((?:   .*\n)+)", section, flags=re.MULTILINE
    )
    records = ["\n".join(line[3:] for line in b.splitlines()) for b in blocks]
    assert len(records) == 2
    # the total's record (above the typed counts) and the count's, as the build gives
    # them: the second is this build's own
    assert records[1] in warnings
    assert records[0] == records[1].replace(" > from > spec", "").replace(
        " from need type 'spec' (or a type inheriting from it)", ""
    )


#: the need types and link types the "Typed counts" example of ``configuration.rst``
#: names, which the page leaves out of its TOML block
EXAMPLE_TYPES = """\
[needs.links.satisfies]

[needs.links.verifies]
"""

#: one need of each kind the example tells apart: a requirement nobody satisfies, an
#: architecture element a unit test alone verifies, a specification satisfying nothing
EXAMPLE_INDEX = """\
Example
=======

.. req:: Satisfied by nothing
   :id: REQ_1

.. arch:: Verified by a unit test alone
   :id: ARCH_1

.. spec:: Satisfies nothing
   :id: SPEC_1

.. unit_test:: Verifies the architecture element
   :id: UTEST_1
   :verifies: ARCH_1
"""


def _example_toml(rst: str) -> str:
    """The TOML block of the "Typed counts" part of ``configuration.rst``, unindented."""
    start = rst.index("**Typed counts.**")
    block = rst.index(".. code-block:: toml\n\n", start)
    lines: list[str] = []
    for line in rst[block:].splitlines()[2:]:
        if line and not line.startswith("   "):
            break
        lines.append(line.removeprefix("   "))
    return "\n".join(lines).strip() + "\n"


def test_the_configuration_page_example_reports_what_it_says(
    make_app: Any, tmp_path: Path
) -> None:
    """The TOML example of the "Typed counts" part of ``configuration.rst``, built as
    written beside the need types it names, gives no configuration finding (each count
    declared) and the three ``link_fail`` its comments imply: the requirement no
    specification satisfies, the architecture element no integration test verifies (at
    ``warning``: its unit test meets the other count), the specification satisfying no
    requirement. A misspelt type, key, keyword or value in the example is red here."""
    toml = _example_toml((DOCS / "configuration.rst").read_text(encoding="utf-8"))
    types = "".join(
        f'\n[needs.types.{name}]\ntitle = "{name}"\nprefix = "{prefix}"\n'
        for name, prefix in [
            ("req", "REQ_"),
            ("arch", "ARCH_"),
            ("spec", "SPEC_"),
            ("unit_test", "UTEST_"),
            ("integration_test", "IT_"),
        ]
    )
    src = tmp_path / "example"
    src.mkdir()
    for name, text in (
        ("conf.py", TOML_CONF),
        ("ubproject.toml", f"{EXAMPLE_TYPES}{types}\n{toml}"),
        ("index.rst", EXAMPLE_INDEX),
    ):
        (src / name).write_text(text, encoding="utf-8")
    app = make_app("needs", srcdir=src, freshenv=True)
    app.build()
    warnings = build_warnings(app)
    assert [w for w in warnings if "[needs." in w] == []
    assert len(warnings) == 3
    schema = SphinxNeedsData(app.env).get_schema()
    assert sorted(
        c.key
        for need_type in ("req", "arch", "spec")
        for c in schema.for_type(need_type).typed_counts()
    ) == [
        ("from", "satisfies", "spec"),
        ("from", "verifies", "integration_test"),
        ("from", "verifies", "unit_test"),
        ("to", "satisfies", "req"),
    ]
    assert {
        need_id: [
            (
                v["subtype"],
                v["details"]["severity"],
                v["details"]["field"],
                v["details"]["schema_path"],
                v["details"].get("source_type"),
                v["details"].get("target_type"),
            )
            for v in found
        ]
        for need_id, found in _violations(app).items()
    } == {
        "REQ_1": [
            (
                "link_fail",
                "violation",
                "satisfies_back",
                "links > schema > properties > satisfies_back > from > spec > minItems",
                "spec",
                None,
            )
        ],
        "ARCH_1": [
            (
                "link_fail",
                "warning",
                "verifies_back",
                "links > schema > properties > verifies_back > from > integration_test"
                " > minItems",
                "integration_test",
                None,
            )
        ],
        "SPEC_1": [
            (
                "link_fail",
                "violation",
                "satisfies",
                "links > schema > properties > satisfies > to > req > minItems",
                None,
                "req",
            )
        ],
    }
