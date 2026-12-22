"""Where the linked need stands: ``points_to`` on a link type's entry and a need type's.

``points_to`` is one of ``"upstream"`` (the linked need comes first; the default),
``"downstream"`` (it comes after) and ``"peer"`` (neither comes first). A link type's
entry gives its own value, and a need type's entry of the link type may give another, for
the links written on its needs: the value of a (need type, link type) pair is the type's
own entry's, else the nearest ancestor's along ``inherits``, else the link type's own,
else ``"upstream"`` -- read through one resolver, :meth:`FieldsSchema.points_to`.
sphinx-needs checks it and keeps it, and acts on it nowhere: no link, check, view or
exported file moves with it. The shared corpus pins the resolution
(``tests/fixtures/field_declaration_conformance.toml``); this module pins what the corpus
does not compare: the configuration findings and their texts, the API (the resolver
agreeing with each need type's schema), the ``conf.py`` route, and that ``needs.json`` is
the same with it as without it.
"""

import dataclasses
import json
from pathlib import Path
from typing import Any, get_args

import pytest

from sphinx_needs.config import (
    LINK_POINTS_TO_VALUES,
    LinkPointsTo,
    NeedLinksConfig,
    NeedTypeLinkDeclaration,
)
from sphinx_needs.data import SphinxNeedsData
from sphinx_needs.derive import DeriveInvalid, parse_derive
from sphinx_needs.needs import NEED_TYPE_LINK_KEYS, NEED_TYPE_LINK_SHAPE_KEYS
from sphinx_needs.needs_schema import FieldsSchema, LinkDisplayConfig, LinkSchema
from sphinx_needs_testkit import build_warnings


def _project(conf: str, index: str) -> dict:
    return {
        "buildername": "needs",
        "files": [(Path("conf.py"), conf), (Path("index.rst"), index)],
    }


def _needs(app: Any) -> dict[str, Any]:
    data = json.loads(Path(app.outdir, "needs.json").read_text("utf8"))
    return data["versions"][data["current_version"]]["needs"]


def _read(schema: FieldsSchema, need_type: str | None, link_type: str) -> str | None:
    """A pair's value, read through the resolver; asserted equal to the need type's
    schema's declaration of the link type, which the resolver reads."""
    got = schema.points_to(need_type, link_type)
    link = schema.for_type(need_type).get_link_field(link_type)
    assert got == (None if link is None else link.points_to), (need_type, link_type)
    return got


def test_the_names_are_one_constant() -> None:
    """The three names are one constant, which the TypedDict's ``Literal`` is; the key
    is a need type's own (a key of its entry that narrows nothing), no part of a link
    type's shape."""
    assert LINK_POINTS_TO_VALUES == ("upstream", "downstream", "peer")
    assert get_args(LinkPointsTo) == LINK_POINTS_TO_VALUES
    # each declaration of the key is typed by the alias, not by names of its own
    for klass in (NeedLinksConfig, NeedTypeLinkDeclaration, LinkSchema):
        assert "LinkPointsTo" in str(klass.__annotations__["points_to"]), klass
    assert "points_to" in NEED_TYPE_LINK_KEYS
    assert "points_to" not in NEED_TYPE_LINK_SHAPE_KEYS


CONF_NAMES = """\
extensions = ["sphinx_needs"]
needs_build_json = True
suppress_warnings = ["needs.deprecated"]
needs_links = {
    "satisfies": {"points_to": "upstream"},
    "satisfied_by": {"points_to": "downstream"},
    "related": {"points_to": "peer"},
    "plain": {},
    "parent_needs": {"points_to": "downstream"},
}
needs_extra_links = [{"option": "realised_by", "points_to": "downstream"}]
needs_types = [
    {"directive": "req", "title": "Requirement", "prefix": "R_"},
    {"directive": "spec", "title": "Specification", "prefix": "S_"},
]
"""

INDEX_NAMES = """\
Points to
=========

.. req:: Requirement
   :id: REQ_1
   :satisfied_by: SPEC_1
   :realised_by: SPEC_1

.. spec:: Specification
   :id: SPEC_1
   :satisfies: REQ_1
   :related: REQ_1
   :plain: REQ_1
   :parent_needs: REQ_1
"""


@pytest.mark.parametrize("test_app", [_project(CONF_NAMES, INDEX_NAMES)], indirect=True)
def test_points_to_is_one_of_three_names(test_app: Any) -> None:
    """Each of the three names is accepted, with no warning (a ``-W`` build passes), on
    ``needs_links``, ``needs_extra_links`` and a core link type's entry, and kept as the
    link type's own value; a link type that gives none, ``links`` among them, is
    ``"upstream"``. A need type with no entry reads the link type's value, and so does a
    need type the schema does not know. The links are held as any link type's."""
    app = test_app
    app.build()
    assert build_warnings(app) == []
    schema = SphinxNeedsData(app.env).get_schema()
    expected = {
        "satisfies": "upstream",
        "satisfied_by": "downstream",
        "related": "peer",
        "plain": "upstream",
        "parent_needs": "downstream",
        "realised_by": "downstream",
        "links": "upstream",
    }
    for need_type in (None, "req", "spec"):
        assert {
            name: _read(schema, need_type, name)
            for name in schema.iter_link_field_names()
            if not name.endswith("_back")
        } == expected, need_type
    # no such link type
    assert schema.points_to("spec", "nothing") is None
    assert schema.points_to(None, "nothing") is None
    # a need type the schema does not know reads like a need type with no entry: the
    # link type's own value, else "upstream"; no such link type is still None
    assert schema.points_to("nope", "satisfied_by") == "downstream"
    assert schema.points_to("nope", "plain") == "upstream"
    assert schema.points_to("nope", "nothing") is None
    needs = _needs(app)
    assert needs["SPEC_1"]["satisfies"] == ["REQ_1"]
    assert needs["REQ_1"]["satisfied_by"] == ["SPEC_1"]
    assert needs["SPEC_1"]["satisfied_by_back"] == ["REQ_1"]
    assert needs["REQ_1"]["realised_by"] == ["SPEC_1"]


def _wrong_conf(option: str, value: object) -> str:
    entry = {
        "needs_links": f'needs_links = {{"satisfied_by": {{"points_to": {value!r}}}}}',
        "needs_extra_links": (
            "needs_extra_links = "
            f'[{{"option": "satisfied_by", "points_to": {value!r}}}]'
        ),
        "needs_types": (
            'needs_links = {"satisfied_by": {"points_to": "peer"}}\n'
            'needs_types = [{"directive": "req", "title": "Requirement", '
            f'"prefix": "R_", "links": {{"satisfied_by": {{"points_to": {value!r}}}}}}}]'
        ),
    }[option]
    return (
        'extensions = ["sphinx_needs"]\n'
        "needs_build_json = True\n"
        'suppress_warnings = ["needs.deprecated"]\n'
        f"{entry}\n"
    )


INDEX_WRONG = """\
Points to
=========

.. req:: Requirement
   :id: REQ_1

.. req:: Another
   :id: REQ_2
   :satisfied_by: REQ_1
"""

#: where each option names the entry, and the value the type then reads
_WRONG_WHERE = {
    "needs_links": ("needs_links['satisfied_by']", "upstream"),
    "needs_extra_links": ("needs_extra_links['satisfied_by']", "upstream"),
    # a list of need types names an entry by its position; the type reads the link
    # type's own value, as if the key were not written
    "needs_types": ("needs_types entry 1 ('req').links['satisfied_by']", "peer"),
}


@pytest.mark.parametrize(
    ("value", "got"),
    [
        ("up", "'up'"),
        ("source", "'source'"),
        ("target", "'target'"),
        ("both", "'both'"),
        ("Downstream", "'Downstream'"),
        (1, "int"),
        (True, "bool"),
        ("", "''"),
    ],
    ids=[
        "another-string",
        "an-old-name-source",
        "an-old-name-target",
        "an-old-name-both",
        "a-name-in-another-case",
        "a-number",
        "a-boolean",
        "the-empty-string",
    ],
)
@pytest.mark.parametrize("option", ["needs_links", "needs_extra_links", "needs_types"])
def test_a_points_to_that_is_no_name_is_ignored(
    option: str, value: object, got: str, make_app: Any, tmp_path: Path
) -> None:
    """A value that is none of the three names -- another string, one of the old names,
    a name in another case, a number, a boolean -- is one ``needs.config`` warning
    naming it, the key is ignored and the build goes on: a link type's entry then has
    the default, ``"upstream"``, and a need type's entry reads as if it did not give the
    key (the link type's own value)."""
    srcdir = tmp_path / "src"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(_wrong_conf(option, value), encoding="utf8")
    (srcdir / "index.rst").write_text(INDEX_WRONG, encoding="utf8")
    app = make_app("needs", srcdir=srcdir, freshenv=True)
    where, reads = _WRONG_WHERE[option]
    try:
        app.build()
        assert build_warnings(app) == [
            f"WARNING: {where} has a 'points_to' that is not one of "
            f"'upstream', 'downstream' and 'peer' (got {got}); the key is ignored "
            "[needs.config]"
        ]
        schema = SphinxNeedsData(app.env).get_schema()
        assert _read(schema, "req", "satisfied_by") == reads
        assert _needs(app)["REQ_2"]["satisfied_by"] == ["REQ_1"]
    finally:
        app.cleanup()


#: ``dependent``, the key's name before ``points_to``, on each route a link type's or a
#: need type's entry is read by
CONF_OLD_KEY = """\
extensions = ["sphinx_needs"]
needs_build_json = True
suppress_warnings = ["needs.deprecated"]
needs_links = {"satisfies": {"dependent": "target"}}
needs_extra_links = [{"option": "blocks", "dependent": "target"}]
needs_types = {
    "spec": {
        "title": "Specification",
        "prefix": "S_",
        "links": {"satisfies": {"dependent": "target"}, "rel": {"dependent": "both"}},
    },
}
"""

INDEX_OLD_KEY = """\
Old key
=======

.. spec:: Specification
   :id: SPEC_1
   :satisfies: SPEC_1
   :blocks: SPEC_1
   :rel: SPEC_1
"""


@pytest.mark.parametrize(
    "test_app", [_project(CONF_OLD_KEY, INDEX_OLD_KEY)], indirect=True
)
def test_dependent_is_an_unknown_key(test_app: Any) -> None:
    """``dependent`` is no alias of ``points_to``: on a ``needs_links``, a
    ``needs_extra_links`` and a need type's entry (of a link type declared otherwise,
    and of one declared on need types alone) it is an unknown key, reported as any is,
    and ignored; the default, ``"upstream"``, stands."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        # a need type's entries are read first, when the configuration is
        "WARNING: needs_types['spec'].links['satisfies'] has an unknown key "
        "'dependent'; known keys are allow_dead_links, arrow, color, copy, default, "
        "derive, description, incoming, line, outgoing, points_to, predicates, "
        "schema, severity, style, style_end, style_part, style_start, summary, "
        "target_types, to; the key is ignored [needs.config]",
        "WARNING: needs_types['spec'].links['rel'] has an unknown key 'dependent'; "
        "known keys are allow_dead_links, arrow, color, copy, default, derive, "
        "description, incoming, line, outgoing, points_to, predicates, schema, "
        "severity, style, style_end, style_part, style_start, summary, target_types, to; "
        "the key is ignored [needs.config]",
        "WARNING: needs_links['satisfies'] has an unknown key 'dependent'; known keys "
        "are allow_dead_links, arrow, color, copy, default, derive, derive_by_type, "
        "description, incoming, line, outgoing, parse_conditions, "
        "parse_dynamic_functions, parse_variants, points_to, predicates, schema, "
        "style, style_end, style_part, style_start, summary, target_types; the key is "
        "ignored [needs.config]",
        "WARNING: needs_extra_links['blocks'] has an unknown key 'dependent'; known "
        "keys are allow_dead_links, arrow, color, copy, default, derive, "
        "derive_by_type, description, incoming, line, option, outgoing, "
        "parse_conditions, parse_dynamic_functions, parse_variants, points_to, "
        "predicates, schema, style, style_end, style_part, style_start, summary, "
        "target_types; the key is ignored [needs.config]",
    ]
    schema = SphinxNeedsData(app.env).get_schema()
    for need_type in (None, "spec"):
        for link_type in ("satisfies", "blocks", "rel"):
            assert _read(schema, need_type, link_type) == "upstream", link_type
    needs = _needs(app)
    assert needs["SPEC_1"]["satisfies"] == ["SPEC_1"]
    assert needs["SPEC_1"]["rel"] == ["SPEC_1"]


#: one link type ``rel`` (its own value ``"peer"``) and one ``bare`` (none), over a
#: chain of four types and two other roots: each step of the resolution once
TOML_STEPS = """\
[needs.links.rel]
points_to = "peer"

[needs.links.bare]

[needs.types.a]
title = "A"
prefix = "A_"

[needs.types.a.links.rel]
points_to = "downstream"

[needs.types.a.links.bare]
points_to = "downstream"

[needs.types.b]
title = "B"
prefix = "B_"
inherits = "a"

[needs.types.c]
title = "C"
prefix = "C_"
inherits = "b"

[needs.types.c.links.rel]
points_to = "upstream"

[needs.types.d]
title = "D"
prefix = "D_"
inherits = "c"

[needs.types.d.links.rel]
description = "Says nothing of points_to"

[needs.types.e]
title = "E"
prefix = "E_"

[needs.types.f]
title = "F"
prefix = "F_"

[needs.types.f.links.rel]
"""

#: the same project as :data:`TOML_STEPS`, as a ``conf.py`` writes it
CONF_STEPS = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_links = {"rel": {"points_to": "peer"}, "bare": {}}
needs_types = [
    {
        "directive": "a",
        "title": "A",
        "prefix": "A_",
        "links": {"rel": {"points_to": "downstream"}, "bare": {"points_to": "downstream"}},
    },
    {"directive": "b", "title": "B", "prefix": "B_", "inherits": "a"},
    {
        "directive": "c",
        "title": "C",
        "prefix": "C_",
        "inherits": "b",
        "links": {"rel": {"points_to": "upstream"}},
    },
    {
        "directive": "d",
        "title": "D",
        "prefix": "D_",
        "inherits": "c",
        "links": {"rel": {"description": "Says nothing of points_to"}},
    },
    {"directive": "e", "title": "E", "prefix": "E_"},
    {"directive": "f", "title": "F", "prefix": "F_", "links": {"rel": {}}},
]
"""

#: (need type, link type) -> the value :data:`TOML_STEPS` gives the pair
STEPS = {
    # the type's own entry
    ("a", "rel"): "downstream",
    ("a", "bare"): "downstream",
    # the nearest ancestor's: a child stating nothing takes its parent's
    ("b", "rel"): "downstream",
    ("b", "bare"): "downstream",
    # a grandchild overriding it, for itself and its children
    ("c", "rel"): "upstream",
    ("c", "bare"): "downstream",
    # a great-grandchild whose entry is silent on it takes its parent's
    ("d", "rel"): "upstream",
    ("d", "bare"): "downstream",
    # a root with no entry, and with an entry silent on it: the link type's own
    ("e", "rel"): "peer",
    ("f", "rel"): "peer",
    # nothing anywhere: the default
    ("e", "bare"): "upstream",
    ("f", "bare"): "upstream",
    # no need type: the link type's own
    (None, "rel"): "peer",
    (None, "bare"): "upstream",
}

INDEX_STEPS = """\
Steps
=====

.. a:: A
   :id: A_001
   :rel: E_001

.. e:: E
   :id: E_001

.. d:: D
   :id: D_001
   :rel: A_001
   :bare: A_001
"""


def _build_steps(make_app: Any, srcdir: Path, *, toml: bool) -> dict[Any, Any]:
    srcdir.mkdir()
    if toml:
        conf = (
            'extensions = ["sphinx_needs"]\n'
            "needs_build_json = True\n"
            'needs_from_toml = "ubproject.toml"\n'
        )
        (srcdir / "ubproject.toml").write_text(TOML_STEPS, encoding="utf8")
    else:
        conf = CONF_STEPS
    (srcdir / "conf.py").write_text(conf, encoding="utf8")
    (srcdir / "index.rst").write_text(INDEX_STEPS, encoding="utf8")
    app = make_app("needs", srcdir=srcdir, freshenv=True)
    try:
        app.build()
        assert build_warnings(app) == []
        schema = SphinxNeedsData(app.env).get_schema()
        values = {pair: _read(schema, *pair) for pair in STEPS}
        needs = _needs(app)
        assert needs["D_001"]["rel"] == ["A_001"]
        assert needs["D_001"]["bare"] == ["A_001"]
        return values
    finally:
        app.cleanup()


def test_each_step_of_the_resolution(make_app: Any, tmp_path: Path) -> None:
    """A (need type, link type) pair's value is the type's own entry's, else the
    nearest ancestor's along ``inherits`` (down a chain of four, a grandchild's override
    holding for its child), else the link type's own, else ``"upstream"``; the resolver
    and each need type's schema agree on every pair, and no value is a finding (a
    ``-W`` build passes). The ``conf.py`` route (a list of need types) gives the same
    values as the ``ubproject.toml`` one."""
    assert _build_steps(make_app, tmp_path / "toml", toml=True) == STEPS
    assert _build_steps(make_app, tmp_path / "conf", toml=False) == STEPS


CONF_ENTRIES = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_links = {"satisfies": {"points_to": "upstream"}, "verified_by": {}}
needs_types = [
    {
        "directive": "req",
        "title": "Requirement",
        "prefix": "R_",
        "links": {"refines": {"points_to": "downstream"}},
    },
    {"directive": "sreq", "title": "Sub-requirement", "prefix": "SR_", "inherits": "req"},
    {
        "directive": "spec",
        "title": "Specification",
        "prefix": "S_",
        "links": {
            "refines": {"points_to": "upstream"},
            "satisfies": {"points_to": "downstream", "schema": {"maxItems": 1}},
            "verified_by": {"points_to": "peer", "schema": {"maxItems": 1}},
        },
    },
    {
        "directive": "wide",
        "title": "Widening",
        "prefix": "W_",
        "inherits": "spec",
        "links": {"verified_by": {"points_to": "upstream", "schema": {"maxItems": 3}}},
    },
    {"directive": "wchild", "title": "Its child", "prefix": "WC_", "inherits": "wide"},
    {"directive": "memo", "title": "Memo", "prefix": "M_", "links": {"refines": {}}},
    {"directive": "comp", "title": "Component", "prefix": "C_"},
]
"""

INDEX_ENTRIES = """\
Need types' entries
===================

.. req:: Requirement
   :id: REQ_1
   :refines: SPEC_1

.. req:: Another
   :id: REQ_2

.. sreq:: Sub-requirement
   :id: SREQ_1
   :refines: SPEC_1

.. spec:: Specification
   :id: SPEC_1
   :refines: REQ_1
   :satisfies: REQ_1, REQ_2

.. memo:: Memo
   :id: MEMO_1
   :refines: REQ_1

.. comp:: Component
   :id: COMP_1
"""


@pytest.mark.parametrize(
    "test_app", [_project(CONF_ENTRIES, INDEX_ENTRIES)], indirect=True
)
def test_points_to_on_a_need_types_entry(test_app: Any) -> None:
    """A need type's entry gives its own value, and is no narrowing: on a link type
    ``needs_links`` declares, an entry giving another value is used with the rest of
    the entry, with no finding (its ``schema`` holds); on a link type need types alone
    declare, roots giving different values all declare it (no ``type_conflict``), a
    child stating nothing takes its parent's, and a silent root is ``"upstream"`` -- the
    link type has no value of its own, so not the first root's. An entry refused for
    another key (``type_widening``) does not count, for its type nor its children, which
    read the declaration before it."""
    app = test_app
    app.build()
    assert build_warnings(app) == [
        "WARNING: needs_types['wide'].links['verified_by'] widens the field as need "
        "type 'spec' declares it: Child 'maxItems' 3 is greater than parent "
        "'maxItems' 1. [needs.type_widening]",
        # the rest of spec's entry is used: its schema holds
        "ERROR: Need 'SPEC_1' has schema violations:\n"
        "  Severity:       violation\n"
        "  Field:          satisfies\n"
        "  Need path:      SPEC_1\n"
        "  Schema path:    links > schema > properties > satisfies > maxItems\n"
        '  Schema message: ["REQ_1","REQ_2"] has more than 1 item '
        "[sn_schema_violation.link_fail]",
    ]
    schema = SphinxNeedsData(app.env).get_schema()
    pairs = {
        (None, "satisfies"): "upstream",
        ("req", "satisfies"): "upstream",
        ("spec", "satisfies"): "downstream",
        # a link type need types alone declare has no value of its own
        (None, "refines"): "upstream",
        ("req", "refines"): "downstream",
        ("sreq", "refines"): "downstream",
        ("spec", "refines"): "upstream",
        ("memo", "refines"): "upstream",
        # an entry refused by type_widening does not count, for its child neither
        ("spec", "verified_by"): "peer",
        ("wide", "verified_by"): "peer",
        ("wchild", "verified_by"): "peer",
        ("comp", "verified_by"): "upstream",
    }
    assert {pair: _read(schema, *pair) for pair in pairs} == pairs
    needs = _needs(app)
    assert needs["REQ_1"]["refines"] == ["SPEC_1"]
    assert needs["SREQ_1"]["refines"] == ["SPEC_1"]
    assert needs["SPEC_1"]["refines"] == ["REQ_1"]
    assert needs["MEMO_1"]["refines"] == ["REQ_1"]
    assert needs["COMP_1"]["refines"] == []
    assert needs["SPEC_1"]["satisfies"] == ["REQ_1", "REQ_2"]


#: a project setting ``points_to`` on every route a link type is declared by, and on
#: every kind of computed link type; ``POINTS_TO`` maps a link type to its entry's key,
#: ``BY_TYPE`` a need type to its entries of link types declared otherwise
CONF_EVERY_ROUTE = """\
extensions = ["sphinx_needs"]
needs_build_json = True
needs_reproducible_json = True
suppress_warnings = ["needs.deprecated"]
_UNION = {"kind": "union", "fields": ["satisfies", "satisfied_by"]}
_BY_TYPE = {"spec": {"kind": "links", "where": "type == 'req'"}}
_COPY = {"kind": "copy", "field": "id", "over": "satisfies"}
_SELECTED = {"kind": "links", "where": "type == 'comp'"}
_MENTIONED = {"kind": "content_links"}
needs_links = {
    "satisfies": {**POINTS_TO.get("satisfies", {})},
    "satisfied_by": {"outgoing": "is satisfied by", **POINTS_TO.get("satisfied_by", {})},
    "trace": {"derive": _UNION, **POINTS_TO.get("trace", {})},
    "refines": {"derive_by_type": _BY_TYPE, **POINTS_TO.get("refines", {})},
    "selected": {"derive": _SELECTED, **POINTS_TO.get("selected", {})},
    "mentions": {"derive": _MENTIONED, **POINTS_TO.get("mentions", {})},
    "covers": {"summary": True, **POINTS_TO.get("covers", {})},
}
needs_extra_links = [{"option": "old", **POINTS_TO.get("old", {})}]
needs_types = [
    {
        "directive": "req",
        "title": "Requirement",
        "prefix": "R_",
        "links": {
            "realised_by": {**POINTS_TO.get("realised_by", {})},
            **BY_TYPE.get("req", {}),
        },
    },
    {
        "directive": "spec",
        "title": "Specification",
        "prefix": "S_",
        "links": {
            "chain": {"derive": _COPY, **POINTS_TO.get("chain", {})},
            "both_ways": {"derive": _UNION, **POINTS_TO.get("both_ways", {})},
            **BY_TYPE.get("spec", {}),
        },
    },
    {
        "directive": "comp",
        "title": "Component",
        "prefix": "C_",
        "links": {"both_ways": {"derive": _UNION, **POINTS_TO.get("both_ways_c", {})}},
    },
]
"""

#: the value each link type of :data:`CONF_EVERY_ROUTE` is given on its own entry, or
#: on the one need type's entry that declares it (``both_ways_c``: ``comp``'s entry of
#: ``both_ways``, another value than ``spec``'s)
EVERY_ROUTE = {
    "satisfies": "upstream",
    "satisfied_by": "downstream",
    "trace": "peer",
    "refines": "downstream",
    "selected": "downstream",
    "mentions": "downstream",
    "covers": "downstream",
    "old": "downstream",
    "realised_by": "downstream",
    "chain": "downstream",
    "both_ways": "peer",
    "both_ways_c": "downstream",
}

#: the values need types' entries give link types declared otherwise, beside their
#: rules: a union, a summary, a derive_by_type, a links and a content_links rule
EVERY_TYPE = {
    "req": {"trace": "upstream", "covers": "peer", "refines": "peer"},
    "spec": {"trace": "downstream", "selected": "peer", "mentions": "upstream"},
}

#: the link types of :data:`CONF_EVERY_ROUTE`
EVERY_LINK_TYPE = [name for name in EVERY_ROUTE if name != "both_ways_c"]

INDEX_EVERY_ROUTE = """\
Every route
===========

.. req:: Requirement
   :id: REQ_1
   :realised_by: COMP_1

.. comp:: Component
   :id: COMP_1

.. spec:: Specification
   :id: SPEC_1
   :satisfies: REQ_1
   :satisfied_by: REQ_1
   :covers: REQ_1
   :old: REQ_1

   Mentions :need:`REQ_1`.
"""


def _build_every_route(
    make_app: Any,
    srcdir: Path,
    points_to: dict[str, str],
    by_type: dict[str, dict[str, str]],
    *,
    format_version: str | None = None,
) -> tuple[list[str], bytes, dict[tuple[str | None, str], str | None]]:
    srcdir.mkdir()
    given = {name: {"points_to": value} for name, value in points_to.items()}
    types = {
        need_type: {name: {"points_to": value} for name, value in links.items()}
        for need_type, links in by_type.items()
    }
    version = (
        ""
        if format_version is None
        else f"needs_json_format_version = {format_version!r}\n"
    )
    (srcdir / "conf.py").write_text(
        f"POINTS_TO = {given!r}\nBY_TYPE = {types!r}\n{version}{CONF_EVERY_ROUTE}",
        encoding="utf8",
    )
    (srcdir / "index.rst").write_text(INDEX_EVERY_ROUTE, encoding="utf8")
    app = make_app("needs", srcdir=srcdir, freshenv=True)
    try:
        app.build()
        schema = SphinxNeedsData(app.env).get_schema()
        stored = {
            (need_type, name): _read(schema, need_type, name)
            for need_type in (None, "req", "spec", "comp")
            for name in EVERY_LINK_TYPE
        }
        return (
            build_warnings(app),
            Path(app.outdir, "needs.json").read_bytes(),
            stored,
        )
    finally:
        app.cleanup()


def test_points_to_on_a_summary_or_union_link_type(
    make_app: Any, tmp_path: Path
) -> None:
    """On a summary link type (``summary = true``, a ``copy`` or ``collect``), a union,
    and a ``links`` or ``content_links`` rule's link type (an ordinary one for
    ``points_to``), beside a ``derive`` or a ``derive_by_type``, on a ``needs_links``
    entry and on a need type's entry alike -- different values on two types' entries of
    a union need types alone declare included -- ``points_to`` is accepted with no
    finding (no ``derive_invalid``, as ``summary = false`` beside a copy is, no
    ``type_conflict``) and kept as given; every rule computes its links as without
    it."""
    warnings, _, stored = _build_every_route(
        make_app, tmp_path / "with", EVERY_ROUTE, EVERY_TYPE
    )
    assert warnings == []
    # a link type's own value, on its needs_links or needs_extra_links entry
    for name in EVERY_LINK_TYPE:
        if name not in ("realised_by", "chain", "both_ways"):
            assert stored[(None, name)] == EVERY_ROUTE[name], name
    # a link type need types alone declare: each declaring type's own
    assert stored[("req", "realised_by")] == "downstream"
    for need_type, links in EVERY_TYPE.items():
        for name, value in links.items():
            assert stored[(need_type, name)] == value, (need_type, name)
    assert stored[("spec", "chain")] == "downstream"
    assert stored[("spec", "both_ways")] == "peer"
    assert stored[("comp", "both_ways")] == "downstream"
    plain_warnings, _, plain = _build_every_route(
        make_app, tmp_path / "without", {}, {}
    )
    assert plain_warnings == []
    assert set(plain.values()) == {"upstream"}


@pytest.mark.parametrize("format_version", [None, "2a2"], ids=["format-1", "draft"])
def test_needs_json_is_the_same_with_points_to_as_without(
    format_version: str | None, make_app: Any, tmp_path: Path
) -> None:
    """``points_to`` is not exported: two projects differing only in it, on every
    route a link type is declared by, on every kind of computed link type, and on need
    types' entries giving their own values, write the same ``needs.json``, byte for
    byte, in format 1 and in the draft -- every link computed as without it."""
    warnings, given, stored = _build_every_route(
        make_app,
        tmp_path / "with",
        EVERY_ROUTE,
        EVERY_TYPE,
        format_version=format_version,
    )
    plain_warnings, plain, _ = _build_every_route(
        make_app, tmp_path / "without", {}, {}, format_version=format_version
    )
    assert warnings == plain_warnings
    # the two projects differ: the values are in the schema, and not in the file
    assert stored[("req", "trace")] == "upstream"
    assert stored[("spec", "trace")] == "downstream"
    assert given == plain
    assert b"points_to" not in given
    assert b"downstream" not in given
    if format_version is None:
        needs = json.loads(given)["versions"][""]["needs"]
        assert needs["SPEC_1"]["trace"] == ["REQ_1"]
        assert needs["SPEC_1"]["refines"] == ["REQ_1"]
        assert needs["SPEC_1"]["selected"] == ["COMP_1"]
        assert needs["SPEC_1"]["mentions"] == ["REQ_1"]
        assert needs["SPEC_1"]["chain"] == ["REQ_1"]
        assert needs["SPEC_1"]["both_ways"] == ["REQ_1"]
        assert needs["REQ_1"]["realised_by"] == ["COMP_1"]
        assert needs["SPEC_1"]["old"] == ["REQ_1"]
    else:
        assert json.loads(given)["format_version"] == format_version


def test_points_to_is_no_role_of_a_rule() -> None:
    """A rule is no place for it: the link type's entry or a need type's gives it,
    beside the rules. Its old name in a rule is no role either, and nothing more."""
    assert parse_derive(
        {"kind": "links", "where": "type == 'req'", "points_to": "downstream"},
        on_link=True,
    ) == DeriveInvalid(
        "links",
        "kind 'links': 'points_to' is not a role; where the linked need stands is "
        "given on the link type's entry or a need type's, beside derive",
    )
    assert parse_derive(
        {"kind": "links", "where": "type == 'req'", "dependent": "target"},
        on_link=True,
    ) == DeriveInvalid("links", "kind 'links': 'dependent' is not a role")


def _link(**kwargs: Any) -> LinkSchema:
    return LinkSchema(
        name="blocks",
        schema={"type": "array", "items": {"type": "string"}},
        display=LinkDisplayConfig(incoming="blocked by", outgoing="blocks"),
        **kwargs,
    )


def test_the_link_schema_holds_one_of_the_names() -> None:
    """``LinkSchema.points_to`` is ``"upstream"`` unless given, and one of the names;
    a need type's declaration may hold another than the link type's own."""
    assert _link().points_to == "upstream"
    for value in LINK_POINTS_TO_VALUES:
        assert _link(points_to=value).points_to == value
        assert dataclasses.replace(_link(), points_to=value).points_to == value
    for value in ("up", "source", "target", "both", "", 1, True, None):
        with pytest.raises(
            ValueError,
            match="points_to must be one of 'upstream', 'downstream' and 'peer'",
        ):
            _link(points_to=value)
