# @Test suite for the Doxygen needs configuration and its checks, TEST_DOXYGEN_CONFIG_1, test, [IMPL_DOXYGEN_CONFIG_1]
"""``get_doxygen_needs`` and ``[analyse.doxygen_needs]``: the keys and their defaults,
the structure refused at load, every fatal rule with its message, the warnings of the
comment type and of the needs configuration, and both readers (a Sphinx build, from
``ubproject.toml`` and from ``conf.py``, and ``codelinks analyse``).

The tables are ubCode's (``ubc_config::codelinks::doxygen`` and its tests), case for
case, so one ``ubproject.toml`` is refused or warned about alike by both tools. Where
ubCode names C# ``csharp`` this tool names it ``cs``, its ``comment_type`` value.
"""

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

import pytest
from sphinx.testing.util import SphinxTestApp
from typer.testing import CliRunner

from sphinx_codelinks.analyse.entity import EntityKind
from sphinx_codelinks.cmd import app as cli
from sphinx_codelinks.config import (
    DOXYGEN_BLOCK_COMMANDS,
    DOXYGEN_COMMENT_TYPES,
    DOXYGEN_END_COMMANDS,
    DOXYGEN_INLINE_COMMANDS,
    DOXYGEN_REMOVED_COMMANDS,
    DOXYGEN_RULE_KINDS,
    DOXYGEN_STRUCTURAL_COMMANDS,
    DOXYGEN_SWITCH_UNSET,
    DoxygenGroupsConfig,
    DoxygenIdCase,
    DoxygenImplementationConfig,
    DoxygenNeedsConfig,
    DoxygenRule,
    DoxygenTraceCommand,
    SourceAnalyseConfig,
    TemplatePiece,
    convert_analyse_config,
    convert_doxygen_needs_config,
    declared_need_fields,
    doxygen_config_findings,
    doxygen_needs_refused,
    doxygen_needs_warnings,
    doxygen_switch_unset_hint,
    field_tags,
    generate_project_configs,
    is_reserved_command,
    nearest_kind,
    template_pieces,
    usable_field,
)
from sphinx_codelinks.source_discover.config import CommentType, SourceDiscoverConfig
from sphinx_needs_testkit import build_warnings

from .test_cmd import _normalize_output
from .test_need_id_refs import _SHOWS_WARNING_TYPES

#: The needs configuration the checks run against, ubCode's test schema: the types
#: ``dd``, ``unit`` and ``swgroup`` (prefixes ``DD_``, ``UNIT_``, ``GRP_``) and ``odd``
#: (prefix ``O.``), and the link types ``satisfies``, ``implements`` and ``member_of``.
NEED_TYPES = {"dd": "DD_", "unit": "UNIT_", "swgroup": "GRP_", "odd": "O."}
LINK_TYPES = frozenset({"satisfies", "implements", "member_of"})
NEED_FIELDS = {"asil": None, "plain": "string", "level": "integer"}


def _table(toml_table: dict[str, Any]) -> DoxygenNeedsConfig:
    """The table as ``convert_analyse_config`` reads it, the switch on."""
    config = convert_analyse_config(
        {"get_doxygen_needs": True, "doxygen_needs": toml_table}
    )
    return config.doxygen_needs_config


# -- the keys, their defaults, and the structure ------------------------------------


def test_off_by_default_with_the_documented_defaults() -> None:
    """Off by default, with the defaults of the published table; off, the table is not
    checked."""
    config = SourceAnalyseConfig()
    assert config.get_doxygen_needs is False
    assert config.doxygen_needs_config == DoxygenNeedsConfig()
    table = DoxygenNeedsConfig()
    assert table.type is None
    assert table.id_template == "{prefix}{name}"
    assert table.id_case is DoxygenIdCase.upper
    assert table.declaration is True
    assert table.trace_commands == []
    assert table.rules == []
    assert table.groups is None
    assert table.implementation is None
    # ``type`` unset is fatal only while the switch is on
    assert config.check_fields_configuration() == []
    assert convert_analyse_config({}).doxygen_needs_config == DoxygenNeedsConfig()


def test_the_worked_example_is_read() -> None:
    """The design's worked example: the trace commands become ``(command, link)``
    pairs, each nested table its dataclass, its defaults filled in."""
    config = convert_analyse_config(
        {
            "get_oneline_needs": False,
            "get_need_id_refs": False,
            "get_doxygen_needs": True,
            "doxygen_needs": {
                "type": "dd",
                "trace_commands": [
                    "satisfies",
                    {"command": "verifies", "link": "implements"},
                ],
                "rules": [{"files": ["src/**"], "type": "unit"}],
                "groups": {"type": "swgroup", "link": "member_of"},
                "implementation": {
                    "type": "unit",
                    "link": "implements",
                    "files": ["src/**"],
                },
            },
        }
    )
    assert config.get_doxygen_needs is True
    assert config.doxygen_needs_config == DoxygenNeedsConfig(
        type="dd",
        trace_commands=[
            DoxygenTraceCommand(command="satisfies", link="satisfies"),
            DoxygenTraceCommand(command="verifies", link="implements"),
        ],
        rules=[DoxygenRule(files=["src/**"], type="unit")],
        groups=DoxygenGroupsConfig(
            type="swgroup", link="member_of", id_template="{prefix}{name}"
        ),
        implementation=DoxygenImplementationConfig(
            type="unit",
            link="implements",
            id_template="{prefix}{name}",
            title="{name}",
            files=["src/**"],
        ),
    )
    assert config.check_fields_configuration() == []


def test_implementation_files_default_to_every_file() -> None:
    table = convert_doxygen_needs_config(
        {"implementation": {"type": "unit", "link": "implements"}}
    )
    assert table.implementation is not None
    assert table.implementation.files == ["**"]


@pytest.mark.parametrize("case", ["upper", "lower", "keep"])
def test_an_id_case_is_read_as_its_member(case: str) -> None:
    assert convert_doxygen_needs_config({"id_case": case}).id_case is DoxygenIdCase(
        case
    )


#: the keys of each table, as an unknown key's finding lists them
_TABLE_KEYS = (
    "`type`, `id_template`, `id_case`, `declaration`, `trace_commands`, `rules`, "
    "`groups`, `implementation`, `scope_link`, `tags`, `fields`"
)
_RULE_KEYS = "`files`, `kinds`, `groups`, `type`, `id_template`, `skip`, `fields`"
_IMPLEMENTATION_KEYS = "`type`, `link`, `id_template`, `title`, `files`, `fields`"


@pytest.mark.parametrize(
    ("toml_table", "expected"),
    [
        pytest.param(
            {"tpye": "dd"},
            [
                (
                    "doxygen_needs.tpye",
                    "`doxygen_needs` has no key `tpye`; did you mean `type`? Its keys "
                    f"are {_TABLE_KEYS}",
                )
            ],
            id="table",
        ),
        pytest.param(
            {"type": "dd", "trace_command": ["satisfies"]},
            [
                (
                    "doxygen_needs.trace_command",
                    "`doxygen_needs` has no key `trace_command`; did you mean "
                    f"`trace_commands`? Its keys are {_TABLE_KEYS}",
                )
            ],
            id="trace_command_misspelt",
        ),
        pytest.param(
            {"rules": [{"files": ["**"], "typ": "dd"}]},
            [
                (
                    "doxygen_needs.rules[0].typ",
                    "`doxygen_needs.rules[0]` has no key `typ`; did you mean `type`? "
                    f"Its keys are {_RULE_KEYS}",
                )
            ],
            id="rule",
        ),
        pytest.param(
            {"rules": {"files": ["**"]}},
            [("doxygen_needs.rules", "`doxygen_needs.rules` must be a list")],
            id="rules",
        ),
        pytest.param(
            {"rules": ["**"]},
            [("doxygen_needs.rules[0]", "`doxygen_needs.rules[0]` must be a table")],
            id="rule_value",
        ),
        pytest.param(
            {"groups": {"type": "g", "link": "l", "title": "x"}},
            [
                (
                    "doxygen_needs.groups.title",
                    "`doxygen_needs.groups` has no key `title`. Its keys are `type`, "
                    "`link`, `id_template`, `fields`",
                )
            ],
            id="groups",
        ),
        pytest.param(
            {"groups": {"type": "g"}},
            [("doxygen_needs.groups.link", "`doxygen_needs.groups.link` is required")],
            id="groups_without_link",
        ),
        pytest.param(
            {"groups": "swgroup"},
            [("doxygen_needs.groups", "`doxygen_needs.groups` must be a table")],
            id="groups_value",
        ),
        pytest.param(
            {"implementation": {"type": "u", "link": "l", "kinds": []}},
            [
                (
                    "doxygen_needs.implementation.kinds",
                    "`doxygen_needs.implementation` has no key `kinds`. Its keys are "
                    + _IMPLEMENTATION_KEYS,
                )
            ],
            id="implementation",
        ),
        pytest.param(
            {"implementation": {"link": "l", "file": ["src/**"]}},
            [
                (
                    "doxygen_needs.implementation.file",
                    "`doxygen_needs.implementation` has no key `file`; did you mean "
                    f"`files`? Its keys are {_IMPLEMENTATION_KEYS}",
                ),
                (
                    "doxygen_needs.implementation.type",
                    "`doxygen_needs.implementation.type` is required",
                ),
            ],
            id="implementation_misspelt_and_without_type",
        ),
        pytest.param(
            {"trace_commands": [{"command": "a", "type": "b"}]},
            [
                (
                    "doxygen_needs.trace_commands[0].type",
                    "`doxygen_needs.trace_commands[0]` has no key `type`. Its keys are "
                    "`command`, `link`",
                ),
                (
                    "doxygen_needs.trace_commands[0].link",
                    "`doxygen_needs.trace_commands[0].link` is required",
                ),
            ],
            id="trace_table",
        ),
        pytest.param(
            {"trace_commands": [{"command": "a"}]},
            [
                (
                    "doxygen_needs.trace_commands[0].link",
                    "`doxygen_needs.trace_commands[0].link` is required",
                )
            ],
            id="trace_table_without_link",
        ),
        pytest.param(
            {"trace_commands": [1]},
            [
                (
                    "doxygen_needs.trace_commands[0]",
                    "`doxygen_needs.trace_commands[0]` must be a command name, or a "
                    "`{ command, link }` table",
                )
            ],
            id="trace_number",
        ),
        pytest.param(
            {"trace_commands": "satisfies"},
            [
                (
                    "doxygen_needs.trace_commands",
                    "`doxygen_needs.trace_commands` must be a list",
                )
            ],
            id="trace_commands",
        ),
    ],
)
@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
def test_a_malformed_table_is_a_finding(
    toml_table: dict[str, Any], expected: list[tuple[str, str]], on: bool
) -> None:
    """Each table refuses a key it does not know (naming the close one, then every one
    of its keys) and needs its required keys, as every codelinks table does, and a
    trace command of neither shape is refused with the value space named -- whether or
    not the switch is on. Nothing is raised: each mistake is a finding at its key path,
    the other findings of the table wait for the structure to be right, and the
    analyse configuration reports them under their heading (``codelinks analyse``
    refuses the configuration with them)."""
    analyse = convert_analyse_config(
        {"get_doxygen_needs": on, "doxygen_needs": toml_table}
    )
    findings = analyse.doxygen_needs_config.findings(on=on)
    assert [(finding.path, finding.message) for finding in findings] == expected
    errors = analyse.check_fields_configuration()
    assert errors[: len(expected) + 1] == [
        "DoxygenNeeds configuration errors:",
        *(message for _, message in expected),
    ]


def test_the_table_must_be_a_table() -> None:
    analyse = convert_analyse_config({"doxygen_needs": "dd"})
    assert [
        (finding.path, finding.message)
        for finding in analyse.doxygen_needs_config.findings(on=False)
    ] == [("doxygen_needs", "`doxygen_needs` must be a table")]


def test_a_rule_needs_no_files_and_may_skip() -> None:
    """A rule without ``files`` selects every file, so ``{ skip = true }`` alone is a
    rule (it skips every comment the rules before it leave); a rule may also type
    without ``files``."""
    table = _table(
        {
            "type": "dd",
            "rules": [
                {"kinds": ["function"], "type": "fn"},
                {"kinds": ["file"], "skip": True},
                {"skip": False},
                {"skip": True},
            ],
        }
    )
    assert table.check_fields_configuration() == []
    assert [(rule.files, rule.skip) for rule in table.rules] == [
        (None, False),
        (None, True),
        (None, False),
        (None, True),
    ]


@pytest.mark.parametrize(
    ("toml_table", "expected"),
    [
        pytest.param(
            {"type": 1},
            [
                "Schema validation error in field 'doxygen_needs.type': 1 is not of type "
                "'string', 'null'"
            ],
            id="type",
        ),
        pytest.param(
            {"type": "dd", "id_case": "title"},
            [
                "Schema validation error in field 'doxygen_needs.id_case': 'title' is not "
                "one of ['upper', 'lower', 'keep']"
            ],
            id="id_case",
        ),
        pytest.param(
            {"type": "dd", "declaration": "yes"},
            [
                "Schema validation error in field 'doxygen_needs.declaration': 'yes' is "
                "not of type 'boolean'"
            ],
            id="declaration",
        ),
        pytest.param(
            {"type": "dd", "trace_commands": [{"command": 1, "link": "x"}]},
            [
                "Schema validation error in field 'doxygen_needs.trace_commands[0]."
                "command': 1 is not of type 'string'"
            ],
            id="trace_command",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"files": "src/**", "kinds": ["function", 2]}]},
            [
                "Schema validation error in field 'doxygen_needs.rules[0].files': "
                "'src/**' is not of type 'array', 'null'",
                "Schema validation error in field 'doxygen_needs.rules[0].kinds': "
                "2 is not of type 'string'",
            ],
            id="rule",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"skip": "yes"}]},
            [
                "Schema validation error in field 'doxygen_needs.rules[0].skip': "
                "'yes' is not of type 'boolean'"
            ],
            id="rule_skip",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"groups": "drivers"}]},
            [
                "Schema validation error in field 'doxygen_needs.rules[0].groups': "
                "'drivers' is not of type 'array', 'null'"
            ],
            id="rule_groups",
        ),
        pytest.param(
            {"type": "dd", "tags": "yes"},
            [
                "Schema validation error in field 'doxygen_needs.tags': 'yes' is not "
                "of type 'boolean'"
            ],
            id="tags",
        ),
        pytest.param(
            {"type": "dd", "groups": {"type": "g", "link": ["l"]}},
            [
                "Schema validation error in field 'doxygen_needs.groups.link': ['l'] is "
                "not of type 'string'"
            ],
            id="groups",
        ),
        pytest.param(
            {"type": "", "implementation": {"type": "u", "link": "l", "title": 1}},
            [
                "Schema validation error in field 'doxygen_needs.implementation.title': "
                "1 is not of type 'string'"
            ],
            id="implementation_before_the_rules",
        ),
        pytest.param(
            {"type": "dd", "fields": {"tags": ["safety"]}},
            [
                "Schema validation error in field 'doxygen_needs.fields': ['safety'] "
                "is not of type 'string'"
            ],
            id="v1_a_list_is_no_field_value",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"fields": "asil"}]},
            [
                "Schema validation error in field 'doxygen_needs.rules[0].fields': "
                "'asil' is not of type 'object', 'null'"
            ],
            id="v1_a_rule_fields_is_a_table",
        ),
        pytest.param(
            {"type": "dd", "groups": {"type": "g", "link": "l", "fields": {"a": 1}}},
            [
                "Schema validation error in field 'doxygen_needs.groups.fields': 1 is "
                "not of type 'string'"
            ],
            id="v1_groups_field_value",
        ),
    ],
)
def test_a_value_of_the_wrong_type_is_a_schema_error(
    toml_table: dict[str, Any], expected: list[str]
) -> None:
    """A value of the wrong type is reported by the schema of its key, named by its
    path; the rules of the table are checked only once every type is right (an empty
    ``type`` is reported then, not beside a type error)."""
    assert _table(toml_table).check_fields_configuration() == expected


# -- the fatal rules ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("toml_table", "expected"),
    [
        pytest.param(
            {},
            ["`doxygen_needs.type` is required when `get_doxygen_needs` is on"],
            id="type_unset",
        ),
        pytest.param(
            {"type": ""}, ["`doxygen_needs.type` must not be empty"], id="type_empty"
        ),
        pytest.param(
            {"type": "dd", "id_template": "{prefix}{nme}"},
            [
                "`doxygen_needs.id_template` uses `{nme}`, which is not one of "
                "`{prefix}`, `{name}`, `{file}`, `{path}`",
                "`doxygen_needs.id_template` must use `{name}`",
            ],
            id="unknown_placeholder",
        ),
        pytest.param(
            {"type": "dd", "id_template": "{name}{x}{x}"},
            [
                "`doxygen_needs.id_template` uses `{x}`, which is not one of "
                "`{prefix}`, `{name}`, `{file}`, `{path}`"
            ],
            id="unknown_placeholder_once",
        ),
        pytest.param(
            {"type": "dd", "id_template": "{name}{}"},
            [
                "`doxygen_needs.id_template` uses `{}`, which is not one of "
                "`{prefix}`, `{name}`, `{file}`, `{path}`"
            ],
            id="empty_placeholder",
        ),
        pytest.param(
            {"type": "dd", "id_template": "{prefix}{file}"},
            ["`doxygen_needs.id_template` must use `{name}`"],
            id="id_without_name",
        ),
        pytest.param(
            {"type": "dd", "id_template": "{prefix}{file}.{name}"},
            [
                "`doxygen_needs.id_template` may hold only ASCII letters, digits, `_` "
                "and `-` outside its placeholders"
            ],
            id="id_literal_text",
        ),
        pytest.param(
            {"type": "dd", "id_template": "{prefix}{name"},
            [
                "`doxygen_needs.id_template` must use `{name}`",
                "`doxygen_needs.id_template` may hold only ASCII letters, digits, `_` "
                "and `-` outside its placeholders",
            ],
            id="id_unclosed_brace",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"files": ["**"], "id_template": "X_{title}"}]},
            [
                "`doxygen_needs.rules[0].id_template` uses `{title}`, which is not one "
                "of `{prefix}`, `{name}`, `{file}`, `{path}`",
                "`doxygen_needs.rules[0].id_template` must use `{name}`",
            ],
            id="rule_template",
        ),
        pytest.param(
            {
                "type": "dd",
                "groups": {
                    "type": "swgroup",
                    "link": "member_of",
                    "id_template": "{file}{name}",
                },
            },
            [
                "`doxygen_needs.groups.id_template` uses `{file}`, which is not one of "
                "`{prefix}`, `{name}`"
            ],
            id="group_template_takes_no_file",
        ),
        pytest.param(
            {
                "type": "dd",
                "implementation": {
                    "type": "unit",
                    "link": "implements",
                    "title": "{path}: {title}",
                },
            },
            [
                "`doxygen_needs.implementation.title` uses `{path}`, which is not one "
                "of `{name}`, `{file}`, `{title}`"
            ],
            id="title_placeholders",
        ),
        pytest.param(
            {"type": "dd", "trace_commands": ["@satisfies"]},
            [
                "trace command `@satisfies` must be an ASCII letter followed by ASCII "
                "letters, digits or `_`, written without `@` or `\\`"
            ],
            id="trace_command_with_sigil",
        ),
        pytest.param(
            {"type": "dd", "trace_commands": ["2satisfies"]},
            [
                "trace command `2satisfies` must be an ASCII letter followed by ASCII "
                "letters, digits or `_`, written without `@` or `\\`"
            ],
            id="trace_command_digit_first",
        ),
        pytest.param(
            {"type": "dd", "trace_commands": [""]},
            [
                "trace command `` must be an ASCII letter followed by ASCII letters, "
                "digits or `_`, written without `@` or `\\`",
                "trace command `` has an empty `link`",
            ],
            id="trace_command_empty",
        ),
        pytest.param(
            {
                "type": "dd",
                "trace_commands": [
                    "brief",
                    {"command": "ingroup", "link": "member_of"},
                ],
            },
            [
                "trace command `brief` is a Doxygen command that is read for its own "
                "meaning, so it cannot be a trace command",
                "trace command `ingroup` is a Doxygen command that is read for its own "
                "meaning, so it cannot be a trace command",
            ],
            id="trace_command_reserved",
        ),
        pytest.param(
            {
                "type": "dd",
                "trace_commands": [
                    "satisfies",
                    {"command": "satisfies", "link": "implements"},
                    "satisfies",
                ],
            },
            ["trace command `satisfies` is listed more than once"],
            id="trace_command_twice",
        ),
        pytest.param(
            {"type": "dd", "trace_commands": [{"command": "satisfies", "link": ""}]},
            ["trace command `satisfies` has an empty `link`"],
            id="trace_command_empty_link",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [
                    {"files": ["**"], "kinds": ["function", "functoin", "lambda"]}
                ],
            },
            [
                "`doxygen_needs.rules[0].kinds` names `functoin`, which is no entity "
                "kind; did you mean `function`?",
                "`doxygen_needs.rules[0].kinds` names `lambda`, which is no entity kind",
            ],
            id="rule_unknown_kind",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [{"files": ["**"], "kinds": ["structs", "Macro", "metod"]}],
            },
            [
                "`doxygen_needs.rules[0].kinds` names `structs`, which is no entity "
                "kind; did you mean `struct`?",
                "`doxygen_needs.rules[0].kinds` names `Macro`, which is no entity "
                "kind; did you mean `macro`?",
                "`doxygen_needs.rules[0].kinds` names `metod`, which is no entity "
                "kind; did you mean `method`?",
            ],
            id="w11_rule_kind_suggests_the_nearest",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [{"files": ["", "   ", "#gen", "!", "! ", "\\#gen", "!x"]}],
                "implementation": {
                    "type": "impl",
                    "link": "implements",
                    "files": ["#*.c"],
                },
            },
            [
                "`doxygen_needs.rules[0].files` holds ``, which selects nothing: it "
                "is empty",
                "`doxygen_needs.rules[0].files` holds `   `, which selects nothing: it "
                "is empty",
                "`doxygen_needs.rules[0].files` holds `#gen`, which selects nothing: "
                "it is a comment (write `\\#` for a pattern that starts with `#`)",
                "`doxygen_needs.rules[0].files` holds `!`, which selects nothing: it "
                "is a `!` that negates nothing",
                "`doxygen_needs.rules[0].files` holds `! `, which selects nothing: it "
                "is a `!` that negates nothing",
                "`doxygen_needs.implementation.files` holds `#*.c`, which selects "
                "nothing: it is a comment (write `\\#` for a pattern that starts "
                "with `#`)",
            ],
            id="w11_glob_entries_that_select_nothing",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [{"fields": {"title": "T", "asil": "D", "": "x"}}],
                "groups": {"type": "g", "link": "l", "fields": {"type": "x"}},
                "implementation": {
                    "type": "u",
                    "link": "l",
                    "fields": {"content": "x", "id": "X"},
                },
                "fields": {"id": "X", "status": "draft"},
            },
            [
                "`doxygen_needs.rules[0].fields` holds an empty field name",
                "`doxygen_needs.rules[0].fields` sets `title`, which codelinks sets "
                "itself; a field table cannot set `id`, `title`, `type` or `content`",
                "`doxygen_needs.groups.fields` sets `type`, which codelinks sets "
                "itself; a field table cannot set `id`, `title`, `type` or `content`",
                "`doxygen_needs.implementation.fields` sets `content`, which codelinks "
                "sets itself; a field table cannot set `id`, `title`, `type` or "
                "`content`",
                "`doxygen_needs.implementation.fields` sets `id`, which codelinks sets "
                "itself; a field table cannot set `id`, `title`, `type` or `content`",
                "`doxygen_needs.fields` sets `id`, which codelinks sets itself; a field "
                "table cannot set `id`, `title`, `type` or `content`",
            ],
            id="v1_fields_codelinks_sets_itself",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [{"kinds": ["implementation"], "skip": True, "fields": {}}],
            },
            [
                "`doxygen_needs.rules[0].skip` is true, so the rule must not give "
                "`fields`: it makes no need",
            ],
            id="v1_skip_with_fields",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [{"files": ["**"]}, {"files": [], "kinds": [], "type": ""}],
            },
            [
                "`doxygen_needs.rules[1].files` must not be empty",
                "`doxygen_needs.rules[1].kinds` must not be empty",
                "`doxygen_needs.rules[1].type` must not be empty",
            ],
            id="rule_empty_lists",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"files": ["src/[a"]}]},
            [
                "`doxygen_needs.rules[0].files` holds `src/[a`, which is not a valid "
                "glob: unclosed character class; missing ']'"
            ],
            id="rule_invalid_glob",
        ),
        pytest.param(
            {"type": "dd", "groups": {"type": "", "link": ""}},
            [
                "`doxygen_needs.groups.type` must not be empty",
                "`doxygen_needs.groups.link` must not be empty",
            ],
            id="group_empty_keys",
        ),
        pytest.param(
            {"type": "dd", "scope_link": ""},
            ["`doxygen_needs.scope_link` must not be empty"],
            id="t5_scope_link_empty",
        ),
        pytest.param(
            {
                "type": "dd",
                "implementation": {"type": "", "link": "implements", "files": []},
            },
            [
                "`doxygen_needs.implementation.type` must not be empty",
                "`doxygen_needs.implementation.files` must not be empty",
            ],
            id="implementation_empty_keys",
        ),
        pytest.param(
            {
                "type": "dd",
                "implementation": {
                    "type": "unit",
                    "link": "implements",
                    "files": ["src/{a,b", "**"],
                },
            },
            [
                "`doxygen_needs.implementation.files` holds `src/{a,b`, which is not "
                "a valid glob: unclosed alternate group; missing '}' (maybe escape '{' "
                "with '[{]'?)"
            ],
            id="implementation_invalid_glob",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"skip": True, "type": "unit"}]},
            [
                "`doxygen_needs.rules[0].skip` is true, so the rule must not give "
                "`type` or `id_template`: it makes no need"
            ],
            id="skip_with_type",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [
                    {"skip": False, "type": "unit"},
                    {"skip": True, "id_template": "{name}"},
                ],
            },
            [
                "`doxygen_needs.rules[1].skip` is true, so the rule must not give "
                "`type` or `id_template`: it makes no need"
            ],
            id="skip_with_id_template",
        ),
        pytest.param(
            {"type": "dd", "rules": [{"groups": []}, {"groups": ["a b", "", "ok"]}]},
            [
                "`doxygen_needs.rules[0].groups` must not be empty",
                "`doxygen_needs.rules[1].groups` names `a b`, which is no group name: a "
                "group name is one word",
                "`doxygen_needs.rules[1].groups` names ``, which is no group name: a "
                "group name is one word",
            ],
            id="rule_groups_empty_and_not_names",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [
                    {"kinds": ["group"], "id_template": "{prefix}{file}_{name}"},
                    {"kinds": ["function"], "id_template": "{prefix}{file}_{name}"},
                ],
            },
            [
                "`doxygen_needs.rules[0].id_template` uses `{file}`, which is not one "
                "of `{prefix}`, `{name}`"
            ],
            id="group_rule_takes_the_group_placeholders",
        ),
        pytest.param(
            {
                "trace_commands": ["brief", "brief"],
                "rules": [{"files": [], "kinds": ["x"], "type": "", "skip": True}],
                "groups": {"type": "", "link": "l", "id_template": "{x}"},
                "implementation": {
                    "type": "u",
                    "link": "",
                    "id_template": "a.b",
                    "title": "{y}",
                    "files": ["["],
                },
            },
            [
                "`doxygen_needs.type` is required when `get_doxygen_needs` is on",
                "trace command `brief` is a Doxygen command that is read for its own "
                "meaning, so it cannot be a trace command",
                "trace command `brief` is a Doxygen command that is read for its own "
                "meaning, so it cannot be a trace command",
                "trace command `brief` is listed more than once",
                "`doxygen_needs.rules[0].files` must not be empty",
                "`doxygen_needs.rules[0].kinds` names `x`, which is no entity kind",
                "`doxygen_needs.rules[0].type` must not be empty",
                "`doxygen_needs.rules[0].skip` is true, so the rule must not give "
                "`type` or `id_template`: it makes no need",
                "`doxygen_needs.groups.type` must not be empty",
                "`doxygen_needs.groups.id_template` uses `{x}`, which is not one of "
                "`{prefix}`, `{name}`",
                "`doxygen_needs.groups.id_template` must use `{name}`",
                "`doxygen_needs.implementation.link` must not be empty",
                "`doxygen_needs.implementation.id_template` must use `{name}`",
                "`doxygen_needs.implementation.id_template` may hold only ASCII "
                "letters, digits, `_` and `-` outside its placeholders",
                "`doxygen_needs.implementation.title` uses `{y}`, which is not one of "
                "`{name}`, `{file}`, `{title}`",
                "`doxygen_needs.implementation.files` holds `[`, which is not a valid "
                "glob: unclosed character class; missing ']'",
            ],
            id="in_the_order_of_the_keys",
        ),
    ],
)
def test_a_fatal_configuration(toml_table: dict[str, Any], expected: list[str]) -> None:
    """Every fatal rule, with its message, in the order of the keys; reported under its
    own heading among the project's analyse errors while the switch is on, and not at
    all while it is off."""
    assert _table(toml_table).check_fields_configuration() == expected

    on = convert_analyse_config(
        {"get_doxygen_needs": True, "doxygen_needs": toml_table}
    )
    errors = on.check_fields_configuration()
    assert "DoxygenNeeds configuration errors:" in errors
    assert errors[-len(expected) :] == expected

    off = convert_analyse_config(
        {"get_doxygen_needs": False, "doxygen_needs": toml_table}
    )
    assert off.check_fields_configuration() == []


@pytest.mark.parametrize(
    ("analyse", "expected"),
    [
        pytest.param(
            {"get_doxygen_needs": True, "doxygen_needs": {"trace_commands": ["2x"]}},
            [
                "codelinks.projects.p.analyse.doxygen_needs.type: `doxygen_needs.type` "
                "is required when `get_doxygen_needs` is on",
                "codelinks.projects.p.analyse.doxygen_needs.trace_commands: trace "
                "command `2x` must be an ASCII letter followed by ASCII letters, digits "
                "or `_`, written without `@` or `\\`",
            ],
            id="rules",
        ),
        pytest.param(
            {"get_doxygen_needs": True, "doxygen_needs": {"type": 1}},
            [
                "codelinks.projects.p.analyse.doxygen_needs.type: Schema validation "
                "error in field 'doxygen_needs.type': 1 is not of type 'string', 'null'"
            ],
            id="wrong_type",
        ),
        pytest.param(
            {
                "get_doxygen_needs": False,
                "doxygen_needs": {"type": "dd", "rules": [{"skip": True, "typo": 1}]},
            },
            [
                "codelinks.projects.p.analyse.doxygen_needs.rules[0].typo: "
                "`doxygen_needs.rules[0]` has no key `typo`; did you mean `type`? Its "
                f"keys are {_RULE_KEYS}"
            ],
            id="structure_while_off",
        ),
        pytest.param(
            {"get_doxygen_needs": False, "doxygen_needs": {"trace_commands": ["2x"]}},
            [],
            id="values_while_off",
        ),
    ],
)
def test_each_finding_names_its_full_key_path(
    analyse: dict[str, Any], expected: list[str]
) -> None:
    """What a Sphinx build warns: each finding at its full key path,
    ``codelinks.projects.<name>.analyse.<path>``, then its message; the project is
    refused exactly when there is one."""
    project: dict[str, Any] = {"source_discover": {"src_dir": "."}, "analyse": analyse}
    generate_project_configs({"p": project})
    assert doxygen_config_findings("p", project) == expected
    assert doxygen_needs_refused(project) is bool(expected)


def test_a_valid_configuration_passes() -> None:
    """What the fatal rules accept: every placeholder of each key, ID characters around
    them, a title of any text, every listed kind (``group`` among them), group names of
    one word, ``tags``, and a command that is a Doxygen command with no meaning of its
    own (``satisfies``, ``implements``) or none at all."""
    table = _table(
        {
            "type": "dd",
            "id_template": "SW-{prefix}{path}_{file}__{name}",
            "id_case": "keep",
            "declaration": False,
            "trace_commands": [
                "satisfies",
                {"command": "implements", "link": "implements"},
                {"command": "my_trace2", "link": "satisfies"},
            ],
            "rules": [
                {
                    "files": ["src/*.c", "lib/**"],
                    "kinds": ["function", "file"],
                    "type": "unit",
                    "id_template": "{name}",
                },
                {"files": ["**"], "kinds": list(DOXYGEN_RULE_KINDS)},
                {"kinds": ["group"], "groups": ["drivers", "a.b-c"], "type": "mod"},
                {"groups": ["drivers"], "skip": True},
            ],
            "groups": {
                "type": "swgroup",
                "link": "member_of",
                "id_template": "G-{name}",
            },
            "tags": False,
            "implementation": {
                "type": "unit",
                "link": "implements",
                "id_template": "{prefix}{name}__{file}",
                "title": "Implements {title} ({name} in {file}) }{",
            },
        }
    )
    assert table.check_fields_configuration() == []


# -- the warnings -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("comment_type", "implementation", "expected"),
    [
        pytest.param(
            "rust",
            False,
            [
                "`get_doxygen_needs` is on, but comment_type `rust` has no Doxygen "
                "comments, so nothing is read (Doxygen comments are read for `cpp`, "
                "`cs`, `python`, `vhdl`)"
            ],
            id="rust",
        ),
        pytest.param(
            "python",
            True,
            [
                "`doxygen_needs.implementation` is ignored: only comment_type `cpp` "
                "pairs declarations with definitions, and this project's is `python`"
            ],
            id="python_implementation",
        ),
        pytest.param(
            "go",
            True,
            [
                "`get_doxygen_needs` is on, but comment_type `go` has no Doxygen "
                "comments, so nothing is read (Doxygen comments are read for `cpp`, "
                "`cs`, `python`, `vhdl`)",
                "`doxygen_needs.implementation` is ignored: only comment_type `cpp` "
                "pairs declarations with definitions, and this project's is `go`",
            ],
            id="go_implementation",
        ),
        pytest.param("cpp", True, [], id="cpp_implementation"),
        pytest.param("cs", False, [], id="cs"),
        pytest.param("python", False, [], id="python"),
        pytest.param("vhdl", False, [], id="vhdl"),
    ],
)
def test_the_comment_type_warns(
    comment_type: str, implementation: bool, expected: list[str]
) -> None:
    """On in a language with no Doxygen comments, and ``implementation`` outside C and
    C++; the four Doxygen languages warn of nothing. Each warning names its project;
    a project with the switch off gives none."""
    toml_table: dict[str, Any] = {"type": "dd"}
    if implementation:
        toml_table["implementation"] = {"type": "unit", "link": "implements"}
    analyse = convert_analyse_config(
        {"get_doxygen_needs": True, "doxygen_needs": toml_table}
    )
    analyse.comment_type = CommentType(comment_type)
    assert analyse.doxygen_needs_config.comment_type_warnings(comment_type) == expected
    assert doxygen_needs_warnings("p", {"analyse_config": analyse}) == [
        f"Project 'p': {warning}" for warning in expected
    ]

    analyse.get_doxygen_needs = False
    assert doxygen_needs_warnings("p", {"analyse_config": analyse}) == []


def test_the_doxygen_comment_types_are_those_ubcode_names_by_its_spelling() -> None:
    """ubCode's ``cpp``, ``csharp``, ``python``, ``vhdl``: C# is ``cs`` here."""
    assert [kind.value for kind in DOXYGEN_COMMENT_TYPES] == [
        "cpp",
        "cs",
        "python",
        "vhdl",
    ]


@pytest.mark.parametrize(
    ("toml_table", "expected"),
    [
        pytest.param(
            {
                "type": "design",
                "rules": [{"files": ["**"], "type": "code"}],
                "groups": {"type": "grp", "link": "member_of"},
                "implementation": {"type": "impl2", "link": "implements"},
            },
            [
                "need type `design` of `doxygen_needs.type` is not declared in "
                "[needs.types]; its Doxygen needs are not created",
                "need type `code` of `doxygen_needs.rules[0].type` is not declared in "
                "[needs.types]; its Doxygen needs are not created",
                "need type `grp` of `doxygen_needs.groups.type` is not declared in "
                "[needs.types]; its Doxygen needs are not created",
                "need type `impl2` of `doxygen_needs.implementation.type` is not "
                "declared in [needs.types]; its Doxygen needs are not created",
            ],
            id="undeclared_types",
        ),
        pytest.param(
            {
                "type": "dd",
                "trace_commands": ["satisfies", "verifies"],
                "groups": {"type": "swgroup", "link": "in_group"},
                "implementation": {"type": "unit", "link": "realises"},
            },
            [
                "link type `verifies` of `doxygen_needs.trace_commands` is not declared "
                "in [needs.links]; those links are dropped",
                "link type `in_group` of `doxygen_needs.groups.link` is not declared in "
                "[needs.links]; those links are dropped",
                "link type `realises` of `doxygen_needs.implementation.link` is not "
                "declared in [needs.links]; those links are dropped",
            ],
            id="undeclared_links",
        ),
        pytest.param(
            {"type": "dd", "scope_link": "member_of_class"},
            [
                "link type `member_of_class` of `doxygen_needs.scope_link` is not "
                "declared in [needs.links]; those links are dropped",
            ],
            id="t5_undeclared_scope_link",
        ),
        pytest.param(
            {"type": "odd"},
            [
                "`doxygen_needs.id_template` uses `{prefix}`, but the prefix `O.` of "
                "need type `odd` holds characters other than ASCII letters, digits, "
                "`_` and `-`; write the prefix in the template instead"
            ],
            id="prefix_used",
        ),
        pytest.param(
            {
                "type": "dd",
                "rules": [
                    {"files": ["**"], "type": "odd"},
                    {"files": ["x/**"], "type": "odd"},
                ],
            },
            [
                "`doxygen_needs.id_template` uses `{prefix}`, but the prefix `O.` of "
                "need type `odd` holds characters other than ASCII letters, digits, "
                "`_` and `-`; write the prefix in the template instead"
            ],
            id="prefix_of_a_rule_type_in_the_table_template",
        ),
        pytest.param(
            {
                "type": "odd",
                "id_template": "O_{name}",
                "rules": [{"files": ["**"], "id_template": "{prefix}{file}{name}"}],
            },
            [
                "`doxygen_needs.rules[0].id_template` uses `{prefix}`, but the prefix "
                "`O.` of need type `odd` holds characters other than ASCII letters, "
                "digits, `_` and `-`; write the prefix in the template instead"
            ],
            id="prefix_of_the_table_type_in_a_rule_template",
        ),
        pytest.param(
            {"type": "odd", "id_template": "O_{name}"}, [], id="prefix_not_used"
        ),
        pytest.param(
            {"type": "other", "id_template": "{prefix}{name}"},
            [
                "need type `other` of `doxygen_needs.type` is not declared in "
                "[needs.types]; its Doxygen needs are not created"
            ],
            id="prefix_of_an_undeclared_type_is_not_read",
        ),
        pytest.param(
            {
                "type": "dd",
                "groups": {"type": "odd", "link": "member_of"},
                "implementation": {"type": "odd", "link": "implements"},
            },
            [
                "`doxygen_needs.groups.id_template` uses `{prefix}`, but the prefix "
                "`O.` of need type `odd` holds characters other than ASCII letters, "
                "digits, `_` and `-`; write the prefix in the template instead",
                "`doxygen_needs.implementation.id_template` uses `{prefix}`, but the "
                "prefix `O.` of need type `odd` holds characters other than ASCII "
                "letters, digits, `_` and `-`; write the prefix in the template instead",
            ],
            id="prefix_of_groups_and_implementation",
        ),
        pytest.param(
            {
                "type": "dd",
                "fields": {
                    "asil": "D",
                    "status": "draft",
                    "tags": "safety",
                    "owner": "x",
                    "level": "2",
                    "satisfies": "R",
                    "satisfies_back": "R",
                    "plain": "y",
                },
                "rules": [{"fields": {"reviewer": "z", "asil": "B"}}],
                "groups": {
                    "type": "dd",
                    "link": "member_of",
                    "fields": {"member_of": "g"},
                },
                "implementation": {
                    "type": "dd",
                    "link": "implements",
                    "fields": {"level": "1"},
                },
            },
            [
                "field `reviewer` of `doxygen_needs.rules[0].fields` is not declared in "
                "[needs.fields]; it is dropped",
                "field `member_of` of `doxygen_needs.groups.fields` is a link type; a "
                "Doxygen need's links come from its trace commands, so it is dropped",
                "field `level` of `doxygen_needs.implementation.fields` is declared "
                "with the type `integer`, but a field table gives text; it is dropped",
                "field `level` of `doxygen_needs.fields` is declared with the type "
                "`integer`, but a field table gives text; it is dropped",
                "field `owner` of `doxygen_needs.fields` is not declared in "
                "[needs.fields]; it is dropped",
                "field `satisfies` of `doxygen_needs.fields` is a link type; a Doxygen "
                "need's links come from its trace commands, so it is dropped",
                "field `satisfies_back` of `doxygen_needs.fields` is a link type; a "
                "Doxygen need's links come from its trace commands, so it is dropped",
            ],
            id="v1_fields_that_do_not_reach_the_needs",
        ),
    ],
)
def test_the_needs_configuration_warns(
    toml_table: dict[str, Any], expected: list[str]
) -> None:
    """Each undeclared need type and link type at its key, a ``prefix`` a template
    uses as ``{prefix}`` that is no ID text, once per template and type, and each
    ``fields`` key that does not reach the needs (V1: a link type or its back links, a
    field not declared, a declared field that is not text; ``status`` and ``tags``
    always reach them), table by table, names in code-point order; all non-fatal."""
    table = _table(toml_table)
    assert table.check_fields_configuration() == []
    assert table.cross_validate(NEED_TYPES, LINK_TYPES, NEED_FIELDS) == expected


@pytest.mark.parametrize(
    ("name", "declared", "usable"),
    [
        pytest.param("status", {}, True, id="status_always"),
        pytest.param("tags", {}, True, id="tags_always"),
        pytest.param("asil", {"asil": None}, True, id="declared_without_a_type"),
        pytest.param("asil", {"asil": "string"}, True, id="declared_as_text"),
        pytest.param("level", {"level": "integer"}, False, id="declared_as_a_number"),
        pytest.param("owner", {"asil": None}, False, id="not_declared"),
        pytest.param("Asil", {"asil": None}, False, id="names_are_compared_as_written"),
    ],
)
def test_which_fields_reach_the_needs(
    name: str, declared: dict[str, str | None], usable: bool
) -> None:
    """V1: ``status`` and ``tags`` always, any other field only when the needs
    configuration declares it with no schema type or the type ``string``."""
    assert usable_field(name, declared) is usable


@pytest.mark.parametrize(
    ("value", "tags"),
    [
        pytest.param("safety", ["safety"], id="one"),
        pytest.param(
            "safety, asil_d;qm", ["safety", "asil_d", "qm"], id="both_separators"
        ),
        pytest.param(" a ,, ; b \t", ["a", "b"], id="blanks_and_empty_parts"),
        pytest.param("asil d", ["asil d"], id="a_space_inside_is_kept"),
        pytest.param("", [], id="empty"),
    ],
)
def test_the_tags_of_a_fields_table(value: str, tags: list[str]) -> None:
    """V1: a ``fields`` table's ``tags`` value is split at ``,`` and ``;``, each part
    without the blanks around it, empty parts left out."""
    assert field_tags(value) == tags


def test_the_declared_need_fields_of_a_sphinx_configuration() -> None:
    """V1: the fields of ``needs_extra_options`` (a name, a table's ``name``) and
    ``needs_fields`` (a key, read last), each with its schema ``type`` when it is text;
    a link type and a link type's back links are no field."""
    config = SimpleNamespace(
        needs_extra_options=[
            "owner",
            {"name": "level", "schema": {"type": "integer"}},
            {"name": "asil", "schema": {"type": "integer"}},
            3,
        ],
        needs_fields={
            "asil": {"description": "Safety integrity"},
            "score": {"schema": {"type": "number"}},
            "kind": {"schema": {"type": ["string", "null"]}},
            "satisfies": {},
            "satisfies_back": {},
        },
        needs_links={"satisfies": {}},
        needs_extra_links=[],
    )
    assert declared_need_fields(config) == {  # ty: ignore[invalid-argument-type]
        "owner": None,
        "level": "integer",
        "asil": None,
        "score": "number",
        "kind": None,
    }


# -- the vocabularies and the templates ---------------------------------------------


def test_the_reserved_commands_are_the_five_sets() -> None:
    """The reserved commands are the five command sets, and only those: the trace
    commands Doxygen projects write (``satisfies``, ``implements``, ``verifies``, all
    Doxygen commands with no meaning here) are free, and so is a name in another
    case."""
    for command_set in (
        DOXYGEN_REMOVED_COMMANDS,
        DOXYGEN_BLOCK_COMMANDS,
        DOXYGEN_END_COMMANDS,
        DOXYGEN_INLINE_COMMANDS,
        DOXYGEN_STRUCTURAL_COMMANDS,
    ):
        for name in command_set:
            assert is_reserved_command(name), name
    for free in ("satisfies", "implements", "verifies", "Brief", "my_trace"):
        assert not is_reserved_command(free), free


def test_the_command_sets_are_ubcodes() -> None:
    """The five sets hold ubCode's names, so a trace command one tool refuses the
    other refuses too: 15 removed, 52 block (the three copy commands among them since
    decision Y4), 13 end, 10 inline and 21 structural commands, every one a command
    name, so a reserved one is refused as reserved, never as malformed."""
    sets = (
        DOXYGEN_REMOVED_COMMANDS,
        DOXYGEN_BLOCK_COMMANDS,
        DOXYGEN_END_COMMANDS,
        DOXYGEN_INLINE_COMMANDS,
        DOXYGEN_STRUCTURAL_COMMANDS,
    )
    assert [len(command_set) for command_set in sets] == [15, 52, 13, 10, 21]
    for command_set in sets:
        assert len(set(command_set)) == len(command_set)
        for name in command_set:
            assert _table(
                {"type": "dd", "trace_commands": [name]}
            )._trace_command_errors() == [
                f"trace command `{name}` is a Doxygen command that is read for its "
                "own meaning, so it cannot be a trace command"
            ]


def test_the_rule_kinds_are_ubcodes() -> None:
    """A rule's kinds are the spelling of every entity kind a comment can document
    (``typedef`` and ``variable`` with ``macro`` the data entities of package Z), then
    ``file``, ``group`` (a group's need, decision Y12) and ``implementation`` (an
    implementation need, package V): ubCode's list, in its order.
    A kind added to ``EntityKind`` fails here until both tools take it."""
    assert DOXYGEN_RULE_KINDS == (
        "function",
        "method",
        "constructor",
        "destructor",
        "operator",
        "class",
        "struct",
        "union",
        "enum",
        "interface",
        "trait",
        "impl",
        "record",
        "namespace",
        "module",
        "type",
        "macro",
        "typedef",
        "variable",
        "property",
        "event",
        "indexer",
        "delegate",
        "test",
        "key",
        "item",
        "file",
        "group",
        "implementation",
    )
    assert DOXYGEN_RULE_KINDS[:-3] == get_args(EntityKind)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        pytest.param("functoin", "function", id="swapped"),
        pytest.param("functions", "function", id="plural"),
        pytest.param("Macro", "macro", id="case_is_an_edit"),
        pytest.param("typdef", "typedef", id="dropped"),
        pytest.param("tyt", "type", id="tie_takes_the_first_listed"),
        pytest.param("groups", "group", id="file_and_group_too"),
        pytest.param("trate", "trait", id="two_edits"),
        pytest.param("fucntoin", "function", id="u6_two_transpositions_are_two_edits"),
        pytest.param("ufcntoin", None, id="u6_three_transpositions_are_too_far"),
        pytest.param("lambda", None, id="far"),
        pytest.param("var", None, id="three_edits_is_too_far"),
        pytest.param("", None, id="empty"),
    ],
)
def test_the_nearest_kind(name: str, expected: str | None) -> None:
    """W11: an unknown kind's finding suggests the kind the fewest edits apart, at most
    two, the first listed of several, compared as written; none further away. A
    transposition of two adjacent characters is one edit (U6)."""
    assert nearest_kind(name) == expected


def _literal(text: str) -> TemplatePiece:
    return TemplatePiece(text, placeholder=False)


def _placeholder(name: str) -> TemplatePiece:
    return TemplatePiece(name, placeholder=True)


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        pytest.param(
            "{prefix}{name}",
            [_placeholder("prefix"), _placeholder("name")],
            id="default",
        ),
        pytest.param(
            "A-{name}_b",
            [_literal("A-"), _placeholder("name"), _literal("_b")],
            id="literal_around",
        ),
        pytest.param("{}", [_placeholder("")], id="empty_placeholder"),
        pytest.param("{name", [_literal("{name")], id="unclosed"),
        pytest.param("name}", [_literal("name}")], id="stray_close"),
        pytest.param(
            "{{name}}",
            [_literal("{"), _placeholder("name"), _literal("}")],
            id="doubled",
        ),
        pytest.param(
            "{a{name}", [_literal("{a"), _placeholder("name")], id="open_inside"
        ),
        pytest.param("", [], id="nothing"),
    ],
)
def test_the_pieces_of_a_template(template: str, expected: list[TemplatePiece]) -> None:
    """A placeholder is a ``{``, text holding no brace, then a ``}``; any other brace
    is literal."""
    assert template_pieces(template) == expected


# -- both readers -------------------------------------------------------------------

_TABLE_TOML = """
[codelinks.projects.p]
remote_url_pattern = "https://example.com/{commit}/{path}#L{line}"

[codelinks.projects.p.source_discover]
src_dir = "src"
comment_type = "python"

[codelinks.projects.p.analyse]
get_doxygen_needs = true

[codelinks.projects.p.analyse.doxygen_needs]
type = "dd"
trace_commands = ["satisfies", { command = "verifies", link = "tests" }]
rules = [{ files = ["src/**"], type = "unit" }]

[codelinks.projects.p.analyse.doxygen_needs.implementation]
type = "impl2"
link = "implements"
"""

_TABLE_DICT = {
    "type": "dd",
    "trace_commands": ["satisfies", {"command": "verifies", "link": "tests"}],
    "rules": [{"files": ["src/**"], "type": "unit"}],
    "implementation": {"type": "impl2", "link": "implements"},
}

#: what that table warns of against the conf.py below: its language takes no
#: ``implementation``, ``unit`` and ``impl2`` are no declared types, and ``tests`` no
#: declared link type
_TABLE_WARNINGS = [
    "Project 'p': `doxygen_needs.implementation` is ignored: only comment_type `cpp` "
    "pairs declarations with definitions, and this project's is `python`",
    "Project 'p': need type `unit` of `doxygen_needs.rules[0].type` is not declared "
    "in [needs.types]; its Doxygen needs are not created",
    "Project 'p': need type `impl2` of `doxygen_needs.implementation.type` is not "
    "declared in [needs.types]; its Doxygen needs are not created",
    "Project 'p': link type `tests` of `doxygen_needs.trace_commands` is not declared "
    "in [needs.links]; those links are dropped",
]

_CONF_PY = (
    "extensions = ['sphinx_needs', 'sphinx_codelinks']\n"
    "exclude_patterns = ['_build']\n"
    "needs_types = [{'directive': 'dd', 'title': 'Design', 'prefix': 'DD_'}]\n"
    "needs_extra_links = [\n"
    "    {'option': 'satisfies', 'incoming': 'satisfied by', 'outgoing': 'satisfies'},\n"
    "    {'option': 'implements', 'incoming': 'implemented by', 'outgoing': 'implements'},\n"
    "]\n"
)


def _sphinx_project(root: Path, conf_extra: str = "", toml: str | None = None) -> Path:
    (root / "src").mkdir()
    (root / "src" / "m.py").write_text("## @brief A module.\n", encoding="utf-8")
    (root / "conf.py").write_text(_CONF_PY + conf_extra, encoding="utf-8")
    (root / "index.rst").write_text("Doxygen needs\n=============\n", encoding="utf-8")
    if toml is not None:
        (root / "ubproject.toml").write_text(toml, encoding="utf-8")
    return root


def _codelinks_warnings(app: SphinxTestApp) -> list[str]:
    suffix = " [codelinks.config]" if _SHOWS_WARNING_TYPES else ""
    return [
        warning.removeprefix("WARNING: ").removesuffix(suffix)
        for warning in build_warnings(app)
        if "Project 'p'" in warning
    ]


def test_a_build_reads_the_table_from_ubproject_toml(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """``ubproject.toml``'s table is read and checked at configuration time, and its
    warnings are ``codelinks.config`` warnings naming the project: the comment type's
    first, then those against the build's need types and link types (Sphinx-Needs'
    resolved ones). No ``src-trace`` directive traces the project, so no need is created."""
    project = _sphinx_project(tmp_path, toml=_TABLE_TOML)
    app = make_app(srcdir=project, freshenv=True)
    app.build()

    analyse = app.config.src_trace_projects["p"]["analyse_config"]
    assert analyse.get_doxygen_needs is True
    assert analyse.doxygen_needs_config == convert_doxygen_needs_config(_TABLE_DICT)
    assert _codelinks_warnings(app) == _TABLE_WARNINGS


def test_a_build_reads_the_table_from_conf_py(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """The same table given as ``src_trace_projects`` in ``conf.py`` is read and warned
    about alike."""
    projects = {
        "p": {
            "remote_url_pattern": "https://example.com/{commit}/{path}#L{line}",
            "source_discover": {"src_dir": "src", "comment_type": "python"},
            "analyse": {"get_doxygen_needs": True, "doxygen_needs": _TABLE_DICT},
        }
    }
    project = _sphinx_project(
        tmp_path,
        conf_extra=f"src_trace_config_from_toml = None\nsrc_trace_projects = {projects!r}\n",
    )
    app = make_app(srcdir=project, freshenv=True)
    app.build()

    analyse = app.config.src_trace_projects["p"]["analyse_config"]
    assert analyse.doxygen_needs_config == convert_doxygen_needs_config(_TABLE_DICT)
    assert _codelinks_warnings(app) == _TABLE_WARNINGS


def test_a_build_warns_a_fatal_table_and_goes_on(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp]
) -> None:
    """A fatal finding of the table does not stop the build (no crash, no Sphinx error
    banner): each is a ``codelinks.config`` warning at its full key path, and no other
    warning of the table is given, since the project is not traced. Read from
    ``ubproject.toml`` (a misspelt key, the switch on without ``type``)."""
    toml = _TABLE_TOML.replace(
        'type = "dd"\ntrace_commands = ["satisfies", { command = "verifies", link = "tests" }]\n',
        'trace_command = ["satisfies"]\n',
    )
    project = _sphinx_project(tmp_path, toml=toml)
    app = make_app(srcdir=project, freshenv=True)
    app.build()

    suffix = " [codelinks.config]" if _SHOWS_WARNING_TYPES else ""

    def codelinks(app: SphinxTestApp) -> list[str]:
        return [w for w in build_warnings(app) if "codelinks.projects" in w]

    assert codelinks(app) == [
        "WARNING: codelinks.projects.p.analyse.doxygen_needs.trace_command: "
        "`doxygen_needs` has no key `trace_command`; did you mean `trace_commands`? "
        f"Its keys are {_TABLE_KEYS}" + suffix
    ]

    # with the key fixed, the switch on without ``type`` is the finding
    (project / "ubproject.toml").write_text(
        toml.replace('trace_command = ["satisfies"]\n', ""), encoding="utf-8"
    )
    fixed = make_app(srcdir=project, freshenv=True)
    fixed.build()
    assert codelinks(fixed) == [
        "WARNING: codelinks.projects.p.analyse.doxygen_needs.type: "
        "`doxygen_needs.type` is required when `get_doxygen_needs` is on" + suffix
    ]


_UNSET_TOML = _TABLE_TOML.replace("get_doxygen_needs = true\n", "")


@pytest.mark.parametrize(
    ("switch", "hinted"),
    [
        pytest.param("", True, id="unset"),
        pytest.param("get_doxygen_needs = false\n", False, id="explicit_false"),
    ],
)
def test_a_build_hints_at_a_table_whose_switch_is_unset(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp], switch: str, hinted: bool
) -> None:
    """W11: a ``doxygen_needs`` table read while ``get_doxygen_needs`` is unset is
    otherwise silently ignored, so the build gives one ``codelinks.config`` hint naming
    the switch; an explicit ``false`` keeps it unread without one. The table is not
    checked against the needs configuration while it is off."""
    toml = _UNSET_TOML.replace(
        "[codelinks.projects.p.analyse]\n", f"[codelinks.projects.p.analyse]\n{switch}"
    )
    project = _sphinx_project(tmp_path, toml=toml)
    app = make_app(srcdir=project, freshenv=True)
    app.build()
    assert (
        app.config.src_trace_projects["p"]["analyse_config"].get_doxygen_needs is False
    )
    hint = f"Project 'p': {DOXYGEN_SWITCH_UNSET}"
    assert _codelinks_warnings(app) == ([hint] if hinted else [])


@pytest.mark.parametrize(
    ("analyse", "expected"),
    [
        pytest.param({"doxygen_needs": {}}, True, id="table_alone"),
        pytest.param(
            {"doxygen_needs": {"type": "dd"}, "get_doxygen_needs": False},
            False,
            id="explicit_false",
        ),
        pytest.param(
            {"doxygen_needs": {"type": "dd"}, "get_doxygen_needs": True},
            False,
            id="on",
        ),
        pytest.param({"get_oneline_needs": True}, False, id="no_table"),
        pytest.param(None, False, id="no_section"),
    ],
)
def test_the_hint_for_a_table_whose_switch_is_unset(
    analyse: dict[str, Any] | None, expected: bool
) -> None:
    """W11: only a ``doxygen_needs`` table without any ``get_doxygen_needs`` key is
    hinted at."""
    project = {} if analyse is None else {"analyse": analyse}
    assert doxygen_switch_unset_hint("p", project) == (
        f"Project 'p': {DOXYGEN_SWITCH_UNSET}" if expected else None
    )


runner = CliRunner()


def _cli(
    tmp_path: Path,
    table: str,
    comment_type: str,
    switch: str = "get_doxygen_needs = true\n",
) -> tuple[int, str]:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.rs").write_text("/// A function.\nfn f() {}\n")
    config = tmp_path / "ubproject.toml"
    config.write_text(
        "[codelinks.projects.p.source_discover]\n"
        'src_dir = "src"\n'
        f'comment_type = "{comment_type}"\n'
        "[codelinks.projects.p.analyse]\n"
        f"{switch}"
        "[codelinks.projects.p.analyse.doxygen_needs]\n" + table,
        encoding="utf-8",
    )
    result = runner.invoke(cli, ["analyse", str(config), "--outdir", str(tmp_path)])
    return result.exit_code, _normalize_output(result.output)


def test_codelinks_analyse_warns_of_the_comment_type(tmp_path: Path) -> None:
    """``codelinks analyse`` has no needs configuration: it warns of what the comment
    type reads of the table alone, and analyses."""
    exit_code, output = _cli(
        tmp_path, 'type = "dd"\ntrace_commands = ["satisfies"]\n', "rust"
    )
    assert exit_code == 0, output
    assert (
        "Project 'p': `get_doxygen_needs` is on, but comment_type `rust` has no "
        "Doxygen comments, so nothing is read (Doxygen comments are read for `cpp`, "
        "`cs`, `python`, `vhdl`)"
    ) in output
    assert "not declared" not in output


def test_codelinks_analyse_hints_at_a_table_whose_switch_is_unset(
    tmp_path: Path,
) -> None:
    """W11: ``codelinks analyse`` gives the same hint once, and analyses."""
    exit_code, output = _cli(tmp_path, 'type = "dd"\n', "cpp", switch="")
    assert exit_code == 0, output
    assert output.count(f"Project 'p': {DOXYGEN_SWITCH_UNSET}") == 1


def test_codelinks_analyse_refuses_a_fatal_table(tmp_path: Path) -> None:
    exit_code, output = _cli(tmp_path, 'trace_commands = ["2x"]\n', "cpp")
    assert exit_code == 2
    assert "`doxygen_needs.type` is required when `get_doxygen_needs` is on" in output
    assert "trace command `2x` must be an ASCII letter" in output


def test_codelinks_analyse_refuses_a_malformed_table_in_plain_words(
    tmp_path: Path,
) -> None:
    """A misspelt key makes ``codelinks analyse`` exit with the finding (the close key,
    the valid ones), never with a Python constructor's message."""
    exit_code, output = _cli(
        tmp_path, 'type = "dd"\ntrace_command = ["satisfies"]\n', "cpp"
    )
    assert exit_code == 2
    assert "`doxygen_needs` has no key `trace_command`; did you mean" in output
    assert "__init__" not in output


def test_tags_default_to_on_and_read_off() -> None:
    """Every need carries its kind tags unless ``tags = false`` (decision Y11)."""
    assert _table({"type": "dd"}).tags is True
    assert _table({"type": "dd", "tags": False}).tags is False


def test_a_rule_reads_its_groups() -> None:
    """``rules[].groups`` is read as written; absent, a rule selects whatever the
    groups (decision Y12)."""
    table = _table({"type": "dd", "rules": [{"groups": ["a", "b"]}, {"type": "x"}]})
    assert [rule.groups for rule in table.rules] == [["a", "b"], None]


@pytest.mark.parametrize("spelling", ["cs", "csharp"])
def test_csharp_is_read_in_both_spellings(spelling: str) -> None:
    """``comment_type`` accepts ``csharp``, ubCode's spelling, as ``cs`` (decision Y9;
    trial D2, where a shared ``ubproject.toml`` aborted the Sphinx build): the schema
    accepts it and every reader sees ``cs``."""
    config = SourceDiscoverConfig(comment_type=spelling)
    assert config.comment_type == "cs"
    assert config.check_schema() == []
