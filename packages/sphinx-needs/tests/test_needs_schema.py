import enum
from dataclasses import dataclass, replace

import pytest

from sphinx_needs.exceptions import FunctionParsingException
from sphinx_needs.functions.functions import (
    DynamicFunctionParsed,
)
from sphinx_needs.need_item import NeedLink
from sphinx_needs.needs_schema import (
    FieldFunctionArray,
    FieldLiteralValue,
    FieldSchema,
    LinkDisplayConfig,
    LinkSchema,
    LinksFunctionArray,
    LinksLiteralValue,
    LinkSplitWarning,
    ListItemType,
    _split_link_list,
    _split_list,
    _split_string,
    create_inherited_field,
    inherit_schema,
)
from sphinx_needs.variant_data import VariantDataParsed
from sphinx_needs.variants import VariantFunctionParsed


class _Level(enum.IntEnum):
    """An ``int`` subclass that is not a boolean: an integer, and a number."""

    LOW = 1
    HIGH = 2


@pytest.mark.parametrize(
    "value",
    [FieldLiteralValue("open"), FieldFunctionArray(("open",))],
    ids=["literal", "function_array"],
)
def test_predicate_defaults_accepted_at_construction(value):
    """A schema built with predicate defaults is checked, not refused.

    The check used to read ``isinstance(v, FieldLiteralValue) | FieldFunctionArray``,
    a ``bool | type`` that raises ``TypeError`` for any (filter, value) pair; builds
    escaped it only because predicates are attached after construction.
    """
    field = FieldSchema(
        name="test_field",
        schema={"type": "string"},
        allow_defaults=True,
        predicate_defaults=(('status == "draft"', value),),
    )
    assert field.predicate_defaults == (('status == "draft"', value),)


def test_predicate_defaults_wrong_value_refused():
    with pytest.raises(ValueError, match="predicate_defaults must be a list"):
        FieldSchema(
            name="test_field",
            schema={"type": "string"},
            allow_defaults=True,
            predicate_defaults=(('status == "draft"', "open"),),
        )


@pytest.mark.parametrize(
    "type_,item_type,nullable,default,expected",
    [
        ("string", None, False, None, {"type": "string"}),
        ("string", None, True, None, {"type": ["string", "null"], "default": None}),
        ("boolean", None, False, None, {"type": "boolean"}),
        ("boolean", None, True, None, {"type": ["boolean", "null"], "default": None}),
        ("integer", None, False, None, {"type": "integer"}),
        ("integer", None, True, None, {"type": ["integer", "null"], "default": None}),
        ("number", None, False, None, {"type": "number"}),
        ("number", None, True, None, {"type": ["number", "null"], "default": None}),
        (
            "array",
            "string",
            False,
            None,
            {"type": "array", "items": {"type": "string"}},
        ),
        (
            "array",
            "string",
            True,
            None,
            {"type": ["array", "null"], "items": {"type": "string"}, "default": None},
        ),
        (
            "array",
            "boolean",
            False,
            None,
            {"type": "array", "items": {"type": "boolean"}},
        ),
        (
            "array",
            "boolean",
            True,
            None,
            {"type": ["array", "null"], "items": {"type": "boolean"}, "default": None},
        ),
        (
            "array",
            "integer",
            False,
            None,
            {"type": "array", "items": {"type": "integer"}},
        ),
        (
            "array",
            "integer",
            True,
            None,
            {"type": ["array", "null"], "items": {"type": "integer"}, "default": None},
        ),
        (
            "array",
            "number",
            False,
            None,
            {"type": "array", "items": {"type": "number"}},
        ),
        (
            "array",
            "number",
            True,
            None,
            {"type": ["array", "null"], "items": {"type": "number"}, "default": None},
        ),
        ("string", None, False, "a", {"type": "string", "default": "a"}),
        ("boolean", None, False, True, {"type": "boolean", "default": True}),
        ("integer", None, False, 1, {"type": "integer", "default": 1}),
        ("number", None, False, 1.0, {"type": "number", "default": 1.0}),
    ],
)
def test_json_schema(type_, item_type, nullable, default, expected):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        nullable=nullable,
        allow_defaults=True,
        default=FieldLiteralValue(default) if default is not None else None,
    )
    assert field.json_schema() == expected


@pytest.mark.parametrize(
    "type_,item_type,nullable,input,result",
    [
        ("string", None, False, "test", True),
        ("string", None, False, None, False),
        ("string", None, False, 1, False),
        ("string", None, True, "test", True),
        ("string", None, True, None, True),
        ("string", None, True, 1, False),
        ("boolean", None, False, True, True),
        ("boolean", None, False, False, True),
        ("boolean", None, False, None, False),
        ("boolean", None, False, 1, False),
        ("boolean", None, True, True, True),
        ("boolean", None, True, False, True),
        ("boolean", None, True, None, True),
        ("boolean", None, True, 1, False),
        ("integer", None, False, 1, True),
        ("integer", None, False, -1, True),
        ("integer", None, False, 0, True),
        ("integer", None, False, None, False),
        ("integer", None, False, 1.5, False),
        ("integer", None, False, "1", False),
        ("integer", None, False, True, False),
        ("integer", None, False, False, False),
        ("integer", None, False, _Level.LOW, True),
        ("integer", None, True, 1, True),
        ("integer", None, True, -1, True),
        ("integer", None, True, 0, True),
        ("integer", None, True, None, True),
        ("integer", None, True, 1.5, False),
        ("integer", None, True, "1", False),
        ("integer", None, True, True, False),
        ("number", None, False, 1, True),
        ("number", None, False, 1.5, True),
        ("number", None, False, -1.5, True),
        ("number", None, False, 0.0, True),
        ("number", None, False, 1.0e10, True),
        ("number", None, False, None, False),
        ("number", None, False, "1.5", False),
        ("number", None, False, True, False),
        ("number", None, False, False, False),
        ("number", None, True, 1.5, True),
        ("number", None, True, -1.5, True),
        ("number", None, True, 0.0, True),
        ("number", None, True, 1.0e10, True),
        ("number", None, True, None, True),
        ("number", None, True, "1.5", False),
        ("number", None, True, False, False),
        ("number", None, True, 1, True),
        ("number", None, False, _Level.LOW, True),
        ("array", "string", False, ["a", "b", "c"], True),
        ("array", "string", False, [], True),
        ("array", "string", False, None, False),
        ("array", "string", False, ["a", 1, "c"], False),
        ("array", "string", True, ["a", "b", "c"], True),
        ("array", "string", True, [], True),
        ("array", "string", True, None, True),
        ("array", "string", True, ["a", 1, "c"], False),
        ("array", "boolean", False, [True, False, True], True),
        ("array", "boolean", False, [], True),
        ("array", "boolean", False, None, False),
        ("array", "boolean", False, [True, 1, False], False),
        ("array", "boolean", True, [True, False, True], True),
        ("array", "boolean", True, [], True),
        ("array", "boolean", True, None, True),
        ("array", "boolean", True, [True, 1, False], False),
        ("array", "integer", False, [1, -1, 0], True),
        ("array", "integer", False, [], True),
        ("array", "integer", False, None, False),
        ("array", "integer", False, [1, 2.5, 3], False),
        ("array", "integer", True, [1, -1, 0], True),
        ("array", "integer", True, [], True),
        ("array", "integer", True, None, True),
        ("array", "integer", True, [1, 2.5, 3], False),
        ("array", "integer", False, [1, True], False),
        ("array", "integer", True, [False], False),
        ("array", "integer", False, [_Level.LOW, 2], True),
        ("array", "number", False, [1.5, -1.5, 0.0], True),
        ("array", "number", False, [], True),
        ("array", "number", False, None, False),
        ("array", "number", False, [1.5, "2.5", 3.0], False),
        ("array", "number", True, [1.5, -1.5, 0.0], True),
        ("array", "number", True, [], True),
        ("array", "number", True, None, True),
        ("array", "number", True, [1.5, "2.5", 3.0], False),
        ("array", "number", False, [1, 2, 3], True),
        ("array", "number", False, [1.5, True], False),
        ("array", "number", True, [False], False),
        ("array", "number", False, [_Level.HIGH, 1.5], True),
    ],
)
def test_type_check(type_, item_type, nullable, input, result):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        nullable=nullable,
    )
    assert field.type_check(input) is result


@pytest.mark.parametrize(
    "item_type,input,result",
    [
        ("string", "a", True),
        ("string", 1, False),
        ("boolean", True, True),
        ("boolean", 1, False),
        ("integer", 1, True),
        ("integer", 1.5, False),
        ("integer", True, False),
        ("integer", False, False),
        ("integer", _Level.LOW, True),
        ("number", 1.5, True),
        ("number", 1, True),
        ("number", "1.5", False),
        ("number", True, False),
        ("number", False, False),
        ("number", _Level.HIGH, True),
    ],
)
def test_type_check_item(item_type, input, result):
    """An item of an array: a boolean is not an integer or a number (#2533)."""
    field = FieldSchema(
        name="test_field",
        schema={"type": "array", "items": {"type": item_type}},
        nullable=True,
    )
    assert field.type_check_item(input) is result


def test_type_check_item_of_a_field_that_is_no_array():
    assert FieldSchema(name="f", schema={"type": "integer"}).type_check_item(1) is False


@pytest.mark.parametrize(
    "type_,item_type,allow_df,input,expected",
    [
        ("string", None, False, "", ""),
        ("string", None, False, "test", "test"),
        ("string", None, False, "[[test()]]", "[[test()]]"),
        ("boolean", None, False, "", True),
        ("boolean", None, False, "true", True),
        ("boolean", None, False, "yes", True),
        ("boolean", None, False, "false", False),
        ("boolean", None, False, "no", False),
        ("integer", None, False, "1", 1),
        ("number", None, False, "1", 1.0),
        ("number", None, False, "1.5", 1.5),
        ("array", "string", False, "", []),
        ("array", "string", False, "a,b ; c", ["a", "b", "c"]),
        (
            "array",
            "boolean",
            False,
            " true , yes , no,false ",
            [True, True, False, False],
        ),
        ("array", "integer", False, "1,2, 3, 3_000", [1, 2, 3, 3000]),
        (
            "array",
            "number",
            False,
            "1,1.5,2.5,3.5,3_000,3.5e2,3.5e-2",
            [1.0, 1.5, 2.5, 3.5, 3000.0, 350, 0.035],
        ),
    ],
)
def test_convert_directive_option_value(type_, item_type, allow_df, input, expected):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        parse_dynamic_functions=allow_df,
    )
    assert field.convert_directive_option(input) == FieldLiteralValue(expected)


@pytest.mark.parametrize(
    "type_,item_type,input,expected",
    [
        (
            "string",
            None,
            "[[test()]]",
            FieldFunctionArray(
                (DynamicFunctionParsed(name="test", args=(), kwargs=()),)
            ),
        ),
        (
            "string",
            None,
            "x [[test()]]y[[other()]]z[[more()",
            FieldFunctionArray(
                (
                    "x ",
                    DynamicFunctionParsed(name="test", args=(), kwargs=()),
                    "y",
                    DynamicFunctionParsed(name="other", args=(), kwargs=()),
                    # the last ``[[`` is not closed: text, not a call (#2120)
                    "z[[more()",
                )
            ),
        ),
        (
            "boolean",
            None,
            "[[test()]]",
            FieldFunctionArray(
                (DynamicFunctionParsed(name="test", args=(), kwargs=()),)
            ),
        ),
        (
            "integer",
            None,
            "[[test()]]",
            FieldFunctionArray(
                (DynamicFunctionParsed(name="test", args=(), kwargs=()),)
            ),
        ),
        (
            "number",
            None,
            "[[ test() ]]",
            FieldFunctionArray(
                (DynamicFunctionParsed(name="test", args=(), kwargs=()),)
            ),
        ),
        (
            "array",
            "string",
            "[[test()]]",
            FieldFunctionArray(
                (DynamicFunctionParsed(name="test", args=(), kwargs=()),)
            ),
        ),
        (
            "array",
            "string",
            "a, [[test()]], c",
            FieldFunctionArray(
                (
                    "a",
                    DynamicFunctionParsed(name="test", args=(), kwargs=()),
                    "c",
                )
            ),
        ),
        (
            "array",
            "boolean",
            "true, [[test()]], false",
            FieldFunctionArray(
                (
                    True,
                    DynamicFunctionParsed(name="test", args=(), kwargs=()),
                    False,
                )
            ),
        ),
        (
            "array",
            "integer",
            "1, [[test()]], 3",
            FieldFunctionArray(
                (
                    1,
                    DynamicFunctionParsed(name="test", args=(), kwargs=()),
                    3,
                )
            ),
        ),
        (
            "array",
            "number",
            "1.5, [[ test() ]], 3.5",
            FieldFunctionArray(
                (
                    1.5,
                    DynamicFunctionParsed(name="test", args=(), kwargs=()),
                    3.5,
                )
            ),
        ),
    ],
)
def test_convert_directive_option_df(type_, item_type, input, expected):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        parse_dynamic_functions=True,
    )
    assert field.convert_directive_option(input) == expected


@pytest.mark.parametrize(
    "type_,item_type,input,expected",
    [
        (
            "string",
            None,
            "<<a:b,c>>",
            FieldFunctionArray((VariantFunctionParsed((("a", False, "b"),), "c"),)),
        ),
        (
            "string",
            None,
            "x <<a:b,c>>y<<[x]:y>>z<<v",
            FieldFunctionArray(
                (
                    "x ",
                    VariantFunctionParsed((("a", False, "b"),), "c"),
                    "y",
                    VariantFunctionParsed((("x", True, "y"),), None),
                    # the last ``<<`` is not closed: text, not a variant (#2120)
                    "z<<v",
                )
            ),
        ),
        (
            "boolean",
            None,
            "<<a:true,false>>",
            FieldFunctionArray((VariantFunctionParsed((("a", False, True),), False),)),
        ),
        (
            "integer",
            None,
            "<<a:2,4>>",
            FieldFunctionArray((VariantFunctionParsed((("a", False, 2),), 4),)),
        ),
        (
            "number",
            None,
            "<< a:2.5,4.5 >>",
            FieldFunctionArray((VariantFunctionParsed((("a", False, 2.5),), 4.5),)),
        ),
        (
            "array",
            "string",
            "<<test>>",
            FieldFunctionArray((VariantFunctionParsed((), "test"),)),
        ),
        (
            "array",
            "string",
            "a, <<test>>, c",
            FieldFunctionArray(
                (
                    "a",
                    VariantFunctionParsed((), "test"),
                    "c",
                )
            ),
        ),
        (
            "array",
            "boolean",
            "true, <<a:yes,no>>, false",
            FieldFunctionArray(
                (
                    True,
                    VariantFunctionParsed((("a", False, True),), False),
                    False,
                )
            ),
        ),
        (
            "array",
            "integer",
            "1, <<a:2,4>>, 3",
            FieldFunctionArray(
                (
                    1,
                    VariantFunctionParsed((("a", False, 2),), 4),
                    3,
                )
            ),
        ),
        (
            "array",
            "number",
            "1.5, << a:2.5,4.5 >>, 3.5",
            FieldFunctionArray(
                (
                    1.5,
                    VariantFunctionParsed((("a", False, 2.5),), 4.5),
                    3.5,
                )
            ),
        ),
    ],
)
def test_convert_directive_option_vf(type_, item_type, input, expected):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        parse_variants=True,
    )
    assert field.convert_directive_option(input) == expected


@pytest.mark.parametrize(
    "type_,item_type,input,expected",
    [
        (
            "string",
            None,
            "<{ var.a.b }>",
            FieldFunctionArray((VariantDataParsed("var.a.b"),)),
        ),
        (
            "string",
            None,
            "x <{ var.a }>y<{ var.b }>z",
            FieldFunctionArray(
                (
                    "x ",
                    VariantDataParsed("var.a"),
                    "y",
                    VariantDataParsed("var.b"),
                    "z",
                )
            ),
        ),
        (
            "integer",
            None,
            "<{ var.a }>",
            FieldFunctionArray((VariantDataParsed("var.a"),)),
        ),
        (
            "array",
            "string",
            "<{ var.a }>",
            FieldFunctionArray((VariantDataParsed("var.a"),)),
        ),
        (
            "array",
            "string",
            "a, <{ var.b }>, c",
            FieldFunctionArray(
                (
                    "a",
                    VariantDataParsed("var.b"),
                    "c",
                )
            ),
        ),
    ],
)
def test_convert_directive_option_vd(type_, item_type, input, expected):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        parse_variants=True,
    )
    assert field.convert_directive_option(input) == expected


@pytest.mark.parametrize(
    "type_,item_type,allow_df,allow_vf,input",
    [
        ("boolean", None, False, False, "a"),
        ("boolean", None, False, False, "[[test()]]"),
        ("boolean", None, False, True, "<<a:b>>"),
        ("integer", None, False, False, "a"),
        ("integer", None, False, False, "1.5"),
        ("integer", None, False, False, "[[test()]]"),
        ("integer", None, False, True, "<<a:b>>"),
        ("number", None, False, False, "a"),
        ("number", None, False, False, "[[test()]]"),
        ("number", None, False, True, "<<a:b>>"),
        ("array", "boolean", False, False, "a, false"),
        ("array", "boolean", False, False, "true, [[test()]], false"),
        ("array", "boolean", False, True, "<<a:b>>"),
        ("array", "integer", False, False, "a, 1"),
        ("array", "integer", False, False, "1, [[test()]], 3"),
        ("array", "integer", False, True, "<<a:b>>"),
        ("array", "number", False, False, "a, 1"),
        ("array", "number", False, False, "1.5, [[ test() ]], 3.5"),
        ("array", "number", False, False, "1.5, a[[ test() ]], 3.5"),
        ("array", "number", False, False, "1.5, [[ test() ]]b, 3.5"),
        ("array", "number", False, True, "<<a:b>>"),
    ],
)
def test_convert_directive_option_value_errors(
    type_, item_type, allow_df, allow_vf, input
):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        parse_dynamic_functions=allow_df,
        parse_variants=allow_vf,
    )
    with pytest.raises(ValueError):
        field.convert_directive_option(input)


@pytest.mark.parametrize(
    "type_,item_type,input",
    [
        ("boolean", None, "[[test(]]"),
        ("integer", None, "[[test(]]"),
        ("number", None, "[[test(]]"),
        ("array", "string", "true, [[test(]], false"),
        ("array", "boolean", "true, [[test(]], false"),
        ("array", "integer", "1, [[test(]], 3"),
        ("array", "number", "1.5, [[ test( ]], 3.5"),
    ],
)
def test_convert_directive_option_df_errors(type_, item_type, input):
    schema = {"type": type_}
    if item_type is not None:
        schema["items"] = {"type": item_type}
    field = FieldSchema(
        name="test_field",
        schema=schema,
        parse_dynamic_functions=True,
    )
    with pytest.raises(FunctionParsingException):
        field.convert_directive_option(input)


# --- an opener with no closer after it is text, not a function (#2120) ---

_DF_ID = DynamicFunctionParsed.from_string('copy("id")', allow_need=True)
_FIELD_KINDS = {
    "string": {"type": "string"},
    "array": {"type": "array", "items": {"type": "string"}},
    "integer": {"type": "integer"},
}
_OPENED = {
    "[[": "a dynamic function with '[[' that is not closed by ']]'",
    "<<": "a variant function with '<<' that is not closed by '>>'",
    "<{": "a variant data reference with '<{' that is not closed by '}>'",
}


@dataclass(frozen=True)
class _Raises:
    """The conversion raises *exception*, its message matching *match*."""

    exception: type[Exception]
    match: str


def _unclosed_field(kind: str) -> FieldSchema | LinkSchema:
    """A field (or link type) of *kind* that parses dynamic functions and variants."""
    if kind == "link":
        return LinkSchema(
            name="test_link",
            schema={"type": "array", "items": {"type": "string"}},
            display=LinkDisplayConfig(incoming="in", outgoing="out"),
            parse_dynamic_functions=True,
            parse_variants=True,
        )
    return FieldSchema(
        name="test_field",
        schema=_FIELD_KINDS[kind],
        parse_dynamic_functions=True,
        parse_variants=True,
    )


#: (kind, case, value, what it converts to, the openers its one report names);
#: a ``_Raises``: the conversion raises, as before, and reports nothing
UNCLOSED_CASES = [
    # a string field: the value as written, opener and all
    ("string", "df", '[[copy("id")', FieldLiteralValue('[[copy("id")'), ["[["]),
    (
        "string",
        "df-one-bracket",
        '[[copy("id")]',
        FieldLiteralValue('[[copy("id")]'),
        ["[["],
    ),
    ("string", "vf", "<<va:a, b", FieldLiteralValue("<<va:a, b"), ["<<"]),
    ("string", "vf-one-bracket", "<<va:a, b>", FieldLiteralValue("<<va:a, b>"), ["<<"]),
    ("string", "vd", "<{ var.x", FieldLiteralValue("<{ var.x"), ["<{"]),
    ("string", "vd-one-bracket", "<{ var.x }", FieldLiteralValue("<{ var.x }"), ["<{"]),
    (
        "string",
        "text-before",
        'prefix [[copy("id")',
        FieldLiteralValue('prefix [[copy("id")'),
        ["[["],
    ),
    # a closed call keeps working, the unclosed tail is its text
    (
        "string",
        "closed-then-unclosed",
        '[[copy("id")]] mid [[copy("title")',
        FieldFunctionArray((_DF_ID, ' mid [[copy("title")')),
        ["[["],
    ),
    # a lone ``<<`` ate the text after it as a variant's default
    ("string", "lone-in-text", "a << b", FieldLiteralValue("a << b"), ["<<"]),
    ("string", "lone", "<<", FieldLiteralValue("<<"), ["<<"]),
    # refused before ("Not a function call"): now the text
    ("string", "refused-text", "see [[note", FieldLiteralValue("see [[note"), ["[["]),
    ("string", "refused-bare", "[[", FieldLiteralValue("[["), ["[["]),
    (
        "string",
        "refused-before-comma",
        '[[copy("id"), b',
        FieldLiteralValue('[[copy("id"), b'),
        ["[["],
    ),
    # parsed as a call before, which named no field and resolved to nothing (a
    # needs.dynamic_function warning): now the text
    (
        "string",
        "call-inside",
        "[[copy(need.id)",
        FieldLiteralValue("[[copy(need.id)"),
        ["[["],
    ),
    ("string", "two-openers", "[[a <<b", FieldLiteralValue("[[a <<b"), ["[[", "<<"]),
    ("string", "padded", '  [[copy("id")  ', FieldLiteralValue('[[copy("id")'), ["[["]),
    # controls: closed, or no opener -- as before, nothing reported
    ("string", "closed-df", '[[copy("id")]]', FieldFunctionArray((_DF_ID,)), []),
    (
        "string",
        "closed-vf",
        "<<va:a, b>>",
        FieldFunctionArray((VariantFunctionParsed((("va", False, "a"),), "b"),)),
        [],
    ),
    (
        "string",
        "closed-vd",
        "<{ var.x }>",
        FieldFunctionArray((VariantDataParsed.from_string(" var.x "),)),
        [],
    ),
    ("string", "no-opener-gtgt", "a >> b", FieldLiteralValue("a >> b"), []),
    ("string", "no-opener-brackets", "a ]] b", FieldLiteralValue("a ]] b"), []),
    # an opener repeated in one value is named once, in its one report
    ("string", "repeated-opener", "[[a [[b", FieldLiteralValue("[[a [[b"), ["[["]),
    # controls: a closed variant data reference keeps the brace before its closer out
    # of its content, as it always has
    (
        "string",
        "closed-vd-extra-brace",
        "<{ var.x }}>",
        FieldFunctionArray((VariantDataParsed("var.x"),)),
        [],
    ),
    (
        "string",
        "closed-vd-extra-brace-tight",
        "<{var.x}}>",
        FieldFunctionArray((VariantDataParsed("var.x"),)),
        [],
    ),
    (
        "string",
        "closed-vd-brace-only",
        "<{}}>",
        FieldFunctionArray((VariantDataParsed(""),)),
        [],
    ),
    # ... and a variant data reference alone: a variant function keeps its brace
    (
        "string",
        "closed-vf-brace-kept",
        "<<va:x}>>",
        FieldFunctionArray((VariantFunctionParsed.from_string("va:x}"),)),
        [],
    ),
    # an array field: the opener is text in its item, a delimiter still ends the item
    (
        "array",
        "last-item",
        'a, [[copy("id")',
        FieldLiteralValue(["a", '[[copy("id")']),
        ["[["],
    ),
    (
        "array",
        "refused-before-comma",
        '[[copy("id"), b',
        FieldLiteralValue(['[[copy("id")', "b"]),
        ["[["],
    ),
    (
        "array",
        "variant-split",
        "a, <<va:open, closed",
        FieldLiteralValue(["a", "<<va:open", "closed"]),
        ["<<"],
    ),
    ("array", "vd", "<{ var.x", FieldLiteralValue(["<{ var.x"]), ["<{"]),
    ("array", "lone", "<<", FieldLiteralValue(["<<"]), ["<<"]),
    (
        "array",
        "refused-text-in-item",
        'prefix [[copy("id")',
        FieldLiteralValue(['prefix [[copy("id")']),
        ["[["],
    ),
    (
        "array",
        "closed-then-unclosed",
        '[[copy("id")]], [[copy("title")',
        FieldFunctionArray((_DF_ID, '[[copy("title")')),
        ["[["],
    ),
    (
        "array",
        "two-items",
        "a, [[x, <<y",
        FieldLiteralValue(["a", "[[x", "<<y"]),
        ["[[", "<<"],
    ),
    ("array", "closed-df", 'a, [[copy("id")]]', FieldFunctionArray(("a", _DF_ID)), []),
    (
        "array",
        "no-opener",
        "a >> b, c ]] d",
        FieldLiteralValue(["a >> b", "c ]] d"]),
        [],
    ),
    (
        "array",
        "closed-vd-extra-brace",
        "a, <{ var.x }}>",
        FieldFunctionArray(("a", VariantDataParsed("var.x"))),
        [],
    ),
    # an integer field: as before, the text, which does not convert, and no report
    ("integer", "df", '[[copy("id")', _Raises(ValueError, "Cannot convert"), []),
    ("integer", "vf", "<<va:1", _Raises(ValueError, "Cannot convert"), []),
    ("integer", "closed-df", '[[copy("id")]]', FieldFunctionArray((_DF_ID,)), []),
    # a link type: an opener at the start of an item is the link's text
    (
        "link",
        "df",
        '[[copy("id")',
        LinksLiteralValue([NeedLink(id='[[copy("id")')]),
        ["[["],
    ),
    (
        "link",
        "df-one-bracket",
        '[[copy("id")]',
        LinksLiteralValue([NeedLink(id='[[copy("id")]')]),
        ["[["],
    ),
    (
        "link",
        "variant-split",
        "A, <<va:TGT, X",
        LinksLiteralValue(
            [NeedLink(id="A"), NeedLink(id="<<va:TGT"), NeedLink(id="X")]
        ),
        ["<<"],
    ),
    (
        "link",
        "vd",
        "<{ var.x",
        LinksLiteralValue([NeedLink(id="<{ var", part="x")]),
        ["<{"],
    ),
    (
        "link",
        "closed-then-unclosed",
        '[[copy("id")]], [[copy("title")',
        LinksFunctionArray((_DF_ID, NeedLink(id='[[copy("title")'))),
        ["[["],
    ),
    ("link", "closed-df", '[[copy("id")]]', LinksFunctionArray((_DF_ID,)), []),
    # ``[[`` after a link's id opens its condition, never a function
    (
        "link",
        "condition",
        "REQ[[x>1]]",
        LinksLiteralValue([NeedLink(id="REQ", condition="x>1")]),
        [],
    ),
    (
        "link",
        "no-opener",
        "A, B",
        LinksLiteralValue([NeedLink(id="A"), NeedLink(id="B")]),
        [],
    ),
    # one report for the value, naming each opener left open
    (
        "link",
        "two-openers",
        "[[a, <<b",
        LinksLiteralValue([NeedLink(id="[[a"), NeedLink(id="<<b")]),
        ["[[", "<<"],
    ),
    # an opener after the start of an item is the link's text, as always: here an
    # unclosed condition, refused as before, and no report
    (
        "link",
        "text-before",
        "see [[note",
        _Raises(ValueError, "Unclosed condition brackets"),
        [],
    ),
    (
        "link",
        "closed-vd-extra-brace",
        "<{ var.x }}>",
        LinksFunctionArray((VariantDataParsed("var.x"),)),
        [],
    ),
]

_UNCLOSED_PARAMS = [
    pytest.param(kind, value, expected, openers, id=f"{kind}-{case}")
    for kind, case, value, expected, openers in UNCLOSED_CASES
]


@pytest.mark.parametrize(("kind", "value", "expected", "openers"), _UNCLOSED_PARAMS)
def test_convert_unclosed_is_text(kind, value, expected, openers):
    """An opener with no closer after it is two characters of text: the value is
    converted as written, and only the values with such an opener change (#2120).

    The closed calls and the values without an opener are the controls."""
    field = _unclosed_field(kind)
    if isinstance(expected, _Raises):
        with pytest.raises(expected.exception, match=expected.match):
            field.convert_directive_option(value)
    else:
        assert field.convert_directive_option(value) == expected


@pytest.mark.parametrize(("kind", "value", "expected", "openers"), _UNCLOSED_PARAMS)
def test_convert_unclosed_is_reported(kind, value, expected, openers):
    """The converter tells ``on_unclosed`` once per value, naming each opener left
    open, and keeps the value; a closed call, a value without an opener and a
    value that does not convert are never reported."""
    field = _unclosed_field(kind)
    messages: list[str] = []
    if isinstance(expected, _Raises):
        with pytest.raises(expected.exception, match=expected.match):
            field.convert_directive_option(value, on_unclosed=messages.append)
    else:
        result = field.convert_directive_option(value, on_unclosed=messages.append)
        assert result == expected
    assert messages == (
        [
            f"the value {value!r} opens "
            + " and ".join(_OPENED[opener] for opener in openers)
            + "; it is kept as text"
        ]
        if openers
        else []
    )


def test_convert_unclosed_list_items_are_not_reported():
    """A list value is data: an unclosed item is already its text (only a closed
    one is a function), and nothing is reported for it."""
    field = _unclosed_field("array")
    messages: list[str] = []
    value = ["a", '[[copy("id")', "<<va:x"]
    assert field.convert_or_type_check(
        value, allow_coercion=True, on_unclosed=messages.append
    ) == FieldLiteralValue(value)
    assert messages == []


@pytest.mark.parametrize(
    ("kind", "parse_dynamic_functions", "parse_variants", "value"),
    [
        ("string", False, True, '[[copy("id")'),
        ("string", True, False, "<<va:open, closed"),
        ("string", True, False, "<{ var.x"),
        ("array", False, True, 'a, [[copy("id")'),
        ("link", False, False, '[[copy("id")'),
    ],
)
def test_unclosed_with_parsing_off_is_not_reported(
    kind, parse_dynamic_functions, parse_variants, value
):
    """The documented silencing: with the field's parsing off, the opener is no
    opener, the value is its text as before, and nothing is reported."""
    field = replace(
        _unclosed_field(kind),
        parse_dynamic_functions=parse_dynamic_functions,
        parse_variants=parse_variants,
    )
    messages: list[str] = []
    assert field.convert_directive_option(
        value, on_unclosed=messages.append
    ) == field.convert_directive_option(value)
    result = field.convert_directive_option(value)
    if kind == "link":
        assert result == LinksLiteralValue([NeedLink(id=value)])
    elif kind == "array":
        assert result == FieldLiteralValue([v.strip() for v in value.split(",")])
    else:
        assert result == FieldLiteralValue(value)
    assert messages == []


def test_unclosed_not_reported_for_a_value_refused_otherwise():
    """A value refused for another reason is only that error: the report comes after
    the conversion succeeded."""
    field = _unclosed_field("string")
    messages: list[str] = []
    with pytest.raises(FunctionParsingException):
        field.convert_directive_option("[[bad(]] [[x", on_unclosed=messages.append)
    assert messages == []


def test_unclosed_default_is_reported_once_and_kept():
    """A default with an unclosed opener is the text, reported once when set."""
    field = _unclosed_field("string")
    object.__setattr__(field, "allow_defaults", True)
    messages: list[str] = []
    field._set_default('[[copy("id")', allow_coercion=True, on_unclosed=messages.append)
    assert field.default == FieldLiteralValue('[[copy("id")')
    field._set_predicate_defaults(
        [("status == 'a'", "<<va:x"), ("status == 'b'", "<<va:y>>")],
        allow_coercion=True,
        on_unclosed=messages.append,
    )
    assert field.predicate_defaults == (
        ("status == 'a'", FieldLiteralValue("<<va:x")),
        (
            "status == 'b'",
            FieldFunctionArray((VariantFunctionParsed((("va", False, "y"),), None),)),
        ),
    )
    assert messages == [
        "the value '[[copy(\"id\")' opens " + _OPENED["[["] + "; it is kept as text",
        f"the value {'<<va:x'!r} opens {_OPENED['<<']}; it is kept as text",
    ]


@pytest.mark.parametrize(
    "text, expected",
    [
        (None, []),
        ("a", [[("a", ListItemType.STD)]]),
        ("a,", [[("a", ListItemType.STD)]]),
        ("[[a]]", [[("a", ListItemType.DF)]]),
        ("<<a>>", [[("a", ListItemType.VF)]]),
        ("a,b", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a, b", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a,b,", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a|b", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a| b", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a|b,", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a;b", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a; b", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        ("a;b,", [[("a", ListItemType.STD)], [("b", ListItemType.STD)]]),
        (
            "a,b|c;d,",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.STD)],
                [("c", ListItemType.STD)],
                [("d", ListItemType.STD)],
            ],
        ),
        (
            " a ,, b; c ",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.STD)],
                [("c", ListItemType.STD)],
            ],
        ),
        ("[[x,y]],b", [[("x,y", ListItemType.DF)], [("b", ListItemType.STD)]]),
        (
            "a,[[x,y]],b",
            [
                [("a", ListItemType.STD)],
                [("x,y", ListItemType.DF)],
                [("b", ListItemType.STD)],
            ],
        ),
        # an opener with no closer after it is text, and a delimiter still ends the item
        (
            "a,[[x,y",
            [
                [("a", ListItemType.STD)],
                [("[[x", ListItemType.STD)],
                [("y", ListItemType.STD)],
            ],
        ),
        (
            "a,[[x,y]",
            [
                [("a", ListItemType.STD)],
                [("[[x", ListItemType.STD)],
                [("y]", ListItemType.STD)],
            ],
        ),
        ("[[a]]b", [[("a", ListItemType.DF), ("b", ListItemType.STD)]]),
        ("b[[a]]", [[("b", ListItemType.STD), ("a", ListItemType.DF)]]),
        (
            "[[a]]b[[c]]d",
            [
                [
                    ("a", ListItemType.DF),
                    ("b", ListItemType.STD),
                    ("c", ListItemType.DF),
                    ("d", ListItemType.STD),
                ]
            ],
        ),
        ("[[a;]],", [[("a;", ListItemType.DF)]]),
        (
            "a,b;c",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.STD)],
                [("c", ListItemType.STD)],
            ],
        ),
        (
            "[[a]],[[b]];[[c]]",
            [
                [("a", ListItemType.DF)],
                [("b", ListItemType.DF)],
                [("c", ListItemType.DF)],
            ],
        ),
        (
            " [[a]] ,, [[b]] ; [[c]] ",
            [
                [("a", ListItemType.DF)],
                [("b", ListItemType.DF)],
                [("c", ListItemType.DF)],
            ],
        ),
        (
            "a,[[b]];c",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.DF)],
                [("c", ListItemType.STD)],
            ],
        ),
        (
            " a ,, [[b;]] ; c ",
            [
                [("a", ListItemType.STD)],
                [("b;", ListItemType.DF)],
                [("c", ListItemType.STD)],
            ],
        ),
        ("<<x,y>>,b", [[("x,y", ListItemType.VF)], [("b", ListItemType.STD)]]),
        (
            "a,<<x,y>>,b",
            [
                [("a", ListItemType.STD)],
                [("x,y", ListItemType.VF)],
                [("b", ListItemType.STD)],
            ],
        ),
        (
            "a,<<x,y",
            [
                [("a", ListItemType.STD)],
                [("<<x", ListItemType.STD)],
                [("y", ListItemType.STD)],
            ],
        ),
        (
            "a,<<x,y>",
            [
                [("a", ListItemType.STD)],
                [("<<x", ListItemType.STD)],
                [("y>", ListItemType.STD)],
            ],
        ),
        ("<<a>>b", [[("a", ListItemType.VF), ("b", ListItemType.STD)]]),
        ("b<<a>>", [[("b", ListItemType.STD), ("a", ListItemType.VF)]]),
        (
            "<<a>>b<<c>>d",
            [
                [
                    ("a", ListItemType.VF),
                    ("b", ListItemType.STD),
                    ("c", ListItemType.VF),
                    ("d", ListItemType.STD),
                ]
            ],
        ),
        ("<<a;>>,", [[("a;", ListItemType.VF)]]),
        (
            "<<a>>,<<b>>;<<c>>",
            [
                [("a", ListItemType.VF)],
                [("b", ListItemType.VF)],
                [("c", ListItemType.VF)],
            ],
        ),
        (
            " <<a>> ,, <<b>> ; <<c>> ",
            [
                [("a", ListItemType.VF)],
                [("b", ListItemType.VF)],
                [("c", ListItemType.VF)],
            ],
        ),
        (
            "a,<<b>>;c",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.VF)],
                [("c", ListItemType.STD)],
            ],
        ),
        (
            " a ,, <<b;>> ; c ",
            [
                [("a", ListItemType.STD)],
                [("b;", ListItemType.VF)],
                [("c", ListItemType.STD)],
            ],
        ),
        (
            " a << b >> c [[ d ]] e ",
            [
                [
                    ("a ", ListItemType.STD),
                    (" b ", ListItemType.VF),
                    (" c ", ListItemType.STD),
                    (" d ", ListItemType.DF),
                    (" e", ListItemType.STD),
                ],
            ],
        ),
        (
            "a,[[b]],<<c>>;d",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.DF)],
                [("c", ListItemType.VF)],
                [("d", ListItemType.STD)],
            ],
        ),
        # --- variant data <{...}> ---
        ("<{a}>", [[("a", ListItemType.VD)]]),
        ("<{ var.a.b }>", [[(" var.a.b ", ListItemType.VD)]]),
        ("<{a}", [[("<{a}", ListItemType.STD)]]),
        ("<{a", [[("<{a", ListItemType.STD)]]),
        (
            "a,<{b}>,c",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.VD)],
                [("c", ListItemType.STD)],
            ],
        ),
        ("<{a}>b", [[("a", ListItemType.VD), ("b", ListItemType.STD)]]),
        ("b<{a}>", [[("b", ListItemType.STD), ("a", ListItemType.VD)]]),
        (
            "a,[[b]],<<c>>,<{d}>;e",
            [
                [("a", ListItemType.STD)],
                [("b", ListItemType.DF)],
                [("c", ListItemType.VF)],
                [("d", ListItemType.VD)],
                [("e", ListItemType.STD)],
            ],
        ),
    ],
)
def test_split_list(text, expected):
    assert list(_split_list(text, True, True)) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("", [("", ListItemType.STD)]),
        ("a", [("a", ListItemType.STD)]),
        ("[[a]]", [("a", ListItemType.DF)]),
        ("<<a>>", [("a", ListItemType.VF)]),
        # an opener with no closer after it is text
        ("[[a]", [("[[a]", ListItemType.STD)]),
        ("<<a>", [("<<a>", ListItemType.STD)]),
        ("[[a", [("[[a", ListItemType.STD)]),
        ("<<a", [("<<a", ListItemType.STD)]),
        ("<{a}>", [("a", ListItemType.VD)]),
        ("<{ var.a }>", [(" var.a ", ListItemType.VD)]),
        ("<{a}", [("<{a}", ListItemType.STD)]),
        ("<{a", [("<{a", ListItemType.STD)]),
        (
            " a << b >> c [[ d ]] e ",
            [
                ("a ", ListItemType.STD),
                (" b ", ListItemType.VF),
                (" c ", ListItemType.STD),
                (" d ", ListItemType.DF),
                (" e", ListItemType.STD),
            ],
        ),
        (
            "a,[[b]],<<c>>;d",
            [
                ("a,", ListItemType.STD),
                ("b", ListItemType.DF),
                (",", ListItemType.STD),
                ("c", ListItemType.VF),
                (";d", ListItemType.STD),
            ],
        ),
    ],
)
def test_split_string(text, expected):
    assert _split_string(text, True, True) == expected


@pytest.mark.parametrize(
    "text, parse_df, parse_vf, expected",
    [
        # --- Plain IDs ---
        ("", True, True, []),
        ("REQ-001", True, True, [NeedLink(id="REQ-001")]),
        ("  REQ-001  ", True, True, [NeedLink(id="REQ-001")]),
        # --- Parts ---
        ("REQ-001.part", True, True, [NeedLink(id="REQ-001", part="part")]),
        # --- Conditions ---
        (
            "REQ-001[status=='open']",
            True,
            True,
            [NeedLink(id="REQ-001", condition="status=='open'")],
        ),
        (
            "REQ.part[x>1]",
            True,
            True,
            [NeedLink(id="REQ", part="part", condition="x>1")],
        ),
        # Matched bracket depth: [[ ]] strips both layers, allowing ] inside condition
        (
            "REQ[[a[0]>1]]",
            True,
            True,
            [NeedLink(id="REQ", condition="a[0]>1")],
        ),
        # Empty condition brackets -> condition is None
        ("REQ[]", True, True, [NeedLink(id="REQ")]),
        # --- Delimiters ---
        (
            "REQ-001, REQ-002",
            True,
            True,
            [NeedLink(id="REQ-001"), NeedLink(id="REQ-002")],
        ),
        (
            "REQ-001; REQ-002",
            True,
            True,
            [NeedLink(id="REQ-001"), NeedLink(id="REQ-002")],
        ),
        (
            "REQ-001| REQ-002",
            True,
            True,
            [NeedLink(id="REQ-001"), NeedLink(id="REQ-002")],
        ),
        (
            "REQ-001,",
            True,
            True,
            [NeedLink(id="REQ-001")],
        ),
        # Multiple with conditions
        (
            "REQ-001, REQ-002[x>1]",
            True,
            True,
            [NeedLink(id="REQ-001"), NeedLink(id="REQ-002", condition="x>1")],
        ),
        # --- Dynamic functions ---
        (
            "[[copy('links')]]",
            True,
            True,
            [DynamicFunctionParsed.from_string("copy('links')")],
        ),
        (
            "[[func()]],REQ-001",
            True,
            True,
            [DynamicFunctionParsed.from_string("func()"), NeedLink(id="REQ-001")],
        ),
        # --- Variant functions ---
        (
            "<<ubuntu:REQ-1, REQ-2>>",
            True,
            True,
            [VariantFunctionParsed.from_string("ubuntu:REQ-1, REQ-2")],
        ),
        # --- Mixed ---
        (
            "REQ[a>1], [[func()]], <<var>>",
            True,
            True,
            [
                NeedLink(id="REQ", condition="a>1"),
                DynamicFunctionParsed.from_string("func()"),
                VariantFunctionParsed.from_string("var"),
            ],
        ),
        # --- Whitespace handling ---
        (
            "ID;    [[func()]]  ;",
            True,
            True,
            [NeedLink(id="ID"), DynamicFunctionParsed.from_string("func()")],
        ),
        (
            "  A  ,  B.p  ;  C[x]  ",
            True,
            True,
            [
                NeedLink(id="A"),
                NeedLink(id="B", part="p"),
                NeedLink(id="C", condition="x"),
            ],
        ),
        # Delimiters inside [[ ]] are preserved
        (
            "[[func('a','b')]],REQ",
            True,
            True,
            [DynamicFunctionParsed.from_string("func('a','b')"), NeedLink(id="REQ")],
        ),
        # Delimiters inside << >> are preserved
        (
            "<<a:1,b:2>>;REQ",
            True,
            True,
            [VariantFunctionParsed.from_string("a:1,b:2"), NeedLink(id="REQ")],
        ),
        # DF/VF disabled: [[ and << treated as plain text
        (
            "[[func()]]",
            False,
            False,
            [NeedLink(id="[[func()]]")],
        ),
        # Only DF enabled
        (
            "<<var>>",
            True,
            False,
            [NeedLink(id="<<var>>")],
        ),
        # Only VF enabled
        (
            "[[func()]]",
            False,
            True,
            [NeedLink(id="[[func()]]")],
        ),
        # --- Warnings (non-fatal issues yielded as LinkSplitWarning) ---
        (
            "[[func()]]b",
            True,
            True,
            [
                DynamicFunctionParsed.from_string("func()"),
                LinkSplitWarning(
                    "only one string, dynamic function or variant function allowed per array item."
                ),
            ],
        ),
        (
            "<<var>>b",
            True,
            True,
            [
                VariantFunctionParsed.from_string("var"),
                LinkSplitWarning(
                    "only one string, dynamic function or variant function allowed per array item."
                ),
            ],
        ),
        (
            "REQ[unclosed",
            True,
            True,
            [
                LinkSplitWarning(
                    "Unclosed condition brackets in link 'REQ[unclosed': expected 1 closing ']' characters."
                )
            ],
        ),
        (
            "REQ[[unclosed",
            True,
            True,
            [
                LinkSplitWarning(
                    "Unclosed condition brackets in link 'REQ[[unclosed': expected 2 closing ']' characters."
                )
            ],
        ),
        # Closed by fewer brackets than opened: a condition that starts with `[`
        # (warned "Unclosed condition brackets" until #2489)
        (
            "REQ[[unclosed]",
            True,
            True,
            [NeedLink(id="REQ", condition="[unclosed")],
        ),
        (
            "REQ[[[x]]",
            True,
            True,
            [NeedLink(id="REQ", condition="[x")],
        ),
        # Bare opening bracket with no closing
        (
            "REQ[",
            True,
            True,
            [
                LinkSplitWarning(
                    "Unclosed condition brackets in link 'REQ[': expected 1 closing ']' characters."
                )
            ],
        ),
        # Trailing content after closing bracket is caught
        (
            "REQ[cond]trailing",
            True,
            True,
            [
                LinkSplitWarning(
                    "Unexpected text after closing condition bracket in link 'REQ[cond]trailing': 'trailing'."
                )
            ],
        ),
        # Condition containing a dot (should not be confused with part separator)
        (
            "REQ[a.b > 1]",
            True,
            True,
            [NeedLink(id="REQ", condition="a.b > 1")],
        ),
    ],
)
def test_split_link_list(text, parse_df, parse_vf, expected):
    assert list(_split_link_list(text, parse_df, parse_vf)) == expected


@pytest.mark.parametrize(
    "text, parse_df, parse_vf, expected",
    [
        # Brackets treated as literal text when parse_conditions=False
        (
            "REQ[cond]",
            True,
            True,
            [NeedLink(id="REQ[cond]")],
        ),
        # Part with brackets treated as literal text
        (
            "REQ.partA[cond]",
            True,
            True,
            [NeedLink(id="REQ", part="partA[cond]")],
        ),
        # Plain ID unchanged
        (
            "REQ-001",
            True,
            True,
            [NeedLink(id="REQ-001")],
        ),
        # Multiple items with brackets as literal text
        (
            "REQ[c1];SPEC[c2]",
            True,
            True,
            [NeedLink(id="REQ[c1]"), NeedLink(id="SPEC[c2]")],
        ),
    ],
)
def test_split_link_list_no_parse_conditions(text, parse_df, parse_vf, expected):
    assert (
        list(_split_link_list(text, parse_df, parse_vf, parse_conditions=False))
        == expected
    )


@pytest.mark.parametrize(
    "parent_schema,child_schema,expected",
    [
        # String: const constraint - child inherits parent const
        (
            {"type": "string", "const": "value"},
            {"type": "string"},
            {"type": "string", "const": "value"},
        ),
        # String: const constraint - child has same const (valid)
        (
            {"type": "string", "const": "value"},
            {"type": "string", "const": "value"},
            {"type": "string", "const": "value"},
        ),
        # String: enum constraint - child inherits parent enum
        (
            {"type": "string", "enum": ["a", "b", "c"]},
            {"type": "string"},
            {"type": "string", "enum": ["a", "b", "c"]},
        ),
        # String: enum constraint - child enum is subset (valid)
        (
            {"type": "string", "enum": ["a", "b", "c"]},
            {"type": "string", "enum": ["a", "b"]},
            {"type": "string", "enum": ["a", "b"]},
        ),
        # String: pattern constraint - child inherits pattern
        (
            {"type": "string", "pattern": "^[a-z]+$"},
            {"type": "string"},
            {"type": "string", "pattern": "^[a-z]+$"},
        ),
        # String: pattern constraint - child has same pattern (valid)
        (
            {"type": "string", "pattern": "^[a-z]+$"},
            {"type": "string", "pattern": "^[a-z]+$"},
            {"type": "string", "pattern": "^[a-z]+$"},
        ),
        # String: format constraint - child inherits format
        (
            {"type": "string", "format": "email"},
            {"type": "string"},
            {"type": "string", "format": "email"},
        ),
        # String: format constraint - child has same format (valid)
        (
            {"type": "string", "format": "email"},
            {"type": "string", "format": "email"},
            {"type": "string", "format": "email"},
        ),
        # String: minLength constraint - child inherits minLength
        (
            {"type": "string", "minLength": 5},
            {"type": "string"},
            {"type": "string", "minLength": 5},
        ),
        # String: minLength constraint - child has equal or greater minLength (valid)
        (
            {"type": "string", "minLength": 5},
            {"type": "string", "minLength": 10},
            {"type": "string", "minLength": 10},
        ),
        # String: maxLength constraint - child inherits maxLength
        (
            {"type": "string", "maxLength": 20},
            {"type": "string"},
            {"type": "string", "maxLength": 20},
        ),
        # String: maxLength constraint - child has equal or smaller maxLength (valid)
        (
            {"type": "string", "maxLength": 20},
            {"type": "string", "maxLength": 10},
            {"type": "string", "maxLength": 10},
        ),
        # String: multiple constraints combined
        (
            {"type": "string", "minLength": 5, "maxLength": 20, "pattern": "^[a-z]+$"},
            {"type": "string", "minLength": 8, "maxLength": 15},
            {"type": "string", "minLength": 8, "maxLength": 15, "pattern": "^[a-z]+$"},
        ),
        # Boolean: const constraint - child inherits parent const
        (
            {"type": "boolean", "const": True},
            {"type": "boolean"},
            {"type": "boolean", "const": True},
        ),
        # Boolean: const constraint - child has same const (valid)
        (
            {"type": "boolean", "const": False},
            {"type": "boolean", "const": False},
            {"type": "boolean", "const": False},
        ),
        # Integer: const constraint - child inherits parent const
        (
            {"type": "integer", "const": 42},
            {"type": "integer"},
            {"type": "integer", "const": 42},
        ),
        # Integer: const constraint - child has same const (valid)
        (
            {"type": "integer", "const": 42},
            {"type": "integer", "const": 42},
            {"type": "integer", "const": 42},
        ),
        # Integer: enum constraint - child inherits parent enum
        (
            {"type": "integer", "enum": [1, 2, 3]},
            {"type": "integer"},
            {"type": "integer", "enum": [1, 2, 3]},
        ),
        # Integer: enum constraint - child enum is subset (valid)
        (
            {"type": "integer", "enum": [1, 2, 3]},
            {"type": "integer", "enum": [1, 3]},
            {"type": "integer", "enum": [1, 3]},
        ),
        # Integer: minimum constraint - child inherits minimum
        (
            {"type": "integer", "minimum": 10},
            {"type": "integer"},
            {"type": "integer", "minimum": 10},
        ),
        # Integer: minimum constraint - child has equal or greater minimum (valid)
        (
            {"type": "integer", "minimum": 10},
            {"type": "integer", "minimum": 20},
            {"type": "integer", "minimum": 20},
        ),
        # Integer: maximum constraint - child inherits maximum
        (
            {"type": "integer", "maximum": 100},
            {"type": "integer"},
            {"type": "integer", "maximum": 100},
        ),
        # Integer: maximum constraint - child has equal or smaller maximum (valid)
        (
            {"type": "integer", "maximum": 100},
            {"type": "integer", "maximum": 50},
            {"type": "integer", "maximum": 50},
        ),
        # Integer: exclusiveMinimum constraint - child inherits exclusiveMinimum
        (
            {"type": "integer", "exclusiveMinimum": 0},
            {"type": "integer"},
            {"type": "integer", "exclusiveMinimum": 0},
        ),
        # Integer: exclusiveMinimum constraint - child has equal or greater (valid)
        (
            {"type": "integer", "exclusiveMinimum": 0},
            {"type": "integer", "exclusiveMinimum": 10},
            {"type": "integer", "exclusiveMinimum": 10},
        ),
        # Integer: exclusiveMaximum constraint - child inherits exclusiveMaximum
        (
            {"type": "integer", "exclusiveMaximum": 100},
            {"type": "integer"},
            {"type": "integer", "exclusiveMaximum": 100},
        ),
        # Integer: exclusiveMaximum constraint - child has equal or smaller (valid)
        (
            {"type": "integer", "exclusiveMaximum": 100},
            {"type": "integer", "exclusiveMaximum": 50},
            {"type": "integer", "exclusiveMaximum": 50},
        ),
        # Integer: multipleOf constraint - child inherits multipleOf
        (
            {"type": "integer", "multipleOf": 5},
            {"type": "integer"},
            {"type": "integer", "multipleOf": 5},
        ),
        # Integer: multipleOf constraint - child is multiple of parent (valid)
        (
            {"type": "integer", "multipleOf": 5},
            {"type": "integer", "multipleOf": 10},
            {"type": "integer", "multipleOf": 10},
        ),
        # Integer: multiple constraints combined
        (
            {"type": "integer", "minimum": 10, "maximum": 100, "multipleOf": 5},
            {"type": "integer", "minimum": 20, "maximum": 80},
            {"type": "integer", "minimum": 20, "maximum": 80, "multipleOf": 5},
        ),
        # Number: const constraint - child inherits parent const
        (
            {"type": "number", "const": 3.14},
            {"type": "number"},
            {"type": "number", "const": 3.14},
        ),
        # Number: const constraint - child has same const (valid)
        (
            {"type": "number", "const": 3.14},
            {"type": "number", "const": 3.14},
            {"type": "number", "const": 3.14},
        ),
        # Number: enum constraint - child inherits parent enum
        (
            {"type": "number", "enum": [1.5, 2.5, 3.5]},
            {"type": "number"},
            {"type": "number", "enum": [1.5, 2.5, 3.5]},
        ),
        # Number: enum constraint - child enum is subset (valid)
        (
            {"type": "number", "enum": [1.5, 2.5, 3.5]},
            {"type": "number", "enum": [1.5, 3.5]},
            {"type": "number", "enum": [1.5, 3.5]},
        ),
        # Number: minimum constraint - child inherits minimum
        (
            {"type": "number", "minimum": 0.0},
            {"type": "number"},
            {"type": "number", "minimum": 0.0},
        ),
        # Number: minimum constraint - child has equal or greater minimum (valid)
        (
            {"type": "number", "minimum": 0.0},
            {"type": "number", "minimum": 10.5},
            {"type": "number", "minimum": 10.5},
        ),
        # Number: maximum constraint - child inherits maximum
        (
            {"type": "number", "maximum": 100.0},
            {"type": "number"},
            {"type": "number", "maximum": 100.0},
        ),
        # Number: maximum constraint - child has equal or smaller maximum (valid)
        (
            {"type": "number", "maximum": 100.0},
            {"type": "number", "maximum": 50.5},
            {"type": "number", "maximum": 50.5},
        ),
        # Number: exclusiveMinimum constraint - child inherits exclusiveMinimum
        (
            {"type": "number", "exclusiveMinimum": 0.0},
            {"type": "number"},
            {"type": "number", "exclusiveMinimum": 0.0},
        ),
        # Number: exclusiveMinimum constraint - child has equal or greater (valid)
        (
            {"type": "number", "exclusiveMinimum": 0.0},
            {"type": "number", "exclusiveMinimum": 10.5},
            {"type": "number", "exclusiveMinimum": 10.5},
        ),
        # Number: exclusiveMaximum constraint - child inherits exclusiveMaximum
        (
            {"type": "number", "exclusiveMaximum": 100.0},
            {"type": "number"},
            {"type": "number", "exclusiveMaximum": 100.0},
        ),
        # Number: exclusiveMaximum constraint - child has equal or smaller (valid)
        (
            {"type": "number", "exclusiveMaximum": 100.0},
            {"type": "number", "exclusiveMaximum": 50.5},
            {"type": "number", "exclusiveMaximum": 50.5},
        ),
        # Number: multipleOf constraint - child inherits multipleOf
        (
            {"type": "number", "multipleOf": 0.5},
            {"type": "number"},
            {"type": "number", "multipleOf": 0.5},
        ),
        # Number: multipleOf constraint - child is multiple of parent (valid)
        (
            {"type": "number", "multipleOf": 0.5},
            {"type": "number", "multipleOf": 1.5},
            {"type": "number", "multipleOf": 1.5},
        ),
        # Number: multiple constraints combined
        (
            {"type": "number", "minimum": 0.0, "maximum": 100.0, "multipleOf": 0.5},
            {"type": "number", "minimum": 10.0, "maximum": 90.0},
            {"type": "number", "minimum": 10.0, "maximum": 90.0, "multipleOf": 0.5},
        ),
        # Array: minItems constraint - child inherits minItems
        (
            {"type": "array", "items": {"type": "string"}, "minItems": 2},
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "string"}, "minItems": 2},
        ),
        # Array: minItems constraint - child has equal or greater minItems (valid)
        (
            {"type": "array", "items": {"type": "string"}, "minItems": 2},
            {"type": "array", "items": {"type": "string"}, "minItems": 5},
            {"type": "array", "items": {"type": "string"}, "minItems": 5},
        ),
        # Array: maxItems constraint - child inherits maxItems
        (
            {"type": "array", "items": {"type": "string"}, "maxItems": 10},
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "string"}, "maxItems": 10},
        ),
        # Array: maxItems constraint - child has equal or smaller maxItems (valid)
        (
            {"type": "array", "items": {"type": "string"}, "maxItems": 10},
            {"type": "array", "items": {"type": "string"}, "maxItems": 5},
            {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        ),
        # Array: uniqueItems constraint - child inherits uniqueItems
        (
            {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
        ),
        # Array: uniqueItems constraint - child has same value (valid)
        (
            {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
            {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
            {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
        ),
        # Array: minContains constraint - child inherits minContains
        (
            {"type": "array", "items": {"type": "string"}, "minContains": 1},
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "string"}, "minContains": 1},
        ),
        # Array: minContains constraint - child has equal or greater (valid)
        (
            {"type": "array", "items": {"type": "string"}, "minContains": 1},
            {"type": "array", "items": {"type": "string"}, "minContains": 2},
            {"type": "array", "items": {"type": "string"}, "minContains": 2},
        ),
        # Array: maxContains constraint - child inherits maxContains
        (
            {"type": "array", "items": {"type": "string"}, "maxContains": 5},
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "string"}, "maxContains": 5},
        ),
        # Array: maxContains constraint - child has equal or smaller (valid)
        (
            {"type": "array", "items": {"type": "string"}, "maxContains": 5},
            {"type": "array", "items": {"type": "string"}, "maxContains": 3},
            {"type": "array", "items": {"type": "string"}, "maxContains": 3},
        ),
        # Array: contains constraint - child inherits contains
        (
            {
                "type": "array",
                "items": {"type": "string"},
                "contains": {"type": "string", "pattern": "^test"},
            },
            {"type": "array", "items": {"type": "string"}},
            {
                "type": "array",
                "items": {"type": "string"},
                "contains": {"type": "string", "pattern": "^test"},
            },
        ),
        # Array: multiple constraints combined
        (
            {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 2,
                "maxItems": 10,
            },
            {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 3,
                "maxItems": 8,
            },
            {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 3,
                "maxItems": 8,
            },
        ),
        # Array: nested item constraints inherited
        (
            {"type": "array", "items": {"type": "string", "minLength": 3}},
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "string", "minLength": 3}},
        ),
        # Array: nested item constraints narrowed
        (
            {
                "type": "array",
                "items": {"type": "string", "minLength": 3, "maxLength": 20},
            },
            {
                "type": "array",
                "items": {"type": "string", "minLength": 5, "maxLength": 15},
            },
            {
                "type": "array",
                "items": {"type": "string", "minLength": 5, "maxLength": 15},
            },
        ),
        # Type inference: child missing type inherits from parent
        (
            {"type": "string", "minLength": 5},
            {},
            {"type": "string", "minLength": 5},
        ),
        # Number: multipleOf with floats (tests precision fix - 0.2 is a multiple of 0.1)
        (
            {"type": "number", "multipleOf": 0.1},
            {"type": "number", "multipleOf": 0.2},
            {"type": "number", "multipleOf": 0.2},
        ),
        # Number: multipleOf with floats (0.3 is a multiple of 0.1)
        (
            {"type": "number", "multipleOf": 0.1},
            {"type": "number", "multipleOf": 0.3},
            {"type": "number", "multipleOf": 0.3},
        ),
        # String: const in parent enum is valid
        (
            {"type": "string", "enum": ["a", "b", "c"]},
            {"type": "string", "const": "b"},
            {"type": "string", "enum": ["a", "b", "c"], "const": "b"},
        ),
        # String: new pattern when parent has no pattern (valid regex)
        (
            {"type": "string"},
            {"type": "string", "pattern": "^[a-z]+$"},
            {"type": "string", "pattern": "^[a-z]+$"},
        ),
    ],
)
def test_inherit_schema_valid(parent_schema, child_schema, expected):
    """Test valid schema inheritance cases."""
    inherit_schema(parent_schema, child_schema)
    assert child_schema == expected


@pytest.mark.parametrize(
    "parent_schema,child_schema,error_match",
    [
        # String: const mismatch
        (
            {"type": "string", "const": "value1"},
            {"type": "string", "const": "value2"},
            r"Child 'const' value.*does not match parent 'const' value",
        ),
        # String: enum not subset
        (
            {"type": "string", "enum": ["a", "b"]},
            {"type": "string", "enum": ["a", "c"]},
            r"Child 'enum' values.*are not a subset",
        ),
        # String: pattern mismatch
        (
            {"type": "string", "pattern": "^[a-z]+$"},
            {"type": "string", "pattern": "^[A-Z]+$"},
            r"Child 'pattern'.*does not match parent 'pattern'",
        ),
        # String: format mismatch
        (
            {"type": "string", "format": "email"},
            {"type": "string", "format": "uri"},
            r"Child 'format'.*does not match parent 'format'",
        ),
        # String: minLength too small
        (
            {"type": "string", "minLength": 10},
            {"type": "string", "minLength": 5},
            r"Child 'minLength'.*is less than parent 'minLength'",
        ),
        # String: maxLength too large
        (
            {"type": "string", "maxLength": 20},
            {"type": "string", "maxLength": 30},
            r"Child 'maxLength'.*is greater than parent 'maxLength'",
        ),
        # Boolean: const mismatch
        (
            {"type": "boolean", "const": True},
            {"type": "boolean", "const": False},
            r"Child 'const' value.*does not match parent 'const' value",
        ),
        # Integer: const mismatch
        (
            {"type": "integer", "const": 42},
            {"type": "integer", "const": 43},
            r"Child 'const' value.*does not match parent 'const' value",
        ),
        # Integer: enum not subset
        (
            {"type": "integer", "enum": [1, 2, 3]},
            {"type": "integer", "enum": [1, 4]},
            r"Child 'enum' values.*are not a subset",
        ),
        # Integer: minimum too small
        (
            {"type": "integer", "minimum": 10},
            {"type": "integer", "minimum": 5},
            r"Child 'minimum'.*is less than parent 'minimum'",
        ),
        # Integer: maximum too large
        (
            {"type": "integer", "maximum": 100},
            {"type": "integer", "maximum": 150},
            r"Child 'maximum'.*is greater than parent 'maximum'",
        ),
        # Integer: exclusiveMinimum too small
        (
            {"type": "integer", "exclusiveMinimum": 10},
            {"type": "integer", "exclusiveMinimum": 5},
            r"Child 'exclusiveMinimum'.*is less than parent 'exclusiveMinimum'",
        ),
        # Integer: exclusiveMaximum too large
        (
            {"type": "integer", "exclusiveMaximum": 100},
            {"type": "integer", "exclusiveMaximum": 150},
            r"Child 'exclusiveMaximum'.*is greater than parent 'exclusiveMaximum'",
        ),
        # Integer: multipleOf not a multiple
        (
            {"type": "integer", "multipleOf": 5},
            {"type": "integer", "multipleOf": 7},
            r"Child 'multipleOf'.*must be a multiple of parent 'multipleOf'",
        ),
        # Number: const mismatch
        (
            {"type": "number", "const": 3.14},
            {"type": "number", "const": 2.71},
            r"Child 'const' value.*does not match parent 'const' value",
        ),
        # Number: enum not subset
        (
            {"type": "number", "enum": [1.5, 2.5]},
            {"type": "number", "enum": [1.5, 3.5]},
            r"Child 'enum' values.*are not a subset",
        ),
        # Number: minimum too small
        (
            {"type": "number", "minimum": 10.0},
            {"type": "number", "minimum": 5.0},
            r"Child 'minimum'.*is less than parent 'minimum'",
        ),
        # Number: maximum too large
        (
            {"type": "number", "maximum": 100.0},
            {"type": "number", "maximum": 150.0},
            r"Child 'maximum'.*is greater than parent 'maximum'",
        ),
        # Number: exclusiveMinimum too small
        (
            {"type": "number", "exclusiveMinimum": 10.0},
            {"type": "number", "exclusiveMinimum": 5.0},
            r"Child 'exclusiveMinimum'.*is less than parent 'exclusiveMinimum'",
        ),
        # Number: exclusiveMaximum too large
        (
            {"type": "number", "exclusiveMaximum": 100.0},
            {"type": "number", "exclusiveMaximum": 150.0},
            r"Child 'exclusiveMaximum'.*is greater than parent 'exclusiveMaximum'",
        ),
        # Number: multipleOf not a multiple
        (
            {"type": "number", "multipleOf": 0.5},
            {"type": "number", "multipleOf": 0.7},
            r"Child 'multipleOf'.*must be a multiple of parent 'multipleOf'",
        ),
        # Array: minItems too small
        (
            {"type": "array", "items": {"type": "string"}, "minItems": 5},
            {"type": "array", "items": {"type": "string"}, "minItems": 3},
            r"Child 'minItems'.*is less than parent 'minItems'",
        ),
        # Array: maxItems too large
        (
            {"type": "array", "items": {"type": "string"}, "maxItems": 10},
            {"type": "array", "items": {"type": "string"}, "maxItems": 15},
            r"Child 'maxItems'.*is greater than parent 'maxItems'",
        ),
        # Array: uniqueItems too permissive
        (
            {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
            {"type": "array", "items": {"type": "string"}, "uniqueItems": False},
            r"Child 'uniqueItems' constraint cannot be less restrictive",
        ),
        # Array: minContains too small
        (
            {"type": "array", "items": {"type": "string"}, "minContains": 2},
            {"type": "array", "items": {"type": "string"}, "minContains": 1},
            r"Child 'minContains'.*is less than parent 'minContains'",
        ),
        # Array: maxContains too large
        (
            {"type": "array", "items": {"type": "string"}, "maxContains": 5},
            {"type": "array", "items": {"type": "string"}, "maxContains": 8},
            r"Child 'maxContains'.*is greater than parent 'maxContains'",
        ),
        # Array: contains constraint mismatch
        (
            {
                "type": "array",
                "items": {"type": "string"},
                "contains": {"type": "string", "pattern": "^test"},
            },
            {
                "type": "array",
                "items": {"type": "string"},
                "contains": {"type": "string", "pattern": "^other"},
            },
            r"Child 'contains' constraint does not match parent 'contains' constraint",
        ),
        # Array: nested item constraint violation (minLength too small)
        (
            {"type": "array", "items": {"type": "string", "minLength": 10}},
            {"type": "array", "items": {"type": "string", "minLength": 5}},
            r"Child 'minLength'.*is less than parent 'minLength'",
        ),
        # Array: nested item constraint violation (maxLength too large)
        (
            {"type": "array", "items": {"type": "string", "maxLength": 20}},
            {"type": "array", "items": {"type": "string", "maxLength": 30}},
            r"Child 'maxLength'.*is greater than parent 'maxLength'",
        ),
        # Type mismatch: string vs integer
        (
            {"type": "string"},
            {"type": "integer"},
            r"Child 'type'.*does not match parent 'type'",
        ),
        # Type mismatch: integer vs number
        (
            {"type": "integer"},
            {"type": "number"},
            r"Child 'type'.*does not match parent 'type'",
        ),
        # Type mismatch: boolean vs string
        (
            {"type": "boolean"},
            {"type": "string"},
            r"Child 'type'.*does not match parent 'type'",
        ),
        # Array: item type mismatch
        (
            {"type": "array", "items": {"type": "string"}},
            {"type": "array", "items": {"type": "integer"}},
            r"'items' inheritance: Child 'type'.*does not match parent 'type'",
        ),
        # Invalid child schema (not a dict)
        (
            {"type": "string"},
            "not a dict",
            r"Child schema must be a dictionary",
        ),
        # String: const not in parent enum
        (
            {"type": "string", "enum": ["a", "b", "c"]},
            {"type": "string", "const": "d"},
            r"Child 'const' value 'd' is not in parent 'enum' values",
        ),
        # Integer: const not in parent enum
        (
            {"type": "integer", "enum": [1, 2, 3]},
            {"type": "integer", "const": 4},
            r"Child 'const' value 4 is not in parent 'enum' values",
        ),
        # Number: const not in parent enum
        (
            {"type": "number", "enum": [1.0, 2.0, 3.0]},
            {"type": "number", "const": 4.0},
            r"Child 'const' value 4\.0 is not in parent 'enum' values",
        ),
        # Number: multipleOf not a multiple (using floats to test precision fix)
        (
            {"type": "number", "multipleOf": 0.1},
            {"type": "number", "multipleOf": 0.25},
            r"Child 'multipleOf' 0\.25 must be a multiple of parent 'multipleOf' 0\.1",
        ),
    ],
)
def test_inherit_schema_invalid(parent_schema, child_schema, error_match):
    """Test invalid schema inheritance cases that should raise ValueError."""
    with pytest.raises(ValueError, match=error_match):
        inherit_schema(parent_schema, child_schema)


# =============================================================================
# Tests for create_inherited_field
# =============================================================================


class TestCreateInheritedField:
    """Tests for create_inherited_field function."""

    @staticmethod
    def _base_field(
        schema: dict | None = None,
        nullable: bool = False,
        parse_variants: bool = False,
        description: str = "",
    ) -> FieldSchema:
        """Create a base FieldSchema for testing."""
        return FieldSchema(
            name="test_field",
            schema=schema or {"type": "string"},
            nullable=nullable,
            directive_option=True,
            parse_dynamic_functions=False,
            parse_variants=parse_variants,
            description=description,
        )

    def test_nullable_cannot_widen(self):
        """Test that nullable cannot be changed from False to True."""
        parent = self._base_field(nullable=False)
        child = {"nullable": True}

        with pytest.raises(
            ValueError, match="Cannot change 'nullable' from False to True"
        ):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_nullable_can_narrow(self):
        """Test that nullable can be changed from True to False (narrowing)."""
        parent = self._base_field(nullable=True)
        child = {"nullable": False}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.nullable is False

    def test_nullable_false_on_already_non_nullable(self):
        """Test that setting nullable=False on already non-nullable is a no-op."""
        parent = self._base_field(nullable=False)
        child = {"nullable": False}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.nullable is False

    def test_nullable_true_on_already_nullable(self):
        """Test that setting nullable=True on already nullable is a no-op."""
        parent = self._base_field(nullable=True)
        child = {"nullable": True}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.nullable is True

    def test_parse_variants_not_allowed(self):
        """Test that parse_variants=True is rejected when not allowed."""
        parent = self._base_field()
        child = {"parse_variants": True}

        with pytest.raises(
            ValueError, match="parse_variants is not allowed to be True"
        ):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_parse_variants_allowed_when_permitted(self):
        """Test that parse_variants=True is allowed when permitted."""
        parent = self._base_field()
        child = {"parse_variants": True}

        result = create_inherited_field(
            parent, child, allow_variants=True, allow_dynamic_functions=False
        )
        assert result.parse_variants is True

    def test_parse_variants_false_explicitly(self):
        """Test that explicitly setting parse_variants=False is allowed."""
        parent = self._base_field()
        child = {"parse_variants": False}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.parse_variants is False

    def test_parse_dynamic_functions_not_allowed(self):
        """Test that parse_dynamic_functions=True is rejected when not allowed."""
        parent = self._base_field()
        child = {"parse_dynamic_functions": True}

        with pytest.raises(
            ValueError,
            match="parse_dynamic_functions is not allowed to be True",
        ):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_parse_dynamic_functions_allowed_when_permitted(self):
        """Test that parse_dynamic_functions=True is allowed when permitted."""
        parent = self._base_field()
        child = {"parse_dynamic_functions": True}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=True
        )
        assert result.parse_dynamic_functions is True

    def test_parse_dynamic_functions_false_explicitly(self):
        """Test that explicitly setting parse_dynamic_functions=False is allowed."""
        parent = self._base_field()
        child = {"parse_dynamic_functions": False}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.parse_dynamic_functions is False

    def test_parse_dynamic_functions_invalid_type(self):
        """Test that non-boolean parse_dynamic_functions value raises error."""
        parent = self._base_field()
        child = {"parse_dynamic_functions": "yes"}

        with pytest.raises(
            ValueError,
            match="Child 'parse_dynamic_functions' must be a boolean",
        ):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_description_override(self):
        """Test that child description overrides parent description."""
        parent = self._base_field(description="Original description")
        child = {"description": "New description"}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.description == "New description"

    def test_description_inherited_when_not_provided(self):
        """Test that parent description is preserved when child doesn't override."""
        parent = self._base_field(description="Original description")
        child = {}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.description == "Original description"

    def test_empty_child_inherits_from_parent(self):
        """Test that an empty child dict inherits everything from parent."""
        parent = self._base_field(
            schema={"type": "string", "minLength": 5},
            nullable=True,
            parse_variants=True,
            description="Parent description",
        )
        child = {}

        result = create_inherited_field(
            parent, child, allow_variants=True, allow_dynamic_functions=False
        )
        assert result.nullable is True
        assert result.parse_variants is True
        assert result.description == "Parent description"
        assert result.schema == {"type": "string", "minLength": 5}

    def test_schema_type_mismatch_at_field_level(self):
        """Test type mismatch error when child provides different schema type."""
        parent = self._base_field(schema={"type": "string"})
        child = {"schema": {"type": "integer"}}

        with pytest.raises(
            ValueError, match=r"Child 'type'.*does not match parent 'type'"
        ):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_schema_inheritance_valid_subset(self):
        """Test valid schema inheritance with enum subset."""
        parent = self._base_field(schema={"type": "string", "enum": ["a", "b", "c"]})
        child = {"schema": {"type": "string", "enum": ["a", "b"]}}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.schema == {"type": "string", "enum": ["a", "b"]}

    def test_schema_inheritance_invalid_subset(self):
        """Test invalid schema inheritance with enum not a subset."""
        parent = self._base_field(schema={"type": "string", "enum": ["a", "b"]})
        child = {"schema": {"type": "string", "enum": ["a", "c"]}}

        with pytest.raises(ValueError, match="are not a subset"):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_child_adds_constraint_when_parent_has_none(self):
        """Test that child can add constraints when parent doesn't have them."""
        parent = self._base_field(schema={"type": "string"})
        child = {"schema": {"type": "string", "minLength": 5, "pattern": "^[a-z]+$"}}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.schema == {
            "type": "string",
            "minLength": 5,
            "pattern": "^[a-z]+$",
        }

    def test_combined_enum_narrowing_and_const(self):
        """Test child can narrow enum and set const simultaneously."""
        parent = self._base_field(
            schema={"type": "string", "enum": ["a", "b", "c", "d"]}
        )
        child = {"schema": {"type": "string", "enum": ["a", "b"], "const": "a"}}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.schema["enum"] == ["a", "b"]
        assert result.schema["const"] == "a"

    def test_invalid_nullable_type(self):
        """Test that non-boolean nullable value raises error."""
        parent = self._base_field()
        child = {"nullable": "yes"}

        with pytest.raises(ValueError, match="Child 'nullable' must be a boolean"):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_invalid_parse_variants_type(self):
        """Test that non-boolean parse_variants value raises error."""
        parent = self._base_field()
        child = {"parse_variants": "yes"}

        with pytest.raises(
            ValueError, match="Child 'parse_variants' must be a boolean"
        ):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_invalid_description_type(self):
        """Test that non-string description value raises error."""
        parent = self._base_field()
        child = {"description": 123}

        with pytest.raises(ValueError, match="Child 'description' must be a string"):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_array_item_type_mismatch(self):
        """Test type mismatch error for array item types."""
        parent = self._base_field(schema={"type": "array", "items": {"type": "string"}})
        child = {"schema": {"type": "array", "items": {"type": "integer"}}}

        with pytest.raises(ValueError, match=r"'items' inheritance.*does not match"):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_array_item_constraints_inherited(self):
        """Test that array item constraints are properly inherited."""
        parent = self._base_field(
            schema={"type": "array", "items": {"type": "string", "minLength": 3}}
        )
        child = {
            "schema": {"type": "array", "items": {"type": "string", "minLength": 5}}
        }

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.schema["items"]["minLength"] == 5

    def test_array_item_constraint_violation(self):
        """Test that array item constraint violations are detected."""
        parent = self._base_field(
            schema={"type": "array", "items": {"type": "string", "minLength": 10}}
        )
        child = {
            "schema": {"type": "array", "items": {"type": "string", "minLength": 5}}
        }

        with pytest.raises(ValueError, match=r"'minLength'.*is less than parent"):
            create_inherited_field(
                parent, child, allow_variants=False, allow_dynamic_functions=False
            )

    def test_multiple_properties_overridden(self):
        """Test that multiple properties can be overridden simultaneously."""
        parent = self._base_field(
            schema={"type": "string", "minLength": 1},
            nullable=True,
            description="Original",
        )
        child = {
            "schema": {"type": "string", "minLength": 5},
            "nullable": False,
            "description": "Updated",
        }

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.schema["minLength"] == 5
        assert result.nullable is False
        assert result.description == "Updated"

    def test_uniqueitems_can_become_more_restrictive(self):
        """Test that uniqueItems can be made more restrictive (false -> true)."""
        parent = self._base_field(
            schema={"type": "array", "items": {"type": "string"}, "uniqueItems": False}
        )
        child = {
            "schema": {
                "type": "array",
                "items": {"type": "string"},
                "uniqueItems": True,
            }
        }

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.schema["uniqueItems"] is True

    def test_contains_inherited_when_not_overridden(self):
        """Test that contains constraint is inherited when child doesn't specify it."""
        parent = self._base_field(
            schema={
                "type": "array",
                "items": {"type": "string"},
                "contains": {"type": "string", "pattern": "^test"},
            }
        )
        child = {"schema": {"type": "array", "items": {"type": "string"}}}

        result = create_inherited_field(
            parent, child, allow_variants=False, allow_dynamic_functions=False
        )
        assert result.schema["contains"] == {"type": "string", "pattern": "^test"}
