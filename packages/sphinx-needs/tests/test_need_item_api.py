"""Test the need item API."""

import pickle

import pytest

from sphinx_needs.data import NeedsInfoType
from sphinx_needs.need_item import (
    NeedConstraintResults,
    NeedItem,
    NeedLink,
    NeedModification,
    NeedPartData,
    NeedsContent,
)
from sphinx_needs.needs_schema import FieldSchema, FieldsSchema, TypeFieldsSchema


def core() -> NeedsInfoType:
    return {
        "id": "abc",
        "type": "type",
        "type_name": "type title",
        "type_prefix": "type prefix",
        "type_color": "#000000",
        "type_style": "node",
        "status": None,
        "tags": ["tag1"],
        "constraints": ("const1",),
        "title": "title",
        "collapse": False,
        "arch": {},
        "style": None,
        "layout": None,
        "hide": False,
        "external_css": "external_link",
        "has_dead_links": False,
        "has_forbidden_dead_links": False,
        "sections": (),
        "signature": None,
    }


def content(content: str = "content") -> NeedsContent:
    return NeedsContent(doctype=".rst", content=content)


def test_need_item_validate():
    with pytest.raises(TypeError, match=r"NeedItem core must be a dictionary."):
        NeedItem(core=1, content=content(), extras={}, links={}, source=None)

    with pytest.raises(
        TypeError, match=r"NeedItem content must be a NeedsContent instance."
    ):
        NeedItem(core=core(), content=1, extras={}, links={}, source=None)

    with pytest.raises(
        TypeError, match=r"NeedItem source must obey the NeeItemSourceProtocol."
    ):
        NeedItem(core=core(), content=content(), extras={}, links={}, source=1)

    with pytest.raises(TypeError, match=r"NeedItem extras must be a dictionary."):
        NeedItem(core=core(), content=content(), extras=1, links={}, source=None)

    with pytest.raises(TypeError, match=r"NeedItem links must be a dictionary."):
        NeedItem(core=core(), content=content(), extras={}, links=1, source=None)

    with pytest.raises(
        TypeError,
        match=r"NeedItem links must be a dictionary of lists of NeedLink instances.",
    ):
        NeedItem(
            core=core(), content=content(), extras={}, links={"a": [1]}, source=None
        )

    with pytest.raises(TypeError, match=r"NeedItem backlinks must be a dictionary."):
        NeedItem(
            core=core(),
            content=content(),
            extras={},
            links={},
            backlinks=1,
            source=None,
        )

    with pytest.raises(
        TypeError,
        match=r"NeedItem backlinks must be a dictionary of lists of NeedLink instance.",
    ):
        NeedItem(
            core=core(),
            content=content(),
            extras={},
            links={},
            backlinks={"a": [1]},
            source=None,
        )

    core_copy = core()
    del core_copy["id"]
    with pytest.raises(
        ValueError, match="NeedItem core missing required keys: \\['id'\\]"
    ):
        NeedItem(core=core_copy, content=content(), extras={}, links={}, source=None)

    with pytest.raises(
        ValueError, match="NeedItem core contains extra keys: \\['other'\\]"
    ):
        NeedItem(
            core=core() | {"other": "a"},
            content=content(),
            extras={},
            links={},
            source=None,
        )

    with pytest.raises(
        ValueError,
        match="NeedItem keys must be unique across core, computed, extras, links, and backlinks. Duplicate keys: \\['id', 'is_need', 'other'\\]",  # noqa: RUF043
    ):
        NeedItem(
            core=core(),
            content=content(),
            extras={"id": "value1", "is_need": "value2", "other": "x"},
            links={"other": ["y"]},
            source=None,
        )

    with pytest.raises(
        ValueError,
        match="Backlink keys must be the same as link keys, difference found: \\['a', 'b'\\]",
    ):
        NeedItem(
            core=core(),
            content=content(),
            extras={},
            links={"b": ["value1"]},
            backlinks={"a": ["value1"]},
            source=None,
        )


def test_need_item_get(snapshot):
    item = NeedItem(
        core=core(),
        content=content(),
        extras={"extra1": "value1", "extra2": "value2"},
        links={"link1": ["ref1"], "link2": ["ref2"]},
        backlinks={"link1": ["ref3"], "link2": []},
        source=None,
    )

    assert sorted(item) == snapshot(name="item_list")
    assert sorted(item.keys()) == snapshot(name="item_keys")
    assert {**item} == snapshot(name="item_unpacked")

    assert "id" in item
    assert "extra1" in item
    assert "docname" in item
    assert "link1" in item
    assert "link1_back" in item
    assert "non_existent" not in item

    with pytest.raises(KeyError, match="'non_existent'"):
        item["non_existent"]
    assert item.get("non_existent", "default") == "default"
    assert item["id"] == "abc"
    assert item.get("id") == "abc"
    assert item.get("extra1") == "value1"
    assert item["extra1"] == "value1"
    assert item.get("link1") == ["ref1"]
    assert item["link1"] == ["ref1"]
    assert item.get("link1_back") == ["ref3"]
    assert item["link1_back"] == ["ref3"]

    assert sorted(item.iter_extra_keys()) == ["extra1", "extra2"]
    assert sorted(item.iter_extra_items()) == [
        ("extra1", "value1"),
        ("extra2", "value2"),
    ]
    assert item.get_extra("extra1") == "value1"
    with pytest.raises(KeyError, match="'unknown_extra'"):
        item.get_extra("unknown_extra")
    assert sorted(item.iter_links_keys()) == ["link1", "link2"]
    assert sorted(item.iter_links_items()) == [("link1", ["ref1"]), ("link2", ["ref2"])]
    assert sorted(item.iter_links_items(as_str=True)) == [
        ("link1", ["ref1"]),
        ("link2", ["ref2"]),
    ]
    assert sorted(item.iter_links_items(as_str=False)) == [
        ("link1", [NeedLink(id="ref1")]),
        ("link2", [NeedLink(id="ref2")]),
    ]
    assert item.get_links("link1") == ["ref1"]
    assert item.get_links("link1", as_str=True) == ["ref1"]
    assert item.get_links("link1", as_str=False) == [NeedLink(id="ref1")]
    with pytest.raises(KeyError, match="'unknown_link'"):
        item.get_links("unknown_link")
    with pytest.raises(KeyError, match="'unknown_link'"):
        item.get_links("unknown_link", as_str=False)
    assert sorted(item.iter_backlinks_items()) == [("link1", ["ref3"]), ("link2", [])]
    assert sorted(item.iter_backlinks_items(as_str=True)) == [
        ("link1", ["ref3"]),
        ("link2", []),
    ]
    assert sorted(item.iter_backlinks_items(as_str=False)) == [
        ("link1", [NeedLink(id="ref3")]),
        ("link2", []),
    ]
    assert item.get_backlinks("link1") == ["ref3"]
    assert item.get_backlinks("link1", as_str=True) == ["ref3"]
    assert item.get_backlinks("link1", as_str=False) == [NeedLink(id="ref3")]
    assert item.get_backlinks("link2", as_str=False) == []
    with pytest.raises(KeyError, match="'unknown_link'"):
        item.get_backlinks("unknown_link")
    with pytest.raises(KeyError, match="'unknown_link'"):
        item.get_backlinks("unknown_link", as_str=False)


def test_need_item_set():
    item = NeedItem(
        core=core(),
        content=content(),
        extras={"extra1": "value1", "extra2": "value2"},
        links={"link1": ["ref1"], "link2": ["ref2"]},
        backlinks={"link1": ["ref3"], "link2": []},
        source=None,
    )

    with pytest.raises(
        KeyError, match="Only existing keys can be set, not: 'unknown_key'"
    ):
        item["unknown_key"] = 1

    item["extra1"] = "value3"
    assert item["extra1"] == "value3"

    with pytest.raises(TypeError):
        item["link1"] = 1

    with pytest.raises(TypeError):
        item["link1"] = [1]

    item["link1"] = ["ref4"]
    assert item["link1"] == ["ref4"]

    with pytest.raises(TypeError):
        item["link1_back"] = 1

    with pytest.raises(TypeError):
        item["link1_back"] = [1]

    item["link1_back"] = ["ref5"]
    assert item["link1_back"] == ["ref5"]


def typed_fields(count_type: str = "integer") -> TypeFieldsSchema:
    """The fields of a hand-built schema, as a need's type reads them: ``status`` and
    ``tags`` core fields, ``count``, ``ratio``, ``kept`` and ``soft`` extras."""
    schema = FieldsSchema()
    schema.add_core_field(
        FieldSchema(name="status", schema={"type": "string"}, nullable=True)
    )
    schema.add_core_field(
        FieldSchema(name="tags", schema={"type": "array", "items": {"type": "string"}})
    )
    schema.add_extra_field(
        FieldSchema(name="count", schema={"type": count_type}, nullable=True)
    )
    schema.add_extra_field(
        FieldSchema(name="ratio", schema={"type": "number"}, nullable=True)
    )
    schema.add_extra_field(FieldSchema(name="kept", schema={"type": "string"}))
    schema.add_extra_field(
        FieldSchema(
            name="nums",
            schema={"type": "array", "items": {"type": "integer"}},
            nullable=True,
        )
    )
    # a content key, closed to every write, with a schema
    schema.add_core_field(
        FieldSchema(name="template", schema={"type": "string"}, nullable=True)
    )
    # not nullable, at a severity below violation: a need may hold None
    schema.add_extra_field(
        FieldSchema(name="soft", schema={"type": "string"}, severity="warning")
    )
    return schema.for_type(None)


def typed_item(fields: TypeFieldsSchema | None) -> NeedItem:
    """A need of the fields of :func:`typed_fields`, with an extra ``free`` that no
    field declares."""
    return NeedItem(
        core=core(),
        content=content(),
        extras={
            "count": None,
            "ratio": None,
            "kept": "k",
            "soft": "s",
            "nums": None,
            "free": "f",
        },
        links={"links": []},
        source=None,
        fields=fields,
    )


#: (key, value, the refusal's message)
WRONG_TYPED_WRITES = [
    (
        "count",
        "3",
        "Value for field 'count' of need 'abc' must be an integer or None, "
        "not str '3'.",
    ),
    (
        "count",
        True,
        "Value for field 'count' of need 'abc' must be an integer or None, "
        "not bool True.",
    ),
    (
        "ratio",
        True,
        "Value for field 'ratio' of need 'abc' must be a number or None, "
        "not bool True.",
    ),
    (
        "kept",
        None,
        "Value for field 'kept' of need 'abc' must be a string, not NoneType None.",
    ),
    (
        "tags",
        "a,b",
        "Value for field 'tags' of need 'abc' must be a list of strings, "
        "not str 'a,b'.",
    ),
    (
        "tags",
        ("a",),
        "Value for field 'tags' of need 'abc' must be a list of strings, "
        "not tuple ('a',).",
    ),
    (
        "tags",
        ["a", 1],
        "Value for field 'tags' of need 'abc' must be a list of strings, "
        "not list ['a', 1].",
    ),
    (
        "tags",
        None,
        "Value for field 'tags' of need 'abc' must be a list of strings, "
        "not NoneType None.",
    ),
    (
        "status",
        5,
        "Value for field 'status' of need 'abc' must be a string or None, not int 5.",
    ),
    (
        "nums",
        ["a"],
        "Value for field 'nums' of need 'abc' must be a list of integers or None, "
        "not list ['a'].",
    ),
    (
        # not nullable, below violation: it admits None, so the refusal says so
        "soft",
        5,
        "Value for field 'soft' of need 'abc' must be a string or None, not int 5.",
    ),
]


@pytest.mark.parametrize(
    ("key", "value", "message"),
    WRONG_TYPED_WRITES,
    ids=[f"{key}-{type(value).__name__}" for key, value, _ in WRONG_TYPED_WRITES],
)
def test_need_item_set_refuses_a_wrong_typed_field(key, value, message):
    """``need[key] = value`` refuses a value its field's declaration does not admit,
    naming the field, the need, the type expected and the value; the need keeps the
    value it held."""
    item = typed_item(typed_fields())
    before = item[key]
    with pytest.raises(TypeError) as excinfo:
        item[key] = value
    assert excinfo.value.args == (message,)
    assert item[key] == before


class Text(str):
    """A ``str`` subclass."""


def test_need_item_set_takes_a_well_typed_field():
    """A value of the field's type is set as written: ``None`` where the field admits
    it (nullable, or not nullable below violation), an integer in a ``number`` field
    (not converted), a ``str`` subclass (not converted), an empty list. A key no field
    declares is not checked (a core key without a schema, an extra the need holds
    beyond the schema); a link key keeps its own check."""
    item = typed_item(typed_fields())
    item["status"] = None
    assert item["status"] is None
    item["soft"] = None
    assert item["soft"] is None
    item["ratio"] = 3
    assert item["ratio"] == 3
    assert type(item["ratio"]) is int
    item["ratio"] = 2.5
    assert item["ratio"] == 2.5
    text = Text("t")
    item["status"] = text
    assert item["status"] is text
    item["tags"] = []
    assert item["tags"] == []
    item["count"] = 3
    assert item["count"] == 3
    item["kept"] = '[[copy("id")]]'
    assert item["kept"] == '[[copy("id")]]'

    item["signature"] = 5
    assert item["signature"] == 5
    item["sections"] = ("a", "b")
    assert item["sections"] == ("a", "b")
    item["free"] = 5
    assert item["free"] == 5

    with pytest.raises(
        TypeError,
        match=r"Value for link key 'links' must be a list of strings or NeedLink",
    ):
        item["links"] = 1
    item["links"] = ["ref1"]
    assert item["links"] == ["ref1"]


def test_need_item_without_fields_does_not_check():
    """A need made without the fields of its type (``fields=None``, the default: a
    need built by hand) takes any value, as before."""
    for item in (
        typed_item(None),
        NeedItem(
            core=core(),
            content=content(),
            extras={"count": None},
            links={},
            source=None,
        ),
    ):
        item["count"] = "3"
        assert item["count"] == "3"
        item["tags"] = "a,b"
        assert item["tags"] == "a,b"


def test_need_item_resolved_write_does_not_check():
    """The resolver's own write (``_set_resolved``) is not checked here: the resolver
    checks what it computes itself, and reports a wrong type as a warning."""
    item = typed_item(typed_fields())
    item._set_resolved("count", "3")
    assert item["count"] == "3"


def test_need_item_copies_check_field_types():
    """A copy, and a need pickled and unpickled, check what the need checks; a
    working copy checks against the fields it is given, and equality ignores
    them."""
    item = typed_item(typed_fields())
    for other in (item.copy(), pickle.loads(pickle.dumps(item))):
        with pytest.raises(TypeError, match=r"Value for field 'count' of need 'abc'"):
            other["count"] = "3"

    working = item._working_copy(fields=typed_fields(count_type="string"))
    working["count"] = "3"
    assert working["count"] == "3"
    with pytest.raises(TypeError, match=r"must be a string or None, not int 3\."):
        working["count"] = 3

    unchecked = item._working_copy(fields=None)
    unchecked["count"] = "3"
    assert unchecked["count"] == "3"

    assert typed_item(typed_fields()) == typed_item(None)


#: the refusal of a write to a derived field (``need[key] = value``)
DERIVED_REFUSAL = (
    r"Cannot set derived field 'x' in NeedItem: its value is computed by its derive "
    r"rule\."
)


def derived_item() -> NeedItem:
    """A need with a derived extra ``x`` and a derived link type ``dl``."""
    return NeedItem(
        core=core(),
        content=content(),
        extras={"x": None, "y": None},
        links={"dl": [], "plain": []},
        source=None,
        derived={"x", "dl"},
    )


def assert_refuses_derived(item: NeedItem) -> None:
    """A derived key refuses ``need[key] = value``; a plain key and the resolver's
    write (``_set_resolved``) are taken."""
    with pytest.raises(KeyError, match=DERIVED_REFUSAL):
        item["x"] = 1
    with pytest.raises(KeyError, match=r"Cannot set derived field 'dl' in NeedItem"):
        item["dl"] = ["ref1"]
    assert item["x"] is None
    assert item["dl"] == []
    item["y"] = 1
    assert item["y"] == 1
    item["plain"] = ["ref2"]
    assert item["plain"] == ["ref2"]


def test_need_item_refuses_a_derived_field():
    """``need[key] = value`` refuses a derived extra and a derived link type; the
    resolver's own write sets them, a link's strings converted as for any link."""
    item = derived_item()
    assert_refuses_derived(item)

    item._set_resolved("x", 1)
    assert item["x"] == 1
    item._set_resolved("dl", ["ref3", "ref4.part"])
    assert item["dl"] == ["ref3", "ref4.part"]
    assert item.get_links("dl", as_str=False) == [
        NeedLink(id="ref3"),
        NeedLink(id="ref4", part="part"),
    ]
    # every other refusal holds for the resolver's write
    with pytest.raises(KeyError, match=r"Cannot modify immutable key 'id'"):
        item._set_resolved("id", "other")
    with pytest.raises(KeyError, match=r"Only existing keys can be set"):
        item._set_resolved("unknown_key", 1)
    with pytest.raises(TypeError, match=r"Value for link key 'dl' must be a list"):
        item._set_resolved("dl", 1)


def test_need_item_copy_refuses_a_derived_field():
    """A copy refuses what the need refuses."""
    copied = derived_item().copy()
    assert_refuses_derived(copied)


def test_need_item_pickled_refuses_a_derived_field():
    """A need pickled and unpickled (the environment, a parallel build's worker)
    refuses what the need refuses."""
    unpickled = pickle.loads(pickle.dumps(derived_item()))
    assert_refuses_derived(unpickled)


def test_need_item_derived_keys_are_fields():
    """A derived key is an extras or links key."""
    with pytest.raises(
        ValueError,
        match=r"NeedItem derived keys must be extras or links keys, not: \['status', 'z'\]",
    ):
        NeedItem(
            core=core(),
            content=content(),
            extras={"x": None},
            links={},
            source=None,
            derived={"x", "z", "status"},
        )


def test_need_mutations():
    item = NeedItem(
        core=core(),
        content=content(),
        extras={},
        links={},
        backlinks={},
        source=None,
    )
    assert item.modifications == ()

    assert item["modifications"] == 0
    assert item["is_modified"] is False

    item.add_modification(NeedModification(docname="doc1", lineno=1))
    assert item.modifications == (NeedModification(docname="doc1", lineno=1),)

    assert item["modifications"] == 1
    assert item["is_modified"] is True

    item.add_modification(NeedModification(docname="doc2", lineno=2))
    assert item.modifications == (
        NeedModification(docname="doc1", lineno=1),
        NeedModification(docname="doc2", lineno=2),
    )

    assert item["modifications"] == 2
    assert item["is_modified"] is True

    with pytest.raises(
        TypeError, match=r"modification must be a NeedModification instance."
    ):
        item.add_modification("not a modification")

    copied = item.copy()
    assert copied.modifications == (
        NeedModification(docname="doc1", lineno=1),
        NeedModification(docname="doc2", lineno=2),
    )
    assert copied["modifications"] == 2
    assert copied["is_modified"] is True

    assert copied.modifications == item.modifications


def test_need_constraints_results():
    item = NeedItem(
        core=core(),
        content=content(),
        extras={},
        links={},
        backlinks={},
        source=None,
    )
    assert item["constraints_results"] is None
    assert item["constraints_error"] is None
    assert item["constraints_passed"] is None

    with pytest.raises(
        TypeError,
        match=r"constraint_results must be a NeedConstraintResults instance or None.",
    ):
        item.set_constraint_results("not a NeedConstraintResults")

    with pytest.raises(
        ValueError,
        match=r"constraint_results keys must match the constraints defined in the need.",
    ):
        item.set_constraint_results(NeedConstraintResults({}))

    item.set_constraint_results(
        NeedConstraintResults(
            {
                "const1": (
                    ("check_0", True, None),
                    ("check_1", False, "error message"),
                ),
            }
        )
    )
    assert item["constraints_results"] == {
        "const1": {"check_0": True, "check_1": False},
    }
    assert item["constraints_error"] == "error message"
    assert item["constraints_passed"] is False

    copied = item.copy()
    assert copied["constraints_results"] == {
        "const1": {"check_0": True, "check_1": False},
    }
    assert copied["constraints_error"] == "error message"
    assert copied["constraints_passed"] is False

    assert item == copied

    copied.set_constraint_results(None)
    assert item != copied

    copied.set_constraint_results(
        NeedConstraintResults(
            {
                "const1": (
                    ("check_0", True, None),
                    ("check_1", False, "error message"),
                ),
            }
        )
    )
    assert item == copied


def test_need_part_item(snapshot):
    item = NeedItem(
        core=core(),
        parts=(
            NeedPartData(
                id="part1", content="Part 1", backlinks={"links": [NeedLink(id="ref3")]}
            ),
        ),
        content=content("Need 1"),
        extras={
            "extra1": "value1",
        },
        links={"links": ["ref1"], "other": ["ref2"]},
        backlinks={"links": ["ref2"], "other": []},
        source=None,
    )
    assert item["content"] == "Need 1"
    assert item.get_part_item("unknown") is None
    part = item.get_part_item("part1")
    assert part is not None
    assert part["is_need"] is False
    assert part["is_part"] is True
    assert part["id"] == "part1"
    assert part["id_complete"] == "abc.part1"
    assert part["id_parent"] == "abc"
    assert part["content"] == "Part 1"
    assert part["extra1"] == "value1"
    assert part["links"] == []
    assert part["links_back"] == ["ref3"]

    assert "docname" in part
    assert "unknown_key" not in part

    assert sorted(part.keys()) == snapshot(name="part_keys")
    assert sorted(part.items()) == snapshot(name="part_items")
    assert {**part} == snapshot(name="item_unpacked")
    assert sorted(part.iter_extra_keys()) == ["extra1"]
    assert sorted(part.iter_extra_items()) == [("extra1", "value1")]
    assert part.get_extra("extra1") == "value1"
    with pytest.raises(KeyError, match="'unknown_extra'"):
        part.get_extra("unknown_extra")
    assert sorted(part.iter_links_keys()) == ["links", "other"]
    assert sorted(part.iter_links_items()) == [("links", []), ("other", [])]
    assert sorted(part.iter_links_items(as_str=True)) == [
        ("links", []),
        ("other", []),
    ]
    assert sorted(part.iter_links_items(as_str=False)) == [
        ("links", []),
        ("other", []),
    ]
    assert part.get_links("other") == []
    assert part.get_links("other", as_str=True) == []
    assert part.get_links("other", as_str=False) == []
    with pytest.raises(KeyError, match="'unknown_link'"):
        part.get_links("unknown_link")
    with pytest.raises(KeyError, match="'unknown_link'"):
        part.get_links("unknown_link", as_str=False)
    assert sorted(part.iter_backlinks_items()) == [("links", ["ref3"]), ("other", [])]
    assert sorted(part.iter_backlinks_items(as_str=True)) == [
        ("links", ["ref3"]),
        ("other", []),
    ]
    assert sorted(part.iter_backlinks_items(as_str=False)) == [
        ("links", [NeedLink(id="ref3")]),
        ("other", []),
    ]
    assert part.get_backlinks("links") == ["ref3"]
    assert part.get_backlinks("links", as_str=True) == ["ref3"]
    assert part.get_backlinks("links", as_str=False) == [NeedLink(id="ref3")]
    assert part.get_backlinks("other", as_str=False) == []
    with pytest.raises(KeyError, match="'unknown_link'"):
        part.get_backlinks("unknown_link")
    with pytest.raises(KeyError, match="'unknown_link'"):
        part.get_backlinks("unknown_link", as_str=False)


class TestNeedLinkFromString:
    """Tests for NeedLink.from_string and from_string_with_warnings."""

    def test_plain_id(self) -> None:
        link = NeedLink.from_string("NEED-1")
        assert link == NeedLink(id="NEED-1")

    def test_id_with_part(self) -> None:
        link = NeedLink.from_string("NEED-1.partA")
        assert link == NeedLink(id="NEED-1", part="partA")

    def test_id_with_condition(self) -> None:
        link = NeedLink.from_string('NEED-1[status=="open"]')
        assert link == NeedLink(id="NEED-1", condition='status=="open"')

    def test_id_part_with_condition(self) -> None:
        link = NeedLink.from_string('NEED-1.partA[status=="open"]')
        assert link == NeedLink(id="NEED-1", part="partA", condition='status=="open"')

    def test_nested_brackets(self) -> None:
        link = NeedLink.from_string("NEED-1[[x>1]]")
        assert link == NeedLink(id="NEED-1", condition="x>1")

    def test_empty_condition_becomes_none(self) -> None:
        link = NeedLink.from_string("NEED-1[]")
        assert link == NeedLink(id="NEED-1", condition=None)

    def test_unclosed_bracket_fallback(self) -> None:
        # Infallible: falls back to no condition
        link = NeedLink.from_string("NEED-1[unclosed")
        assert link.id == "NEED-1[unclosed"
        assert link.condition is None

    def test_trailing_text_fallback(self) -> None:
        link = NeedLink.from_string("NEED-1[cond]extra")
        assert link.id == "NEED-1"
        assert link.condition is None

    def test_warnings_clean(self) -> None:
        link, warnings = NeedLink.from_string_with_warnings('NEED-1[status=="open"]')
        assert link == NeedLink(id="NEED-1", condition='status=="open"')
        assert warnings == []

    def test_warnings_unclosed(self) -> None:
        link, warnings = NeedLink.from_string_with_warnings("NEED-1[unclosed")
        assert link.id == "NEED-1[unclosed"
        assert link.condition is None
        assert len(warnings) == 1
        assert "Unclosed" in warnings[0]

    def test_warnings_trailing(self) -> None:
        link, warnings = NeedLink.from_string_with_warnings("NEED-1[cond]extra")
        assert link.id == "NEED-1"
        assert link.condition is None
        assert len(warnings) == 1
        assert "Unexpected text" in warnings[0]

    def test_parse_conditions_false_with_brackets(self) -> None:
        link = NeedLink.from_string("NEED-1[cond]", parse_conditions=False)
        assert link == NeedLink(id="NEED-1[cond]", condition=None)

    def test_parse_conditions_false_with_part_and_brackets(self) -> None:
        link = NeedLink.from_string("NEED-1.partA[cond]", parse_conditions=False)
        assert link == NeedLink(id="NEED-1", part="partA[cond]", condition=None)

    def test_parse_conditions_false_plain_id(self) -> None:
        link = NeedLink.from_string("NEED-1", parse_conditions=False)
        assert link == NeedLink(id="NEED-1")

    def test_parse_conditions_false_with_warnings(self) -> None:
        link, warnings = NeedLink.from_string_with_warnings(
            "NEED-1[cond]", parse_conditions=False
        )
        assert link == NeedLink(id="NEED-1[cond]", condition=None)
        assert warnings == []


class TestNeedLinkToLinkString:
    """Tests for NeedLink.to_link_string."""

    def test_plain_id(self) -> None:
        assert NeedLink(id="NEED-1").to_link_string() == "NEED-1"

    def test_id_with_part(self) -> None:
        assert NeedLink(id="NEED-1", part="partA").to_link_string() == "NEED-1.partA"

    def test_id_with_condition(self) -> None:
        assert NeedLink(id="NEED-1", condition="x>0").to_link_string() == "NEED-1[x>0]"

    def test_id_part_condition(self) -> None:
        link = NeedLink(id="NEED-1", part="partA", condition="x>0")
        assert link.to_link_string() == "NEED-1.partA[x>0]"

    def test_condition_with_bracket_uses_double(self) -> None:
        link = NeedLink(id="NEED-1", condition="x]y")
        assert link.to_link_string() == "NEED-1[[x]y]]"

    def test_round_trip_plain(self) -> None:
        link = NeedLink(id="NEED-1")
        assert NeedLink.from_string(link.to_link_string()) == link

    def test_round_trip_part(self) -> None:
        link = NeedLink(id="NEED-1", part="partA")
        assert NeedLink.from_string(link.to_link_string()) == link

    def test_round_trip_condition(self) -> None:
        link = NeedLink(id="NEED-1", condition='status=="open"')
        assert NeedLink.from_string(link.to_link_string()) == link

    def test_round_trip_part_condition(self) -> None:
        link = NeedLink(id="NEED-1", part="partA", condition='status=="open"')
        assert NeedLink.from_string(link.to_link_string()) == link

    def test_round_trip_nested(self) -> None:
        link = NeedLink(id="NEED-1", condition="x]y")
        assert NeedLink.from_string(link.to_link_string()) == link

    def test_condition_with_consecutive_brackets(self) -> None:
        link = NeedLink(id="NEED-1", condition="a]]b")
        # max run of ']' is 2, so depth = 3
        assert link.to_link_string() == "NEED-1[[[a]]b]]]"
        assert NeedLink.from_string(link.to_link_string()) == link


def test_need_item_keeps_the_need_it_is_written_in():
    """The need a need is written in (#2661) is kept by a copy, and two needs that
    differ only in it are not equal: an incremental build compares them."""
    item = NeedItem(core=core(), content=content(), extras={}, links={}, source=None)
    assert item.nested_in is None
    item._set_nested_in("PARENT")
    assert item.nested_in == "PARENT"
    assert item.copy().nested_in == "PARENT"
    assert item.copy() == item
    other = item.copy()
    other._set_nested_in(None)
    assert other != item


def test_need_item_set_refuses_a_closed_key_before_its_type():
    """A key ``need[key] = value`` cannot write is refused as it was before the type
    check, whatever the value: a content key with a schema (``template``), and
    ``constraints`` once its results are computed, with their ``KeyError``."""
    item = typed_item(typed_fields())
    for value in ("x", 5):
        with pytest.raises(KeyError, match=r"Cannot modify content key 'template'"):
            item["template"] = value

    fields = FieldsSchema()
    fields.add_core_field(
        FieldSchema(
            name="constraints", schema={"type": "array", "items": {"type": "string"}}
        )
    )
    constrained = NeedItem(
        core=core(),
        content=content(),
        extras={},
        links={},
        source=None,
        constraint_results=NeedConstraintResults({"const1": (("check", True, None),)}),
        fields=fields.for_type(None),
    )
    for value in (["c"], "c"):
        with pytest.raises(
            KeyError,
            match=r"Cannot modify 'constraints' if 'constraints_results' has already",
        ):
            constrained["constraints"] = value


def test_need_item_extended_write_does_not_check():
    """A ``needextend``'s write (``_set_extended``) is not type-checked: its value was
    converted by the field's declaration when its document was read, which a need kept
    from an earlier build may no longer share. Every other refusal holds."""
    item = typed_item(typed_fields())
    item._set_extended("count", "3")
    assert item["count"] == "3"
    with pytest.raises(KeyError, match=r"Cannot modify content key 'template'"):
        item._set_extended("template", "x")
    derived = derived_item()
    with pytest.raises(KeyError, match=DERIVED_REFUSAL):
        derived._set_extended("x", 1)
