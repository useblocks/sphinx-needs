# @Test suite for the Doxygen plan and the pairing rule, TEST_DOXYGEN_PLAN_1, test, [IMPL_DOXYGEN_PLAN_1, IMPL_DOXYGEN_IDS_1, IMPL_DOXYGEN_PAIRING_1, IMPL_DOXYGEN_DEFINITIONS_1]
"""The plan of a project's Doxygen needs, and the rule that pairs declarations with
definitions, against the design both tools are built from.

The pairing table is ubCode's (``ubc_codelinks::pairing``'s tests), case for case and
under the same names. The plan is tested on records built here, so that each rule of
section 5 is shown alone and the plan's purity with it (no file exists), and on the
design's worked example analysed from its files, whose needs are spelled out below as
the design writes them. The shared corpus (``tests/data/extraction/doxygen_mint.yaml``)
pins the plan of whole projects.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.analyse.doxygen_plan import (
    DUPLICATE_ID,
    Origin,
    Plan,
    UniverseFile,
    _extension,
    _stem,
    plan,
    sanitise,
    spell_destructor,
    spell_pointers,
    universe_files,
)
from sphinx_codelinks.analyse.entity import CodeScope
from sphinx_codelinks.analyse.models import (
    CodeDefinition,
    DoxygenBlock,
    DoxygenGroup,
    DoxygenTrace,
)
from sphinx_codelinks.analyse.pairing import choose
from sphinx_codelinks.config import (
    DoxygenNeedsConfigType,
    SourceAnalyseConfig,
    convert_doxygen_needs_config,
)
from sphinx_codelinks.source_discover.config import CommentType

from .test_extraction_fixtures import FIXTURE_DIR, _mint

# --------------------------------------------------------------------------------------
# The pairing rule


@pytest.mark.parametrize(
    ("own_signature", "candidates", "expected"),
    [
        # step 1: an equal signature, wherever it is
        pytest.param("(int)", [(1, "(int)")], [0], id="equal_signature"),
        pytest.param(
            "(int)", [(1, None), (2, "(int)")], [1], id="equal_signature_over_none"
        ),
        pytest.param(
            "(int)",
            [(1, "(double)"), (2, "(int)")],
            [1],
            id="equal_signature_over_other",
        ),
        pytest.param(None, [(1, None), (2, None)], [0, 1], id="both_without_signature"),
        # step 2: a missing signature on either side
        pytest.param("(int)", [(1, None)], [0], id="candidate_without_signature"),
        pytest.param(
            None, [(1, "(int)"), (2, "()")], [0, 1], id="own_without_signature"
        ),
        pytest.param("(int)", [(1, "(double)")], [], id="other_signatures_do_not_pair"),
        pytest.param("(int)", [], [], id="no_candidate"),
        # step 3: own file first, after the signature steps
        pytest.param(None, [(1, None), (0, None), (2, None)], [1], id="own_file_first"),
        pytest.param(
            "(int)",
            [(0, None), (1, "(int)")],
            [1],
            id="own_file_never_beats_a_signature",
        ),
        pytest.param(
            "(int)",
            [(0, "(int)"), (1, "(int)"), (0, "(int)")],
            [0, 2],
            id="two_in_own_file",
        ),
    ],
)
def test_the_pairing_rule(
    own_signature: str | None,
    candidates: list[tuple[int, str | None]],
    expected: list[int],
) -> None:
    """Each step of the rule, and the cases where steps meet, over candidates in the files
    ``0``, ``1`` and ``2``; ``own`` is in file ``0``."""
    assert choose(0, own_signature, candidates) == expected


def test_a_file_is_any_comparable_value() -> None:
    """The file is any comparable value: a path for the Doxygen plan, an index
    elsewhere."""
    candidates: list[tuple[str, str | None]] = [
        ("src/f.c", None),
        ("include/f.h", "(int)"),
    ]
    assert choose("include/f.h", "(int)", candidates) == [1]
    assert choose("src/g.c", "(long)", candidates) == [0]


# --------------------------------------------------------------------------------------
# Sanitising a name


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("Vec::operator==", "Vec_operator_eq_eq", id="operator_eq"),
        pytest.param("Vec::operator!=", "Vec_operator_not_eq", id="operator_not_eq"),
        pytest.param("operator()", "operator_lparen_rparen", id="call"),
        pytest.param("operator[]", "operator_lbracket_rbracket", id="index"),
        pytest.param("operator<<=", "operator_lt_lt_eq", id="shift_assign"),
        pytest.param("operator ->*", "operator_minus_gt_star", id="spaces_then_run"),
        pytest.param("operator,", "operator_comma", id="comma"),
        pytest.param(
            "a::operator+-*/%^&|~!=<>,()[]",
            "a_operator_plus_minus_star_slash_percent_caret_amp_pipe_tilde_not_eq_lt_gt"
            "_comma_lparen_rparen_lbracket_rbracket",
            id="every_operator_character",
        ),
        pytest.param("Vec::operator bool", "Vec_operator_bool", id="conversion"),
        pytest.param(
            "operator new[]", "operator_new", id="word_operator_run_untouched"
        ),
        pytest.param("my_operator==", "my_operator", id="preceded_by_underscore"),
        pytest.param("xoperator==", "xoperator", id="preceded_by_letter"),
        pytest.param("xéoperator==", "x_operator_eq_eq", id="preceded_by_non_ascii"),
        pytest.param("ns::Widget::draw", "ns_Widget_draw", id="qualified"),
        pytest.param("Widget::~Widget", "Widget_Widget", id="destructor"),
        pytest.param("__init__", "init", id="underscores_collapse"),
        pytest.param("a__b", "a_b", id="never_two_underscores"),
        pytest.param("include/bms.h", "include_bms_h", id="path"),
        pytest.param("café", "caf", id="non_ascii_letter"),
        pytest.param("日本", "", id="nothing_left"),
        pytest.param("", "", id="empty"),
        pytest.param("(uint32_t, const T&) const", "uint32_t_const_T_const", id="sig"),
    ],
)
def test_sanitise(text: str, expected: str) -> None:
    """Operators are spelled out first, then every run of characters that are not ASCII
    letters or digits is one ``_``, a leading and a trailing one dropped; the result
    never holds ``__``."""
    assert sanitise(text) == expected
    assert "__" not in sanitise(text)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        pytest.param("Motor::~Motor", "Motor::Motor_dtor", id="destructor"),
        pytest.param("ns::Widget::~Widget", "ns::Widget::Widget_dtor", id="qualified"),
        pytest.param("Foo<T>::~Foo", "Foo<T>::Foo_dtor", id="template"),
        pytest.param("~Motor", "Motor_dtor", id="alone"),
        pytest.param("Bits::operator~", "Bits::operator~", id="operator_tilde"),
        pytest.param("a ~ b", "a ~ b", id="no_name_after"),
        pytest.param("~Wídget", "W_dtorídget", id="non_ascii_after"),
        pytest.param("Motor::Motor", "Motor::Motor", id="constructor"),
    ],
)
def test_a_destructors_name(name: str, expected: str) -> None:
    """A destructor's ``~`` becomes ``_dtor`` after its name (X4), so its ID never equals
    its constructor's; ``operator~`` and a ``~`` that starts no name are no destructor
    (ubCode's cases)."""
    assert spell_destructor(name) == expected


@pytest.mark.parametrize(
    ("signature", "expected"),
    [
        pytest.param("(int*)", "int_ptr", id="pointer"),
        pytest.param("(const char**)", "const_char_ptr_ptr", id="two_pointers"),
        pytest.param("(const T&)", "const_T_ref", id="reference"),
        pytest.param("(std::string&&)", "std_string_rref", id="rvalue"),
        pytest.param("(int, long)", "int_long", id="none"),
    ],
)
def test_a_spelled_signature(signature: str, expected: str) -> None:
    """``&&``, ``&`` and ``*`` are spelled before sanitising, the ladder's spelled
    signature step (X4; ubCode's cases)."""
    assert sanitise(spell_pointers(signature)) == expected


@pytest.mark.parametrize(
    ("path", "stem", "extension"),
    [
        ("a.c", "a", "c"),
        ("dir/a.tar.gz", "a.tar", "gz"),
        (".h", ".h", ""),
        ("Makefile", "Makefile", ""),
        ("a.", "a", ""),
        ("x.y/z", "z", ""),
    ],
)
def test_a_file_s_stem_and_extension(path: str, stem: str, extension: str) -> None:
    """``{file}`` is the name without its last extension, which follows the last ``.``
    when that is not the name's first character (Rust's ``file_stem`` and
    ``extension``)."""
    assert (_stem(path), _extension(path)) == (stem, extension)


# --------------------------------------------------------------------------------------
# Records built here


def _scope(
    name: str | None,
    *,
    kind: str = "function",
    language: str = "cpp",
    node: str = "declaration",
    start: int = 1,
    end: int | None = None,
    mechanism: str = "doc_comment",
) -> CodeScope:
    return cast(
        "CodeScope",
        {
            "kind": node,
            "start": start,
            "end": start if end is None else end,
            "language": language,
            "entity_kind": kind,
            "qualified_name": name,
            "semantic": None if name is None else [{"kind": kind, "name": name}],
            "mechanism": mechanism,
        },
    )


def _block(  # a record has that many fields
    row: int,
    name: str | None,
    *,
    block: str = "entity",
    kind: str = "function",
    language: str | None = None,
    signature: str | None = "()",
    definition: bool = False,
    linkage: str | None = "external",
    need_id: str | None = None,
    title: str | None = None,
    title_from: str = "brief",
    body: str = "",
    declaration: str | None = None,
    traces: tuple[tuple[str, tuple[str, ...]], ...] = (),
    ingroup: tuple[str, ...] = (),
    group: tuple[str, str | None] | None = None,
    region_group: str | None = None,
    path: str = "",
) -> DoxygenBlock:
    """A Doxygen record at ``row``; an entity block's scope starts on the next line."""
    scope = None
    if block == "entity":
        scope = _scope(
            name,
            kind=kind,
            language=language or ("c" if path.endswith(".c") else "cpp"),
            node="function_definition" if definition else "declaration",
            start=row + 2,
        )
    return DoxygenBlock(
        Path(path),
        None,
        {"start": {"row": row, "column": 3}, "end": {"row": row, "column": 10}},
        cast("Any", None),
        None,
        block=block,
        title=title if title is not None else f"Title of {name}",
        title_from=title_from,
        body=body,
        declaration=declaration,
        signature=signature if block == "entity" else None,
        definition=definition,
        linkage=linkage if block == "entity" else None,
        need_id=need_id,
        traces=[
            DoxygenTrace(command=command, ids=list(ids), row=row)
            for command, ids in traces
        ],
        ingroup=list(ingroup),
        group=None
        if group is None
        else DoxygenGroup(command=group[0], name=group[1], title=None),
        region_group=region_group,
        scope=scope,
    )


def _definition(
    row: int,
    name: str,
    *,
    signature: str | None = "()",
    linkage: str = "external",
    path: str = "",
    kind: str = "function",
) -> CodeDefinition:
    language = "c" if path.endswith(".c") else "cpp"
    return CodeDefinition(
        Path(path),
        None,
        {"start": {"row": row, "column": 0}, "end": {"row": row, "column": 12}},
        cast("Any", None),
        signature=signature,
        linkage=linkage,
        declaration=f"void {name}()",
        scope=_scope(
            name,
            kind=kind,
            language=language,
            node="function_definition",
            start=row + 1,
            mechanism="definition",
        ),
    )


Record = tuple[str, DoxygenBlock | CodeDefinition]


def _universe(records: list[Record]) -> list[UniverseFile]:
    files: dict[str, tuple[list[DoxygenBlock], list[CodeDefinition]]] = {}
    for path, record in records:
        blocks, definitions = files.setdefault(path, ([], []))
        if isinstance(record, CodeDefinition):
            definitions.append(record)
        else:
            blocks.append(record)
    return [UniverseFile(path, tuple(b), tuple(d)) for path, (b, d) in files.items()]


def _plan(
    records: list[Record],
    table: dict[str, Any] | None = None,
    prefixes: dict[str, str] | None = None,
) -> Plan:
    config = convert_doxygen_needs_config(
        cast("DoxygenNeedsConfigType", {"type": "dd", **(table or {})})
    )
    return plan(_universe(records), config, {"dd": "DD_", **(prefixes or {})})


def _ids(result: Plan) -> list[str]:
    return [need.id for need in result.needs]


def _entity(path: str, row: int, name: str, **kwargs: Any) -> Record:
    return path, _block(row, name, path=path, **kwargs)


# --------------------------------------------------------------------------------------
# IDs


@pytest.mark.parametrize(
    ("records", "prefixes", "expected"),
    [
        pytest.param(
            [
                _entity("api.h", 0, "f", signature="()"),
                _entity("api.h", 2, "f", signature="(int)"),
            ],
            {},
            ["DD_F", "DD_F__INT"],
            id="overloads",
        ),
        pytest.param(
            [
                _entity("a.c", 0, "init", linkage="internal", definition=True),
                _entity("b.c", 0, "init", linkage="internal", definition=True),
            ],
            {"dd": "UNIT_"},
            ["UNIT_INIT__A", "UNIT_INIT__B"],
            id="static_twins",
        ),
        pytest.param(
            [_entity("a.c", 0, "init", linkage="internal", definition=True)],
            {"dd": "UNIT_"},
            ["UNIT_INIT__A"],
            id="static_alone",
        ),
        pytest.param(
            [
                _entity("w.hpp", 0, "Widget::Widget", kind="constructor"),
                _entity("w.hpp", 2, "Widget::~Widget", kind="destructor"),
            ],
            {},
            ["DD_WIDGET_WIDGET", "DD_WIDGET_WIDGET_DTOR"],
            id="constructor_destructor",
        ),
        pytest.param(
            [
                _entity("s.hpp", 0, "S::put", signature="(int)", kind="method"),
                _entity("s.hpp", 2, "S::put", signature="(int*)", kind="method"),
            ],
            {},
            ["DD_S_PUT__INT", "DD_S_PUT__INT_PTR"],
            id="pointer_overloads",
        ),
        pytest.param(
            [
                _entity("x/util.h", 0, "f", signature="(int)"),
                _entity("y/util.h", 0, "f", signature="(int)"),
                _entity("x.c", 0, "f", linkage="internal", definition=True),
            ],
            {},
            ["DD_F__X__UTIL", "DD_F__Y", "DD_F__X"],
            id="suffix_meets_a_static_function",
        ),
        pytest.param(
            [
                _entity("v.hpp", 0, "Vec::operator==", kind="operator"),
                _entity("v.hpp", 2, "Vec::operator!=", kind="operator"),
            ],
            {},
            ["DD_VEC_OPERATOR_EQ_EQ", "DD_VEC_OPERATOR_NOT_EQ"],
            id="operators",
        ),
        pytest.param(
            [_entity("x/util.h", 0, "clamp"), _entity("y/util.h", 0, "clamp")],
            {},
            ["DD_CLAMP__X", "DD_CLAMP__Y"],
            id="same_stem_directories",
        ),
        pytest.param(
            [
                _entity("inc/f.h", 0, "f"),
                _entity("src/f.c", 0, "f", definition=True),
            ],
            {},
            ["DD_F__H", "DD_F__C"],
            id="header_and_source",
        ),
        pytest.param(
            [
                _entity("a.c", 0, "f", linkage="internal", definition=True),
                _entity("m.h", 0, "f_a"),
            ],
            {},
            ["DD_F__A", "DD_F_A"],
            id="static_beside_suffix_lookalike",
        ),
        pytest.param(
            [_entity("w.hpp", 0, "ns::Widget::draw", kind="method")],
            {},
            ["DD_NS_WIDGET_DRAW"],
            id="qualified",
        ),
    ],
)
def test_the_design_s_id_table(
    records: list[Record], prefixes: dict[str, str], expected: list[str]
) -> None:
    """Each row of the ID table of section 5.4: the candidate (a destructor's ``~``
    spelled), the file a file-local name always carries, and the ladder's file,
    signature, spelled signature, kind, extension and directory, regrouped against every
    derived ID before each step and climbing again when a suffix meets another need's
    ID."""
    assert sorted(_ids(_plan(records, prefixes=prefixes))) == sorted(expected)


def test_a_static_function_of_a_file_with_no_name_carries_nothing() -> None:
    """A file whose stem sanitises to nothing gives a file-local name no suffix, as an
    empty ladder value appends nothing."""
    result = _plan([_entity("src/+.c", 0, "init", linkage="internal", definition=True)])
    assert _ids(result) == ["DD_INIT"]


def test_an_id_does_not_depend_on_any_order() -> None:
    """The plan of a universe is the same whatever order its files and their records come
    in: every step reads only a need's own file, signature and kind."""
    records = [
        _entity("a.hpp", 0, "f", signature="(int)"),
        _entity("a.hpp", 2, "f", signature="(double)"),
        _entity("b.hpp", 0, "f", signature="(int)"),
        _entity("x/util.h", 0, "clamp"),
        _entity("y/util.h", 0, "clamp"),
        _entity("api.h", 4, "Reset"),
        _entity("api.h", 6, "reset"),
        _entity("a.c", 0, "init", linkage="internal", definition=True),
        ("a.c", _definition(10, "f", path="a.c")),
    ]
    table = {"implementation": {"type": "unit", "link": "implements"}}
    expected = _plan(records, table).to_dict()
    rng = random.Random(4630)
    for _ in range(20):
        shuffled = records[:]
        rng.shuffle(shuffled)
        assert _plan(shuffled, table).to_dict() == expected


def test_an_unrelated_entity_moves_no_id() -> None:
    """Adding an entity of another candidate, before or after every file, changes no ID;
    adding one of the same candidate renames its namesakes, as section 5.4 says."""
    base = [
        _entity("inc/api.h", 0, "f", signature="(int)"),
        _entity("inc/api.h", 2, "g"),
        _entity("src/a.c", 0, "init", linkage="internal", definition=True),
    ]
    ids = _ids(_plan(base))
    for added in (_entity("aaa/x.h", 0, "other"), _entity("zzz/x.h", 0, "other")):
        assert [i for i in _ids(_plan([*base, added])) if i != "DD_OTHER"] == ids
    renamed = _ids(_plan([*base, _entity("inc/api.h", 4, "f", signature="(double)")]))
    assert "DD_F" not in renamed
    assert {"DD_F__INT", "DD_F__DOUBLE"} <= set(renamed)


#: what a ``doxygen_duplicate_id`` finding says follows from it, before its cure
DROPPED = (
    "this one is not created, and the implementation and membership links to it are "
    "dropped; "
)


def test_a_collision_left_is_reported_and_not_created() -> None:
    """Derived IDs the ladder cannot separate, and a derived ID equal to an explicit one:
    every derived need holding it is left out, with a finding at its site naming every
    site of the ID, and how many derived it and how many were given it by ``@need_id``
    (W11: a pinned ID is never called derived); the explicit need is created, and two
    equal explicit IDs both are."""
    result = _plan(
        [
            _entity("api.h", 0, "Reset"),
            _entity("api.h", 2, "reset"),
            _entity("api.h", 4, "g", need_id="DD_F"),
            _entity("api.h", 6, "f"),
            _entity("api.h", 8, "x1", need_id="DD_X"),
            _entity("api.h", 10, "x2", need_id="DD_X"),
        ]
    )
    assert _ids(result) == ["DD_F", "DD_X", "DD_X"]
    assert [(f.code, f.row, f.message) for f in result.findings] == [
        (
            DUPLICATE_ID,
            0,
            "Doxygen need ID 'DD_RESET' is derived for 2 entities (api.h:1, api.h:3); "
            + DROPPED
            + "give each one '@need_id'",
        ),
        (
            DUPLICATE_ID,
            2,
            "Doxygen need ID 'DD_RESET' is derived for 2 entities (api.h:1, api.h:3); "
            + DROPPED
            + "give each one '@need_id'",
        ),
        (
            DUPLICATE_ID,
            6,
            "Doxygen need ID 'DD_F' is derived for 1 entity and given by '@need_id' "
            "to 1 (api.h:5, api.h:7); " + DROPPED + "give each derived one '@need_id'",
        ),
    ]


def test_a_name_that_sanitises_to_nothing_is_its_kind() -> None:
    """A ``{name}`` with no ASCII letter or digit is the need's kind: the entity's,
    ``file`` or ``group``, or an implementation need's definition's kind."""
    result = _plan(
        [
            _entity("a.h", 0, "日本"),
            _entity("a.h", 2, "Ñ", kind="class"),
            ("a.h", _block(4, None, block="group", group=("defgroup", "中"))),
            ("d.c", _definition(0, "日本", path="d.c")),
        ],
        {
            "groups": {"type": "grp", "link": "member_of"},
            "implementation": {"type": "unit", "link": "implements"},
        },
        {"grp": "G_", "unit": "U_"},
    )
    assert sorted(_ids(result)) == [
        "DD_CLASS",
        "DD_FUNCTION",
        "G_GROUP",
        "U_FUNCTION",
    ]


# --------------------------------------------------------------------------------------
# Pairing in the plan


_IMPLEMENTATION = {"implementation": {"type": "unit", "link": "implements"}}


def _implements(result: Plan) -> dict[str, tuple[str, ...]]:
    return {
        need.id: need.links.get("implements", ())
        for need in result.needs
        if need.origin is Origin.IMPLEMENTATION
    }


def test_c_ignores_signatures_in_both_directions() -> None:
    """A record of a C file pairs without its signature: a header prototype with a ``.c``
    definition of other parameter types, a ``.c`` declaration with a definition of any
    signature."""
    result = _plan(
        [
            _entity("m.h", 0, "measure", signature="(uint8_t)"),
            ("m.c", _definition(0, "measure", signature="(int)", path="m.c")),
            _entity("p.c", 0, "ping", signature="(int)"),
            ("p.cpp", _definition(0, "ping", signature="(long)", path="p.cpp")),
        ],
        _IMPLEMENTATION,
        {"unit": "UNIT_"},
    )
    assert _implements(result) == {
        "UNIT_MEASURE": ("DD_MEASURE",),
        "UNIT_PING": ("DD_PING",),
    }


def test_a_static_definition_pairs_in_its_own_file_only() -> None:
    """The plan leaves an internal definition out of the candidates of a declaration in
    another file, before the rule chooses."""
    result = _plan(
        [
            _entity("h.h", 0, "helper"),
            ("a.c", _definition(0, "helper", linkage="internal", path="a.c")),
            ("b.c", _definition(0, "helper", path="b.c")),
            _entity("c.c", 0, "local", linkage="internal"),
            ("c.c", _definition(3, "local", linkage="internal", path="c.c")),
        ],
        _IMPLEMENTATION,
        {"unit": "UNIT_"},
    )
    assert _implements(result) == {
        "UNIT_HELPER": ("DD_HELPER",),
        "UNIT_LOCAL__C": ("DD_LOCAL__C",),
    }
    assert {need.site.path for need in result.needs if need.id == "UNIT_HELPER"} == {
        "b.c"
    }


def test_definitions_of_one_file_one_name_and_signature_are_one() -> None:
    """A conditional's arms in one file are one definition, sited at the first; in C the
    signature does not tell arms apart, in C++ it does."""
    result = _plan(
        [
            _entity("api.h", 0, "f"),
            _entity("api.h", 2, "g", signature="(int)"),
            ("f.c", _definition(1, "f", path="f.c")),
            ("f.c", _definition(5, "f", signature="(int)", path="f.c")),
            ("g.cpp", _definition(1, "g", signature="(long)", path="g.cpp")),
            ("g.cpp", _definition(5, "g", signature="(int)", path="g.cpp")),
        ],
        _IMPLEMENTATION,
        {"unit": "UNIT_"},
    )
    sites = {
        need.id: (need.site.path, need.site.row)
        for need in result.needs
        if need.origin is Origin.IMPLEMENTATION
    }
    assert sites == {"UNIT_F": ("f.c", 1), "UNIT_G": ("g.cpp", 5)}


def test_a_documented_definition_becomes_its_implementation_need() -> None:
    """A definition documented by its own block that pairs: the block mints no need of
    its own; the implementation need takes its ID, title, body, traces and membership.
    Unpaired, the block is an ordinary entity need."""
    result = _plan(
        [
            _entity("v.h", 0, "open"),
            _entity(
                "v.c",
                0,
                "open",
                definition=True,
                need_id="IMPL_OPEN",
                title="Opens fast",
                body="Both coils.",
                traces=(("satisfies", ("REQ_B",)),),
                ingroup=("valves",),
            ),
            ("v.c", _definition(1, "open", path="v.c")),
            _entity("v.c", 6, "alone", definition=True),
            ("v.c", _definition(7, "alone", path="v.c")),
        ],
        {
            "trace_commands": ["satisfies"],
            "groups": {"type": "grp", "link": "member_of"},
            **_IMPLEMENTATION,
        },
        {"grp": "GRP_"},
    )
    needs = {need.id: need for need in result.needs}
    assert sorted(needs) == ["DD_ALONE", "DD_OPEN", "IMPL_OPEN"]
    implementation = needs["IMPL_OPEN"]
    assert implementation.title == "Opens fast"
    assert implementation.content == (
        ".. code-block:: c\n\n   void open()\n\nBoth coils."
    )
    assert dict(implementation.links) == {
        "implements": ("DD_OPEN",),
        "member_of": ("GRP_VALVES",),
        "satisfies": ("REQ_B",),
    }
    assert implementation.entity is not None
    assert implementation.entity["mechanism"] == "doc_comment"
    assert (implementation.site.row, needs["DD_ALONE"].origin) == (1, Origin.DOXYGEN)


def test_a_link_to_a_need_not_created_is_left_out() -> None:
    """When the declaration's derived ID equals an explicit one, the declaration's need is
    not created, and the implementation need does not link to its ID, which would name
    the explicit need."""
    result = _plan(
        [
            _entity("api.h", 0, "g", need_id="DD_F"),
            _entity("api.h", 2, "f"),
            ("f.c", _definition(0, "f", path="f.c")),
        ],
        _IMPLEMENTATION,
        {"unit": "UNIT_"},
    )
    assert _implements(result) == {"UNIT_F": ()}


def test_a_link_to_a_need_of_an_undeclared_type_is_left_out() -> None:
    """A planned need of a type the prefixes do not list (the build's declared types) is
    not created, so the implementation and membership links to it are left out, as for
    a need the ladder leaves undecided; the needs themselves stay in the plan (the
    creation counts and reports them). A trace command's ID, and a membership link to a
    group no block defines, name no planned need and stay."""
    result = _plan(
        [
            ("g.h", _block(0, None, block="group", group=("defgroup", "grp"))),
            _entity(
                "g.h",
                2,
                "f",
                region_group="grp",
                traces=(("satisfies", ("REQ_F",)),),
            ),
            _entity("g.h", 4, "h", ingroup=("elsewhere",)),
            ("f.c", _definition(0, "f", path="f.c")),
        ],
        {
            "type": "design",
            "trace_commands": ["satisfies"],
            "groups": {"type": "grp", "link": "member_of"},
            **_IMPLEMENTATION,
        },
        {"unit": "UNIT_"},
    )
    assert {need.id: dict(need.links) for need in result.needs} == {
        "GRP": {},
        "F": {"satisfies": ("REQ_F",)},
        "H": {"member_of": ("ELSEWHERE",)},
        "UNIT_F": {},
    }


# --------------------------------------------------------------------------------------
# Rules that skip


def test_a_rule_that_skips_makes_no_need() -> None:
    """Only functions: a rule types every function, and one with neither ``files`` nor
    ``kinds`` (it selects every comment) skips the rest. The file and the class make no
    need, and the class' membership no link; a group block is no comment a rule
    selects, so the group need is made."""
    result = _plan(
        [
            ("api.h", _block(0, None, block="file", title="The API")),
            ("api.h", _block(2, None, block="group", group=("defgroup", "api"))),
            _entity("api.h", 4, "Filter", kind="class", region_group="api"),
            _entity("api.h", 6, "start", region_group="api"),
        ],
        {
            "type": "doc",
            "rules": [{"kinds": ["function"], "type": "dd"}, {"skip": True}],
            "groups": {"type": "grp", "link": "member_of"},
        },
        {"doc": "DOC_", "grp": "GRP_"},
    )
    assert {need.id: dict(need.links) for need in result.needs} == {
        "GRP_API": {},
        "DD_START": {"member_of": ("GRP_API",)},
    }


def test_a_skipped_declaration_pairs_with_nothing() -> None:
    """A definition that implements only a skipped declaration makes no implementation
    need, as one implementing an undocumented declaration; a definition that implements
    a skipped and a kept declaration implements only the kept one."""
    result = _plan(
        [
            _entity("legacy/f.h", 0, "f"),
            _entity("legacy/g.h", 0, "g"),
            _entity("include/g.h", 0, "g"),
            ("src/f.c", _definition(0, "f", path="src/f.c")),
            ("src/g.c", _definition(0, "g", path="src/g.c")),
        ],
        {"rules": [{"files": ["legacy/**"], "skip": True}], **_IMPLEMENTATION},
        {"unit": "UNIT_"},
    )
    assert _ids(result) == ["DD_G", "UNIT_G"]
    assert _implements(result) == {"UNIT_G": ("DD_G",)}


def test_a_skipped_comment_documents_no_definition() -> None:
    """A skipped comment on a definition that pairs is not taken over: the
    implementation need is the undocumented definition's (derived ID, the title
    template, no body, no trace or membership link, the definition as its entity). A
    skipped comment on a definition that does not pair makes no need."""
    result = _plan(
        [
            _entity("v.h", 0, "open"),
            _entity(
                "src/v.c",
                0,
                "open",
                definition=True,
                need_id="IMPL_OPEN",
                title="Opens fast",
                body="Both coils.",
                traces=(("satisfies", ("REQ_B",)),),
                ingroup=("valves",),
            ),
            ("src/v.c", _definition(1, "open", path="src/v.c")),
            _entity("src/v.c", 6, "alone", definition=True),
            ("src/v.c", _definition(7, "alone", path="src/v.c")),
        ],
        {
            "trace_commands": ["satisfies"],
            "rules": [{"files": ["src/**"], "skip": True}],
            "groups": {"type": "grp", "link": "member_of"},
            **_IMPLEMENTATION,
        },
        {"grp": "GRP_", "unit": "UNIT_"},
    )
    needs = {need.id: need for need in result.needs}
    assert sorted(needs) == ["DD_OPEN", "UNIT_OPEN"]
    implementation = needs["UNIT_OPEN"]
    assert implementation.title == "open"
    assert implementation.content == ".. code-block:: c\n\n   void open()"
    assert dict(implementation.links) == {"implements": ("DD_OPEN",)}
    assert implementation.entity is not None
    assert implementation.entity["mechanism"] == "definition"


def test_a_rule_without_files_selects_every_file_and_skip_keeps_the_order() -> None:
    """The first matching rule wins whether it skips or types: a typing rule before a
    skipping one keeps what it selects, a skipping one before a typing one removes
    it."""
    records = [_entity("a/x.h", 0, "x"), _entity("b/y.h", 0, "y")]
    typed_first = _plan(
        records,
        {"rules": [{"files": ["a/**"], "type": "t"}, {"skip": True}]},
        {"t": "T_"},
    )
    skipped_first = _plan(
        records,
        {"rules": [{"skip": True}, {"files": ["a/**"], "type": "t"}]},
        {"t": "T_"},
    )
    assert _ids(typed_first) == ["T_X"]
    assert _ids(skipped_first) == []


# --------------------------------------------------------------------------------------
# Groups and links


def test_a_group_takes_its_parent_and_its_members_link_to_it() -> None:
    """A group's parents are its blocks' ``ingroup`` names, else its first block's
    region; an entity's are its ``ingroup`` names, else its region's group; a name no
    block defines is linked by the ID the group template derives."""
    result = _plan(
        [
            ("g.h", _block(0, None, block="group", group=("defgroup", "outer"))),
            (
                "g.h",
                _block(
                    2,
                    None,
                    block="group",
                    group=("defgroup", "inner"),
                    region_group="outer",
                ),
            ),
            _entity("g.h", 4, "f", region_group="inner"),
            _entity("g.h", 6, "g", region_group="inner", ingroup=("elsewhere",)),
        ],
        {"groups": {"type": "grp", "link": "member_of"}},
        {"grp": "GRP_"},
    )
    links = {need.id: dict(need.links) for need in result.needs}
    assert links == {
        "GRP_OUTER": {},
        "GRP_INNER": {"member_of": ("GRP_OUTER",)},
        "DD_F": {"member_of": ("GRP_INNER",)},
        "DD_G": {"member_of": ("GRP_ELSEWHERE",)},
    }


def test_without_groups_no_group_need_and_no_membership() -> None:
    result = _plan(
        [
            ("g.h", _block(0, None, block="group", group=("defgroup", "outer"))),
            _entity("g.h", 2, "f", region_group="outer", ingroup=("x",)),
        ]
    )
    assert [(need.id, dict(need.links)) for need in result.needs] == [("DD_F", {})]


_GROUPS = {"groups": {"type": "grp", "link": "member_of"}}


def _group(path: str, row: int, name: str, **kwargs: Any) -> Record:
    return path, _block(row, None, block="group", group=("defgroup", name), **kwargs)


def _types(result: Plan) -> dict[str, str]:
    return {need.id: need.type for need in result.needs}


def test_a_rule_selects_a_comment_by_its_groups_nested_ones_included() -> None:
    """A rule's ``groups`` selects a comment whose entity is a member of a listed group,
    by ``@ingroup`` or by its region, or of a group nested in one, at any depth
    (decision Y12, the user's "need types from the Doxygen groups"); a comment in no
    such group falls through to the next rule, or the table."""
    result = _plan(
        [
            _group("d.h", 0, "drivers"),
            _group("d.h", 2, "adc", ingroup=("drivers",)),
            _group("d.h", 4, "fast_adc", region_group="adc"),
            _entity("d.h", 6, "fast_read", region_group="fast_adc"),
            _entity("d.h", 8, "reset", ingroup=("drivers",)),
            _entity("d.h", 10, "helper"),
            _entity("d.h", 12, "other", ingroup=("elsewhere",)),
        ],
        {"rules": [{"groups": ["drivers"], "type": "drv"}], **_GROUPS},
        {"drv": "DRV_", "grp": "GRP_"},
    )
    assert _types(result) == {
        "GRP_DRIVERS": "grp",
        "GRP_ADC": "grp",
        "GRP_FAST_ADC": "grp",
        "DRV_FAST_READ": "drv",
        "DRV_RESET": "drv",
        "DD_HELPER": "dd",
        "DD_OTHER": "dd",
    }


def test_only_a_rule_naming_the_group_kind_selects_a_group_s_need() -> None:
    """A group's need is selected only by a rule whose ``kinds`` names ``group``: by its
    own name or a group it is nested in, and by the file of the block it is made from.
    Its type and template fall back to ``groups``', never to the table's; a rule
    without ``kinds`` (here the catch-all) leaves group needs alone."""
    result = _plan(
        [
            _group("a/g.h", 0, "drivers"),
            _group("a/g.h", 2, "adc", ingroup=("drivers",)),
            _group("b/g.h", 0, "app"),
            _entity("a/g.h", 4, "f", region_group="adc"),
        ],
        {
            "rules": [
                {"kinds": ["group"], "groups": ["adc"], "type": "mod"},
                {"kinds": ["group"], "files": ["b/**"], "id_template": "APP_{name}"},
                {"type": "doc"},
            ],
            **_GROUPS,
        },
        {"mod": "MOD_", "grp": "GRP_", "doc": "DOC_"},
    )
    assert _types(result) == {
        "GRP_DRIVERS": "grp",
        "MOD_ADC": "mod",
        "DOC_F": "doc",
        "APP_APP": "grp",
    }
    links = {need.id: dict(need.links) for need in result.needs}
    assert links["MOD_ADC"] == {"member_of": ("GRP_DRIVERS",)}
    assert links["DOC_F"] == {"member_of": ("MOD_ADC",)}


def test_a_skipped_group_makes_no_need_and_takes_its_links_along() -> None:
    """A group a rule skips makes no need, nor do the groups nested in it (they match
    the same rule), and the membership links to them are dropped, not left dead; the
    members are still in them for the rules that follow."""
    result = _plan(
        [
            _group("g.h", 0, "public"),
            _group("g.h", 2, "internal"),
            _group("g.h", 4, "debug", ingroup=("internal",)),
            _entity("g.h", 6, "dump", ingroup=("debug", "public")),
        ],
        {
            "rules": [
                {"kinds": ["group"], "groups": ["internal"], "skip": True},
                {"groups": ["debug"], "type": "dbg"},
            ],
            **_GROUPS,
        },
        {"dbg": "DBG_", "grp": "GRP_"},
    )
    assert {need.id: dict(need.links) for need in result.needs} == {
        "GRP_PUBLIC": {},
        "DBG_DUMP": {"member_of": ("GRP_PUBLIC",)},
    }


def test_a_group_is_never_a_member_of_itself() -> None:
    """A group's own name is left out of its parents, whether an ``@ingroup`` of one of
    its blocks names it or its region is its own (X1)."""
    result = _plan(
        [
            _group("g.h", 0, "a", ingroup=("a", "outer")),
            (
                "g.h",
                _block(
                    2, None, block="group", group=("defgroup", "b"), region_group="b"
                ),
            ),
        ],
        _GROUPS,
        {"grp": "GRP_"},
    )
    assert {need.id: dict(need.links) for need in result.needs} == {
        "GRP_A": {"member_of": ("GRP_OUTER",)},
        "GRP_B": {},
    }


def test_a_membership_cycle_ends_where_it_closes() -> None:
    """Groups that are each other's members are nested in each other: the walk ends
    where the cycle closes, and both are selected through either."""
    result = _plan(
        [
            _group("g.h", 0, "a", ingroup=("b",)),
            _group("g.h", 2, "b", ingroup=("a",)),
            _entity("g.h", 4, "f", ingroup=("a",)),
        ],
        {"rules": [{"groups": ["b"], "type": "t"}], **_GROUPS},
        {"t": "T_", "grp": "GRP_"},
    )
    assert _types(result)["T_F"] == "t"


def test_rules_select_by_group_without_the_groups_table() -> None:
    """Membership is the comments', so ``rules[].groups`` selects without ``groups``
    configured (which only decides whether groups become needs)."""
    result = _plan(
        [_group("g.h", 0, "drivers"), _entity("g.h", 2, "f", ingroup=("drivers",))],
        {"rules": [{"groups": ["drivers"], "type": "drv"}]},
        {"drv": "DRV_"},
    )
    assert _ids(result) == ["DRV_F"]


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param(_entity("a.h", 0, "f"), ("function", "declaration"), id="decl"),
        pytest.param(
            _entity("a.h", 0, "f", definition=True),
            ("function", "definition"),
            id="inline_definition",
        ),
        pytest.param(
            _entity("a.h", 0, "C::m", kind="method"),
            ("method", "declaration"),
            id="method",
        ),
        pytest.param(_entity("a.h", 0, "C", kind="class"), ("class",), id="class"),
        pytest.param(
            ("a.h", _block(0, None, block="file", title="F")), ("file",), id="file"
        ),
        pytest.param(_group("a.h", 0, "g"), ("group",), id="group"),
    ],
)
def test_each_need_is_tagged_with_what_it_is(
    record: Record, expected: tuple[str, ...]
) -> None:
    """A need's tags: its kind, then ``declaration`` or ``definition`` for a
    function-like entity, by whether the entity has a body (decision Y11)."""
    result = _plan([record], _GROUPS, {"grp": "GRP_"})
    assert [need.tags for need in result.needs] == [expected]


def test_an_implementation_need_is_tagged_and_tags_turn_off() -> None:
    """An implementation need is its definition's kind, ``definition`` and
    ``implementation``; ``tags = false`` tags no need."""
    records = [
        _entity("f.h", 0, "f"),
        ("src/f.c", _definition(0, "f", path="src/f.c")),
    ]
    tagged = _plan(records, _IMPLEMENTATION, {"unit": "UNIT_"})
    assert {need.id: need.tags for need in tagged.needs} == {
        "DD_F": ("function", "declaration"),
        "UNIT_F": ("function", "definition", "implementation"),
    }
    untagged = _plan(records, {"tags": False, **_IMPLEMENTATION}, {"unit": "UNIT_"})
    assert [need.tags for need in untagged.needs] == [(), ()]


def test_a_glob_key_that_selects_no_file_is_a_finding() -> None:
    """A ``rules[].files`` or ``implementation.files`` that selects no file of the
    universe, files without records included, is one finding about the configuration
    (decision Y8): no path, row 0, naming the key; an empty universe gives none."""
    universe = [
        UniverseFile("drivers/source/drv.c"),
        UniverseFile("drivers/include/drv.h"),
    ]
    config = convert_doxygen_needs_config(
        cast(
            "DoxygenNeedsConfigType",
            {
                "type": "dd",
                "rules": [
                    {"files": ["source/"], "type": "t"},
                    {"files": ["lib/**"], "type": "t"},
                    {"kinds": ["file"], "skip": True},
                ],
                "implementation": {
                    "type": "u",
                    "link": "l",
                    "files": ["src/**"],
                },
            },
        )
    )
    findings = plan(universe, config, {}).findings
    assert [(f.code, f.path, f.row) for f in findings] == [
        ("doxygen_glob_unmatched", "", 0),
        ("doxygen_glob_unmatched", "", 0),
    ]
    assert [f.message.split("`")[1] for f in findings] == [
        "doxygen_needs.implementation.files",
        "doxygen_needs.rules[1].files",
    ]
    assert plan([], config, {}).findings == ()


def test_a_rule_group_no_comment_names_is_a_finding() -> None:
    """V3: a group name of a rule's ``groups`` that no block of the universe defines or
    names in an ``@ingroup`` is one finding about the configuration (no path, row 0),
    without a suggestion when no group is close; a universe of files without records
    knows no group, and an empty universe gives none."""
    config = convert_doxygen_needs_config(
        cast(
            "DoxygenNeedsConfigType",
            {"type": "dd", "rules": [{"groups": ["drivers"], "type": "t"}]},
        )
    )
    findings = plan([UniverseFile("drv.c")], config, {}).findings
    assert [(f.code, f.path, f.row, f.message) for f in findings] == [
        (
            "doxygen_group_unmatched",
            "",
            0,
            "`doxygen_needs.rules[0].groups` names `drivers`, which is no Doxygen "
            "group of the project",
        )
    ]
    assert plan([], config, {}).findings == ()


def test_the_paths_of_files_without_records_join_the_universe(tmp_path: Path) -> None:
    """``universe_files`` lists every file it is given, a file with no record too, so
    the plan sees what a glob key could select."""
    files = universe_files([], [], tmp_path, [tmp_path / "a.c", tmp_path / "b" / "c.h"])
    assert [(file.path, file.blocks, file.definitions) for file in files] == [
        ("a.c", (), ()),
        ("b/c.h", (), ()),
    ]


def test_a_duplicate_id_s_message_lists_five_sites() -> None:
    """Each needs of a colliding ID is reported at its site, and the message lists the
    first five sites in plan order and counts the rest: N collisions give N messages of
    bounded length, not N of N sites each (review T-trivial)."""
    records = [
        _entity("n.h", row * 2, name)
        for row, name in enumerate(["x_y", "x__y", "x___y", "_x_y", "x_y_", "__x_y"])
    ]
    findings = _plan(records).findings
    assert len(findings) == 6
    assert {finding.message for finding in findings} == {
        "Doxygen need ID 'DD_X_Y' is derived for 6 entities (n.h:1, n.h:3, n.h:5, "
        "n.h:7, n.h:9, and 1 more); this one is not created, and the implementation and "
        "membership links to it are dropped; give each one '@need_id'"
    }
    five = _plan(records[:5]).findings
    assert "n.h:9); this one" in five[0].message


def test_links_merge_in_first_appearance_order() -> None:
    """Commands of one link type merge into one list, each ID once: implementation links
    first, then traces in source order, then membership."""
    result = _plan(
        [
            _entity(
                "a.h",
                0,
                "f",
                traces=(
                    ("partof", ("EXT",)),
                    ("satisfies", ("A", "B")),
                    ("verifies", ("B", "C")),
                ),
                ingroup=("g1", "g1"),
            ),
            _entity(
                "f.c",
                0,
                "f",
                definition=True,
                traces=(("satisfies", ("D", "DD_F")),),
            ),
            ("f.c", _definition(1, "f", path="f.c")),
        ],
        {
            "trace_commands": [
                "satisfies",
                {"command": "verifies", "link": "satisfies"},
                {"command": "partof", "link": "member_of"},
            ],
            "groups": {"type": "grp", "link": "member_of"},
            "implementation": {"type": "unit", "link": "satisfies"},
        },
        {"grp": "GRP_", "unit": "UNIT_"},
    )
    links = {need.id: dict(need.links) for need in result.needs}
    assert links == {
        "DD_F": {"member_of": ("EXT", "GRP_G1"), "satisfies": ("A", "B", "C")},
        "UNIT_F": {"satisfies": ("DD_F", "D")},
    }


# --------------------------------------------------------------------------------------
# The design's worked example, from its files


_EXAMPLE = yaml.safe_load(
    (FIXTURE_DIR / "doxygen_mint.yaml").read_text(encoding="utf-8")
)


def test_the_worked_example(tmp_path: Path) -> None:
    """Section 2: the build mints exactly four needs, as the design spells them."""
    result = _mint(_EXAMPLE["header_source_pair"], tmp_path)
    needs = [
        (need["id"], need["type"], need["title"], need["links"])
        for need in result["needs"]
    ]
    assert needs == [
        ("GRP_BMS_CELL_PROTECTION", "swgroup", "Cell Protection", {}),
        (
            "GRP_BMS_CONTACTOR",
            "swgroup",
            "High-Voltage Contactor Actuator",
            {
                "member_of": ["GRP_BMS_CELL_PROTECTION"],
                "satisfies": ["ARCH_CONTACTOR_ACTUATOR"],
            },
        ),
        (
            "DD_BMS_CONTACTOR_OPEN",
            "dd",
            "De-energise both coil channels within 10 ms of the open command",
            {
                "member_of": ["GRP_BMS_CONTACTOR"],
                "satisfies": ["SWREQ_CONTACTOR_DEENERGISE"],
            },
        ),
        (
            "UNIT_BMS_CONTACTOR_OPEN",
            "unit",
            "bms_contactor_open",
            {"implements": ["DD_BMS_CONTACTOR_OPEN"]},
        ),
    ]
    contents = [need["content"] for need in result["needs"]]
    assert contents == [
        "",
        "Drives the two coil channels of the main contactor.",
        ".. code-block:: cpp\n"
        "\n"
        "   uint32_t bms_contactor_open(uint32_t now_ms);\n"
        "\n"
        "Both channels are written in the same call, so the measured reaction\n"
        "is the call itself.\n"
        "\n"
        ".. rubric:: Parameters\n"
        "\n"
        "- ``now_ms`` (in): Current time in milliseconds.\n"
        "\n"
        ".. rubric:: Returns\n"
        "\n"
        "Time at which the coils were released, in ms.",
        ".. code-block:: c\n\n   uint32_t bms_contactor_open(uint32_t now_ms)",
    ]
    assert result["needs"][2]["site"] == {
        "path": "include/bms_contactor.h",
        "row": 11,
        "column": 3,
    }
    assert result["findings"] == []


@pytest.mark.parametrize(
    "case", ["unrelated_addition_before", "unrelated_addition_after"]
)
def test_an_unrelated_file_moves_none_of_the_example_s_needs(
    tmp_path: Path, case: str
) -> None:
    """The corpus' two additions to the worked example keep every one of its needs."""
    example = _mint(_EXAMPLE["header_source_pair"], tmp_path / "example")
    added = _mint(_EXAMPLE[case], tmp_path / case)
    assert all(need in added["needs"] for need in example["needs"])
    assert len(added["needs"]) == len(example["needs"]) + 1


# --------------------------------------------------------------------------------------
# The plan's shape


def test_the_plan_reads_only_its_records() -> None:
    """The plan is pure: its files exist nowhere, and the same records give the same
    plan twice."""
    records = [_entity("nowhere/a.h", 0, "f"), ("nowhere/a.c", _definition(0, "f"))]
    assert _plan(records, _IMPLEMENTATION) == _plan(records, _IMPLEMENTATION)


def test_needs_are_sorted_by_site_then_origin() -> None:
    """Needs on one site are listed group, then entity or file, then implementation;
    sites by path, row and column."""
    result = _plan(
        [
            ("b.h", _block(0, None, block="group", group=("defgroup", "g"))),
            _entity("a.h", 4, "f"),
            _entity("a.h", 2, "g"),
        ],
        {"groups": {"type": "grp", "link": "member_of"}},
    )
    assert [(n.site.path, n.site.row, n.origin) for n in result.needs] == [
        ("a.h", 2, Origin.DOXYGEN),
        ("a.h", 4, Origin.DOXYGEN),
        ("b.h", 0, Origin.GROUP),
    ]


def test_sited_in_selects_the_needs_a_directive_creates() -> None:
    result = _plan([_entity("a.h", 0, "f"), _entity("b.h", 0, "g")])
    assert [need.id for need in result.sited_in({"b.h"})] == ["DD_G"]


def test_universe_files_groups_records_by_relative_path(tmp_path: Path) -> None:
    """The analysis' records, by their path relative to ``src_dir``, in path order."""
    blocks = [
        _block(0, "f", path=str(tmp_path / "src" / "b.h")),
        _block(0, "g", path=str(tmp_path / "a.h")),
    ]
    definitions = [_definition(0, "f", path=str(tmp_path / "src" / "b.c"))]
    universe = universe_files(blocks, definitions, tmp_path)
    assert [(f.path, len(f.blocks), len(f.definitions)) for f in universe] == [
        ("a.h", 1, 0),
        ("src/b.c", 0, 1),
        ("src/b.h", 1, 0),
    ]


# --------------------------------------------------------------------------------------
# Definitions in the analysis


def _analyse(
    tmp_path: Path,
    files: dict[str, str],
    table: dict[str, Any],
    *,
    switch: bool = True,
    comment_type: CommentType = CommentType.cpp,
) -> SourceAnalyse:
    paths = []
    for relative, text in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        paths.append(path)
    analyse = SourceAnalyse(
        SourceAnalyseConfig(
            src_files=paths,
            src_dir=tmp_path,
            comment_type=comment_type,
            get_oneline_needs=False,
            get_need_id_refs=False,
            get_doxygen_needs=switch,
            doxygen_needs_config=convert_doxygen_needs_config(
                cast("DoxygenNeedsConfigType", table)
            ),
        )
    )
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run(log_summary=False)
    return analyse


@pytest.mark.parametrize(
    ("switch", "table", "comment_type", "read"),
    [
        pytest.param(True, _IMPLEMENTATION, CommentType.cpp, True, id="on"),
        pytest.param(False, _IMPLEMENTATION, CommentType.cpp, False, id="switch_off"),
        pytest.param(True, {}, CommentType.cpp, False, id="no_implementation"),
        pytest.param(True, _IMPLEMENTATION, CommentType.python, False, id="python"),
    ],
)
def test_definitions_are_read_only_when_they_can_pair(
    tmp_path: Path,
    switch: bool,
    table: dict[str, Any],
    comment_type: CommentType,
    read: bool,
) -> None:
    """Definitions are read with ``get_doxygen_needs`` on and ``implementation``
    configured, in a C and C++ project: nobody else pays for them."""
    analyse = _analyse(
        tmp_path,
        {"a.cpp": "void f() {}\n"},
        table,
        switch=switch,
        comment_type=comment_type,
    )
    assert [d.scope["qualified_name"] for d in analyse.definitions] == (
        ["f"] if read else []
    )


def test_a_file_without_comments_is_read_for_definitions_only(tmp_path: Path) -> None:
    """A file without comments gives its definitions, and is still no source file of the
    marker passes, so their counts do not change."""
    analyse = _analyse(
        tmp_path,
        {"plain.c": "int add(int a, int b) { return a + b; }\n"},
        _IMPLEMENTATION,
    )
    assert [d.scope["qualified_name"] for d in analyse.definitions] == ["add"]
    assert analyse.src_files == []
    assert analyse.all_marked_content == analyse.definitions


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(["src/**"], ["src/a.c"], id="below"),
        pytest.param(["*.c"], ["lib/b.c", "src/a.c"], id="any_depth"),
        pytest.param(["**", "!lib/**"], ["src/a.c"], id="negated"),
    ],
)
def test_implementation_files_match_as_include_does(
    tmp_path: Path, files: list[str], expected: list[str]
) -> None:
    """``implementation.files`` selects the files whose definitions are read, matched
    against the path relative to ``src_dir`` as ``source_discover.include`` is."""
    analyse = _analyse(
        tmp_path,
        {"src/a.c": "void a(void) {}\n", "lib/b.c": "void b(void) {}\n"},
        {"implementation": {"type": "unit", "link": "implements", "files": files}},
    )
    found = sorted(
        d.filepath.relative_to(tmp_path).as_posix() for d in analyse.definitions
    )
    assert found == expected


def test_definitions_place_no_comment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading the definitions places no comment: the attachment runs as often with
    ``implementation`` as without it."""
    from sphinx_codelinks.analyse import utils

    calls: list[int] = []
    real = utils.associate

    def counting(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(utils, "associate", counting)
    source = "".join(f"/** @brief F{n}. */\nvoid f{n}(void) {{}}\n" for n in range(20))
    counts = []
    for table in ({}, _IMPLEMENTATION):
        calls.clear()
        _analyse(tmp_path / str(len(counts)), {"a.c": source}, table)
        counts.append(len(calls))
    assert counts[0] == counts[1] == 20
