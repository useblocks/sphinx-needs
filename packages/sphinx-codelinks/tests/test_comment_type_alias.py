"""``comment_type = "csharp"``, ubCode's spelling of C#, is read as ``cs`` everywhere.

One ``ubproject.toml`` serves both tools, so each reader of a ``comment_type`` is run here
under both spellings and the results compared: the two configuration objects, the CLI's two
commands, and a Sphinx build configured in ``ubproject.toml`` and in ``conf.py``. The
spellings neither tool documents stay refused, by a message that names ``csharp``.
"""

import json
import re
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
from sphinx.testing.util import SphinxTestApp
from sphinx.util.console import strip_colors
from typer.testing import CliRunner

from sphinx_codelinks.analyse.analyse import SourceAnalyse
from sphinx_codelinks.cmd import app
from sphinx_codelinks.config import (
    NeedIdRefsConfig,
    SourceAnalyseConfig,
    convert_analyse_config,
    generate_project_configs,
)
from sphinx_codelinks.source_discover.config import (
    COMMENT_TYPE_ALIASES,
    CommentType,
    CommentTypeName,
    SourceDiscoverConfig,
)
from sphinx_codelinks.source_discover.source_discover import SourceDiscover
from sphinx_needs.api import get_needs_view
from sphinx_needs_testkit import build_warnings

SPELLINGS = ("cs", "csharp")
REFUSED = ("c#", "C#", "CS", "Csharp", "CSharp", "c_sharp", " csharp", "")

#: every kind of record: a one-line need on a class, a reference on a method, and a
#: multi-line need in a C# doc comment, beside a file of another language
SOURCES = {
    "src/Widget.cs": """\
using System;

namespace Acme.Gfx
{
    /// @ A widget, IMPL_WIDGET, impl
    [Serializable]
    public class Widget
    {
        // @need-ids: IMPL_WIDGET
        public void Draw(int depth) { }

        /// @need impl: The area
        /// :id: IMPL_AREA
        ///
        /// Width times height.
        /// @endneed
        public int Area => 1;

        // @ Too, many, fields, for, the, style, here
        int unused;
    }
}
""",
    "src/other.cpp": "// @ Not C#, IMPL_CPP, impl\nvoid f();\n",
}


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _toml(spelling: str) -> str:
    return f"""\
[codelinks.projects.p.source_discover]
src_dir = "./src"
gitignore = false
comment_type = "{spelling}"

[codelinks.projects.p.analyse]
get_oneline_needs = true
get_need_id_refs = true
get_multiline_needs = true
"""


def _plain(output: str) -> str:
    """Typer's panels as one line: no ANSI escapes, no box characters, no wrapping."""
    output = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", output)
    return re.sub(r"\s+", " ", re.sub(r"[─│╭╮╯╰]", " ", output))


def _page(html: str) -> str:
    """A page without the random container ids Sphinx-Needs gives each card."""
    return re.sub(r"SNCB-[0-9a-f]+", "SNCB", html)


def test_the_alias_names_one_comment_type() -> None:
    """An alias is no comment type of its own, and a CLI option offers both kinds."""
    assert COMMENT_TYPE_ALIASES == {"csharp": CommentType.cs}
    assert not set(COMMENT_TYPE_ALIASES) & {member.value for member in CommentType}
    assert [name.value for name in CommentTypeName] == [
        *(member.value for member in CommentType),
        *COMMENT_TYPE_ALIASES,
    ]


def test_the_configuration_objects_are_equal() -> None:
    """Both classes resolve the alias themselves, so neither depends on a caller."""
    assert SourceDiscoverConfig(comment_type="csharp") == SourceDiscoverConfig(
        comment_type="cs"
    )
    # an explicit ``exclude`` skips the default's derivation, not the alias
    assert SourceDiscoverConfig(
        comment_type="csharp", exclude=["x"]
    ) == SourceDiscoverConfig(comment_type="cs", exclude=["x"])
    assert SourceDiscoverConfig(comment_type="csharp").check_schema() == []
    assert (
        SourceAnalyseConfig(comment_type="csharp").comment_type  # ty: ignore[invalid-argument-type]
        == CommentType.cs
    )


def test_the_generated_project_configurations_are_equal() -> None:
    """The objects a build and ``codelinks analyse`` read are the same objects; the
    section keeps what the user wrote."""
    projects = {
        spelling: tomllib.loads(_toml(spelling))["codelinks"]["projects"]
        for spelling in SPELLINGS
    }
    for config in projects.values():
        generate_project_configs(config)
    cs, csharp = (projects[spelling]["p"] for spelling in SPELLINGS)
    assert csharp["source_discover_config"] == cs["source_discover_config"]
    assert csharp["analyse_config"] == cs["analyse_config"]
    assert csharp["analyse_config"].comment_type is CommentType.cs
    assert csharp["source_discover"]["comment_type"] == "csharp"


def test_the_api_conversion_reads_the_alias(tmp_path: Path) -> None:
    """``convert_analyse_config`` takes the comment type of the discovery it is given."""
    _write(tmp_path, SOURCES)
    discover = SourceDiscover(
        SourceDiscoverConfig(tmp_path, gitignore=False, comment_type="csharp")
    )
    assert [path.name for path in discover.source_paths] == ["Widget.cs"]
    config = convert_analyse_config(None, discover)
    assert config.comment_type is CommentType.cs


@pytest.mark.parametrize("spelling", REFUSED)
def test_another_spelling_is_refused(spelling: str) -> None:
    config = SourceDiscoverConfig(comment_type=spelling)
    assert config.comment_type == spelling
    [error] = config.check_schema()
    assert error.startswith(
        f"Schema validation error in field 'comment_type': {spelling!r} is not one of "
    )
    assert "'cs', 'csharp', 'go'" in error


def test_discovery_reads_an_alias_assigned_after_construction(tmp_path: Path) -> None:
    """The schema accepts ``csharp``, so discovery and the conversion of its
    configuration must too, whenever the value was set."""
    _write(tmp_path, SOURCES)
    config = SourceDiscoverConfig(tmp_path, gitignore=False)
    config.comment_type = "csharp"
    assert config.check_schema() == []
    discover = SourceDiscover(config)
    assert [path.name for path in discover.source_paths] == ["Widget.cs"]
    assert convert_analyse_config(None, discover).comment_type == CommentType.cs


def _analysed(
    root: Path, spelling: str, *, assigned: bool = False
) -> tuple[list[object], list[object]]:
    """The records and warnings of ``Widget.cs``, analysed directly; with ``assigned``,
    the comment type is set on the made configuration."""
    config = SourceAnalyseConfig(
        src_files=[root / "src" / "Widget.cs"],
        src_dir=root / "src",
        comment_type="cpp" if assigned else spelling,  # ty: ignore[invalid-argument-type]
        get_oneline_needs=True,
        get_need_id_refs=True,
        get_multiline_needs=True,
        need_id_refs_config=NeedIdRefsConfig(),
    )
    if assigned:
        config.comment_type = spelling  # ty: ignore[invalid-assignment]
    analyse = SourceAnalyse(config)
    analyse.git_remote_url = None
    analyse.git_commit_rev = None
    analyse.run()
    return (
        [marker.to_dict() for marker in analyse.all_marked_content],
        list(analyse.warnings),
    )


def test_the_analysis_api_reads_the_alias(tmp_path: Path) -> None:
    """A ``SourceAnalyseConfig`` made by hand, without a discovery configuration."""
    _write(tmp_path, SOURCES)
    records, warnings = _analysed(tmp_path, "cs")
    assert len(records) == 3
    assert warnings
    assert _analysed(tmp_path, "csharp") == (records, warnings)
    assert _analysed(tmp_path, "csharp", assigned=True) == (records, warnings)


def test_analyse_writes_the_same_file(tmp_path: Path) -> None:
    """``codelinks analyse`` over one tree: the same bytes, and the same output."""
    _write(tmp_path, SOURCES)
    written = {}
    for spelling in SPELLINGS:
        config = tmp_path / "ubproject.toml"
        config.write_text(_toml(spelling), encoding="utf-8")
        outdir = tmp_path / "out"
        outdir.mkdir(exist_ok=True)
        result = CliRunner().invoke(app, ["analyse", str(config), "-o", str(outdir)])
        assert result.exit_code == 0, result.output
        output = outdir / "marked_content.json"
        written[spelling] = (output.read_bytes(), result.output)
        output.unlink()
    assert written["csharp"] == written["cs"]

    records = json.loads(written["csharp"][0])["p"]
    assert [record["type"] for record in records] == [
        "need",
        "need-id-refs",
        "multiline-need",
    ]
    # a multi-line need's record holds no scope
    assert [record["scope"]["language"] for record in records[:2]] == ["csharp"] * 2
    assert "too_many_fields" in written["csharp"][1]


@pytest.mark.parametrize("excludes", [[], ["-e", "**/nothing/**"]])
def test_discover_lists_the_same_files(tmp_path: Path, excludes: list[str]) -> None:
    _write(tmp_path, SOURCES)
    listed = {}
    for spelling in SPELLINGS:
        result = CliRunner().invoke(
            app,
            ["discover", str(tmp_path), "-c", spelling, "--no-gitignore", *excludes],
        )
        assert result.exit_code == 0, result.output
        listed[spelling] = result.output
    assert listed["csharp"] == listed["cs"]
    assert "1 files discovered" in listed["csharp"]
    assert "Widget.cs" in listed["csharp"]


@pytest.mark.parametrize("spelling", ["c#", "CSharp"])
def test_the_cli_refuses_another_spelling(tmp_path: Path, spelling: str) -> None:
    _write(tmp_path, {**SOURCES, "ubproject.toml": _toml(spelling)})
    for command in (
        ["analyse", str(tmp_path / "ubproject.toml")],
        ["discover", str(tmp_path), "--comment-type", spelling],
    ):
        result = CliRunner().invoke(app, command)
        assert result.exit_code == 2, result.output
        output = _plain(result.output)
        assert f"'{spelling}' is not one of" in output
        assert "'csharp'" in output


_CONF = 'extensions = ["sphinx_needs", "sphinx_codelinks"]\nneeds_build_json = False\n'
_CONF_PROJECTS = """\
src_trace_projects = {{
    "p": {{
        "source_discover": {{
            "src_dir": "./src",
            "gitignore": False,
            "comment_type": "{}",
        }},
        "analyse": {{"get_multiline_needs": True}},
    }}
}}
"""


def _project(root: Path, spelling: str, where: str) -> None:
    files = {
        "conf.py": _CONF,
        "index.rst": "Trace\n=====\n\n.. src-trace::\n   :project: p\n",
    }
    if where == "ubproject.toml":
        files["ubproject.toml"] = _toml(spelling)
    else:
        files["conf.py"] += _CONF_PROJECTS.format(spelling)
    _write(root, files)


@pytest.mark.parametrize("where", ["ubproject.toml", "conf.py"])
def test_a_build_reads_the_alias(
    tmp_path: Path, make_app: Callable[..., SphinxTestApp], where: str
) -> None:
    """``src-trace`` gives the same needs, page and warnings under both spellings, and
    switching from one to the other is an ordinary configuration change: the documents
    are read once more, and the build after that reads nothing."""
    _write(tmp_path, SOURCES)
    built = {}
    for spelling in SPELLINGS:
        _project(tmp_path, spelling, where)
        app_ = make_app(srcdir=tmp_path)
        app_.build()
        assert "1 added, 0 changed, 0 removed" in strip_colors(app_.status.getvalue())
        built[spelling] = (
            {key: dict(need) for key, need in get_needs_view(app_).items()},
            _page(Path(app_.outdir, "index.html").read_text(encoding="utf-8")),
            # a second app in one process registers Sphinx's own nodes again
            [w for w in build_warnings(app_) if "while setting up extension" not in w],
        )
    needs, _, warnings = built["csharp"]
    assert set(needs) == {"IMPL_WIDGET", "IMPL_AREA"}
    assert any("too_many_fields" in warning for warning in warnings)
    assert built["csharp"] == built["cs"]

    again = make_app(srcdir=tmp_path)
    again.build()
    assert "0 added, 0 changed, 0 removed" in strip_colors(again.status.getvalue())
