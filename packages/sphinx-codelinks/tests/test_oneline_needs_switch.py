# @Test suite for the project switch of the one-line needs, TEST_ONELINE_SWITCH_1, test, [IMPL_ONE_1]
"""``[analyse] get_oneline_needs`` counts as it is written, on every path that reads a
project's configuration (#1889): ``codelinks analyse``, a build through ``src-trace``,
and the scan of a project no directive traces. ``false`` reads no one-line need and gives
none of the one-line parser's warnings, and leaves multi-line needs and ``@need-ids:``
references as they are; a project that does not set the key reads one-line needs, as
``true`` does.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sphinx.errors import ExtensionError
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors
from typer.testing import CliRunner

from sphinx_codelinks import config as config_module
from sphinx_codelinks.cmd import app as cli
from sphinx_codelinks.config import SourceAnalyseConfig, generate_project_configs
from sphinx_codelinks.sphinx_extension import source_tracing
from sphinx_needs_testkit import build_warnings

_MakeApp = Callable[..., SphinxTestApp]

#: A Doxygen tag line and a malformed marker, which the one-line parser warns about, a
#: one-line need, a tag line in a plain block comment, which it takes for a need, and a
#: reference and a multi-line need beside them
SOURCE = """\
/**
 * @param a, b
 * @need-ids: REQ_1
 */
int f(int a, int b);
// @One line, IMPL_ONE, impl
void g();
// @Malformed, IMPL_BAD, impl, REQ_1
void h();
/*
@need impl: Multi
:id: IMPL_MULTI
@endneed
*/
void k();
/* @param c, PARAM_C */
void m(int c);
"""

CONF = """\
extensions = ["sphinx_needs", "sphinx_codelinks"]
needs_types = [
    dict(directive=name, title=name, prefix=name, color="#fff", style="node")
    for name in ("req", "impl")
]
needs_build_json = True
suppress_warnings = ["codelinks.git_root"]
"""

DIRECTIVE = "\n.. src-trace::\n   :project: p\n"
INDEX = "Title\n=====\n\n.. req:: R\n   :id: REQ_1\n"

#: every extractor the test source has something for, the one-line one as unset
OTHERS_ON = {"get_need_id_refs": True, "get_multiline_needs": True}
ALL_OFF = {
    "get_need_id_refs": False,
    "get_oneline_needs": False,
    "get_multiline_needs": False,
}
#: a style without the required ``title`` and ``type`` fields
BAD_STYLE = {"needs_fields": [{"name": "id", "type": "str"}]}

ON = pytest.mark.parametrize(
    "switch",
    [
        pytest.param({}, id="absent"),
        pytest.param({"get_oneline_needs": True}, id="true"),
    ],
)
#: the file the project is configured in
WHERE = pytest.mark.parametrize("where", ["ubproject.toml", "conf.py"])


def _toml(analyse: dict[str, Any], comment_type: str = "cpp") -> str:
    keys = "".join(f"{key} = {json.dumps(value)}\n" for key, value in analyse.items())
    return (
        "[codelinks]\n"
        "set_local_url = true\n"
        "[codelinks.projects.p.source_discover]\n"
        'src_dir = "src"\n'
        f'comment_type = "{comment_type}"\n'
        "[codelinks.projects.p.analyse]\n" + keys
    )


def _write(
    root: Path, analyse: dict[str, Any], where: str, *, directive: bool = True
) -> Path:
    """The project, its ``analyse`` section written in ``where``."""
    conf = CONF
    if where == "conf.py":
        project = {"source_discover": {"src_dir": "src"}, "analyse": analyse}
        conf += f"src_trace_set_local_url = True\nsrc_trace_projects = {{'p': {project!r}}}\n"
    files = {
        "src/a.cpp": SOURCE,
        "conf.py": conf,
        "index.rst": INDEX + (DIRECTIVE if directive else ""),
    }
    if where == "ubproject.toml":
        files["ubproject.toml"] = _toml(analyse)
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _build(
    make_app: _MakeApp, srcdir: Path, *, fresh: bool = True
) -> tuple[SphinxTestApp, list[str]]:
    """The build, and the documents it read."""
    app = make_app(srcdir=srcdir, freshenv=fresh)
    read: list[str] = []
    app.connect("source-read", lambda _app, docname, _source: read.append(docname))
    app.build()
    assert app.statuscode == 0
    return app, read


def _needs(app: SphinxTestApp) -> dict[str, Any]:
    data = json.loads(Path(app.outdir, "needs.json").read_text(encoding="utf-8"))
    return data["versions"][data["current_version"]]["needs"]


def _status(app: SphinxTestApp) -> str:
    return strip_colors(app._status.getvalue())


def _kinds(app: SphinxTestApp) -> list[tuple[int, str]]:
    """The line and the kind of each warning at a line of the source file."""
    found = [
        re.match(r".*a\.cpp:(\d+): WARNING: (\w+):", w) for w in build_warnings(app)
    ]
    assert all(found), build_warnings(app)
    return [(int(match[1]), match[2]) for match in found if match]


def _analyse(
    tmp_path: Path,
    analyse: dict[str, Any],
    *,
    source: str = SOURCE,
    name: str = "a.cpp",
    comment_type: str = "cpp",
) -> tuple[int, str, list[Any]]:
    """``codelinks analyse``: exit code, output without whitespace or colour codes (rich
    wraps it, and colours it where it takes the output for a terminal, as on a CI runner)
    and the records as ``(type, first line)``."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / name).write_text(source, encoding="utf-8")
    toml = tmp_path / "ubproject.toml"
    toml.write_text(_toml(analyse, comment_type), encoding="utf-8")
    outdir = tmp_path / "out"
    outdir.mkdir()
    result = CliRunner().invoke(cli, ["analyse", str(toml), "--outdir", str(outdir)])
    output = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\s+", "", result.output)
    if result.exit_code:
        return result.exit_code, output, []
    marked = json.loads((outdir / "marked_content.json").read_text(encoding="utf-8"))
    records = [
        (record["type"], record["source_map"]["start"]["row"] + 1)
        for record in marked["p"]
    ]
    return result.exit_code, output, records


ONELINE_WARNINGS = [(2, "doxygen_tag"), (8, "missing_square_brackets")]


# --- codelinks analyse ------------------------------------------------------------------


@ON
def test_the_cli_reads_one_line_needs_unless_switched_off(
    tmp_path: Path, switch: dict[str, bool]
) -> None:
    code, output, records = _analyse(tmp_path, {**OTHERS_ON, **switch})

    assert code == 0, output
    assert records == [
        ("need-id-refs", 3),
        ("need", 6),
        ("multiline-need", 11),
        ("need", 16),
    ]
    assert re.findall(r"a\.cpp:(\d+)-(\w+):", output) == [
        (str(line), kind) for line, kind in ONELINE_WARNINGS
    ]


def test_the_cli_reads_no_one_line_need_when_switched_off(tmp_path: Path) -> None:
    """No record and no warning of the one-line parser; the reference and the multi-line
    need are read as before."""
    code, output, records = _analyse(
        tmp_path, {**OTHERS_ON, "get_oneline_needs": False}
    )

    assert code == 0, output
    assert records == [("need-id-refs", 3), ("multiline-need", 11)]
    assert "Analysewarning" not in output


def test_the_cli_with_every_extractor_off_lists_nothing(tmp_path: Path) -> None:
    code, output, records = _analyse(tmp_path, ALL_OFF)

    assert code == 0, output
    assert records == []
    assert "arning" not in output


@pytest.mark.parametrize(
    ("switch", "expected"),
    [({}, ["need-id-refs", "need"]), ({"get_oneline_needs": False}, ["need-id-refs"])],
    ids=["absent", "false"],
)
def test_the_switch_counts_in_a_language_other_than_cpp(
    tmp_path: Path, switch: dict[str, bool], expected: list[str]
) -> None:
    code, output, records = _analyse(
        tmp_path,
        switch,
        source="# @need-ids: REQ_1\n# @One line, IMPL_ONE, impl\nx = 1\n",
        name="a.py",
        comment_type="python",
    )

    assert code == 0, output
    assert [kind for kind, _line in records] == expected


#: one comment directly above a conditional: a reference on line 2, a one-line need on 3.
#: The conditional wraps two declarations, so the comment is about neither of them
ABOVE_CONDITIONAL = """\
namespace lib {
/* @need-ids: REQ_1
   @Above, IMPL_ABOVE, impl */
#if FEATURE
void active();
void other();
#endif
}
"""


@pytest.mark.parametrize(
    ("analyse", "lines"),
    [
        pytest.param({}, ["2", "3"], id="absent"),
        pytest.param({"get_oneline_needs": False}, ["2"], id="false"),
        pytest.param(
            {"get_oneline_needs": False, "get_need_id_refs": False},
            [],
            id="false-and-no-reference",
        ),
    ],
)
def test_a_one_line_marker_above_a_conditional_is_silent_when_switched_off(
    tmp_path: Path, analyse: dict[str, bool], lines: list[str]
) -> None:
    """A marker that is not read is not attached, so not warned about; the reference in
    the same comment keeps its own warning."""
    code, output, _ = _analyse(tmp_path, analyse, source=ABOVE_CONDITIONAL)

    assert code == 0, output
    assert re.findall(r"a\.cpp:(\d+)-marker_above_conditional:", output) == lines
    assert output.count("Analysewarning") == len(lines)


# --- the build --------------------------------------------------------------------------


@WHERE
@ON
def test_a_build_reads_one_line_needs_unless_switched_off(
    tmp_path: Path, make_app: _MakeApp, where: str, switch: dict[str, bool]
) -> None:
    """The tag line of the plain block comment is a need here: what the switch is for."""
    app, _ = _build(make_app, _write(tmp_path, {**OTHERS_ON, **switch}, where))

    needs = _needs(app)
    assert sorted(needs) == ["IMPL_MULTI", "IMPL_ONE", "PARAM_C", "REQ_1"]
    assert len(needs["REQ_1"]["code_url"]) == 1
    assert _kinds(app) == ONELINE_WARNINGS


@WHERE
def test_a_build_reads_no_one_line_need_when_switched_off(
    tmp_path: Path, make_app: _MakeApp, where: str
) -> None:
    app, _ = _build(
        make_app, _write(tmp_path, {**OTHERS_ON, "get_oneline_needs": False}, where)
    )

    needs = _needs(app)
    assert sorted(needs) == ["IMPL_MULTI", "REQ_1"]
    assert len(needs["REQ_1"]["code_url"]) == 1
    assert build_warnings(app) == []
    assert "codelinks [p]: 1 file, 2 markers\n" in _status(app)


@WHERE
def test_a_build_with_every_extractor_off_traces_nothing_silently(
    tmp_path: Path, make_app: _MakeApp, where: str
) -> None:
    """As a project whose files hold no marker: no warning, and its line counts none."""
    app, _ = _build(make_app, _write(tmp_path, ALL_OFF, where))

    assert sorted(_needs(app)) == ["REQ_1"]
    assert build_warnings(app) == []
    assert "codelinks [p]: 1 file, 0 markers\n" in _status(app)


@pytest.mark.parametrize(
    ("switch", "counted"),
    [
        ({}, ", 2 one-line needs not created (no src-trace directive)"),
        ({"get_oneline_needs": False}, ""),
    ],
    ids=["absent", "false"],
)
def test_a_project_no_directive_traces_follows_the_switch(
    tmp_path: Path, make_app: _MakeApp, switch: dict[str, bool], counted: str
) -> None:
    """Its scan counts the one-line needs it does not create: none when they are off."""
    srcdir = _write(
        tmp_path, {**OTHERS_ON, **switch}, "ubproject.toml", directive=False
    )
    app, _ = _build(make_app, srcdir)

    assert f"codelinks [p]: 1 file, 1 reference{counted}\n" in _status(app)
    assert len(_needs(app)["REQ_1"]["code_url"]) == 1


# --- the configuration's own checks -----------------------------------------------------


def _project_config(analyse: dict[str, Any]) -> SourceAnalyseConfig:
    projects: dict[str, Any] = {"p": {"analyse": analyse}}
    generate_project_configs(projects)
    return projects["p"]["analyse_config"]


def test_a_project_without_an_analyse_section_reads_one_line_needs() -> None:
    projects: dict[str, Any] = {"p": {}}
    generate_project_configs(projects)
    assert projects["p"]["analyse_config"].get_oneline_needs is True


@pytest.mark.parametrize("order", [("off", "unset"), ("unset", "off")])
def test_each_project_has_its_own_value(order: tuple[str, str]) -> None:
    """What one project writes says nothing about the others, whichever comes first."""
    sections: dict[str, dict[str, bool]] = {
        "off": {"get_oneline_needs": False},
        "unset": {},
    }
    projects: dict[str, Any] = {name: {"analyse": sections[name]} for name in order}
    generate_project_configs(projects)
    assert projects["off"]["analyse_config"].get_oneline_needs is False
    assert projects["unset"]["analyse_config"].get_oneline_needs is True


@ON
def test_the_one_line_style_is_checked_when_it_is_used(switch: dict[str, bool]) -> None:
    errors = _project_config(
        {**switch, "oneline_comment_style": BAD_STYLE}
    ).check_fields_configuration()
    assert errors == [
        "OneLineCommentStyle configuration errors:",
        "Missing required fields: ['title', 'type']",
    ]


def test_the_one_line_style_is_not_checked_when_switched_off() -> None:
    config = _project_config(
        {"get_oneline_needs": False, "oneline_comment_style": BAD_STYLE}
    )
    assert config.check_fields_configuration() == []


@pytest.mark.parametrize("marker", ["@", "]]"], ids=["start", "end"])
def test_the_one_line_sequences_are_markers_only_when_used(marker: str) -> None:
    """Off, they are no markers of the project, as the multi-line words are none when
    multi-line needs are off: a reference marker may be the same text."""
    section = {
        "need_id_refs": {"markers": [marker]},
        "oneline_comment_style": {"start_sequence": "@", "end_sequence": "]]"},
    }
    assert _project_config(section).check_fields_configuration() == [
        "analyse configuration errors:",
        f"Marker {marker} is defined multiple times",
    ]
    off = _project_config({**section, "get_oneline_needs": False})
    assert off.check_fields_configuration() == []


def test_a_one_line_start_may_be_the_multi_line_word_when_switched_off(
    tmp_path: Path,
) -> None:
    """One word cannot start both; with one-line needs off, ``@need`` opens a multi-line
    need alone."""
    section = {**OTHERS_ON, "oneline_comment_style": {"start_sequence": "@need"}}
    assert _project_config(section).check_fields_configuration() == [
        "analyse configuration errors:",
        "Marker @need is defined multiple times",
    ]
    off = _project_config({**section, "get_oneline_needs": False})
    assert off.check_fields_configuration() == []


@pytest.mark.parametrize("value", ["false", "no", 0, 1], ids=repr)
def test_a_value_that_is_no_boolean_is_refused(tmp_path: Path, value: object) -> None:
    """Never coerced, as ``get_need_id_refs`` and ``get_multiline_needs`` are not; it was
    overwritten before anything checked it."""
    code, output, _ = _analyse(tmp_path, {"get_oneline_needs": value})
    assert code == 2
    assert (
        f"Schemavalidationerrorinfield'get_oneline_needs':{value!r}isnotoftype'boolean'"
        in output.replace("│", "")
    )


@WHERE
def test_a_value_that_is_no_boolean_stops_the_build(
    tmp_path: Path, make_app: _MakeApp, where: str
) -> None:
    srcdir = _write(tmp_path, {"get_oneline_needs": 0}, where)
    with pytest.raises(
        ExtensionError, match="'get_oneline_needs': 0 is not of type 'boolean'"
    ):
        make_app(srcdir=srcdir)


# --- incremental builds, and the upgrade ------------------------------------------------


def test_switching_the_value_reads_the_page_again(
    tmp_path: Path, make_app: _MakeApp
) -> None:
    srcdir = _write(tmp_path, OTHERS_ON, "ubproject.toml")
    app, _ = _build(make_app, srcdir)
    assert "IMPL_ONE" in _needs(app)

    off = {**OTHERS_ON, "get_oneline_needs": False}
    (srcdir / "ubproject.toml").write_text(_toml(off), encoding="utf-8")
    app, read = _build(make_app, srcdir, fresh=False)
    assert read == ["index"]
    assert sorted(_needs(app)) == ["IMPL_MULTI", "REQ_1"]

    app, read = _build(make_app, srcdir, fresh=False)
    assert read == []

    (srcdir / "ubproject.toml").write_text(_toml(OTHERS_ON), encoding="utf-8")
    app, read = _build(make_app, srcdir, fresh=False)
    assert read == ["index"]
    assert "IMPL_ONE" in _needs(app)


@WHERE
@pytest.mark.parametrize(
    ("switch", "expected_read"),
    [
        pytest.param({"get_oneline_needs": False}, ["index"], id="false"),
        pytest.param({}, [], id="absent"),
    ],
)
def test_an_environment_read_with_the_value_forced_on(
    tmp_path: Path,
    make_app: _MakeApp,
    monkeypatch: pytest.MonkeyPatch,
    where: str,
    switch: dict[str, bool],
    expected_read: list[str],
) -> None:
    """The environment of a release that forced the value to ``True`` holds the one-line
    needs of a project that wrote ``false``. The resolved configuration is part of what
    Sphinx compares (``src_trace_projects``), so this version reads that project's page
    again with ``env_version`` unchanged, and no page of a project that did not write
    the key."""

    def forced(projects: dict[str, Any]) -> None:
        generate_project_configs(projects)
        for project in projects.values():
            project["analyse_config"].get_oneline_needs = True

    srcdir = _write(tmp_path, {**OTHERS_ON, **switch}, where)
    with monkeypatch.context() as patch:
        patch.setattr(config_module, "generate_project_configs", forced)
        patch.setattr(source_tracing, "generate_project_configs", forced)
        app, _ = _build(make_app, srcdir)
    assert "IMPL_ONE" in _needs(app)

    app, read = _build(make_app, srcdir, fresh=False)
    assert read == expected_read
    assert ("IMPL_ONE" in _needs(app)) is (not switch)
